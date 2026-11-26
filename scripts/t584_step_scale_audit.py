# -*- coding: utf-8 -*-
"""T-584: does the price come back at the grid's own step by more than the costs? A direct test on ticks, no grid.

THE QUESTION (T-583, 11.10). For a price without predictability the mean result of any strategy with a
bounded position is minus the costs (a martingale argument: reasoning, not a measurement). So a mean-reversion
grid can have a positive expectation only where the price returns after an adverse move of the size the grid
trades by more than the spread. The project measured variance ratios and autocorrelation only on DAILY series and
only as features to compare 16-23 symbols (T-396.3, T-409.1); never at the step of the grid, never per era, never
with millions of ticks. This instrument does that.

WHAT IT MEASURES per CELL = (leg, era); legs are the nine of T-531, eras early 2010-05-20..2014-12-01 and mid
2015-01-20..2022-05-01 (Dukascopy ticks) and ours 2022-06-01..2026-07-15 (Robo ticks):

  1. VARIANCE RATIOS between the horizons 15 min, 1 h, 4 h, 1 day (overlapping returns taken every 15 minutes):
     VR(60|15) = Var(r_60) / (4 Var(r_15)), VR(240|60), VR(1440|240); a week-block bootstrap gives the interval.
  2. THE CONTINUATION AFTER AN ADVERSE EXCURSION. At every 60th minute counted from the first minute of each session (NOT from the clock
     hour: 183 of 220 sessions of EURCAD ours start at :05 or :06) an ANCHOR price is taken.
     The first minute at which the mid price has moved k steps against a position (k = 1, 3, 6; the step is the
     champion's own grid_step_base_pips of that side: down for the buy side, up for the sell side) is the EVENT.
     The FAVORABLE move over the next H (1 h, 4 h, 1 day) is measured from the event minute, in pips, and the cost
     is half the spread at entry plus half the spread at exit. For a martingale the favorable move has mean zero
     (the event is a stopping time that looks only at the past); a positive mean is reversion, a negative one is
     continuation. A week-block bootstrap gives the interval of the mean and of the mean minus the cost.
  3. THE PRIMARY STATISTIC, fixed BEFORE any run: k = 3, H = 4 h, the mean of the net favorable moves of the buy
     side and of the sell side (the drift of the era cancels between the two sides). A cell is EXPLOITABLE when
     the lower 95% bound of that net is above zero.
  4. The rank correlation, over the cells, of the primary statistic with the yearly ratio of the grid in the same
     cell (the median of the T-531 windows that START inside the era - they may end up to four years after its border - for early
     and mid; for ours the registered champion score of the 4-year window the steps were FITTED on, i.e. inside the selection).

Sessions: a gap of more than 90 minutes ends a session (weekend, holiday); anchors, search window (72 h) and the
forward window never cross a session end, so a weekend gap is never read as a reversion. A minute without a tick is
filled with the last mid, never with zero.

DECISIONS THE REGISTRATION DID NOT NAME (found by the independent reader, docs/reports/T584_reader_recount.txt A1-A5; they decide
WHICH cell is flagged, so the report prints them): (A1) the lattices (anchors and the returns of the variance ratios) start at the first
minute of each session; (A2) the spread of a minute is the MEAN of its tick spreads, the mid is the LAST tick of the minute; (A3) three
READINGS of the primary statistic, all printed: S (the run of 11.10) an event needs the forward window of the LONGEST horizon (1 day)
inside the session, so the three horizons share one event set; P every horizon needs only its OWN forward window (the registration says
'the forward window never crosses a session end', which is nearer to P); D reading S without the single week whose removal lowers the net
the most (the influence of one week). P and D were added AFTER the count of S, as a test of stability, not as a second rule; a cell is
called robust only if it is exploitable under all three; (A4) the threshold test is (mid - anchor) / pip >= k * step in floating point
(exact integer arithmetic differs for 0-12 of ~18000 events); (A5) a tick with a non-positive bid or ask is dropped before the minute is
built and counted (cell field bad_quotes): Dukascopy GBPNZD 2010-10-08 09:12:30.077 has bid 0.0000 and ask 0.00005 against a price near
2.11, the only such tick in the 27 tapes by the reader's scan.

CONTROLS (--controls): a synthetic price = random walk + a mean-reverting component of a chosen size (the planted
edge) is run through the SAME estimator; the share of 20 draws in which the primary statistic is exploitable is the
detection rate, and with no planted component it is the false-positive rate (must stay near 2.5% one-sided).

Usage:
  python -X utf8 scripts/t584_step_scale_audit.py --mini             # 2 legs x 1 era, judged
  python -X utf8 scripts/t584_step_scale_audit.py --run [--legs A,B] [--eras early,mid,ours]
  python -X utf8 scripts/t584_step_scale_audit.py --controls         # planted-edge and null controls
  python -X utf8 scripts/t584_step_scale_audit.py --report [--write] # assemble the report from the cell results
  python -X utf8 scripts/t584_step_scale_audit.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import gzip
import io
import json
import math
import os
import re
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CELLS = os.path.join(ROOT, "logs", "t584_cells")
CACHE = os.path.join(ROOT, "logs", "t584_cache")
REPORT = os.path.join(ROOT, "docs", "reports", "T584_step_scale_audit.txt")
HIST_DIR = r"<DATA>\tick_cache_duka_hist"
ROBO_DIR = r"<DATA>\tick_cache"
REGISTRY = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
T531 = os.path.join(ROOT, "docs", "reports", "T531_rolling_floor.txt")

LEGS9 = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
GAP_MIN = 90                       # minutes: a longer gap ends a session
VR_HORIZONS = (15, 60, 240, 1440)  # minutes
VR_STRIDE = 15
KS = (1, 3, 6)                     # steps against the position
HS = (60, 240, 1440)               # forward horizons, minutes
PRIMARY_K = 3
PRIMARY_H = 240
POWER80 = (1.959964 + 0.841621) / 1.959964     # a true effect of POWER80 half-widths of the interval puts its lower bound above zero in 80% of the runs (normal approximation)
W_MIN = 4320                       # search window of an excursion, 72 hours
ANCHOR_STRIDE = 60                 # one anchor per full hour of a session
MIN_EVENTS = 30                    # BOTH sides need at least this many events, or the cell has no primary statistic
BOOT = 1000
MINUTE_NS = 60_000_000_000
WEEK_MIN = 7 * 1440
WEEK_SHIFT = 4 * 1440              # epoch day 0 is a Thursday: shift to Monday-aligned weeks


def pip_size(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


# --- ticks to a minute grid ---------------------------------------------------------------------

def minute_reduce(t_ns, bid, ask):
    """One row per minute with ticks: (minute, last mid, sum of spreads, tick count). Input in time order."""
    if t_ns.size == 0:
        z = np.zeros(0)
        return np.zeros(0, dtype=np.int64), z, z.copy(), np.zeros(0, dtype=np.int64)
    mid = (bid + ask) * 0.5
    spr = ask - bid
    minute = t_ns // MINUTE_NS
    change = np.flatnonzero(np.diff(minute))
    ends = np.append(change, minute.size - 1)
    starts = np.concatenate(([0], change + 1))
    return minute[ends], mid[ends], np.add.reduceat(spr, starts), (ends - starts + 1).astype(np.int64)


def merge_minutes(parts):
    """Merge per-chunk minute rows (in time order); a minute split between two chunks becomes one row."""
    parts = [p for p in parts if p[0].size]
    if not parts:
        return minute_reduce(np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0))
    mm = np.concatenate([p[0] for p in parts])
    lm = np.concatenate([p[1] for p in parts])
    ss = np.concatenate([p[2] for p in parts])
    cc = np.concatenate([p[3] for p in parts])
    if mm.size > 1 and np.any(np.diff(mm) < 0):
        raise ValueError("minute rows are not in time order")
    change = np.flatnonzero(np.diff(mm))
    ends = np.append(change, mm.size - 1)
    starts = np.concatenate(([0], change + 1))
    return mm[ends], lm[ends], np.add.reduceat(ss, starts), np.add.reduceat(cc, starts)


def to_grid(mm, last_mid, spr_sum, cnt, gap: int = GAP_MIN) -> dict:
    """Regular one-minute grid inside sessions (a gap longer than `gap` minutes starts a new session); an empty
    minute carries the last mid and the last spread forward."""
    if mm.size == 0:
        raise ValueError("no ticks")
    spread = spr_sum / cnt
    brk = np.flatnonzero(np.diff(mm) > gap)
    s_starts = np.concatenate(([0], brk + 1))
    s_ends = np.append(brk, mm.size - 1)
    mids, sprs, epochs, bounds = [], [], [], []
    pos = 0
    for a, b in zip(s_starts, s_ends):
        m0, m1 = int(mm[a]), int(mm[b])
        n = m1 - m0 + 1
        idx = (mm[a:b + 1] - m0).astype(np.int64)
        gm = np.full(n, np.nan)
        gs = np.full(n, np.nan)
        gm[idx] = last_mid[a:b + 1]
        gs[idx] = spread[a:b + 1]
        have = np.where(np.isnan(gm), 0, np.arange(n))
        np.maximum.accumulate(have, out=have)
        mids.append(gm[have])
        sprs.append(gs[have])
        epochs.append(np.arange(m0, m1 + 1, dtype=np.int64))
        bounds.append((pos, pos + n))
        pos += n
    return dict(mid=np.concatenate(mids), spr=np.concatenate(sprs), epoch=np.concatenate(epochs), bounds=np.array(bounds, dtype=np.int64))


def week_ids(epoch_min):
    """Monday-aligned week number of each grid position."""
    return (epoch_min - WEEK_SHIFT) // WEEK_MIN


# --- the statistics -------------------------------------------------------------------------------

def vr_components(grid: dict, pip: float, phase: int = 0, horizons=VR_HORIZONS):
    """Per week sums of squared returns and counts for every horizon (returns every VR_STRIDE minutes, in pips; the lattice starts
    `phase` minutes after the first minute of each session)."""
    wk = week_ids(grid["epoch"])
    uw = np.unique(wk)
    sums = np.zeros((uw.size, len(horizons)))
    cnts = np.zeros((uw.size, len(horizons)))
    mid = grid["mid"] / pip
    for s0, s1 in grid["bounds"]:
        for j, h in enumerate(horizons):
            p = np.arange(s0 + phase, s1 - h, VR_STRIDE)
            if p.size == 0:
                continue
            r = mid[p + h] - mid[p]
            wi = np.searchsorted(uw, wk[p])
            sums[:, j] += np.bincount(wi, weights=r * r, minlength=uw.size)
            cnts[:, j] += np.bincount(wi, minlength=uw.size)
    return uw, sums, cnts


def vr_from_totals(tot):
    """tot: (B, 2 * len(VR_HORIZONS)) totals of [sums..., counts...]; returns the ratios (B, len - 1)."""
    nh = len(VR_HORIZONS)
    var = tot[:, :nh] / np.maximum(tot[:, nh:], 1.0)
    out = []
    with np.errstate(divide="ignore", invalid="ignore"):                  # a flat series has zero variance: the ratio is NaN, not an error
        for j in range(1, nh):
            out.append(var[:, j] / ((VR_HORIZONS[j] / VR_HORIZONS[j - 1]) * var[:, j - 1]))
    return np.stack(out, axis=1)


def vr_phases(grid: dict, pip: float) -> dict:
    """VR(60|15) on each of the VR_STRIDE phases of the 15-minute lattice (point estimates; the printed intervals use phase 0, the lattice
    that starts with the session) and pooled over all phases (the reader, F5: the phase moves the estimate by 0.03-0.04)."""
    hs = (VR_HORIZONS[0], VR_HORIZONS[1])
    tot = np.zeros(4)
    per = []
    with np.errstate(divide="ignore", invalid="ignore"):                  # a flat series has zero variance: the ratio is NaN, not an error
        for ph in range(VR_STRIDE):
            _uw, s, c = vr_components(grid, pip, phase=ph, horizons=hs)
            t_ = np.concatenate([s.sum(axis=0), c.sum(axis=0)])
            tot += t_
            var = t_[:2] / np.maximum(t_[2:], 1.0)
            per.append(float(var[1] / ((hs[1] / hs[0]) * var[0])))
        var = tot[:2] / np.maximum(tot[2:], 1.0)
        return dict(min=min(per), max=max(per), pooled=float(var[1] / ((hs[1] / hs[0]) * var[0])), phase0=per[0])


def find_events(grid: dict, steps: dict, pip: float, ks=KS, hs=HS, w_min: int = W_MIN, stride: int = ANCHOR_STRIDE) -> dict:
    """READING S (the run of 11.10): find_events_all restricted to the events whose forward window fits for EVERY horizon (see shared_only)."""
    return shared_only(find_events_all(grid, steps, pip, ks, hs, w_min, stride))


def find_events_all(grid: dict, steps: dict, pip: float, ks=KS, hs=HS, w_min: int = W_MIN, stride: int = ANCHOR_STRIDE) -> dict:
    """Events per (side, k) for READING P: arrays of the week id, the favorable moves and the costs (pips) for every horizon.

    side 'buy' has the price FALLING against the position by k steps, side 'sell' RISING; the favorable move is the
    recovery after the event minute. Anchors and the search stay inside one session; an event is kept when the forward window of
    the SHORTEST horizon fits, and the favorable move and the cost of a longer horizon whose own forward window would leave the
    session are NaN (that horizon has no such event)."""
    mid = grid["mid"]
    spr = grid["spr"]
    wk = week_ids(grid["epoch"])
    hmin = min(hs)
    acc = {(side, k): dict(week=[], fav=[[] for _ in hs], cost=[[] for _ in hs]) for side in ("buy", "sell") for k in ks}
    for s0, s1 in grid["bounds"]:
        a = s0
        while a < s1 - 1:
            upper = min(a + w_min, s1 - 1 - hmin)
            if upper < a + 1:
                a += stride
                continue
            seg = (mid[a + 1:upper + 1] - mid[a]) / pip
            rmin = np.minimum.accumulate(seg)
            rmax = np.maximum.accumulate(seg)
            for side in ("buy", "sell"):
                step = steps[side]
                for k in ks:
                    d = k * step
                    if side == "buy":
                        j = int(np.searchsorted(-rmin, d, side="left"))
                    else:
                        j = int(np.searchsorted(rmax, d, side="left"))
                    if j >= seg.size:
                        continue
                    tau = a + 1 + j
                    rec = acc[(side, k)]
                    rec["week"].append(wk[tau])
                    sign = 1.0 if side == "buy" else -1.0
                    for i, h in enumerate(hs):
                        if tau + h > s1 - 1:
                            rec["fav"][i].append(np.nan)
                            rec["cost"][i].append(np.nan)
                        else:
                            rec["fav"][i].append(sign * (mid[tau + h] - mid[tau]) / pip)
                            rec["cost"][i].append(0.5 * (spr[tau] + spr[tau + h]) / pip)
            a += stride
    out = {}
    for key, rec in acc.items():
        out[key] = dict(week=np.array(rec["week"], dtype=np.int64),
                        fav=np.array(rec["fav"], dtype=float).reshape(len(hs), -1),
                        cost=np.array(rec["cost"], dtype=float).reshape(len(hs), -1))
    return out


def shared_only(events: dict) -> dict:
    """READING S: the events whose forward windows fit for ALL horizons (no NaN): one event set for every horizon."""
    out = {}
    for key, ev in events.items():
        ok = ~np.isnan(ev["fav"]).any(axis=0)
        out[key] = dict(week=ev["week"][ok], fav=ev["fav"][:, ok], cost=ev["cost"][:, ok])
    return out


def week_table(events: dict, key, hi: int, uw):
    """(sum of favorable, sum of cost, count) per week of `uw` for one (side, k) and horizon index."""
    ev = events[key]
    if ev["week"].size == 0:
        z = np.zeros(uw.size)
        return z, z.copy(), z.copy()
    ok = ~np.isnan(ev["fav"][hi])                       # NaN: the forward window of THIS horizon leaves the session (reading P)
    wi = np.searchsorted(uw, ev["week"][ok])
    f = np.bincount(wi, weights=ev["fav"][hi][ok], minlength=uw.size)
    c = np.bincount(wi, weights=ev["cost"][hi][ok], minlength=uw.size)
    n = np.bincount(wi, minlength=uw.size).astype(float)
    return f, c, n


def boot_totals(table: np.ndarray, reps: int, seed: int):
    """Resample the weeks (rows of `table`) with replacement; returns the (reps, columns) totals."""
    rng = np.random.default_rng(seed)
    w = table.shape[0]
    if w == 0:
        return np.zeros((reps, table.shape[1]))
    idx = rng.integers(0, w, size=(reps, w))
    return table[idx].sum(axis=1)


def net_stat(tot: np.ndarray):
    """tot columns: fav_b, cost_b, n_b, fav_s, cost_s, n_s -> (net mean over both sides, mean fav over both sides)."""
    nb = np.maximum(tot[:, 2], 1.0)
    ns = np.maximum(tot[:, 5], 1.0)
    fav = 0.5 * (tot[:, 0] / nb + tot[:, 3] / ns)
    cost = 0.5 * (tot[:, 1] / nb + tot[:, 4] / ns)
    return fav - cost, fav


def primary_stat(ev: dict, uwe, reps: int, seed: int):
    """The primary statistic of an event set: (dict, the table of weeks). BOTH sides need MIN_EVENTS events or the cell has none."""
    hi_p = HS.index(PRIMARY_H)
    fb, cb, nb = week_table(ev, ("buy", PRIMARY_K), hi_p, uwe)
    fs, cs, ns = week_table(ev, ("sell", PRIMARY_K), hi_p, uwe)
    tab_p = np.stack([fb, cb, nb, fs, cs, ns], axis=1)
    n_b, n_s = int(nb.sum()), int(ns.sum())
    prim = {"n_buy": n_b, "n_sell": n_s, "net": None, "fav": None, "lo": None, "hi": None, "exploitable": None, "net_buy": None, "net_sell": None, "top4_share": None}
    if n_b >= MIN_EVENTS and n_s >= MIN_EVENTS:
        net0, fav0 = net_stat(tab_p.sum(axis=0, keepdims=True))
        netb, _fb = net_stat(boot_totals(tab_p, reps, seed))
        lo, hi = np.percentile(netb, [2.5, 97.5])
        # where the net comes from: each side alone, and the share of the net that the four best weeks carry (a week's part of the net is its event nets over the side's events, averaged over the sides)
        contrib = 0.5 * ((tab_p[:, 0] - tab_p[:, 1]) / n_b + (tab_p[:, 3] - tab_p[:, 4]) / n_s)
        top4 = float(np.sort(contrib)[::-1][:4].sum() / net0[0]) if net0[0] > 0 else None
        prim.update(net=float(net0[0]), fav=float(fav0[0]), lo=float(lo), hi=float(hi), exploitable=bool(lo > 0.0),
                    net_buy=float((tab_p[:, 0].sum() - tab_p[:, 1].sum()) / n_b), net_sell=float((tab_p[:, 3].sum() - tab_p[:, 4].sum()) / n_s), top4_share=top4)
    return prim, tab_p


def leave_best_week_out(tab_p: np.ndarray, uwe, reps: int, seed: int) -> dict:
    """READING D: the primary statistic without the single week whose removal lowers the net the most (a week that leaves a side with fewer than
    MIN_EVENTS events is not a candidate): the week id, the net and its bootstrap bounds."""
    out = {"week": None, "net": None, "lo": None, "hi": None, "exploitable": None}
    if tab_p.shape[0] < 2 or tab_p[:, 2].sum() < MIN_EVENTS or tab_p[:, 5].sum() < MIN_EVENTS:
        return out
    loo = tab_p.sum(axis=0)[None, :] - tab_p                                  # totals without week i
    nets, _fav = net_stat(loo)
    nets = np.where((loo[:, 2] >= MIN_EVENTS) & (loo[:, 5] >= MIN_EVENTS), nets, np.inf)
    i = int(np.argmin(nets))
    if not np.isfinite(nets[i]):
        return out
    rest = np.delete(tab_p, i, axis=0)
    net0, _f0 = net_stat(rest.sum(axis=0, keepdims=True))
    netb, _fb = net_stat(boot_totals(rest, reps, seed))
    lo, hi = np.percentile(netb, [2.5, 97.5])
    out.update(week=int(uwe[i]), net=float(net0[0]), lo=float(lo), hi=float(hi), exploitable=bool(lo > 0.0))
    return out


def cell_stats(grid: dict, steps: dict, pip: float, seed: int = 584, reps: int = BOOT, extras: bool = True) -> dict:
    """All numbers of one cell. `extras` adds the stability readings P and D of the primary statistic and the phases of VR(60|15)."""
    out: dict = {}
    mid_pips = grid["mid"] / pip
    out["n_minutes"] = int(grid["mid"].size)
    out["n_sessions"] = int(len(grid["bounds"]))
    out["mean_spread_pips"] = float(np.mean(grid["spr"]) / pip)
    out["bad_quotes"] = int(grid.get("bad_quotes", 0))
    uw, vs, vc = vr_components(grid, pip)
    out["n_weeks"] = int(uw.size)
    tab = np.concatenate([vs, vc], axis=1)
    pt = vr_from_totals(tab.sum(axis=0, keepdims=True))[0]
    bt = vr_from_totals(boot_totals(tab, reps, seed))
    out["vr"] = {}
    for j in range(1, len(VR_HORIZONS)):
        lo, hi = np.percentile(bt[:, j - 1], [2.5, 97.5])
        out["vr"]["%d|%d" % (VR_HORIZONS[j], VR_HORIZONS[j - 1])] = [float(pt[j - 1]), float(lo), float(hi)]
    ev_all = find_events_all(grid, steps, pip)
    ev = shared_only(ev_all)
    uwe = np.unique(np.concatenate([e["week"] for e in ev_all.values()] + [uw]))
    out["events"] = {}
    for (side, k), e in ev.items():
        out["events"]["%s%d" % (side, k)] = {"n": int(e["week"].size)}
        for hi_, h in enumerate(HS):
            f, c, n = week_table(ev, (side, k), hi_, uwe)
            tf, tc, tn = f.sum(), c.sum(), n.sum()
            if tn > 0:
                out["events"]["%s%d" % (side, k)]["h%d" % h] = [float(tf / tn), float(tc / tn)]
    # the primary statistic with a joint bootstrap of both sides (reading S)
    out["primary"], tab_p = primary_stat(ev, uwe, reps, seed + 1)
    if extras:
        out["primary_ph"], _tab = primary_stat(ev_all, uwe, reps, seed + 1)
        out["primary_drop"] = leave_best_week_out(tab_p, uwe, reps, seed + 2)
        out["vr_phase"] = vr_phases(grid, pip)
    out["steps"] = dict(steps)
    out["mid_range_pips"] = [float(mid_pips.min()), float(mid_pips.max())]
    return out


# --- reading the tick files ------------------------------------------------------------------------

def era_files(leg: str, era: str, hist_dir: str = HIST_DIR, robo_dir: str = ROBO_DIR) -> list[str]:
    """The tick files of a cell in time order: Dukascopy one-month files for early and mid, the Robo tape for ours."""
    if era == "ours":
        best = None
        for p in glob.glob(os.path.join(robo_dir, "%s_2022-06-01_*.parquet" % leg)):
            m = re.match(r"^%s_2022-06-01_(\d{4}-\d{2}-\d{2})_[0-9a-f]+\.parquet$" % leg, os.path.basename(p))
            if m and (best is None or m.group(1) > best[0]):
                best = (m.group(1), p)
        if best is None:
            raise FileNotFoundError("no Robo tape for %s" % leg)
        return [best[1]]
    lo, hi = ERAS[era]
    out = []
    for p in glob.glob(os.path.join(hist_dir, "%s_*.parquet" % leg)):
        m = re.match(r"^%s_(\d{4})-(\d{2})-01_(\d{4})-(\d{2})-01_[0-9a-f]+\.parquet$" % leg, os.path.basename(p))
        if not m:
            continue
        y0, m0, y1, m1 = (int(g) for g in m.groups())
        if (y1 * 12 + m1) - (y0 * 12 + m0) != 1:
            continue                                         # multi-month windows duplicate the monthly files
        start = "%04d-%02d-01" % (y0, m0)
        end = "%04d-%02d-01" % (y1, m1)
        if end > lo and start < hi:
            out.append((start, p))
    return [p for _s, p in sorted(out)]


def quote_ok(bid, ask):
    """Ticks with a positive bid and ask. A zero quote (Dukascopy GBPNZD 2010-10-08 09:12:30.077: bid 0.0000, ask 0.00005, price near 2.11)
    would put the mid of a minute at zero and a fake 'excursion' into every window around it."""
    return (bid > 0.0) & (ask > 0.0)


def read_minutes(path: str, t0: str, t1: str, bad: list | None = None):
    """Minute rows of one tick file cropped to [t0, t1) (dates 'YYYY-MM-DD'); ticks with a non-positive quote are dropped and
    their number is appended to `bad`."""
    import pyarrow.parquet as pq
    lo = int(np.datetime64(t0 + "T00:00:00", "ns").astype("int64"))
    hi = int(np.datetime64(t1 + "T00:00:00", "ns").astype("int64"))
    f = pq.ParquetFile(path)
    parts = []
    for g in range(f.metadata.num_row_groups):
        t = f.read_row_group(g, columns=["time", "bid", "ask"])
        tn = t.column("time").to_numpy().astype("datetime64[ns]").astype("int64")
        if tn.size == 0 or tn[-1] < lo or tn[0] >= hi:
            continue
        sel = (tn >= lo) & (tn < hi)
        b_, a_ = t.column("bid").to_numpy()[sel], t.column("ask").to_numpy()[sel]
        ok = quote_ok(b_, a_)
        if bad is not None:
            bad.append(int((~ok).sum()))
        parts.append(minute_reduce(tn[sel][ok], b_[ok], a_[ok]))
    return merge_minutes(parts)


def build_grid(leg: str, era: str, files: list[str] | None = None) -> dict:
    lo, hi = ERAS[era]
    parts, bad = [], []
    for p in (files if files is not None else era_files(leg, era)):
        parts.append(read_minutes(p, lo, hi, bad))
    g = to_grid(*merge_minutes(parts))
    g["bad_quotes"] = int(sum(bad))
    return g


# --- the champion's step ------------------------------------------------------------------------------

def steps_from_card(card: dict) -> dict:
    cfg = card["config"]
    return {"buy": float(cfg["grid_step_base_pips_buy"]), "sell": float(cfg["grid_step_base_pips_sell"])}


def champion_steps(leg: str) -> dict:
    with io.open(REGISTRY, encoding="utf-8") as f:
        reg = json.load(f)
    ent = [e for e in reg if e["symbol"] == leg][0]
    rid = str(ent["top"][0]["run_id"])[:8]
    path = os.path.join(ROOT, "run_catalog", ent["catalog"], "%s_NA_NA_NA_BS_%s.json.gz" % (leg, rid))
    with gzip.open(path, "rb") as f:
        card = json.load(io.TextIOWrapper(f, encoding="utf-8"))
    return steps_from_card(card)


# --- the cross-cell correlation ------------------------------------------------------------------------

def rank(x):
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    r = np.empty(x.size)
    i = 0
    while i < x.size:
        j = i
        while j + 1 < x.size and x[order[j + 1]] == x[order[i]]:
            j += 1
        r[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    return r


def spearman(x, y) -> float:
    a, b = rank(x), rank(y)
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / den) if den > 0 else 0.0


def spearman_perm_p(x, y, reps: int = 2000, seed: int = 584) -> float:
    """Two-sided permutation p of the Spearman correlation."""
    rng = np.random.default_rng(seed)
    r0 = abs(spearman(x, y))
    y = np.asarray(y, dtype=float)
    hit = 0
    for _ in range(reps):
        if abs(spearman(x, rng.permutation(y))) >= r0 - 1e-12:
            hit += 1
    return (hit + 1) / (reps + 1)


def within_group_ranks(x, groups):
    """Ranks of x inside each group, scaled to [0, 1] ((rank - 1) / (size - 1)); a group of one gets 0.5."""
    x = np.asarray(x, dtype=float)
    g = np.asarray(groups)
    out = np.zeros(x.size)
    for key in np.unique(g):
        idx = np.flatnonzero(g == key)
        if idx.size == 1:
            out[idx] = 0.5
        else:
            out[idx] = (rank(x[idx]) - 1.0) / (idx.size - 1.0)
    return out


def pooled_spearman(x, y, groups) -> float:
    """Correlation of the within-group ranks, pooled: the era of a cell (whose ratios sit on different levels) drops out."""
    return spearman(within_group_ranks(x, groups), within_group_ranks(y, groups))


def pooled_perm_p(x, y, groups, reps: int = 2000, seed: int = 584) -> float:
    """Two-sided permutation p of pooled_spearman, y permuted INSIDE each group."""
    rng = np.random.default_rng(seed)
    g = np.asarray(groups)
    y = np.asarray(y, dtype=float)
    r0 = abs(pooled_spearman(x, y, g))
    hit = 0
    for _ in range(reps):
        yp = y.copy()
        for key in np.unique(g):
            idx = np.flatnonzero(g == key)
            yp[idx] = rng.permutation(y[idx])
        if abs(pooled_spearman(x, yp, g)) >= r0 - 1e-12:
            hit += 1
    return (hit + 1) / (reps + 1)


def parse_t531_ratios(text: str) -> dict:
    """leg -> [(start, yearly ratio)] from the T-531 report tables."""
    out: dict = {}
    leg = None
    for line in text.split("\n"):
        head = line.split(":", 1)[0]
        if ": окон " in line and head.isalpha() and head.isupper() and len(head) == 6:
            leg = head
            out[leg] = []
            continue
        if leg is None:
            continue
        parts = line.split()
        if len(parts) >= 6 and len(parts[0]) == 10 and parts[0][4] == "-" and parts[1][4] == "-":
            try:
                out[leg].append((parts[0], float(parts[4])))
            except ValueError:
                continue
        elif not line.strip():
            leg = None
    return out


def era_ratio(rows: list[tuple[str, float]], era: str):
    """Median yearly ratio of the T-531 windows that START inside the era (early: starts to 2014-06-30, mid: 2015-01-20..2018-01-20)."""
    spans = {"early": ("2010-05-01", "2014-06-30"), "mid": ("2015-01-01", "2018-01-31")}
    if era not in spans:
        return None
    sel = sorted(r for s, r in rows if spans[era][0] <= s <= spans[era][1])
    if not sel:
        return None
    n = len(sel)
    return sel[n // 2] if n % 2 else 0.5 * (sel[n // 2 - 1] + sel[n // 2])


# --- controls: planted reversion and the null ------------------------------------------------------------

def synth_grid(rng, n_min: int, sigma_min: float, spread: float, sigma_x: float, half_life: float, pip: float = 0.0001, sess_len: int = 7200) -> dict:
    """A random walk in pips plus a mean-reverting (AR(1)) component of stationary std sigma_x pips; sessions of
    sess_len minutes, one per synthetic week."""
    eps = rng.normal(0.0, sigma_min, n_min)
    walk = np.cumsum(eps)
    if sigma_x > 0:
        from scipy.signal import lfilter
        phi = 0.5 ** (1.0 / half_life)
        innov = rng.normal(0.0, sigma_x * math.sqrt(1.0 - phi * phi), n_min)
        x0 = rng.normal(0.0, sigma_x)
        x, _zf = lfilter([1.0], [1.0, -phi], innov, zi=[phi * x0])        # x[i] = phi * x[i - 1] + innov[i], started at x0
        price = walk + x
    else:
        price = walk
    n_sess = n_min // sess_len
    bounds = np.array([(i * sess_len, (i + 1) * sess_len) for i in range(n_sess)], dtype=np.int64)
    m = n_sess * sess_len
    epoch = np.concatenate([np.arange(i * WEEK_MIN + WEEK_SHIFT, i * WEEK_MIN + WEEK_SHIFT + sess_len) for i in range(n_sess)])
    return dict(mid=1.1 + price[:m] * pip, spr=np.full(m, spread * pip), epoch=epoch.astype(np.int64), bounds=bounds)


def control_rate(sigma_x: float, draws: int = 20, n_min: int = 7200 * 52, seed: int = 100, step: float = 10.0, spread: float = 0.8, sigma_min: float = 0.75, half_life: float = 30.0) -> dict:
    """Share of draws in which the primary statistic is exploitable, and the mean measured net (in spreads)."""
    hit = 0
    nets = []
    for d in range(draws):
        rng = np.random.default_rng(seed + d)
        g = synth_grid(rng, n_min, sigma_min, spread, sigma_x, half_life)
        st = cell_stats(g, {"buy": step, "sell": step}, 0.0001, seed=seed + d, reps=300, extras=False)
        p = st["primary"]
        if p["net"] is not None:
            nets.append(p["net"] / spread)
            if p["exploitable"]:
                hit += 1
    return dict(sigma_x=sigma_x, draws=draws, detected=hit, rate=hit / draws, mean_net_spreads=float(np.mean(nets)) if nets else float("nan"))


# --- report -------------------------------------------------------------------------------------------------

def merge_controls(old: list, new: list) -> list:
    """The control levels already saved plus the new ones; a level (sigma_x, weeks) that was run again is replaced; sorted by sigma_x."""
    key = lambda r: (round(float(r["sigma_x"]), 6), r.get("weeks"))
    out = {key(r): r for r in old}
    out.update({key(r): r for r in new})
    return [out[k] for k in sorted(out, key=lambda k: (k[0], str(k[1])))]


def cell_path(leg: str, era: str) -> str:
    return os.path.join(CELLS, "%s_%s.json" % (leg, era))


def run_cell(leg: str, era: str, files: list[str] | None = None, write: bool = True) -> dict:
    t0 = time.time()
    steps = champion_steps(leg)
    grid = build_grid(leg, era, files)
    st = cell_stats(grid, steps, pip_size(leg))
    st.update(leg=leg, era=era, seconds=round(time.time() - t0, 1))
    if write:
        os.makedirs(CELLS, exist_ok=True)
        with io.open(cell_path(leg, era), "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
    return st


def stale_cells(cells: dict, steps_fn=None) -> list:
    """The cells whose steps are no longer the champion's: a report built on them would describe an old grid."""
    steps_fn = steps_fn or champion_steps
    return sorted("%s %s" % k for k, c in cells.items() if c["steps"] != steps_fn(k[0]))


def load_cells() -> dict:
    out = {}
    for leg in LEGS9:
        for era in ERAS:
            p = cell_path(leg, era)
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(leg, era)] = json.load(f)
    return out


def week_date(wid) -> str:
    """Date of the Monday (stored clock) that opens the Monday-aligned week `wid`."""
    return time.strftime("%Y-%m-%d", time.gmtime((int(wid) * WEEK_MIN + WEEK_SHIFT) * 60))


def mde_spreads(c: dict):
    """The smallest net reversion per event, in mean spreads of the cell, that the primary statistic of the cell tells from zero in about
    80% of the runs: POWER80 half-widths of its interval (None where the cell has no primary statistic)."""
    p = c.get("primary") or {}
    if p.get("lo") is None or p.get("hi") is None:
        return None
    return POWER80 * 0.5 * (p["hi"] - p["lo"]) / max(c["mean_spread_pips"], 1e-9)


def readings(cells: dict) -> dict:
    """The cells exploitable under reading S (primary), P (primary_ph), D (primary_drop) and under all three, the number of cells with a primary
    statistic and the number of them with a positive point estimate under S."""
    out = {"S": [], "P": [], "D": [], "all": [], "n": 0, "pos": 0}
    for (leg, era), c in sorted(cells.items()):
        pr = c.get("primary") or {}
        if pr.get("net") is None:
            continue
        out["n"] += 1
        fl = {"S": pr.get("exploitable") is True, "P": (c.get("primary_ph") or {}).get("exploitable") is True, "D": (c.get("primary_drop") or {}).get("exploitable") is True}
        for k in "SPD":
            if fl[k]:
                out[k].append("%s %s" % (leg, era))
        if all(fl.values()):
            out["all"].append("%s %s" % (leg, era))
        if pr["net"] > 0:
            out["pos"] += 1
    return out


def render(cells: dict, controls: list | None, ratios: dict | None) -> str:
    L = []
    w = L.append
    w("T-584: ВОЗВРАЩАЕТСЯ ЛИ ЦЕНА НАЗАД НА СТУПЕНИ СЕТКИ СИЛЬНЕЕ, ЧЕМ СТОЯТ ИЗДЕРЖКИ (scripts/t584_step_scale_audit.py, %s)" % time.strftime("%Y-%m-%d %H:%M"))
    bq = sum(int(c.get("bad_quotes", 0)) for c in cells.values())
    w("ПРОИСХОЖДЕНИЕ: профиль нет (минутные ряды из тиков Dukascopy 2010-05-20..2022-05-01 и ленты Робо 2022-06-01..2026-07-15, сетки и движка нет); единицы пункты цены; клеток %d из %d; отброшено тиков с нулевой котировкой: %d" % (len(cells), len(LEGS9) * len(ERAS), bq))
    w("")
    w("ПРАВИЛО ДО СЧЁТА. Событие: цена ушла на k = 1, 3, 6 собственных ступеней чемпиона (grid_step_base_pips_buy вниз, grid_step_base_pips_sell вверх) от якорной цены, якорь каждые 60 минут от первой минуты сессии (не от круглого часа); благоприятный ход считается от минуты события на 1 час, 4 часа, 1 сутки вперёд; издержки - полспреда на входе и полспреда на выходе. ГЛАВНАЯ СТАТИСТИКА: k = 3, H = 4 часа, среднее чистых благоприятных ходов двух сторон; клетка ЭКСПЛУАТИРУЕМА, если нижняя граница 95%% (блочный бутстреп по неделям) выше нуля; клетка, где хотя бы у одной стороны событий меньше %d, главной статистики не имеет." % MIN_EVENTS)
    w("РЕШЕНИЯ, КОТОРЫХ ЗАПИСЬ НЕ НАЗЫВАЛА (нашёл независимый читатель, docs/reports/T584_reader_recount.txt A1-A5): решётки якорей и отношений дисперсий идут от первой минуты сессии; спред минуты - среднее спредов её тиков, середина - последний тик минуты; чтение S (посчитано 11.10) берёт событие, только если сутки вперёд лежат внутри сессии, одно множество событий для трёх горизонтов; шаги чемпиона в эпохе ours подобраны на этом же окне (реестр: 'lab-4y'), в early и mid они вне выборки.")
    w("")
    w("1. ОТНОШЕНИЯ ДИСПЕРСИЙ (1 = случайное блуждание; ниже 1 - возврат, выше 1 - продолжение; в скобках граница 95%; последний столбец - VR(60|15) на каждой из 15 фаз решётки: размах / пул)")
    w("   %-8s %-5s %6s %7s  %-22s %-22s %-22s %s" % ("нога", "эра", "недель", "спред", "VR(60|15)", "VR(240|60)", "VR(1440|240)", "по фазам"))
    ph_rows = []
    for leg in LEGS9:
        for era in ERAS:
            c = cells.get((leg, era))
            if not c:
                continue
            v = c["vr"]
            fmt = lambda key: "%.3f (%.3f..%.3f)" % tuple(v[key])
            ph = c.get("vr_phase")
            if ph:
                ph_rows.append((v["60|15"], ph))
            w("   %-8s %-5s %6d %7.2f  %-22s %-22s %-22s %s" % (leg, era, c["n_weeks"], c["mean_spread_pips"], fmt("60|15"), fmt("240|60"), fmt("1440|240"),
                                                           ("%.3f..%.3f / %.3f" % (ph["min"], ph["max"], ph["pooled"])) if ph else "-"))
    if ph_rows:
        wide = sum(1 for vr_, ph in ph_rows if (ph["max"] - ph["min"]) > 0.5 * (vr_[2] - vr_[1]))
        w("   фаза решётки: размах VR(60|15) по 15 фазам (медиана %.3f) шире ПОЛОВИНЫ печатного интервала (медиана %.3f) в %d клетках из %d (читатель, F5: печатный интервал не знает фазы); пул по всем фазам ниже 1 в %d клетках из %d (печатная фаза 0: в %d)" % (
            float(np.median([ph["max"] - ph["min"] for _v, ph in ph_rows])), float(np.median([0.5 * (v_[2] - v_[1]) for v_, _ph in ph_rows])), wide, len(ph_rows),
            sum(1 for _v, ph in ph_rows if ph["pooled"] < 1.0), len(ph_rows), sum(1 for _v, ph in ph_rows if ph["phase0"] < 1.0)))
    w("")
    w("2. ГЛАВНАЯ СТАТИСТИКА: k = 3, H = 4 ч (пункты; чистый ход = благоприятный минус издержки; спред - средний по клетке; чтение S)")
    w("   %-8s %-5s %6s %6s %7s %7s %8s %8s %-18s %s" % ("нога", "эра", "шаг_в", "шаг_п", "соб_в", "соб_п", "ход", "чистый", "граница 95%", "клетка"))
    prim = []
    for leg in LEGS9:
        for era in ERAS:
            c = cells.get((leg, era))
            if not c:
                continue
            p = c["primary"]
            s = c["steps"]
            if p["net"] is None:
                w("   %-8s %-5s %6.0f %6.0f %7d %7d %8s %8s %-18s %s" % (leg, era, s["buy"], s["sell"], p["n_buy"], p["n_sell"], "-", "-", "-", "МАЛО СОБЫТИЙ"))
            else:
                w("   %-8s %-5s %6.0f %6.0f %7d %7d %8.3f %8.3f %-18s %s" % (leg, era, s["buy"], s["sell"], p["n_buy"], p["n_sell"], p["fav"], p["net"], "%.3f..%.3f" % (p["lo"], p["hi"]), "ЭКСПЛУАТИРУЕМА" if p["exploitable"] else "нет"))
                prim.append((leg, era, p["net"] / max(c["mean_spread_pips"], 1e-9), p["exploitable"]))
    n_cells = len(prim)
    n_exp = sum(1 for _l, _e, _x, ex in prim if ex)
    n_vr = sum(1 for (leg, era), c in cells.items() if abs(c["vr"]["60|15"][0] - 1.0) < 0.05)
    w("")
    w("   клеток с главной статистикой: %d; эксплуатируемых: %d; клеток, где |VR(60|15) - 1| < 0.05: %d из %d" % (n_cells, n_exp, n_vr, len(cells)))
    rd = readings(cells)
    if any("primary_ph" in c for c in cells.values()):
        w("")
        w("2б. ТРИ ЧТЕНИЯ ГЛАВНОЙ СТАТИСТИКИ (S - как посчитано 11.10: событие берётся, только если сутки вперёд лежат внутри сессии, одно множество событий для трёх горизонтов; P - событию каждого горизонта нужно только своё окно вперёд; D - чтение S без одной недели, без которой чистый результат ниже всего). P и D добавлены ПОСЛЕ счёта S как проверка устойчивости, а не как второе правило: клетка устойчиво эксплуатируема, только если нижняя граница выше нуля при всех трёх")
        w("   %-8s %-5s %8s %8s | %8s %8s | %8s %8s %-10s | %7s %7s %7s | %7s  %s" % ("нога", "эра", "S чист", "S ниж", "P чист", "P ниж", "D чист", "D ниж", "D неделя", "S buy", "S sell", "4 нед,%", "МДЭ,спр", "чтения"))
        for leg in LEGS9:
            for era in ERAS:
                c = cells.get((leg, era))
                if not c or c["primary"]["net"] is None:
                    continue
                ps, pp, pd = c["primary"], c.get("primary_ph") or {}, c.get("primary_drop") or {}
                f = lambda d, k: ("%8.3f" % d[k]) if d.get(k) is not None else "%8s" % "-"
                md = mde_spreads(c)
                sd_ = lambda k, fmt, mult=1.0: (fmt % (mult * ps[k])) if ps.get(k) is not None else "-"
                w("   %-8s %-5s %s %s | %s %s | %s %s %-10s | %7s %7s %7s | %7s  %s" % (leg, era, f(ps, "net"), f(ps, "lo"), f(pp, "net"), f(pp, "lo"), f(pd, "net"), f(pd, "lo"),
                                                                                          week_date(pd["week"]) if pd.get("week") is not None else "-", sd_("net_buy", "%.2f"), sd_("net_sell", "%.2f"), sd_("top4_share", "%.0f", 100.0),
                                                                                          ("%.2f" % md) if md is not None else "-", "".join(k for k, d in (("S", ps), ("P", pp), ("D", pd)) if d.get("exploitable") is True) or "-"))
        w("   эксплуатируемы по чтению S: %s; по P: %s; по D: %s; по всем трём: %s" % tuple(", ".join(rd[k]) or "никто" for k in ("S", "P", "D", "all")))
        w("   чистый результат выше нуля (точечная оценка, чтение S): %d клеток из %d" % (rd["pos"], rd["n"]))
        mdes = [m for m in (mde_spreads(c) for c in cells.values()) if m is not None]
        if mdes:
            w("")
            w("2в. ЧТО ПРИБОР ВИДИТ НА НАСТОЯЩЕЙ КЛЕТКЕ (МДЭ = %.2f x полуширина интервала главной статистики, в средних спредах клетки: при истинном чистом возврате выше этого числа нижняя граница выше нуля примерно в 80%% лент)" % POWER80)
            w("   медиана МДЭ по клеткам %.2f спреда; клеток, где МДЭ не выше 1.9 спреда (синтетическая оценка чувствительности из раздела 5): %d из %d; наихудшая клетка %.2f; клеток с МДЭ выше 5 спредов: %d" % (
                float(np.median(mdes)), sum(1 for m in mdes if m <= 1.9), len(mdes), max(mdes), sum(1 for m in mdes if m > 5.0)))
            w("   поэтому 'слабее не видно' НЕВЕРНО: на большинстве клеток прибор не отличает от нуля чистый возврат ниже 2 спредов; отрицательный или нулевой итог клетки читается как 'не различимо', кроме клеток с малым МДЭ")
    w("")
    w("3. ВСЕ k И H (средний благоприятный ход и издержки, пункты; сторона buy - цена вниз, sell - вверх); медианы по клеткам; чтение S")
    for side in ("buy", "sell"):
        for k in KS:
            row = []
            for h in HS:
                favs = [c["events"]["%s%d" % (side, k)]["h%d" % h][0] for c in cells.values() if "h%d" % h in c["events"].get("%s%d" % (side, k), {})]
                cost = [c["events"]["%s%d" % (side, k)]["h%d" % h][1] for c in cells.values() if "h%d" % h in c["events"].get("%s%d" % (side, k), {})]
                row.append("H=%dм: ход %+.2f / издержки %.2f (клеток %d)" % (h, float(np.median(favs)) if favs else float("nan"), float(np.median(cost)) if cost else float("nan"), len(favs)))
            w("   %-5s k=%d  %s" % (side, k, "  ".join(row)))
    w("")
    w("4. СВЯЗЬ С ГОДОВЫМ ОТНОШЕНИЕМ СЕТКИ В ТОЙ ЖЕ КЛЕТКЕ (ранговая, перестановочное p; early и mid - медиана окон T-531, НАЧИНАЮЩИХСЯ внутри эпохи и кончающихся до 4 лет позже её границы; ours - счёт чемпиона на том 4-летнем окне, где подобраны его шаги, то есть внутри выборки)")
    corr_info = None
    if ratios:
        xs, ys, eras_ = [], [], []
        for leg, era, x, _ex in prim:
            y = ratios.get((leg, era))
            if y is not None:
                xs.append(x)
                ys.append(y)
                eras_.append(era)
        if len(xs) >= 8:
            r0 = pooled_spearman(xs, ys, eras_)
            p0 = pooled_perm_p(xs, ys, eras_)
            corr_info = (r0, p0, len(xs))
            w("   клеток %d: Spearman внутри эпох (ранги считаются отдельно в каждой эпохе и склеиваются) %.3f, перестановочное p внутри эпох %.3f; по модулю меньше 0.38 незначимо при n = 27" % (len(xs), r0, p0))
            for era in ERAS:
                ix = [i for i, e in enumerate(eras_) if e == era]
                if len(ix) >= 5:
                    w("      эпоха %-5s клеток %d: Spearman %.3f (при n = 9 значим от 0.68)" % (era, len(ix), spearman([xs[i] for i in ix], [ys[i] for i in ix])))
            w("   связь НЕ ОБНАРУЖЕНА (не 'связи нет'): мощность проверки около 30-55% для истинной ранговой связи 0.28-0.40 (расчёт читателя), и 12 вариантов выбора окна и меры дали связь от -0.17 до +0.17 при p от 0.41 до 0.99")
        else:
            w("   клеток с обеими величинами %d: мало для связи" % len(xs))
    else:
        w("   отношения сетки не подгружены")
    w("")
    w("5. КОНТРОЛЬ ЧУВСТВИТЕЛЬНОСТИ (синтетика: случайное блуждание + заложенный возврат; доля из %s прогонов по %s недель, где главная статистика эксплуатируема)" % ((controls[0]["draws"], controls[0].get("weeks", "?")) if controls else ("?", "?")))
    if controls:
        w("   %10s %12s %10s %14s" % ("sigma_x", "заложено", "найдено", "чистый, спреды"))
        for c in sorted(controls, key=lambda r: r["sigma_x"]):
            w("   %10.2f %12s %10.2f %14.3f%s" % (c["sigma_x"], "нет" if c["sigma_x"] == 0 else "возврат", c["rate"], c["mean_net_spreads"], ("   чистый <= 0: это не положительный контроль" if c["sigma_x"] > 0 and c["mean_net_spreads"] <= 0 else "")))
        ctrl_pos = sorted((c for c in controls if c["sigma_x"] > 0 and c["mean_net_spreads"] > 0), key=lambda r: r["sigma_x"])
        first = [c for c in ctrl_pos if c["rate"] >= 0.8]
        if first:
            k0 = ctrl_pos.index(first[0])
            below = ctrl_pos[k0 - 1] if k0 > 0 else None
            w("   кривая мощности: 80%% лент достигается между чистым %s и %.2f спреда (уровни sigma_x %s и %.2f)" % (("%.2f" % below["mean_net_spreads"]) if below else "(нижнего уровня нет)", first[0]["mean_net_spreads"], ("%.2f" % below["sigma_x"]) if below else "-", first[0]["sigma_x"]))
        else:
            w("   кривая мощности: 80% лент не достигнуты ни на одном уровне")
    else:
        w("   контроль не прогонялся (--controls)")
    w("")
    w("6. ПРОВЕРКА ПРЕДСКАЗАНИЯ predict_1011n (записано ДО написания прибора, docs/tasks.yaml T-584)")
    w("   (а) отношение дисперсий на 60 минут в пределах 1 +- 0.05 не менее чем в 24 клетках из 27: %s (%d из %d)" % ("СБЫЛОСЬ" if n_vr >= 24 else "МИМО", n_vr, len(cells)))
    w("   (б) возврат, который окупает средний спред клетки, не более чем в 3 клетках из 27: по значимости (нижняя граница выше нуля) S %d, P %d, D %d, все три %d - %s; по знаку точечной оценки (чистый выше нуля) %d из %d - %s (в предсказании не названо, какое чтение; печатаются оба)" % (
        len(rd["S"]), len(rd["P"]), len(rd["D"]), len(rd["all"]), "СБЫЛОСЬ" if max(len(rd["S"]), len(rd["P"]), len(rd["D"])) <= 3 else "МИМО", rd["pos"], rd["n"], "СБЫЛОСЬ" if rd["pos"] <= 3 else "МИМО"))
    if corr_info:
        w("   (в) ранговая связь с годовым отношением сетки по модулю меньше 0.38: %s (%.3f, p %.3f, клеток %d); мощность низкая, читать 'не обнаружена'" % ("СБЫЛОСЬ" if abs(corr_info[0]) < 0.38 else "МИМО", corr_info[0], corr_info[1], corr_info[2]))
    else:
        w("   (в) ранговая связь: не считалась")
    hws = []
    for key in ("60|15", "240|60", "1440|240"):
        vals = [0.5 * (c["vr"][key][2] - c["vr"][key][1]) for c in cells.values()]
        hws.append(float(np.median(vals)) if vals else float("nan"))
    inside = [0.042 <= x <= 0.078 for x in hws]
    w("   (г) половина интервала отношения дисперсий порядка 0.06: медианы %.4f / %.4f / %.4f - %s (в пределах 30%% от 0.06 лежит %d из 3)" % (hws[0], hws[1], hws[2], "СБЫЛОСЬ" if all(inside) else ("ЧАСТИЧНО" if any(inside) else "МИМО"), sum(inside)))
    if controls:
        reg = [c for c in controls if abs(c["sigma_x"] - 1.2) < 1e-9]
        if reg:
            w("   УБИВАЮЩЕЕ УСЛОВИЕ (чувствительность на синтетике ниже 80%%): буквально СРАБОТАЛО - на заложенном до счёта уровне 1.5 спреда (sigma_x 1.2) найдено %.2f, но ЧИСТЫЙ результат этого уровня %.2f спреда: контроль поставлен неверно (заложенный возврат проигрывает издержкам по построению, и 'не найдено' верный ответ для ЛЮБОГО прибора); чувствительность см. кривую мощности в разделе 5 и МДЭ клеток в 2в" % (reg[0]["rate"], reg[0]["mean_net_spreads"]))
        else:
            w("   УБИВАЮЩЕЕ УСЛОВИЕ: уровня sigma_x 1.2 в контроле нет")
    else:
        w("   УБИВАЮЩЕЕ УСЛОВИЕ: контроль не прогонялся")
    w("")
    w("7. ЧИСЛА ЧИТАТЕЛЯ (docs/reports/T584_reader_recount.txt; пересчитаны его кодом на EURCAD ours, прибором НЕ воспроизводятся) И ДОЛГИ")
    w("   EURCAD ours, единственная клетка, помеченная при чтении S (стороны и доля четырёх лучших недель считает прибор, таблица 2б; без недели 2025-01-27 и при чтении P клетка не держится): 69 событий sell 2025-01-30 с 16:00 до 22:38 (средний чистый +82.7 пункта) дают 24% суммы sell; без трёх лучших недель граница -0.59..3.57; вход на касании уровня (минутные максимум/минимум) даёт 1.69 (-0.47..3.85), на закрытии минуты касания 2.33 (0.006..4.71); средний перебег входа 1.41 пункта (buy) и 3.21 (sell) - всё это числа читателя, прибор их не воспроизводит (ДОЛГ T-591); на тех же шагах в эпохах early и mid чистый -1.20 и -1.88 (таблица 2)")
    w("   ДОЛГ T-591 (вторая ступень): вход на касании уровня и перебег по всем 27 клеткам, положительный контроль с чистым выигрышем на каждом уровне и точка мощности 80%, устойчивая пометка клетки по трём чтениям")
    w("")
    return "\n".join(L) + "\n"


# --- the self-test -------------------------------------------------------------------------------------------

def _ticks(spec):
    """spec: list of (minute, second, bid, ask) -> arrays t_ns, bid, ask."""
    t = np.array([int(m) * MINUTE_NS + int(s * 1e9) for m, s, _b, _a in spec], dtype=np.int64)
    return t, np.array([b for _m, _s, b, _a in spec]), np.array([a for _m, _s, _b, a in spec])


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # minute_reduce: last mid, mean spread by sum and count
    t, b, a = _ticks([(10, 1, 1.0, 1.2), (10, 30, 1.1, 1.5), (11, 5, 2.0, 2.1), (13, 0, 3.0, 3.4)])
    mm, lm, ss, cc = minute_reduce(t, b, a)
    check(list(mm) == [10, 11, 13] and list(cc) == [2, 1, 1], "minute rows %r %r" % (list(mm), list(cc)))
    check(np.allclose(lm, [1.3, 2.05, 3.2]) and np.allclose(ss, [0.2 + 0.4, 0.1, 0.4]), "last mid and spread sums %r %r" % (lm, ss))
    z = minute_reduce(np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0))
    check(z[0].size == 0 and z[3].dtype == np.int64, "empty input")
    # merge: a minute split between two chunks is one row; order is enforced
    p1 = minute_reduce(*_ticks([(10, 1, 1.0, 1.2), (10, 20, 1.1, 1.3)]))
    p2 = minute_reduce(*_ticks([(10, 40, 1.2, 1.6), (12, 0, 5.0, 5.2)]))
    mg = merge_minutes([p1, p2])
    check(list(mg[0]) == [10, 12] and list(mg[3]) == [3, 1] and abs(mg[1][0] - 1.4) < 1e-12 and abs(mg[2][0] - (0.2 + 0.2 + 0.4)) < 1e-12, "merge across a chunk border %r" % (mg,))
    try:
        merge_minutes([p2, p1])
        check(False, "merge must refuse rows out of order")
    except ValueError:
        pass
    # the grid: a minute without ticks carries the last mid, a gap longer than GAP_MIN starts a session
    g = to_grid(*merge_minutes([minute_reduce(*_ticks([(10, 0, 1.0, 1.2), (13, 0, 2.0, 2.4), (13 + GAP_MIN + 5, 0, 5.0, 5.2), (13 + GAP_MIN + 6, 0, 6.0, 6.2)]))]))
    check(len(g["bounds"]) == 2 and list(g["bounds"][0]) == [0, 4], "two sessions %r" % (g["bounds"].tolist(),))
    check(np.allclose(g["mid"][:4], [1.1, 1.1, 1.1, 2.2]) and np.allclose(g["spr"][:4], [0.2, 0.2, 0.2, 0.4]), "forward fill %r" % (g["mid"][:4],))
    check(g["epoch"][0] == 10 and g["epoch"][3] == 13 and g["mid"].size == 4 + 2, "epoch and size")
    try:
        to_grid(*minute_reduce(np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0)))
        check(False, "to_grid must refuse an empty input")
    except ValueError:
        pass
    # weeks are Monday aligned: epoch day 4 (1970-01-05, a Monday) starts week 0, the Sunday before belongs to week -1
    check(week_ids(np.array([4 * 1440, 4 * 1440 - 1, 11 * 1440 - 1, 11 * 1440])).tolist() == [0, -1, 0, 1], "week alignment")
    check(pip_size("USDJPY") == 0.01 and pip_size("EURCAD") == 0.0001, "pip sizes")
    # events on a hand-made path in PIP units (pip = 1.0 keeps the arithmetic exact): one session of 400 minutes,
    # flat at 0, a drop of 10 pips at minute 100, a recovery of 6 pips at minute 250, a spread of 1 pip
    n = 400
    mid = np.zeros(n)
    mid[100:] = -10.0
    mid[250:] = -4.0
    spr = np.full(n, 1.0)
    grid = dict(mid=mid, spr=spr, epoch=np.arange(n, dtype=np.int64) + 4 * 1440, bounds=np.array([(0, n)], dtype=np.int64))
    st10 = {"buy": 10.0, "sell": 10.0}
    ev = find_events(grid, st10, 1.0, ks=(1,), hs=(60, 120), w_min=300, stride=60)
    eb = ev[("buy", 1)]
    # anchors at 0 and 60 see the drop at minute 100; anchors from 120 on would need ANOTHER 10 pips down
    check(eb["week"].size == 2 and list(eb["week"]) == [0, 0], "events of the buy side %r" % (eb["week"],))
    # 60 and 120 minutes after minute 100 the price is still at -10: no recovery yet
    check(np.allclose(eb["fav"], 0.0), "no recovery inside H yet %r" % (eb["fav"],))
    ev2 = find_events(grid, st10, 1.0, ks=(1,), hs=(150, 160), w_min=300, stride=60)
    # H = 150 reaches minute 250 (the price is -4: +6 pips), H = 160 reaches minute 260 (also +6)
    check(np.allclose(ev2[("buy", 1)]["fav"], 6.0) and ev2[("buy", 1)]["fav"].shape == (2, 2), "recovery of 6 pips %r" % (ev2[("buy", 1)]["fav"],))
    check(np.allclose(ev2[("buy", 1)]["cost"], 1.0), "cost is half the spread twice: 1 pip %r" % (ev2[("buy", 1)]["cost"],))
    check(ev2[("sell", 1)]["week"].size == 0, "the sell side saw no rise of 10 pips")
    # the threshold: met EXACTLY it counts, half a pip above the drop it does not
    check(find_events(grid, {"buy": 10.0, "sell": 10.0}, 1.0, ks=(1,), hs=(60,), w_min=300, stride=60)[("buy", 1)]["week"].size == 2, "exact threshold crossing counts")
    check(find_events(grid, {"buy": 10.5, "sell": 10.5}, 1.0, ks=(1,), hs=(60,), w_min=300, stride=60)[("buy", 1)]["week"].size == 0, "a threshold half a pip above the drop is not crossed")
    # k multiplies the step: k = 2 of a 5-pip step is the same 10 pips
    check(find_events(grid, {"buy": 5.0, "sell": 5.0}, 1.0, ks=(2,), hs=(60,), w_min=300, stride=60)[("buy", 2)]["week"].size == 2, "k times the step")
    # the sell side mirrors the buy side and the sign of the favorable move flips
    gm = dict(grid)
    gm["mid"] = -grid["mid"]
    evm = find_events(gm, st10, 1.0, ks=(1,), hs=(150,), w_min=300, stride=60)
    check(evm[("sell", 1)]["week"].size == 2 and np.allclose(evm[("sell", 1)]["fav"], 6.0) and evm[("buy", 1)]["week"].size == 0, "mirror image gives the sell side")
    # an event whose forward window would leave the session is dropped
    check(find_events(grid, st10, 1.0, ks=(1,), hs=(400,), w_min=300, stride=60)[("buy", 1)]["week"].size == 0, "forward window beyond the session end")
    # the search window is bounded and inclusive: the anchor at 60 reaches minute 100 with w_min 40 but not with 39
    check(find_events(grid, st10, 1.0, ks=(1,), hs=(60,), w_min=40, stride=60)[("buy", 1)]["week"].size == 1, "w_min 40 reaches the drop from the anchor at 60")
    check(find_events(grid, st10, 1.0, ks=(1,), hs=(60,), w_min=39, stride=60)[("buy", 1)]["week"].size == 0, "w_min 39 does not")
    # the anchor stride: with stride 30 the anchors at 0, 30, 60, 90 all see the drop
    check(find_events(grid, st10, 1.0, ks=(1,), hs=(60,), w_min=300, stride=30)[("buy", 1)]["week"].size == 4, "anchors every 30 minutes")
    # a second session is searched on its own: a drop that straddles the gap is not an event
    g2 = dict(mid=np.concatenate([np.zeros(200), np.full(200, -10.0)]), spr=np.full(400, 1.0), epoch=np.concatenate([np.arange(200), np.arange(5000, 5200)]).astype(np.int64) + 4 * 1440,
              bounds=np.array([(0, 200), (200, 400)], dtype=np.int64))
    check(find_events(g2, st10, 1.0, ks=(1,), hs=(30,), w_min=300, stride=60)[("buy", 1)]["week"].size == 0, "a jump across a session gap is not a reversion event")
    # variance ratios: a random walk gives 1, an anti-persistent series well below 1, a trend above 1
    rng = np.random.default_rng(5)
    nn = 7200 * 30
    def vr_of(path_pips):
        gg = dict(mid=1.0 + path_pips * 0.0001, spr=np.full(path_pips.size, 0.0001), epoch=np.concatenate([np.arange(i * WEEK_MIN + WEEK_SHIFT, i * WEEK_MIN + WEEK_SHIFT + 7200) for i in range(path_pips.size // 7200)]).astype(np.int64),
                  bounds=np.array([(i * 7200, (i + 1) * 7200) for i in range(path_pips.size // 7200)], dtype=np.int64))
        u, s_, c_ = vr_components(gg, 0.0001)
        return vr_from_totals(np.concatenate([s_, c_], axis=1).sum(axis=0, keepdims=True))[0]
    walk = np.cumsum(rng.normal(0, 1, nn))
    vr_w = vr_of(walk)
    check(np.all(np.abs(vr_w - 1.0) < 0.12), "random walk variance ratios %r" % (vr_w,))
    from scipy.signal import lfilter
    ar = lfilter([1.0], [1.0, -0.995], rng.normal(0, 1, nn))
    vr_r = vr_of(walk * 0.3 + ar * 3.0)
    check(vr_r[1] < 0.8 or vr_r[2] < 0.8, "a mean-reverting component lowers the ratio %r" % (vr_r,))
    trend = np.cumsum(rng.normal(0.4, 1, nn))
    vr_t = vr_of(trend)
    check(vr_t[2] > 1.3, "a drift raises the ratio %r" % (vr_t,))
    # the week bootstrap: a constant table gives a degenerate interval, the totals follow the resampled weeks
    tab = np.tile(np.array([[2.0, 1.0]]), (30, 1))
    bt = boot_totals(tab, 50, 1)
    check(np.allclose(bt[:, 0], 60.0) and np.allclose(bt[:, 1], 30.0), "constant table totals %r" % (bt[:3],))
    check(np.array_equal(boot_totals(tab, 5, 3), boot_totals(tab, 5, 3)) and boot_totals(np.zeros((0, 2)), 4, 1).shape == (4, 2), "bootstrap is deterministic and survives no weeks")
    tab2 = np.array([[1.0, 1.0], [3.0, 1.0]])
    b2 = boot_totals(tab2, 400, 2)
    check(set(np.round(b2[:, 1], 6)) == {2.0} and 1.9 < (b2[:, 0] / b2[:, 1]).mean() < 2.1, "two weeks resampled: mean of means near 2")
    nt, ft = net_stat(np.array([[10.0, 4.0, 5.0, 6.0, 2.0, 3.0]]))
    check(abs(ft[0] - 0.5 * (10 / 5 + 6 / 3)) < 1e-12 and abs(nt[0] - (ft[0] - 0.5 * (4 / 5 + 2 / 3))) < 1e-12, "net_stat %r %r" % (nt, ft))
    # the control: with a planted reversion the primary statistic is found, without it the false-positive share is small
    pos = control_rate(6.0, draws=4, n_min=7200 * 20, seed=11)
    nul = control_rate(0.0, draws=4, n_min=7200 * 20, seed=21)
    check(pos["rate"] >= 0.75, "planted reversion detection %r" % (pos,))
    check(nul["rate"] <= 0.25, "null false-positive share %r" % (nul,))
    check(pos["mean_net_spreads"] > nul["mean_net_spreads"] + 0.3, "the planted net exceeds the null net %r %r" % (pos["mean_net_spreads"], nul["mean_net_spreads"]))
    # ranks, Spearman, permutation p
    check(np.allclose(rank([10, 20, 20, 30]), [1.0, 2.5, 2.5, 4.0]), "rank with ties")
    check(abs(spearman([1, 2, 3, 4, 5], [2, 4, 6, 8, 10]) - 1.0) < 1e-12 and abs(spearman([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) + 1.0) < 1e-12 and spearman([1, 1, 1], [1, 2, 3]) == 0.0, "spearman")
    check(spearman_perm_p(list(range(12)), list(range(12)), reps=300) < 0.01 and spearman_perm_p(list(range(12)), [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5, 8], reps=300) > 0.05, "permutation p")
    # within-era ranks: a level shift between eras does not create a correlation
    gx = [1, 2, 3, 1, 2, 3]
    gy = [10, 20, 30, 1, 2, 3]
    gg = ["a", "a", "a", "b", "b", "b"]
    check(np.allclose(within_group_ranks(gx, gg), [0.0, 0.5, 1.0, 0.0, 0.5, 1.0]) and abs(pooled_spearman(gx, gy, gg) - 1.0) < 1e-12, "pooled within-era correlation")
    check(abs(pooled_spearman([1, 2, 3, 4, 5, 6], [1, 2, 3, 6, 5, 4], ["a"] * 3 + ["b"] * 3)) < 1e-12 and abs(pooled_spearman([1, 2, 3, 4, 5, 6], [1, 2, 3, 5, 6, 4], ["a"] * 3 + ["b"] * 3) - 0.25) < 1e-12, "pooled within-era correlation of mixed cases")
    check(np.allclose(within_group_ranks([5.0, 7.0], ["a", "b"]), [0.5, 0.5]), "a group of one gets the middle rank")
    check(pooled_perm_p([1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 4, 5, 6, 7, 8], ["a"] * 4 + ["b"] * 4, reps=300) < 0.05 and pooled_perm_p([1, 2, 3, 4, 5, 6, 7, 8], [3, 1, 4, 2, 8, 5, 7, 6], ["a"] * 4 + ["b"] * 4, reps=300) > 0.05, "pooled permutation p")
    # the champion step from a card, the T-531 parser and the era ratio
    check(steps_from_card({"config": {"grid_step_base_pips_buy": 4, "grid_step_base_pips_sell": 30}}) == {"buy": 4.0, "sell": 30.0}, "steps from a card")
    rows = parse_t531_ratios("\n".join(["USDJPY: окон 3 из 3 спланированных", "   старт конец доход пол год сделок события", "   2011-01-20 2015-02-25 1 2 0.10 3 -", "   2012-01-20 2016-02-25 1 2 0.30 3 -", "   2016-01-20 2020-02-25 1 2 0.50 3 -", ""]))
    check(rows["USDJPY"] == [("2011-01-20", 0.10), ("2012-01-20", 0.30), ("2016-01-20", 0.50)], "t531 parse %r" % (rows,))
    check(abs(era_ratio(rows["USDJPY"], "early") - 0.20) < 1e-12 and era_ratio(rows["USDJPY"], "mid") == 0.50 and era_ratio(rows["USDJPY"], "ours") is None, "era ratio")
    # files: only one-month Dukascopy files of the era are listed (a multi-month window duplicates them)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        for nm in ("AAABBB_2012-01-01_2012-02-01_aa.parquet", "AAABBB_2012-02-01_2012-03-01_bb.parquet", "AAABBB_2012-01-01_2012-11-01_cc.parquet", "AAABBB_2009-01-01_2009-02-01_dd.parquet", "AAABBB_2012-02-01_2012-03-01_bb.parquet.quality.json"):
            open(os.path.join(tmp, nm), "w").close()
        fl = era_files("AAABBB", "early", hist_dir=tmp)
        check([os.path.basename(x) for x in fl] == ["AAABBB_2012-01-01_2012-02-01_aa.parquet", "AAABBB_2012-02-01_2012-03-01_bb.parquet"], "era files %r" % (fl,))
        for nm in ("AAABBB_2022-06-01_2026-07-15_ee.parquet", "AAABBB_2022-06-01_2026-07-28_ff.parquet", "AAABBB_2022-01-01_2026-07-28_gg.parquet", "AAABBB_2022-06-01_2026-07-28_ff_rates.parquet"):
            open(os.path.join(tmp, nm), "w").close()
        check([os.path.basename(x) for x in era_files("AAABBB", "ours", robo_dir=tmp)] == ["AAABBB_2022-06-01_2026-07-28_ff.parquet"], "robo tape pick")
    # a rendering on a synthetic result
    fake = dict(n_minutes=1000, n_sessions=3, mean_spread_pips=1.0, n_weeks=10, vr={"60|15": [1.0, 0.95, 1.05], "240|60": [0.9, 0.8, 1.0], "1440|240": [1.1, 1.0, 1.2]},
                events={"buy3": {"n": 100, "h60": [0.1, 0.5], "h240": [0.2, 0.5], "h1440": [0.3, 0.5]}, "sell3": {"n": 90, "h60": [0.1, 0.5], "h240": [0.2, 0.5], "h1440": [0.3, 0.5]}},
                primary=dict(n_buy=100, n_sell=90, net=-0.3, fav=0.2, lo=-0.6, hi=0.0, exploitable=False), steps={"buy": 4.0, "sell": 30.0}, mid_range_pips=[1.0, 2.0])
    txt = render({("EURCAD", "ours"): fake}, [dict(sigma_x=0.0, draws=20, detected=0, rate=0.0, mean_net_spreads=-0.5)], {("EURCAD", "ours"): 1.0})
    check("ПРОИСХОЖДЕНИЕ:" in txt.split("\n")[1] and "EURCAD" in txt and "1.000 (0.950..1.050)" in txt, "render header and variance ratios")
    prim_block = txt.split("2. ГЛАВНАЯ")[1].split("клеток с главной")[0]
    check("ЭКСПЛУАТИРУЕМА" not in prim_block and prim_block.rstrip().endswith("нет") and "клеток с главной статистикой: 1; эксплуатируемых: 0" in txt, "render primary")
    # ---- hand-computed expectations added after the strict mutants of 11.10 (what the first self-test left open) ----
    import inspect
    for arr in minute_reduce(np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0)):
        check(arr.size == 0, "an empty input gives empty arrays")
    for arr in merge_minutes([]):
        check(arr.size == 0, "no chunks give empty arrays")
    try:
        merge_minutes([minute_reduce(*_ticks([(12, 0, 5.0, 5.2)])), minute_reduce(*_ticks([(10, 0, 1.0, 1.2)]))])
        check(False, "two chunks out of order must be refused")
    except ValueError:
        pass
    # a grid minute carries the MEAN tick spread and the last mid; a filled minute repeats both
    gsp = to_grid(*merge_minutes([minute_reduce(*_ticks([(10, 1, 1.0, 1.2), (10, 30, 1.0, 1.6), (12, 0, 2.0, 2.2)]))]))
    check(np.allclose(gsp["spr"], [0.4, 0.4, 0.2]) and np.allclose(gsp["mid"], [1.3, 1.3, 2.1]), "mean tick spread and last mid of a minute: %r %r" % (gsp["spr"], gsp["mid"]))
    # a gap of exactly GAP_MIN minutes stays inside one session, one minute more starts a new one
    g90 = to_grid(*merge_minutes([minute_reduce(*_ticks([(10, 0, 1.0, 1.2), (10 + GAP_MIN, 0, 2.0, 2.2)]))]))
    g91 = to_grid(*merge_minutes([minute_reduce(*_ticks([(10, 0, 1.0, 1.2), (11 + GAP_MIN, 0, 2.0, 2.2)]))]))
    check(len(g90["bounds"]) == 1 and g90["mid"].size == GAP_MIN + 1 and g90["epoch"].size == g90["mid"].size and g90["epoch"][-1] == 10 + GAP_MIN and len(g91["bounds"]) == 2, "the session gap is strict")
    # variance-ratio components of a ramp (a pure trend): every return equals its horizon, so VR equals the horizon ratio
    L_ = 1450
    ramp = dict(mid=np.arange(L_, dtype=float), spr=np.full(L_, 1.0), epoch=np.arange(L_, dtype=np.int64) + WEEK_SHIFT, bounds=np.array([(0, L_)], dtype=np.int64))
    uw_, s_, c_ = vr_components(ramp, 1.0)
    check(uw_.tolist() == [0] and c_[0].tolist() == [96, 93, 81, 1], "return counts per horizon %r" % (c_.tolist(),))
    check(np.allclose(s_[0], [96 * 15 ** 2, 93 * 60 ** 2, 81 * 240 ** 2, 1440 ** 2]), "return sums per horizon %r" % (s_.tolist(),))
    check(np.allclose(vr_from_totals(np.concatenate([s_, c_], axis=1)), [[4.0, 4.0, 6.0]]), "a ramp is a pure trend: the variance ratio is the horizon ratio")
    uw2, s2, c2 = vr_components(dict(ramp, mid=np.arange(L_, dtype=float) * 0.01), 0.01)
    check(np.allclose(s2, s_) and np.allclose(c2, c_), "returns are in pips whatever the pip size")
    # events with a pip of 0.01: the entry minute is the FIRST passage, the cost is half the spread there plus half the spread at the exit
    n2 = 400
    mp = np.zeros(n2)
    mp[100] = -10.0
    mp[101:250] = -12.0
    mp[250:] = -4.0
    sp2 = np.full(n2, 0.03)
    sp2[100] = 0.07
    sp2[250:] = 0.05
    sp2[300:] = 0.09                                   # a wrapped negative index (tau - h) would read 0.09 here, not 0.05
    grid2 = dict(mid=150.0 + mp * 0.01, spr=sp2, epoch=np.arange(n2, dtype=np.int64) + 4 * 1440, bounds=np.array([(0, n2)], dtype=np.int64))
    e3 = find_events(grid2, {"buy": 9.0, "sell": 9.0}, 0.01, ks=(1,), hs=(150, 160), w_min=300, stride=60)[("buy", 1)]
    check(e3["week"].size == 2 and e3["fav"].shape == (2, 2) and np.allclose(e3["fav"], 6.0) and np.allclose(e3["cost"], 6.0), "first passage, favorable move 6 pips, cost 0.5 * (0.07 + 0.05) / 0.01 = 6 pips: %r %r" % (e3["fav"], e3["cost"]))
    cs2 = cell_stats(grid2, {"buy": 9.0, "sell": 9.0}, 0.01, seed=3, reps=20)
    check(cs2["n_minutes"] == 400 and cs2["n_sessions"] == 1 and cs2["n_weeks"] == 1 and abs(cs2["mean_spread_pips"] - 4.76) < 1e-9 and cs2["steps"] == {"buy": 9.0, "sell": 9.0}, "cell header in pips: %r" % (cs2["mean_spread_pips"],))
    check(np.allclose(cs2["mid_range_pips"], [14988.0, 15000.0]) and set(cs2["vr"]) == {"60|15", "240|60", "1440|240"}, "mid range in pips and the variance-ratio keys")
    check(cs2["primary"]["net"] is None and cs2["primary"]["n_buy"] == 0 and all(set(v) == {"n"} and v["n"] == 0 for v in cs2["events"].values()), "a 400-minute session leaves no room for a 1-day forward window: no events")
    # the search window ends where the forward window still fits (last allowed first-passage minute 339 for a 400-minute session and H = 60)
    def drop_grid(t_drop):
        m_ = np.zeros(400)
        m_[t_drop:] = -10.0
        return dict(mid=m_, spr=np.full(400, 1.0), epoch=np.arange(400, dtype=np.int64) + 4 * 1440, bounds=np.array([(0, 400)], dtype=np.int64))
    st_ = {"buy": 10.0, "sell": 10.0}
    check(find_events(drop_grid(339), st_, 1.0, ks=(1,), hs=(60,), w_min=1000, stride=60)[("buy", 1)]["week"].size == 6, "a drop at 339 is seen from the six anchors 0..300")
    check(find_events(drop_grid(340), st_, 1.0, ks=(1,), hs=(60,), w_min=1000, stride=60)[("buy", 1)]["week"].size == 0, "a drop at 340 would need a forward window beyond the session")
    check(find_events(drop_grid(61), st_, 1.0, ks=(1,), hs=(60,), w_min=1, stride=60)[("buy", 1)]["week"].size == 1, "a one-minute search window sees the drop at the next minute")
    # one event per week table, none, and the single-week bootstrap
    evw = {("buy", 1): dict(week=np.array([5, 5, 7]), fav=np.array([[1.0, 2.0, 4.0]]), cost=np.array([[0.5, 0.5, 1.0]]))}
    f_, cc_, n_ = week_table(evw, ("buy", 1), 0, np.array([4, 5, 6, 7]))
    check(np.allclose(f_, [0, 3, 0, 4]) and np.allclose(cc_, [0, 1, 0, 1]) and np.allclose(n_, [0, 2, 0, 1]), "week table by hand")
    f1_, c1_, n1_ = week_table({("buy", 1): dict(week=np.array([6]), fav=np.array([[2.5]]), cost=np.array([[0.5]]))}, ("buy", 1), 0, np.array([5, 6]))
    check(np.allclose(f1_, [0, 2.5]) and np.allclose(c1_, [0, 0.5]) and np.allclose(n1_, [0, 1]), "a single event is not dropped")
    z_ = week_table({("buy", 1): dict(week=np.zeros(0, dtype=np.int64), fav=np.zeros((1, 0)), cost=np.zeros((1, 0)))}, ("buy", 1), 0, np.array([5, 6]))
    check(all(a.shape == (2,) and not a.any() for a in z_), "no events give zero tables")
    check(np.allclose(boot_totals(np.array([[2.0, 1.0]]), 5, 1), [[2.0, 1.0]] * 5), "a single week resampled is itself")
    nt1, ft1 = net_stat(np.array([[3.0, 1.0, 1.0, 5.0, 3.0, 1.0]]))
    check(abs(ft1[0] - 4.0) < 1e-12 and abs(nt1[0] - 2.0) < 1e-12, "net_stat with one event per side: %r %r" % (nt1, ft1))
    nt0, ft0 = net_stat(np.zeros((1, 6)))
    check(nt0[0] == 0.0 and ft0[0] == 0.0, "net_stat of nothing")
    # weeks of a known path: session A falls 30 pips at minute 200 and recovers 5 + 5 at 400 and 500, session B is its mirror image
    def hand_week_grid(k_weeks, spread, with_b=True):
        path = np.zeros(3000)
        path[200:] = -30.0
        path[400:] = -25.0
        path[500:] = -20.0
        mids, epochs, bounds, pos = [], [], [], 0
        for i in range(k_weeks):
            base = i * WEEK_MIN + WEEK_SHIFT
            for off, pth in [(0, path)] + ([(4000, -path)] if with_b else []):
                mids.append(pth)
                epochs.append(np.arange(base + off, base + off + 3000, dtype=np.int64))
                bounds.append((pos, pos + 3000))
                pos += 3000
        return dict(mid=np.concatenate(mids), spr=np.full(pos, spread), epoch=np.concatenate(epochs), bounds=np.array(bounds, dtype=np.int64))
    hg = hand_week_grid(8, 2.0)
    evh = find_events(hg, {"buy": 10.0, "sell": 10.0}, 1.0)
    check([evh[(s0_, k0_)]["week"].size for s0_ in ("buy", "sell") for k0_ in (1, 3, 6)] == [56, 32, 0, 56, 32, 0], "events of the hand-made weeks: %r" % ([evh[(s0_, k0_)]["week"].size for s0_ in ("buy", "sell") for k0_ in (1, 3, 6)],))
    csh = cell_stats(hg, {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=50)
    eh = csh["events"]
    check(eh["buy3"]["n"] == 32 and eh["sell3"]["n"] == 32 and eh["buy1"]["n"] == 56 and set(eh["buy6"]) == {"n"} and eh["buy6"]["n"] == 0, "event counts in the cell")
    check(np.allclose(eh["buy3"]["h60"], [0.0, 2.0]) and np.allclose(eh["buy3"]["h240"], [5.0, 2.0]) and np.allclose(eh["buy3"]["h1440"], [10.0, 2.0]), "mean favorable move and cost of the 3-step events: %r" % (eh["buy3"],))
    check(np.allclose(eh["sell3"]["h240"], [5.0, 2.0]) and np.allclose(eh["buy1"]["h240"], [20.0 / 7.0, 2.0]) and np.allclose(eh["sell1"]["h1440"], [40.0 / 7.0, 2.0]), "means over both sessions of a week: %r %r" % (eh["buy1"], eh["sell1"]))
    ph = csh["primary"]
    check(ph["n_buy"] == 32 and ph["n_sell"] == 32 and abs(ph["net"] - 3.0) < 1e-12 and abs(ph["fav"] - 5.0) < 1e-12 and abs(ph["lo"] - 3.0) < 1e-12 and abs(ph["hi"] - 3.0) < 1e-12 and ph["exploitable"] is True, "primary statistic by hand: %r" % (ph,))
    for sprd, expect in ((4.5, True), (5.0, False), (6.0, False)):
        pp = cell_stats(hand_week_grid(8, sprd), {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=30)["primary"]
        check(abs(pp["net"] - (5.0 - sprd)) < 1e-12 and pp["exploitable"] is expect, "exploitable only when the lower bound is above zero (spread %.1f): %r" % (sprd, pp))
    # the number of events per side that lets a side into the primary statistic is MIN_EVENTS, inclusive, and BOTH sides must reach it
    min_ev0 = MIN_EVENTS
    try:
        globals()["MIN_EVENTS"] = 32
        pg1 = cell_stats(hg, {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=20)["primary"]
        pg3 = cell_stats(hand_week_grid(8, 2.0, with_b=False), {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=20)["primary"]
        globals()["MIN_EVENTS"] = 33
        pg2 = cell_stats(hg, {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=20)["primary"]
    finally:
        globals()["MIN_EVENTS"] = min_ev0
    check(pg1["net"] is not None and pg2["net"] is None and pg3["net"] is None and pg3["n_buy"] == 32 and pg3["n_sell"] == 0, "the MIN_EVENTS gate: %r %r %r" % (pg1["net"], pg2["net"], pg3))
    # the bootstrap intervals are the ones of the documented seeds (VR: seed, primary: seed + 1) and sit in the right column
    gsy = synth_grid(np.random.default_rng(11), 7200 * 12, 0.75, 0.8, 4.0, 30.0)
    cs_a = cell_stats(gsy, {"buy": 10.0, "sell": 10.0}, 0.0001, seed=7, reps=60)
    uwv, svv, cvv = vr_components(gsy, 0.0001)
    tabv = np.concatenate([svv, cvv], axis=1)
    btv = vr_from_totals(boot_totals(tabv, 60, 7))
    check(np.allclose(vr_from_totals(tabv.sum(axis=0, keepdims=True))[0], [cs_a["vr"][k][0] for k in ("60|15", "240|60", "1440|240")]), "variance-ratio point estimates")
    for j_, k_ in enumerate(("60|15", "240|60", "1440|240")):
        lo_, hi_ = np.percentile(btv[:, j_], [2.5, 97.5])
        check(abs(cs_a["vr"][k_][1] - lo_) < 1e-12 and abs(cs_a["vr"][k_][2] - hi_) < 1e-12, "variance-ratio interval %s" % k_)
    check(abs(btv[:, 0].mean() - btv[:, 1].mean()) > 0.05, "the ratio columns differ, so a wrong column would show")
    evv = find_events(gsy, {"buy": 10.0, "sell": 10.0}, 0.0001)
    uwe_ = np.unique(np.concatenate([e["week"] for e in evv.values()] + [uwv]))
    fb_, cb_, nb_ = week_table(evv, ("buy", PRIMARY_K), HS.index(PRIMARY_H), uwe_)
    fs_, cs_, ns_ = week_table(evv, ("sell", PRIMARY_K), HS.index(PRIMARY_H), uwe_)
    netb_ = net_stat(boot_totals(np.stack([fb_, cb_, nb_, fs_, cs_, ns_], axis=1), 60, 8))[0]
    lo_p, hi_p = np.percentile(netb_, [2.5, 97.5])
    check(cs_a["primary"]["net"] is not None and abs(cs_a["primary"]["lo"] - lo_p) < 1e-12 and abs(cs_a["primary"]["hi"] - hi_p) < 1e-12 and cs_a["primary"]["lo"] < cs_a["primary"]["net"] < cs_a["primary"]["hi"], "primary interval from seed + 1: %r" % (cs_a["primary"],))
    # the registered settings are pinned: a silent change of a default would change every cell
    dflt = lambda fn: {k: v.default for k, v in inspect.signature(fn).parameters.items() if v.default is not inspect.Parameter.empty}
    check(dflt(cell_stats) == dict(seed=584, reps=BOOT, extras=True) and BOOT == 1000, "cell_stats defaults")
    check(dflt(spearman_perm_p) == dict(reps=2000, seed=584) and dflt(pooled_perm_p) == dict(reps=2000, seed=584), "permutation defaults")
    check(dflt(control_rate) == dict(draws=20, n_min=7200 * 52, seed=100, step=10.0, spread=0.8, sigma_min=0.75, half_life=30.0), "control defaults")
    check(dflt(synth_grid) == dict(pip=0.0001, sess_len=7200) and dflt(run_cell) == dict(files=None, write=True), "generator and run_cell defaults")
    # the synthetic tape: pure walk without a component, a stationary AR(1) of the registered size with it
    gz = synth_grid(np.random.default_rng(1), 7200 * 3, 0.75, 0.8, 0.0, 30.0)
    eps_ = np.random.default_rng(1).normal(0.0, 0.75, 7200 * 3)
    check(np.allclose(gz["mid"], 1.1 + np.cumsum(eps_) * 0.0001) and np.allclose(gz["spr"], 0.8 * 0.0001), "without a component the mid is 1.1 + pip * the cumulative normal steps")
    check(gz["bounds"].tolist() == [[0, 7200], [7200, 14400], [14400, 21600]] and gz["epoch"].size == 21600 and gz["epoch"][0] == WEEK_SHIFT and gz["epoch"][7199] == WEEK_SHIFT + 7199 and gz["epoch"][7200] == WEEK_MIN + WEEK_SHIFT, "sessions and epochs of the generator")
    check(not np.allclose(synth_grid(np.random.default_rng(2), 7200 * 3, 0.75, 0.8, 0.0, 30.0)["mid"], synth_grid(np.random.default_rng(2), 7200 * 3, 0.75, 0.8, 1.0, 30.0)["mid"]), "a planted component of 1 pip changes the path")
    xa = (synth_grid(np.random.default_rng(3), 7200 * 40, 0.0, 0.8, 4.0, 30.0)["mid"] - 1.1) / 0.0001
    ac30 = float(np.corrcoef(xa[:-30], xa[30:])[0, 1])
    check(abs(xa.std() - 4.0) < 0.3 and abs(xa.mean()) < 0.6 and abs(ac30 - 0.5) < 0.1, "stationary AR(1), std 4 pips, half-life 30 minutes: std %.2f mean %.2f autocorrelation at 30 minutes %.2f" % (xa.std(), xa.mean(), ac30))
    # control_rate: draw d uses the generator seed + d and the bootstrap seed + d
    cr = control_rate(0.0, draws=2, n_min=7200 * 20, seed=5)
    hit_, nets_ = 0, []
    for d_ in range(2):
        p_ = cell_stats(synth_grid(np.random.default_rng(5 + d_), 7200 * 20, 0.75, 0.8, 0.0, 30.0), {"buy": 10.0, "sell": 10.0}, 0.0001, seed=5 + d_, reps=300)["primary"]
        if p_["net"] is not None:
            nets_.append(p_["net"] / 0.8)
            hit_ += 1 if p_["exploitable"] else 0
    check(cr["draws"] == 2 and cr["detected"] == hit_ and cr["rate"] == hit_ / 2 and len(nets_) == 2 and abs(cr["mean_net_spreads"] - float(np.mean(nets_))) < 1e-12, "control_rate follows its documented seeds: %r vs %r" % (cr, nets_))
    # ranks and correlations: two points, exact ties in the permutation p, the registered defaults
    check(abs(spearman([1, 2], [1, 2]) - 1.0) < 1e-12 and abs(spearman([1, 2], [2, 1]) + 1.0) < 1e-12, "spearman of two points")
    p3 = spearman_perm_p([1, 2, 3], [1, 2, 3], reps=3000)
    check(0.28 < p3 < 0.40, "2 of 6 permutations of three points reach |rho| = 1, so p is about 1/3: %r" % p3)
    check(spearman_perm_p([1, 2, 3, 4], [2, 1, 4, 3]) == spearman_perm_p([1, 2, 3, 4], [2, 1, 4, 3], reps=2000, seed=584), "the default permutation settings are the registered ones")
    pp3 = pooled_perm_p([1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], ["a", "a", "b", "b", "c", "c"], reps=3000)
    check(0.20 < pp3 < 0.32, "2 of 8 within-group permutations reach |r| = 1: %r" % pp3)
    check(pooled_perm_p([1, 2, 3, 4], [4, 3, 2, 1], ["a", "a", "b", "b"]) == pooled_perm_p([1, 2, 3, 4], [4, 3, 2, 1], ["a", "a", "b", "b"], reps=2000, seed=584), "the default pooled permutation settings are the registered ones")
    # the T-531 parser rejects what is not a leg table; the era ratio takes its boundaries and its median by hand
    neg = parse_t531_ratios("\n".join(["ИТОГО: окон 168 из 168", "   2011-01-20 2015-02-25 1 2 0.99 3 -", "", "usdjpy: окон 3", "   2011-01-20 2015-02-25 1 2 0.98 3 -", "", "USD123: окон 3",
                                       "   2011-01-20 2015-02-25 1 2 0.97 3 -", "", "USDJPY: окон 3 из 3", "   2011-01-20 2015-02-25 1 2 0.10 3", "   2012-01-20 итого 1 2 0.30 3 -", "   2012-07-20 2016-08-25 1 2 0.40 3 -", ""]))
    check(neg == {"USDJPY": [("2011-01-20", 0.10), ("2012-07-20", 0.40)]}, "the parser takes a six-column row and refuses the lines that are not legs: %r" % (neg,))
    check(abs(era_ratio([("2010-04-30", 0.9), ("2010-05-01", 0.1), ("2014-06-30", 0.3), ("2014-07-01", 0.8)], "early") - 0.2) < 1e-12, "early era: both boundary days in, the days outside out")
    check(abs(era_ratio([("2014-12-31", 0.9), ("2015-01-01", 0.2), ("2018-01-31", 0.6), ("2018-02-01", 0.9)], "mid") - 0.4) < 1e-12, "mid era: both boundary days in, the days outside out")
    check(abs(era_ratio([("2012-01-20", 0.1), ("2012-02-20", 0.2), ("2012-03-20", 0.4), ("2012-04-20", 0.9)], "early") - 0.3) < 1e-12 and era_ratio([("2012-01-20", 0.1), ("2012-02-20", 0.2), ("2012-03-20", 0.4)], "early") == 0.2 and era_ratio([("2012-01-20", 0.7)], "early") == 0.7 and era_ratio([], "early") is None, "median of an even and an odd number of windows")
    # the Dukascopy file list keeps a month that starts on the era end out
    with tempfile.TemporaryDirectory() as tmp3:
        for nm in ("QQQRRR_2014-11-01_2014-12-01_aa.parquet", "QQQRRR_2014-12-01_2015-01-01_bb.parquet", "QQQRRR_2010-04-01_2010-05-01_cc.parquet", "QQQRRR_2010-05-01_2010-06-01_dd.parquet"):
            open(os.path.join(tmp3, nm), "w").close()
        check([os.path.basename(x) for x in era_files("QQQRRR", "early", hist_dir=tmp3)] == ["QQQRRR_2010-05-01_2010-06-01_dd.parquet", "QQQRRR_2014-11-01_2014-12-01_aa.parquet"], "a month that starts at the era end and a month that ends before its start are out")
    # one tick file cropped to [t0, t1): rows at the boundaries, a row group that is skipped, a single-row group inside
    import pyarrow as pa
    import pyarrow.parquet as pq

    def write_ticks(path, times, row_group_size):
        ns = [int(np.datetime64(s, "ns").astype("int64")) for s in times]
        tab = pa.table({"time": pa.array(ns, type=pa.timestamp("ns")), "bid": pa.array([1.0 + 0.1 * i for i in range(len(ns))]), "ask": pa.array([1.2 + 0.1 * i for i in range(len(ns))])})
        pq.write_table(tab, path, row_group_size=row_group_size)
    with tempfile.TemporaryDirectory() as tmp4:
        f1 = os.path.join(tmp4, "a.parquet")
        write_ticks(f1, ["2020-01-01T23:59:30", "2020-01-02T00:00:00", "2020-01-02T12:00:00", "2020-01-02T18:00:00", "2020-01-02T23:59:59"], 2)
        mm1 = read_minutes(f1, "2020-01-02", "2020-01-03")
        base_min = int(np.datetime64("2020-01-02T00:00:00", "ns").astype("int64")) // MINUTE_NS
        check(mm1[0].tolist() == [base_min, base_min + 720, base_min + 1080, base_min + 1439], "ticks of the crop only: the first at the lower bound, a single-row group inside: %r" % (mm1[0].tolist(),))
        f2 = os.path.join(tmp4, "b.parquet")
        write_ticks(f2, ["2020-01-02T23:59:59", "2020-01-03T00:00:00", "2020-01-03T00:00:10"], 2)
        mm2 = read_minutes(f2, "2020-01-02", "2020-01-03")
        check(mm2[0].tolist() == [base_min + 1439], "the upper bound is exclusive: %r" % (mm2[0].tolist(),))
        f3 = os.path.join(tmp4, "c.parquet")
        f4 = os.path.join(tmp4, "d.parquet")
        write_ticks(f3, ["2012-03-05T12:00:00"], 2)
        write_ticks(f4, ["2012-03-06T12:00:00", "2012-03-06T12:01:00"], 2)
        grid_f = build_grid("QQQRRR", "early", files=[f3, f4])
        check(grid_f["bounds"].tolist() == [[0, 1], [1, 3]] and grid_f["mid"].size == 3, "build_grid merges the crops of several files into sessions: %r" % (grid_f["bounds"].tolist(),))
        try:
            build_grid("QQQRRR", "early", files=[f1])
            check(False, "a file with no tick inside the era must give no grid")
        except ValueError:
            pass
    # the report: counts, medians, thresholds of the cross-cell section, labels of the control table
    def fk(vr1=1.0, net=-0.3, spread=1.0, fav240=0.2, cost240=0.5, expl=False):
        return dict(n_minutes=1000, n_sessions=3, mean_spread_pips=spread, n_weeks=10, vr={"60|15": [vr1, vr1 - 0.01, vr1 + 0.01], "240|60": [0.9, 0.8, 1.0], "1440|240": [1.1, 1.0, 1.2]},
                    events={"buy3": {"n": 100, "h60": [0.1, 0.5], "h240": [fav240, cost240], "h1440": [0.3, 0.5]}, "sell3": {"n": 90, "h60": [0.1, 0.5], "h240": [fav240, cost240], "h1440": [0.3, 0.5]}},
                    primary=dict(n_buy=100, n_sell=90, net=net, fav=0.2, lo=-0.6, hi=0.0 if not expl else 1.0, exploitable=expl), steps={"buy": 4.0, "sell": 30.0}, mid_range_pips=[1.0, 2.0])
    five = {(LEGS9[i], "early"): fk(vr1=v1, fav240=f2_, cost240=c2_, expl=ex) for i, (v1, f2_, c2_, ex) in enumerate([(1.0, 1.0, 0.5, False), (0.96, 2.0, 0.6, True), (0.94, 3.0, 0.7, False), (1.049, 4.0, 0.8, True), (1.06, 5.0, 0.9, False)])}
    tx5 = render(five, None, None)
    check("клеток 5 из 27" in tx5.split("\n")[1] and "клеток с главной статистикой: 5; эксплуатируемых: 2; клеток, где |VR(60|15) - 1| < 0.05: 3 из 5" in tx5, "render counts: exploitable cells and cells near a random walk")
    check("H=240м: ход +3.00 / издержки 0.70 (клеток 5)" in tx5 and "отношения сетки не подгружены" in tx5 and "контроль не прогонялся" in tx5, "render medians over the cells and the missing parts")
    eight = {(LEGS9[i], "early"): fk(net=float(i + 1), spread=float(8 - i)) for i in range(8)}
    rat8 = {(LEGS9[i], "early"): float(i + 1) for i in range(8)}
    tx8 = render(eight, [dict(sigma_x=0.0, draws=20, rate=0.0, mean_net_spreads=-1.1), dict(sigma_x=2.0, draws=20, rate=0.1, mean_net_spreads=0.3)], rat8)
    check("клеток 8: Spearman внутри эпох (ранги считаются отдельно в каждой эпохе и склеиваются) 1.000" in tx8 and "эпоха early клеток 8: Spearman 1.000" in tx8, "the cross-cell correlation is taken on net / spread: %r" % ([ln for ln in tx8.split("\n") if "Spearman" in ln],))
    check([ln for ln in tx8.split("\n") if ln.strip().startswith("0.00")][0].split()[1] == "нет" and [ln for ln in tx8.split("\n") if ln.strip().startswith("2.00")][0].split()[1] == "возврат", "control labels: none and planted")
    seven = {k: v for k, v in list(eight.items())[:7]}
    check("клеток с обеими величинами 7: мало для связи" in render(seven, None, rat8), "seven cells are too few for the correlation")
    mixed = {(LEGS9[i], "early" if i < 5 else "mid"): fk(net=float(i + 1), spread=float(9 - i)) for i in range(8)}
    txm = render(mixed, None, {(LEGS9[i], "early" if i < 5 else "mid"): float(i + 1) for i in range(8)})
    check("эпоха early клеток 5: Spearman" in txm and "эпоха mid" not in txm.split("4. СВЯЗЬ")[1].split("5. КОНТРОЛЬ")[0], "per-era lines need five cells")
    # ---- second round after the strict mutants (11.10 evening) ----
    neg2 = parse_t531_ratios("\n".join(["USDJPY: окон 3 из 3", "   2012x01-20 2016-02-25 1 2 0.55 3 -", "   2012-01-20 2016x02-25 1 2 0.56 3 -", "   2012-07-20 2016-08-25 1 2 0.40 3 -", ""]))
    check(neg2 == {"USDJPY": [("2012-07-20", 0.40)]}, "a row whose first or second date has no dash in place is not a window: %r" % (neg2,))
    check(era_ratio([("2012-01-20", 0.1), ("2012-02-20", 0.2), ("2012-03-20", 0.3), ("2012-04-20", 0.4), ("2012-05-20", 0.9)], "early") == 0.3, "median of five windows")
    # control_rate with a strong planted component: the hits are counted one by one and the rate is hits / draws
    cr6 = control_rate(6.0, draws=2, n_min=7200 * 20, seed=5)
    hit6, net6 = 0, []
    for d_ in range(2):
        p6 = cell_stats(synth_grid(np.random.default_rng(5 + d_), 7200 * 20, 0.75, 0.8, 6.0, 30.0), {"buy": 10.0, "sell": 10.0}, 0.0001, seed=5 + d_, reps=300)["primary"]
        if p6["net"] is not None:
            net6.append(p6["net"] / 0.8)
            hit6 += 1 if p6["exploitable"] else 0
    check(hit6 >= 1 and cr6["detected"] == hit6 and abs(cr6["rate"] - hit6 / 2.0) < 1e-12 and abs(cr6["mean_net_spreads"] - float(np.mean(net6))) < 1e-12, "a planted component of 6 pips is detected: %r vs %d" % (cr6, hit6))
    # the saved cells follow the CURRENT champion (a stale cell would describe an old grid); skipped where the cells are not on the disk
    saved = load_cells() if os.path.isdir(CELLS) else {}
    if saved:
        check(stale_cells(saved) == [], "the saved cells carry the steps of the current champions: %r" % (stale_cells(saved),))
    fake_c = {("AAA", "ours"): dict(steps={"buy": 4.0, "sell": 30.0}), ("BBB", "early"): dict(steps={"buy": 5.0, "sell": 31.0})}
    check(stale_cells(fake_c, steps_fn=lambda leg: {"AAA": {"buy": 4.0, "sell": 30.0}, "BBB": {"buy": 4.0, "sell": 30.0}}[leg]) == ["BBB early"], "a cell with other steps is stale; the champion is looked up by the leg")
    # the report shows the length of the control tapes
    txc = render({}, [dict(sigma_x=0.0, draws=20, rate=0.0, mean_net_spreads=-1.0, weeks=216)], None)
    check("доля из 20 прогонов по 216 недель" in txc, "the control header carries the draws and the weeks")
    # ---- revision after the independent reader (11.10 night): the quote filter, the readings P and D, the phases, the detectable effect, the report ----
    # a zero quote is dropped before the minute is built and counted (Dukascopy GBPNZD 2010-10-08 09:12:30.077 had bid 0.0000)
    check(quote_ok(np.array([1.0, 0.0, 1.0, -1.0, np.nan, 2.0, 0.8, 0.65]), np.array([1.2, 0.00005, 0.0, 1.2, 1.2, 2.1, 0.85, 0.7])).tolist() == [True, False, False, False, False, True, True, True], "quote_ok keeps a tick only when bid and ask are both positive (a price below 1, AUDUSD or NZDUSD, is a good price)")
    with tempfile.TemporaryDirectory() as tmp8:
        f8 = os.path.join(tmp8, "z.parquet")
        ns8 = [int(np.datetime64(s_, "ns").astype("int64")) for s_ in ("2012-03-05T10:00:00", "2012-03-05T10:00:30", "2012-03-05T10:01:10", "2012-03-05T10:02:00")]
        pq.write_table(pa.table({"time": pa.array(ns8, type=pa.timestamp("ns")), "bid": pa.array([1.0, 0.0, 1.1, 1.2]), "ask": pa.array([1.2, 0.00005, 1.3, 0.0])}), f8, row_group_size=2)
        bad8 = []
        mm8 = read_minutes(f8, "2012-03-05", "2012-03-06", bad8)
        base8 = int(np.datetime64("2012-03-05T10:00:00", "ns").astype("int64")) // MINUTE_NS
        check(mm8[0].tolist() == [base8, base8 + 1] and np.allclose(mm8[1], [1.1, 1.2]) and mm8[3].tolist() == [1, 1] and np.allclose(mm8[2], [0.2, 0.2]) and bad8 == [1, 1], "the zero quotes are dropped and counted per row group: %r %r" % (mm8[0].tolist(), bad8))
        check(read_minutes(f8, "2012-03-05", "2012-03-06")[0].tolist() == [base8, base8 + 1], "the counter may be omitted")
        g8 = build_grid("QQQRRR", "early", files=[f8])
        check(g8["bad_quotes"] == 2 and np.allclose(g8["mid"], [1.1, 1.2]), "build_grid carries the number of dropped ticks: %r" % (g8.get("bad_quotes"),))
        check(cell_stats(g8, {"buy": 10.0, "sell": 10.0}, 0.0001, seed=1, reps=5)["bad_quotes"] == 2 and cell_stats(grid, st10, 1.0, seed=1, reps=5)["bad_quotes"] == 0, "the cell keeps the count (0 when the grid has none)")
    # the readings of the primary statistic: S needs the longest forward window, P only the horizon's own
    def drop_grid2(t_drop, t_rec):
        m_ = np.zeros(400)
        m_[t_drop:] = -10.0
        m_[t_rec:] = -4.0
        return dict(mid=m_, spr=np.full(400, 1.0), epoch=np.arange(400, dtype=np.int64) + 4 * 1440, bounds=np.array([(0, 400)], dtype=np.int64))
    gp = drop_grid2(200, 260)
    eall = find_events_all(gp, st_, 1.0, ks=(1,), hs=(60, 240), w_min=1000, stride=60)[("buy", 1)]
    check(eall["week"].size == 4 and np.allclose(eall["fav"][0], 6.0) and np.isnan(eall["fav"][1]).all() and np.allclose(eall["cost"][0], 1.0) and np.isnan(eall["cost"][1]).all(), "reading P: the 60-minute window fits (+6 pips, cost 1), the 240-minute window does not: %r" % (eall,))
    check(find_events(gp, st_, 1.0, ks=(1,), hs=(60, 240), w_min=1000, stride=60)[("buy", 1)]["week"].size == 0, "reading S drops an event whose longest forward window leaves the session")
    sh_ = shared_only({("buy", 1): eall})[("buy", 1)]
    check(sh_["week"].size == 0 and sh_["fav"].shape == (2, 0) and sh_["cost"].shape == (2, 0), "shared_only keeps the shape")
    f60, c60, n60 = week_table({("buy", 1): eall}, ("buy", 1), 0, np.array([0]))
    f240, c240, n240 = week_table({("buy", 1): eall}, ("buy", 1), 1, np.array([0]))
    check(n60.tolist() == [4.0] and f60.tolist() == [24.0] and c60.tolist() == [4.0] and n240.tolist() == [0.0] and f240.tolist() == [0.0], "a horizon that has no such event does not count it")
    check(find_events(drop_grid(339), st_, 1.0, ks=(1,), hs=(60, 400), w_min=1000, stride=60)[("buy", 1)]["week"].size == 0 and find_events_all(drop_grid(339), st_, 1.0, ks=(1,), hs=(60, 400), w_min=1000, stride=60)[("buy", 1)]["week"].size == 6, "S needs the longest window, P keeps the event for the short horizon")
    check(csh["primary_ph"] == csh["primary"], "when every event fits every horizon the readings S and P are the same numbers: %r %r" % (csh["primary_ph"], csh["primary"]))

    def late_grid(k_weeks, spread):
        path = np.zeros(3000)
        path[2000:] = -30.0
        path[2100:] = -25.0
        path[2200:] = -20.0
        mids, epochs, bounds, pos = [], [], [], 0
        for i in range(k_weeks):
            base = i * WEEK_MIN + WEEK_SHIFT
            for off, pth in ((0, path), (4000, -path)):
                mids.append(pth)
                epochs.append(np.arange(base + off, base + off + 3000, dtype=np.int64))
                bounds.append((pos, pos + 3000))
                pos += 3000
        return dict(mid=np.concatenate(mids), spr=np.full(pos, spread), epoch=np.concatenate(epochs), bounds=np.array(bounds, dtype=np.int64))
    cl = cell_stats(late_grid(8, 2.0), {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=50)
    check(cl["primary"]["net"] is None and cl["primary"]["n_buy"] == 0 and cl["primary_ph"]["n_buy"] == 272 and cl["primary_ph"]["n_sell"] == 272 and abs(cl["primary_ph"]["net"] - 8.0) < 1e-12 and cl["primary_ph"]["exploitable"] is True and cl["primary_drop"]["net"] is None, "events late in the session: no primary under S (a day does not fit), +10 pips less 2 pips of cost under P: %r %r" % (cl["primary"], cl["primary_ph"]))
    cs_nx = cell_stats(late_grid(8, 2.0), {"buy": 10.0, "sell": 10.0}, 1.0, seed=1, reps=5, extras=False)
    check("primary_ph" not in cs_nx and "primary_drop" not in cs_nx and "vr_phase" not in cs_nx and cs_nx["primary"] == cl["primary"], "extras=False leaves the readings out and the primary statistic as it was")
    # where the net comes from: each side alone and the share of the four best weeks, by hand (six weeks, 50 events a side)
    def mk_ev(weeks, favs, costs):
        w_ = np.array(weeks)
        f_ = np.array(favs, dtype=float)
        c_ = np.array(costs, dtype=float)
        return dict(week=w_, fav=np.stack([f_, f_, f_]), cost=np.stack([c_, c_, c_]))
    bw = [0] * 20 + [1] * 10 + [2] * 5 + [3] * 5 + [4] * 5 + [5] * 5
    bf = [11.0] * 20 + [5.0] * 10 + [3.0] * 5 + [2.0] * 5 + [2.0] * 5 + [1.0] * 5
    sw_ = [0] * 10 + [1] * 10 + [2] * 10 + [3] * 10 + [4] * 10
    evh6 = {("buy", PRIMARY_K): mk_ev(bw, bf, [1.0] * 50), ("sell", PRIMARY_K): mk_ev(sw_, [2.0] * 50, [1.0] * 50)}
    pr6, tab6 = primary_stat(evh6, np.arange(6), 20, 1)
    check(pr6["n_buy"] == 50 and pr6["n_sell"] == 50 and abs(pr6["net"] - 3.1) < 1e-12 and abs(pr6["net_buy"] - 5.2) < 1e-12 and abs(pr6["net_sell"] - 1.0) < 1e-12 and abs(pr6["top4_share"] - 2.95 / 3.1) < 1e-12, "net by side and the share of the four best weeks: %r" % (pr6,))
    check(tab6.shape == (6, 6) and abs(tab6[0, 0] - 220.0) < 1e-12 and abs(tab6[0, 1] - 20.0) < 1e-12 and tab6[0, 2] == 20.0, "the table of weeks has [fav, cost, n] of both sides")
    check(abs(ph["net_buy"] - 3.0) < 1e-12 and abs(ph["net_sell"] - 3.0) < 1e-12 and abs(ph["top4_share"] - 0.5) < 1e-12, "equal weeks: each side 3 pips, four weeks of eight carry half: %r" % (ph,))
    pneg, _t = primary_stat({("buy", PRIMARY_K): mk_ev([0] * 40, [1.0] * 40, [2.0] * 40), ("sell", PRIMARY_K): mk_ev([0] * 40, [1.0] * 40, [2.0] * 40)}, np.arange(1), 10, 1)
    check(pneg["net"] == -1.0 and pneg["top4_share"] is None, "a negative net has no share")
    # reading D: without the one week whose removal lowers the net the most
    tabd = np.array([[20.0, 10.0, 10.0, 20.0, 10.0, 10.0]] * 4 + [[500.0, 10.0, 10.0, 20.0, 10.0, 10.0]])
    ld = leave_best_week_out(tabd, np.array([10, 11, 12, 13, 14]), 50, 1)
    check(ld["week"] == 14 and abs(ld["net"] - 1.0) < 1e-12 and abs(ld["lo"] - 1.0) < 1e-12 and abs(ld["hi"] - 1.0) < 1e-12 and ld["exploitable"] is True, "the best week is the one with the 500 pips: net 5.8 -> 1.0: %r" % (ld,))
    tabc = np.array([[20.0, 20.0, 20.0, 1.0, 1.0, 1.0], [100.0, 20.0, 20.0, 150.0, 15.0, 15.0], [20.0, 20.0, 20.0, 15.0, 15.0, 15.0]])
    lc = leave_best_week_out(tabc, np.array([7, 8, 9]), 20, 1)
    check(lc["week"] == 7 and abs(lc["net"] - 3.25) < 1e-12, "a week that leaves a side below MIN_EVENTS is not a candidate (only week 7 is): %r" % (lc,))
    none_ = {"week": None, "net": None, "lo": None, "hi": None, "exploitable": None}
    check(leave_best_week_out(np.array([[20.0, 10.0, 20.0, 20.0, 10.0, 20.0], [15.0, 8.0, 15.0, 15.0, 8.0, 15.0]]), np.array([5, 6]), 20, 1) == none_ and leave_best_week_out(tabd[:1], np.array([1]), 20, 1) == none_ and
          leave_best_week_out(np.array([[20.0, 10.0, 15.0, 20.0, 10.0, 15.0], [20.0, 10.0, 14.0, 20.0, 10.0, 14.0]]), np.array([5, 6]), 20, 1) == none_, "no candidate week, one week, too few events: nothing")
    # the phases of the 15-minute lattice, by hand on a convex series with two sessions of different lengths
    Lp = 130
    gp2 = dict(mid=np.concatenate([np.arange(Lp, dtype=float) ** 2, np.arange(100, dtype=float) ** 2 * 2.0]), spr=np.full(Lp + 100, 1.0), epoch=np.concatenate([np.arange(Lp), np.arange(5000, 5100)]).astype(np.int64) + WEEK_SHIFT,
               bounds=np.array([(0, Lp), (Lp, Lp + 100)], dtype=np.int64))

    def vr_by_hand(ph):
        s15 = n15 = s60 = n60 = 0
        for s0_, s1_ in ((0, Lp), (Lp, Lp + 100)):
            for i in range(s0_ + ph, s1_ - 15, 15):
                s15 += (gp2["mid"][i + 15] - gp2["mid"][i]) ** 2
                n15 += 1
            for i in range(s0_ + ph, s1_ - 60, 15):
                s60 += (gp2["mid"][i + 60] - gp2["mid"][i]) ** 2
                n60 += 1
        return s15, n15, s60, n60
    parts_ = [vr_by_hand(ph) for ph in range(15)]
    per_ = [(p[2] / p[3]) / (4.0 * (p[0] / p[1])) for p in parts_]
    pooled_ = (sum(p[2] for p in parts_) / sum(p[3] for p in parts_)) / (4.0 * (sum(p[0] for p in parts_) / sum(p[1] for p in parts_)))
    vp = vr_phases(gp2, 1.0)
    check(abs(vp["min"] - min(per_)) < 1e-9 and abs(vp["max"] - max(per_)) < 1e-9 and abs(vp["pooled"] - pooled_) < 1e-9 and abs(vp["phase0"] - per_[0]) < 1e-9 and vp["max"] - vp["min"] > 1e-3, "VR(60|15) on the 15 phases: %r vs %r" % (vp, (min(per_), max(per_), pooled_)))
    uw_p, s_p, c_p = vr_components(gp2, 1.0, phase=7, horizons=(15, 60))
    check(c_p.sum(axis=0).tolist() == [vr_by_hand(7)[1], vr_by_hand(7)[3]] and np.allclose(s_p.sum(axis=0), [vr_by_hand(7)[0], vr_by_hand(7)[2]]), "vr_components takes a phase and a list of horizons")
    # week dates, the detectable effect and the readings by hand
    import datetime as dtm
    wid25 = (dtm.date(2025, 1, 27) - dtm.date(1970, 1, 5)).days // 7
    check(week_date(0) == "1970-01-05" and week_date(1) == "1970-01-12" and week_date(wid25) == "2025-01-27", "the Monday of a week id: %r" % (week_date(wid25),))
    check(abs(POWER80 - 1.4294) < 1e-4, "the factor of the detectable effect")
    check(abs(mde_spreads(dict(primary=dict(lo=1.0, hi=3.0), mean_spread_pips=2.0)) - POWER80 * 0.5) < 1e-12 and mde_spreads(dict(primary=dict(lo=None, hi=None), mean_spread_pips=2.0)) is None and mde_spreads(dict(mean_spread_pips=1.0)) is None, "detectable effect: POWER80 half-widths in spreads")

    def fk3(net, lo, hi, spread, dweek=3, bad=0, vr1=1.0):
        c = fk(net=net, spread=spread, vr1=vr1)
        c["primary"] = dict(n_buy=100, n_sell=90, net=net, fav=net + 1.0, lo=lo, hi=hi, exploitable=lo > 0)
        c["primary_ph"] = dict(n_buy=110, n_sell=95, net=net + 0.2, fav=net + 1.2, lo=lo + 0.2, hi=hi + 0.2, exploitable=(lo + 0.2) > 0)
        c["primary_drop"] = dict(week=dweek, net=net - 0.5, lo=lo - 0.5, hi=hi - 0.5, exploitable=(lo - 0.5) > 0)
        c["vr_phase"] = dict(min=0.94, max=0.99, pooled=0.965, phase0=0.97)
        c["bad_quotes"] = bad
        return c
    cells3 = {("AUDCAD", "early"): fk3(1.0, 0.5, 1.5, 1.0, bad=1), ("EURCAD", "ours"): fk3(2.0, 1.0, 3.0, 1.0, dweek=wid25), ("GBPCAD", "mid"): fk3(-0.3, -1.0, 0.4, 1.0), ("USDJPY", "early"): fk3(0.2, -0.2, 0.6, 2.0, bad=2)}
    cells3[("EURCAD", "ours")]["primary"].update(net_buy=0.43, net_sell=4.99, top4_share=0.64)
    rd3 = readings(cells3)
    check(rd3 == dict(S=["AUDCAD early", "EURCAD ours"], P=["AUDCAD early", "EURCAD ours"], D=["EURCAD ours"], all=["EURCAD ours"], n=4, pos=3), "readings by hand: %r" % (rd3,))
    tx3 = render(cells3, None, None)
    check("отброшено тиков с нулевой котировкой: 3" in tx3.split("\n")[1] and "эксплуатируемы по чтению S: AUDCAD early, EURCAD ours; по P: AUDCAD early, EURCAD ours; по D: EURCAD ours; по всем трём: EURCAD ours" in tx3 and "чистый результат выше нуля (точечная оценка, чтение S): 3 клеток из 4" in tx3, "render: bad quotes, the cells of each reading, the point-estimate count")
    ln_e = [ln for ln in tx3.split("\n") if "|" in ln and ln.split()[:2] == ["EURCAD", "ours"]][0]
    check("2.000" in ln_e and "1.000" in ln_e and "2025-01-27" in ln_e and "1.43" in ln_e and ln_e.rstrip().endswith("SPD") and " 0.43 " in ln_e and " 4.99 " in ln_e and "   64 |" in ln_e, "the row of the robust cell: S, P and D bounds, the dropped week, the detectable effect: %r" % (ln_e,))
    ln_g = [ln for ln in tx3.split("\n") if "|" in ln and ln.split()[:2] == ["GBPCAD", "mid"]][0]
    check(ln_g.rstrip().endswith("-") and "-0.800" in ln_g, "a cell no reading flags ends with a dash: %r" % (ln_g,))
    check("размах VR(60|15) по 15 фазам (медиана 0.050) шире ПОЛОВИНЫ печатного интервала (медиана 0.010) в 4 клетках из 4" in tx3 and "пул по всем фазам ниже 1 в 4 клетках из 4 (печатная фаза 0: в 4)" in tx3, "the phase line")
    check("(б) возврат, который окупает средний спред клетки, не более чем в 3 клетках из 27: по значимости (нижняя граница выше нуля) S 2, P 2, D 1, все три 1 - СБЫЛОСЬ; по знаку точечной оценки (чистый выше нуля) 3 из 4 - СБЫЛОСЬ" in tx3, "prediction (b) is printed under both readings")
    cells4 = dict(cells3)
    cells4[("NZDUSD", "ours")] = fk3(0.5, 0.1, 0.9, 1.0)
    cells4[("NZDCHF", "ours")] = fk3(0.5, 0.1, 0.9, 1.0)
    check("S 4, P 4, D 1, все три 1 - МИМО; по знаку точечной оценки (чистый выше нуля) 5 из 6 - МИМО" in render(cells4, None, None), "prediction (b) misses when more than three cells are flagged")
    ctr3 = [dict(sigma_x=0.0, draws=20, rate=0.0, mean_net_spreads=-1.0, weeks=216), dict(sigma_x=1.2, draws=20, rate=0.0, mean_net_spreads=-0.55, weeks=216), dict(sigma_x=2.0, draws=20, rate=0.1, mean_net_spreads=0.31, weeks=216),
            dict(sigma_x=2.5, draws=20, rate=0.85, mean_net_spreads=1.2, weeks=216), dict(sigma_x=3.0, draws=20, rate=1.0, mean_net_spreads=1.9, weeks=216)]
    tc3 = render(cells3, ctr3, None)
    check("   кривая мощности: 80% лент достигается между чистым 0.31 и 1.20 спреда (уровни sigma_x 2.00 и 2.50)" in tc3 and tc3.count("чистый <= 0: это не положительный контроль") == 1 and "на заложенном до счёта уровне 1.5 спреда (sigma_x 1.2) найдено 0.00, но ЧИСТЫЙ результат этого уровня -0.55 спреда" in tc3, "the power curve names the interval of the 80% point; only the planted level with a negative net is flagged; the kill line names the cause")
    check("80% лент не достигнуты ни на одном уровне" in render(cells3, ctr3[:3], None), "no level reaches 80%")
    pr_ = [ln for ln in tc3.split("\n") if ln.strip().startswith("(г)")][0]
    check("медианы 0.0100 / 0.1000 / 0.1000 - МИМО (в пределах 30% от 0.06 лежит 0 из 3)" in pr_, "prediction (d): the half-widths of the intervals: %r" % (pr_,))
    check("(а) отношение дисперсий на 60 минут в пределах 1 +- 0.05 не менее чем в 24 клетках из 27: МИМО (4 из 4)" in tx3 and "(в) ранговая связь: не считалась" in tx3, "prediction (a) counts the cells; (c) says when it was not computed")
    if bad:
        for x in bad:
            print("СБОЙ САМОПРОВЕРКИ:", x)
        return 1
    print("самопроверка t584_step_scale_audit: ok")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-584: mean reversion at the grid step, measured on ticks")
    ap.add_argument("--run", action="store_true", help="compute the cells (cached results in logs/t584_cells)")
    ap.add_argument("--force", action="store_true", help="with --run: recompute the cells that already have a result")
    ap.add_argument("--legs", default=",".join(LEGS9))
    ap.add_argument("--eras", default=",".join(ERAS))
    ap.add_argument("--mini", action="store_true", help="2 legs x 1 era (USDJPY ours, NZDCHF early), judged")
    ap.add_argument("--controls", action="store_true", help="planted-edge and null controls (20 draws per level)")
    ap.add_argument("--control-weeks", type=int, default=52, help="length of a synthetic tape in weeks (the real cells have 216-380)")
    ap.add_argument("--control-draws", type=int, default=20)
    ap.add_argument("--control-levels", default="0,1,2,4,6", help="stationary std of the planted component, pips")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        for leg, era in (("USDJPY", "ours"), ("NZDCHF", "early")):
            st = run_cell(leg, era)
            print("%s %s: минут %d, недель %d, спред %.2f, %.0f с, главная %r" % (leg, era, st["n_minutes"], st["n_weeks"], st["mean_spread_pips"], st["seconds"], st["primary"]))
        return 0
    if a.run:
        legs = [x for x in a.legs.split(",") if x]
        eras = [x for x in a.eras.split(",") if x]
        for leg in legs:
            for era in eras:
                if os.path.exists(cell_path(leg, era)) and not a.force:
                    print("есть", leg, era)
                    continue
                st = run_cell(leg, era)
                print("%s %s: минут %d, недель %d, %.0f с, главная %r" % (leg, era, st["n_minutes"], st["n_weeks"], st["seconds"], st["primary"]))
                sys.stdout.flush()
        return 0
    if a.controls:
        levels = tuple(float(x) for x in a.control_levels.split(",") if x)
        res = []
        for s in levels:
            res.append(dict(control_rate(s, draws=a.control_draws, n_min=7200 * a.control_weeks), weeks=a.control_weeks))
            print(res[-1])
            sys.stdout.flush()
        os.makedirs(CELLS, exist_ok=True)
        cp_ = os.path.join(CELLS, "controls.json")
        if os.path.exists(cp_):
            with io.open(cp_, encoding="utf-8") as f:
                res = merge_controls(json.load(f), res)
        with io.open(cp_, "w", encoding="utf-8") as f:
            json.dump(res, f)
        return 0
    if a.report:
        cells = load_cells()
        old = stale_cells(cells)
        if old:
            print("ОТКАЗ: клетки построены на других ступенях, чем у нынешнего чемпиона (пересчитать): %s" % ", ".join(old))
            return 2
        controls = None
        cp = os.path.join(CELLS, "controls.json")
        if os.path.exists(cp):
            with io.open(cp, encoding="utf-8") as f:
                controls = json.load(f)
        ratios = {}
        if os.path.exists(T531):
            with io.open(T531, encoding="utf-8") as f:
                t31 = parse_t531_ratios(f.read())
            for leg, rows in t31.items():
                for era in ("early", "mid"):
                    r = era_ratio(rows, era)
                    if r is not None:
                        ratios[(leg, era)] = r
            with io.open(REGISTRY, encoding="utf-8") as f:
                for e in json.load(f):
                    if e["symbol"] in LEGS9:
                        ratios[(e["symbol"], "ours")] = float(e["score"])
        text = render(cells, controls, ratios)
        sys.stdout.write(text)
        if a.write:
            with io.open(REPORT, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            print("записано:", os.path.relpath(REPORT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
