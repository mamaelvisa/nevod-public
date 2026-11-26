# -*- coding: utf-8 -*-
"""T-644: does the price come back at the grid's own step by more than the costs in SOME HOURS of the day?

THE QUESTION. T-584.1 (docs/findings_archive/2026-10.md, id=T-584.1) measured mean reversion at the champions' own steps
pooled over ALL hours: VR(60|15) below 1 in 26 cells of 27, the net favourable move after k = 3 steps in 4 hours negative
(median -1.11 pips), the instrument blind below about 2.3 spreads. Never split by the hour of the day. FX microstructure
differs by session (Asia thin and range-bound, London / New York carry the trend and the news); a grid that may OPEN
baskets only in the reverting hours is a structural rule, not a fitted geometry. This instrument splits T-584's measure by
the UTC hour of the ANCHOR (the moment a basket would open).

MACHINERY. Imported from scripts/t584_step_scale_audit.py (not edited): the minute grid from ticks (build_grid: last mid and
mean tick spread of a minute, a gap > 90 min ends a session), the champion's steps (champion_steps), the primary statistic
(primary_stat: k = 3, H = 4 h, mean of the buy and sell nets, reading S = the 1-day forward window inside the session) with
its week-block bootstrap, the leave-best-week-out reading D, POWER80. The event search is t584.find_events_all for k = 3 only,
re-implemented here so that every event also carries its ANCHOR minute and its EVENT minute (find_events_tagged; the
self-test pins it equal to t584.find_events_all). The server-clock -> UTC conversion is scripts/t587_hour_drift.py
server_to_utc (EET +2 / EEST +3 by the European rule; measured again for this task on EURUSD: both tapes start the week at
stored Monday 00:00 and the rollover spread spike sits at stored 00:00, moving to stored 23:00 in the US-before-EU DST weeks).

THE SPLIT (fixed BEFORE any result; UTC hours of the anchor minute, [start, end)):
  asia 22-06, prelondon 06-07 (the hour the brief's split left out: reported, not one of the five), london 07-12,
  ny 12-16 (London / New York overlap and New York morning), late 16-21, rollover 21-22.
  Extra partitions for the predictions: q1 = asia 22-06 against day 07-16 (Q1), q3 = roll2 21-23 (Q3's band), all = 0-24
  (the T-584 cell itself: the judged parity check).
  NOTE: the NY 17:00 rollover is 21:00 UTC under US summer time and 22:00 UTC under US winter time (Nov-Mar), so in winter
  the rollover spike falls into the first hour of 'asia'; the report prints the spread by UTC hour for both halves of the year.

PER CELL (leg, era) AND LABEL:
  * VR(60|15), VR(240|60): squared mid returns over (p, p + h] that lie WHOLLY inside one contiguous block of the label
    (and one tape session), the lattice on the UTC clock ((p + 1) % 15 == 0); week-block bootstrap 95 percent interval.
    VR(240|60) of a 1-hour label does not exist.
  * the T-584 net favourable move (k = 3, H = 4 h) of the events whose ANCHOR lies in the label; costs are half the spread
    at the event minute plus half at the exit minute FROM THE SAME TAPE (so a session pays its own spread); 95 percent
    week-block bootstrap; reading P (only the 4-hour forward window needed), reading D (without the most helpful week),
    the two halves of the era by weeks (both directions), and the EVENT-hour reading (label of the event minute).
  * MDE = POWER80 x half-width of the interval, in mean spreads of the label's own minutes.
  * THE PLANTED POSITIVE CONTROL (the T-591 debt: a planted NET WIN at each level): the label's week table is shifted so that
    the true net per event is exactly L spreads (L = 0, 0.25, 0.5, 1, 1.5, 2, 3, 5, 10, 20, 50), pseudo-tapes are drawn by resampling
    the weeks, and the full statistic (point + its own bootstrap) is run on each; the detection share per level and the
    80-percent point. L = 0 is the null (false alarms near 2.5 percent).
  * VERDICT: ДА (lower bound > 0); НЕТ (upper bound < 0, or the 80-percent point is at most 1 spread so a 1-spread net win
    would have been seen four times in five); НЕ РАЗЛИЧИМО otherwise; МАЛО СОБЫТИЙ under 30 events on a side.
  The threshold of 1 spread for НЕТ is fixed here before any result.

END-TO-END CONTROL (--controls): a synthetic tape on the server clock with a mean-reverting component planted ONLY in the
asia hours (with one-hour ramps) is pushed through the whole pipeline: asia must be found, london / ny / late must not.

Usage:
  python -X utf8 scripts/t644_session_reversion.py --mini                 # AUDCAD ours (parity with T-584) + EURUSD ours, judged
  python -X utf8 scripts/t644_session_reversion.py --run [--legs ..] [--eras ..] [--vr-only]
  python -X utf8 scripts/t644_session_reversion.py --controls
  python -X utf8 scripts/t644_session_reversion.py --report [--write] [--stamp "<date output>"]
  python -X utf8 scripts/t644_session_reversion.py --self-test
"""
from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

import argparse
import calendar
import io
import json
import math
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import t584_step_scale_audit as t584          # noqa: E402
import t587_hour_drift as t587                # noqa: E402

ROOT = os.path.dirname(HERE)
CELLS = os.path.join(ROOT, "logs", "t644_cells")
REPORT = os.path.join(ROOT, "docs", "reports", "T644_session_reversion.txt")

LEGS7 = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")     # the live legs
LEGS_Q1_EXTRA = ("GBPCHF", "GBPNZD", "USDCAD")                                      # T-584's other legs: Q1 names 9 legs, VR only
ERAS = tuple(t584.ERAS)

PARTITIONS = {
    "s": (("asia", 22, 6), ("prelondon", 6, 7), ("london", 7, 12), ("ny", 12, 16), ("late", 16, 21), ("rollover", 21, 22)),
    "q1": (("asia", 22, 6), ("day", 7, 16)),
    "q3": (("roll2", 21, 23),),
    "all": (("all", 0, 24),),
}
MAIN5 = ("asia", "london", "ny", "late", "rollover")
POWER_LEVELS = (0.0, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 20.0, 50.0)   # planted true net per event, spreads (wide: Robo EURUSD spreads are 0.15 pip against a 47-pip step)
POWER_DRAWS = 40
POWER_REPS = 200
NO_CUT_SPREADS = 1.0                                        # an 80-percent point at or below this reads НЕТ
VR_HS = (15, 60, 240)
VR_STRIDE = 15
K = t584.PRIMARY_K
HS = t584.HS


# --- clock ------------------------------------------------------------------------------------------------------

def utc_minutes(epoch_min: np.ndarray) -> np.ndarray:
    """UTC minute numbers of server-clock minute numbers (t587.server_to_utc: EET +2, EEST +3 by the European rule)."""
    e = np.asarray(epoch_min, dtype=np.int64)
    return t587.server_to_utc(e * 60) // 60


def us_summer(utc_min: np.ndarray) -> np.ndarray:
    """True where New York keeps summer time: second Sunday of March 07:00 UTC .. first Sunday of November 06:00 UTC."""
    u = np.asarray(utc_min, dtype=np.int64)
    out = np.zeros(u.shape, dtype=bool)
    if u.size == 0:
        return out
    y0 = time.gmtime(int(u.min()) * 60).tm_year
    y1 = time.gmtime(int(u.max()) * 60).tm_year
    for y in range(y0, y1 + 1):
        mar = [d for d in range(8, 15) if calendar.weekday(y, 3, d) == 6][0]
        nov = [d for d in range(1, 8) if calendar.weekday(y, 11, d) == 6][0]
        s = calendar.timegm((y, 3, mar, 7, 0, 0)) // 60
        e = calendar.timegm((y, 11, nov, 6, 0, 0)) // 60
        out |= (u >= s) & (u < e)
    return out


def hour_labels(hours: np.ndarray, spec) -> np.ndarray:
    """Label index of every UTC hour under a partition spec ((name, h0, h1), ...); -1 where no label holds."""
    h = np.asarray(hours, dtype=np.int64)
    lab = np.full(h.shape, -1, dtype=np.int64)
    for i, (_n, h0, h1) in enumerate(spec):
        m = ((h >= h0) & (h < h1)) if h0 < h1 else ((h >= h0) | (h < h1))
        if np.any(lab[m] >= 0):
            raise ValueError("overlapping labels in a partition")
        lab[m] = i
    return lab


# --- events with their anchor ---------------------------------------------------------------------------------------

def find_events_tagged(grid: dict, steps: dict, pip: float, k: int = K, hs=HS, w_min: int = t584.W_MIN, stride: int = t584.ANCHOR_STRIDE) -> dict:
    """t584.find_events_all for one k, every event also carrying its anchor and event grid positions (keys 'anchor', 'tau')."""
    mid = grid["mid"]
    spr = grid["spr"]
    wk = t584.week_ids(grid["epoch"])
    hmin = min(hs)
    acc = {side: dict(week=[], fav=[[] for _ in hs], cost=[[] for _ in hs], anchor=[], tau=[]) for side in ("buy", "sell")}
    for s0, s1 in grid["bounds"]:
        a = s0
        while a < s1 - 1:
            upper = min(a + w_min, s1 - 1 - hmin)
            if upper < a + 1:
                a += stride
                continue
            seg = (mid[a + 1:upper + 1] - mid[a]) / pip
            for side in ("buy", "sell"):
                d = k * steps[side]
                if side == "buy":
                    j = int(np.searchsorted(-np.minimum.accumulate(seg), d, side="left"))
                else:
                    j = int(np.searchsorted(np.maximum.accumulate(seg), d, side="left"))
                if j >= seg.size:
                    continue
                tau = a + 1 + j
                rec = acc[side]
                rec["week"].append(wk[tau])
                rec["anchor"].append(a)
                rec["tau"].append(tau)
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
    for side, rec in acc.items():
        out[(side, k)] = dict(week=np.array(rec["week"], dtype=np.int64), fav=np.array(rec["fav"], dtype=float).reshape(len(hs), -1),
                              cost=np.array(rec["cost"], dtype=float).reshape(len(hs), -1),
                              anchor=np.array(rec["anchor"], dtype=np.int64), tau=np.array(rec["tau"], dtype=np.int64))
    return out


def subset(events: dict, mask_fn) -> dict:
    """The events for which mask_fn(event dict) is True, in the t584 shape (week, fav, cost)."""
    out = {}
    for key, e in events.items():
        m = mask_fn(e)
        out[key] = dict(week=e["week"][m], fav=e["fav"][:, m], cost=e["cost"][:, m])
    return out


def shared_mask(e) -> np.ndarray:
    """Reading S: every horizon's forward window inside the session."""
    return ~np.isnan(e["fav"]).any(axis=0)


# --- variance ratios inside a label ---------------------------------------------------------------------------------------

def label_blocks(grid: dict, lab: np.ndarray):
    """Tape-session ids and blocks (a block = a run of one label inside one tape session)."""
    n = lab.size
    ss = np.zeros(n, dtype=bool)
    ss[grid["bounds"][:, 0]] = True
    sess = np.cumsum(ss)
    ch = np.ones(n, dtype=bool)
    ch[1:] = lab[1:] != lab[:-1]
    return sess, np.cumsum(ch | ss)


def vr_tables(grid: dict, pip: float, utc_min: np.ndarray, lab: np.ndarray, nlab: int, uw: np.ndarray, horizons=VR_HS):
    """Per label: a (weeks, 2 * len(horizons)) table of [sums of squared returns..., counts...] of the returns over (p, p + h]
    lying wholly inside one block of the label, p + 1 on the 15-minute UTC lattice; weeks by the stored clock (t584.week_ids)."""
    mid = grid["mid"] / pip
    n = mid.size
    wk = t584.week_ids(grid["epoch"])
    sess, block = label_blocks(grid, lab)
    out = np.zeros((nlab, uw.size, 2 * len(horizons)))
    on = ((utc_min + 1) % VR_STRIDE) == 0
    for j, h in enumerate(horizons):
        if n <= h + 1:
            continue
        p = np.flatnonzero(on[:n - h])
        q = p + h
        p1 = p + 1
        ok = (sess[p] == sess[p1]) & (block[p1] == block[q]) & (lab[p1] >= 0)
        p, q, p1 = p[ok], q[ok], p1[ok]
        r = mid[q] - mid[p]
        L = lab[p1]
        wi = np.searchsorted(uw, wk[p1])
        key = L * uw.size + wi
        out[:, :, j] += np.bincount(key, weights=r * r, minlength=nlab * uw.size).reshape(nlab, uw.size)
        out[:, :, len(horizons) + j] += np.bincount(key, minlength=nlab * uw.size).reshape(nlab, uw.size)
    return out


def vr_ratios(tot: np.ndarray, horizons=VR_HS) -> np.ndarray:
    """tot (B, 2H) -> (B, H - 1): Var(r_h[j]) / ((h[j] / h[j - 1]) Var(r_h[j - 1])); NaN where a horizon has no return."""
    nh = len(horizons)
    with np.errstate(divide="ignore", invalid="ignore"):
        var = np.where(tot[:, nh:] > 0, tot[:, :nh] / np.maximum(tot[:, nh:], 1.0), np.nan)
        return np.stack([var[:, j] / ((horizons[j] / horizons[j - 1]) * var[:, j - 1]) for j in range(1, nh)], axis=1)


def vr_summary(table: np.ndarray, reps: int, seed: int) -> dict:
    pt = vr_ratios(table.sum(axis=0, keepdims=True))[0]
    bt = vr_ratios(t584.boot_totals(table, reps, seed))
    out = {}
    for j, key in enumerate(("60|15", "240|60")):
        if not np.isfinite(pt[j]):
            out[key] = None
            continue
        b = bt[:, j][np.isfinite(bt[:, j])]
        lo, hi = (np.percentile(b, [2.5, 97.5]) if b.size else (np.nan, np.nan))
        out[key] = [float(pt[j]), float(lo), float(hi)]
    out["totals"] = [float(x) for x in table.sum(axis=0)]
    return out


# --- the primary statistic of one label ---------------------------------------------------------------------------------------

def stat_from_table(tab: np.ndarray, reps: int, seed: int) -> dict:
    """Net, its bootstrap bounds and the side counts of a (weeks, 6) table [fav_b, cost_b, n_b, fav_s, cost_s, n_s]."""
    nb, ns = float(tab[:, 2].sum()), float(tab[:, 5].sum())
    out = {"n_buy": int(nb), "n_sell": int(ns), "net": None, "lo": None, "hi": None}
    if nb < t584.MIN_EVENTS or ns < t584.MIN_EVENTS:
        return out
    net0, _f = t584.net_stat(tab.sum(axis=0, keepdims=True))
    nets, _fb = t584.net_stat(t584.boot_totals(tab, reps, seed))
    lo, hi = np.percentile(nets, [2.5, 97.5])
    out.update(net=float(net0[0]), lo=float(lo), hi=float(hi))
    return out


def planted_power(tab: np.ndarray, spread: float, levels=POWER_LEVELS, draws: int = POWER_DRAWS, reps: int = POWER_REPS, seed: int = 644) -> list:
    """The planted positive control: the table shifted so that its true net per event is L spreads, pseudo-tapes drawn by
    resampling its weeks, the full statistic (point and its own bootstrap) on each; [(L, share of draws with lower bound > 0)]."""
    out = []
    nb, ns = tab[:, 2], tab[:, 5]
    if nb.sum() < t584.MIN_EVENTS or ns.sum() < t584.MIN_EVENTS:
        return out
    net0 = float(t584.net_stat(tab.sum(axis=0, keepdims=True))[0][0])
    w = tab.shape[0]
    for li, lev in enumerate(levels):
        c = lev * spread - net0
        t2 = tab.copy()
        t2[:, 0] += c * nb
        t2[:, 3] += c * ns
        rng = np.random.default_rng(seed + 1000 * li)
        hit = 0
        for d in range(draws):
            pseudo = t2[rng.integers(0, w, size=w)]
            if pseudo[:, 2].sum() < t584.MIN_EVENTS or pseudo[:, 5].sum() < t584.MIN_EVENTS:
                continue
            nets, _f = t584.net_stat(t584.boot_totals(pseudo, reps, seed + 7 * d + 1000 * li + 1))
            if np.percentile(nets, 2.5) > 0.0:
                hit += 1
        out.append([float(lev), hit / draws])
    return out


def power80(curve: list):
    """(the first level whose detection share is at least 0.8, the level below it) or (None, last level)."""
    pos = [c for c in curve if c[0] > 0]
    for i, (lev, rate) in enumerate(pos):
        if rate >= 0.8:
            return lev, (pos[i - 1][0] if i > 0 else 0.0)
    return None, (pos[-1][0] if pos else None)


def verdict(r: dict) -> str:
    if r.get("net") is None:
        return "МАЛО СОБЫТИЙ"
    if r["lo"] > 0.0:
        return "ДА"
    p80 = r.get("p80")
    if r["hi"] < 0.0 or (p80 is not None and p80 <= NO_CUT_SPREADS):
        return "НЕТ"
    return "НЕ РАЗЛИЧИМО"


def label_stats(ev: dict, uwe: np.ndarray, spread: float, reps: int, seed: int, power: bool = True, extras: bool = True) -> dict:
    """All numbers of the events whose anchor lies in a label (ev: tagged events already restricted to the label)."""
    evS = subset(ev, shared_mask)
    prim, tab = t584.primary_stat(evS, uwe, reps, seed)
    r = dict(n_buy=prim["n_buy"], n_sell=prim["n_sell"], net=prim["net"], fav=prim["fav"], lo=prim["lo"], hi=prim["hi"],
             net_buy=prim["net_buy"], net_sell=prim["net_sell"], top4=prim["top4_share"], spread=float(spread))
    nb_, ns_ = max(tab[:, 2].sum(), 1.0), max(tab[:, 5].sum(), 1.0)
    r["cost"] = float(0.5 * (tab[:, 1].sum() / nb_ + tab[:, 4].sum() / ns_))
    r["mde"] = (t584.POWER80 * 0.5 * (prim["hi"] - prim["lo"]) / max(spread, 1e-9)) if prim["lo"] is not None else None
    # the same events charged the label's MEAN spread at entry and at exit (half + half = one spread per event) instead of the
    # spreads of the actual entry and exit minutes (which, for an event found hours after its anchor, lie in another session)
    tab_ss = tab.copy()
    tab_ss[:, 1] = spread * tab[:, 2]
    tab_ss[:, 4] = spread * tab[:, 5]
    ss_ = stat_from_table(tab_ss, reps, seed)
    r["net_ss"], r["lo_ss"], r["hi_ss"] = ss_["net"], ss_["lo"], ss_["hi"]
    if extras and prim["net"] is not None:
        pp, _t = t584.primary_stat(subset(ev, lambda e: np.ones(e["week"].size, dtype=bool)), uwe, reps, seed)
        r["P"] = dict(net=pp["net"], lo=pp["lo"], hi=pp["hi"])
        r["D"] = t584.leave_best_week_out(tab, uwe, reps, seed + 1)
        half = uwe.size // 2
        r["half_a"] = stat_from_table(tab[:half], reps, seed + 2)
        r["half_b"] = stat_from_table(tab[half:], reps, seed + 3)
    if power and prim["net"] is not None:
        curve = planted_power(tab, spread, seed=seed + 11)
        r["power"] = curve
        r["p80"], r["p80_below"] = power80(curve)
    r["verdict"] = verdict(r)
    return r


# --- one cell ---------------------------------------------------------------------------------------------------------------------

def cell_from_grid(grid: dict, steps: dict | None, pip: float, seed: int = 644, reps: int = t584.BOOT, power: bool = True, extras: bool = True) -> dict:
    """VR and (when steps are given) the primary statistic per label of every partition."""
    utc = utc_minutes(grid["epoch"])
    hours = (utc % 1440) // 60
    wk = t584.week_ids(grid["epoch"])
    uw = np.unique(wk)
    spr_pips = grid["spr"] / pip
    out: dict = dict(n_minutes=int(grid["mid"].size), n_sessions=int(len(grid["bounds"])), n_weeks=int(uw.size),
                     mean_spread_pips=float(np.mean(spr_pips)), bad_quotes=int(grid.get("bad_quotes", 0)))
    summer = us_summer(utc)
    prof = {}
    for nm, m in (("us_summer", summer), ("us_winter", ~summer)):
        prof[nm] = [float(np.mean(spr_pips[m & (hours == h)])) if np.any(m & (hours == h)) else None for h in range(24)]
    out["spread_by_utc_hour"] = prof
    ev = find_events_tagged(grid, steps, pip) if steps is not None else None
    if ev is not None:
        uwe = np.unique(np.concatenate([e["week"] for e in ev.values()] + [uw]))
        out["steps"] = dict(steps)
    out["parts"] = {}
    for pi, (pname, spec) in enumerate(PARTITIONS.items()):
        lab = hour_labels(hours, spec)
        vt = vr_tables(grid, pip, utc, lab, len(spec), uw)
        res = {}
        for li, (lname, _h0, _h1) in enumerate(spec):
            sd = seed + 100 * pi + 10 * li
            m = lab == li
            r = {"vr": vr_summary(vt[li], reps, sd), "minutes": int(m.sum()),
                 "spread": float(np.mean(spr_pips[m])) if np.any(m) else None}
            if ev is not None and np.any(m):
                in_l = lambda e, li=li: lab[e["anchor"]] == li
                evl = {key: dict(e, **{"keep": in_l(e)}) for key, e in ev.items()}
                evl = {key: dict(week=e["week"][e["keep"]], fav=e["fav"][:, e["keep"]], cost=e["cost"][:, e["keep"]],
                                 anchor=e["anchor"][e["keep"]], tau=e["tau"][e["keep"]]) for key, e in evl.items()}
                do_pow = power and pname in ("s", "all")
                r["ev"] = label_stats(evl, uwe, r["spread"], reps, sd + 1, power=do_pow, extras=extras and pname in ("s", "all"))
                if pname == "s":
                    evt = {key: dict(week=e["week"][lab[e["tau"]] == li], fav=e["fav"][:, lab[e["tau"]] == li], cost=e["cost"][:, lab[e["tau"]] == li])
                           for key, e in ev.items()}
                    pt, tt = t584.primary_stat(subset(evt, shared_mask), uwe, reps, sd + 5)
                    r["ev_by_event_hour"] = dict(n_buy=pt["n_buy"], n_sell=pt["n_sell"], net=pt["net"], fav=pt["fav"], lo=pt["lo"], hi=pt["hi"],
                                                 cost=float(0.5 * (tt[:, 1].sum() / max(tt[:, 2].sum(), 1.0) + tt[:, 4].sum() / max(tt[:, 5].sum(), 1.0))))
            res[lname] = r
        out["parts"][pname] = res
    return out


def cell_path(leg: str, era: str) -> str:
    return os.path.join(CELLS, "%s_%s.json" % (leg, era))


def run_cell(leg: str, era: str, vr_only: bool = False, write: bool = True) -> dict:
    t0 = time.time()
    steps = None if vr_only else t584.champion_steps(leg)
    grid = t584.build_grid(leg, era)
    st = cell_from_grid(grid, steps, t584.pip_size(leg))
    files = t584.era_files(leg, era)
    st.update(leg=leg, era=era, vr_only=vr_only, seconds=round(time.time() - t0, 1), n_files=len(files),
              tape=os.path.basename(files[0]) if era == "ours" else "%s..%s" % (os.path.basename(files[0])[:28], os.path.basename(files[-1])[:28]))
    if write:
        os.makedirs(CELLS, exist_ok=True)
        with io.open(cell_path(leg, era), "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
    return st


def load_cells() -> dict:
    out = {}
    for leg in LEGS7 + LEGS_Q1_EXTRA:
        for era in ERAS:
            p = cell_path(leg, era)
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(leg, era)] = json.load(f)
    return out


# --- the end-to-end synthetic control -------------------------------------------------------------------------------------------

def synth_session_grid(rng, weeks: int, sigma_min: float, spread: float, sigma_x: float, half_life: float = 30.0, start: str = "2013-01-07") -> dict:
    """A random walk in pips plus an AR(1) component of stationary std sigma_x that is switched on ONLY in the asia UTC hours
    (a one-hour linear ramp up over 21-22 UTC and down over 06-07 UTC); weekly sessions Monday 00:00 .. Friday 23:59 on the server
    clock from `start` (a Monday), pip 0.0001."""
    from scipy.signal import lfilter
    sess_len = 7200
    n = weeks * sess_len
    base = int(np.datetime64(start + "T00:00", "m").astype("int64"))
    epoch = np.concatenate([np.arange(base + i * t584.WEEK_MIN, base + i * t584.WEEK_MIN + sess_len, dtype=np.int64) for i in range(weeks)])
    walk = np.cumsum(rng.normal(0.0, sigma_min, n))
    price = walk
    if sigma_x > 0:
        phi = 0.5 ** (1.0 / half_life)
        x, _zf = lfilter([1.0], [1.0, -phi], rng.normal(0.0, sigma_x * math.sqrt(1.0 - phi * phi), n), zi=[phi * rng.normal(0.0, sigma_x)])
        um = (utc_minutes(epoch) % 1440).astype(float)
        mask = np.where((um >= 22 * 60) | (um < 6 * 60), 1.0, 0.0)
        mask = np.where((um >= 21 * 60) & (um < 22 * 60), (um - 21 * 60) / 60.0, mask)
        mask = np.where((um >= 6 * 60) & (um < 7 * 60), 1.0 - (um - 6 * 60) / 60.0, mask)
        price = walk + mask * x
    bounds = np.array([(i * sess_len, (i + 1) * sess_len) for i in range(weeks)], dtype=np.int64)
    return dict(mid=1.1 + price * 0.0001, spr=np.full(n, spread * 0.0001), epoch=epoch, bounds=bounds)


def e2e_control(sigma_x: float, draws: int, weeks: int, seed: int = 6440, step: float = 10.0, spread: float = 0.8, sigma_min: float = 0.75) -> dict:
    """Per session of the 's' partition: share of draws flagged ДА and mean measured net in spreads."""
    out = dict(sigma_x=sigma_x, draws=draws, weeks=weeks)
    acc = {rd: ({n: 0 for n, _a, _b in PARTITIONS["s"]}, {n: [] for n, _a, _b in PARTITIONS["s"]}) for rd in ("ev", "ev_by_event_hour")}
    for d in range(draws):
        g = synth_session_grid(np.random.default_rng(seed + d), weeks, sigma_min, spread, sigma_x)
        c = cell_from_grid(g, {"buy": step, "sell": step}, 0.0001, seed=seed + d, reps=300, power=False, extras=False)
        for n, r in c["parts"]["s"].items():
            for rd, (hits, nets) in acc.items():
                e = r.get(rd) or {}
                if e.get("net") is not None:
                    nets[n].append(e["net"] / spread)
                    hits[n] += 1 if e["lo"] > 0 else 0
    for rd, (hits, nets) in acc.items():
        sfx = "" if rd == "ev" else "_event"
        out["rate" + sfx] = {n: hits[n] / draws for n in hits}
        out["net_spreads" + sfx] = {n: (float(np.mean(v)) if v else None) for n, v in nets.items()}
    return out


# --- report -------------------------------------------------------------------------------------------------------------------------

def _f(x, fmt="%.3f"):
    return (fmt % x) if x is not None else "-"


def pooled_vr(cells: dict, leg: str, part: str, label: str, key_idx: int = 0):
    """VR(60|15) (key_idx 0) or VR(240|60) (1) of a leg pooled over the eras: totals of the eras added."""
    tots = [np.array(c["parts"][part][label]["vr"]["totals"]) for (lg, _e), c in cells.items() if lg == leg]
    if not tots:
        return None
    v = vr_ratios(np.sum(tots, axis=0)[None, :])[0][key_idx]
    return float(v) if np.isfinite(v) else None


def passes(cells: dict, legs=LEGS7, labels=MAIN5, reading: str = "ev") -> list:
    """(leg, era, session) with net > 0 and lower bound > 0; reading 'ev' (by the anchor hour) or 'ev_by_event_hour'."""
    out = []
    for leg in legs:
        for era in ERAS:
            c = cells.get((leg, era))
            if not c or c.get("vr_only"):
                continue
            for s in labels:
                e = c["parts"]["s"][s].get(reading) or {}
                if e.get("net") is not None and e["net"] > 0 and e["lo"] > 0:
                    out.append((leg, era, s))
    return out


def replicated(pass_list: list) -> list:
    """(leg, session, eras) passing on at least 2 of 3 eras."""
    by = {}
    for leg, era, s in pass_list:
        by.setdefault((leg, s), []).append(era)
    return sorted((k[0], k[1], v) for k, v in by.items() if len(v) >= 2)


def score(cells: dict) -> dict:
    """The predictions Q1-Q4 of docs/tasks.yaml T-644 predict_1103 scored on the cells."""
    sc = {}
    # Q1: VR(60|15) lower in 22-06 UTC than in 07-16 UTC, pooled over eras, at least 7 of 9 legs
    rows = []
    for leg in LEGS7 + LEGS_Q1_EXTRA:
        a, d = pooled_vr(cells, leg, "q1", "asia"), pooled_vr(cells, leg, "q1", "day")
        if a is not None and d is not None:
            n_er = sum(1 for era in ERAS if (leg, era) in cells and cells[(leg, era)]["parts"]["q1"]["asia"]["vr"]["60|15"] and cells[(leg, era)]["parts"]["q1"]["day"]["vr"]["60|15"]
                       and cells[(leg, era)]["parts"]["q1"]["asia"]["vr"]["60|15"][0] < cells[(leg, era)]["parts"]["q1"]["day"]["vr"]["60|15"][0])
            rows.append((leg, a, d, a < d, n_er))
    nine = [r for r in rows if r[0] in t584.LEGS9]
    seven = [r for r in rows if r[0] in LEGS7]
    sc["q1"] = dict(rows=rows, nine=(sum(r[3] for r in nine), len(nine)), seven=(sum(r[3] for r in seven), len(seven)),
                    hit=(sum(r[3] for r in nine) >= 7) if len(nine) == 9 else None)
    # Q2: anchors in 22-06 UTC: net not distinguishable from zero on most cells; spreads wider in the same hours
    a_cells, wider = [], 0
    for leg in LEGS7:
        for era in ERAS:
            c = cells.get((leg, era))
            if not c or c.get("vr_only"):
                continue
            e = c["parts"]["s"]["asia"].get("ev") or {}
            if e.get("net") is None:
                continue
            a_cells.append((leg, era, e["lo"] <= 0, e["verdict"]))
            day_spr = [c["parts"]["s"][s]["spread"] for s in ("london", "ny")]
            if c["parts"]["s"]["asia"]["spread"] > max(day_spr):
                wider += 1
    n_nd = sum(1 for x in a_cells if x[2])
    sc["q2"] = dict(n=len(a_cells), not_pos=n_nd, verdicts={v: sum(1 for x in a_cells if x[3] == v) for v in ("ДА", "НЕТ", "НЕ РАЗЛИЧИМО")},
                    wider=wider, hit=(n_nd > len(a_cells) / 2) if a_cells else None)
    # Q3: the rollover is the most reverting AND the most expensive AND drops out net (brief's 21-22 and Q3's 21-23)
    q3 = {}
    for nm, part, lab, rivals in (("21-22", "s", "rollover", ("asia", "london", "ny", "late")), ("21-23", "q3", "roll2", ("london", "ny", "late"))):
        n = rev = exp_ = out_ = allx = 0
        for leg in LEGS7:
            for era in ERAS:
                c = cells.get((leg, era))
                if not c or c.get("vr_only"):
                    continue
                r = c["parts"][part][lab]
                v = r["vr"]["60|15"]
                rv = [c["parts"]["s"][s]["vr"]["60|15"] for s in rivals]
                if v is None or any(x is None for x in rv):
                    continue
                n += 1
                a1 = v[0] < min(x[0] for x in rv)
                a2 = r["spread"] > max(c["parts"]["s"][s]["spread"] for s in rivals)
                e = r.get("ev") or {}
                a3 = e.get("net") is None or e["lo"] <= 0
                rev += a1
                exp_ += a2
                out_ += a3
                allx += a1 and a2 and a3
        q3[nm] = dict(n=n, most_reverting=rev, most_expensive=exp_, drops_out=out_, all_three=allx, hit=(allx > n / 2) if n else None)
    sc["q3"] = q3
    # Q4: if any session survives, it is the same on fewer than 2 of 3 eras per leg
    pl = passes(cells)
    rep = replicated(pl)
    sc["q4"] = dict(passes=pl, replicated=rep, hit=(len(rep) == 0) if pl else None)
    return sc


def render(cells: dict, controls: list | None, stamp: str, t584_cells: dict | None = None) -> str:
    L = []
    w = L.append
    live = {k: c for k, c in cells.items() if k[0] in LEGS7 and not c.get("vr_only")}
    bq = sum(int(c.get("bad_quotes", 0)) for c in cells.values())
    tapes = sorted({c.get("tape", "?") for (lg, e), c in live.items() if e == "ours"})
    w("ПРОИСХОЖДЕНИЕ: минутные середины и спреды из тиков (t584.build_grid): Dukascopy D:\\Nevod_tick_cache_duka_hist месячные файлы (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01), лента Робо D:\\Nevod_tick_cache (ours 2022-06-01..2026-07-15: %s); часы лент серверные (EET +2 зимой, EEST +3 летом по европейскому правилу; перевод в UTC t587.server_to_utc, проверено на EURUSD по началу недели и пику спреда ролловера); сетки и движка нет; клеток %d (живые ноги) + %d только VR; отброшено нулевых котировок %d; дата %s" % (
        ", ".join(tapes), len(live), len(cells) - len(live), bq, stamp))
    w("T-644: ВОЗВРАТ ЦЕНЫ НА СТУПЕНЯХ СЕТКИ ПО СЕССИЯМ СУТОК (scripts/t644_session_reversion.py)")
    w("")
    w("ПРАВИЛО ДО СЧЁТА. Мера T-584 (k = 3 собственные ступени чемпиона против позиции от якоря, якорь каждые 60 минут от начала сессии ленты; благоприятный ход за 4 часа после события; издержки полспреда на входе и полспреда на выходе ИЗ ТОЙ ЖЕ ЛЕНТЫ в минуты входа и выхода; чтение S; блочный бутстреп по неделям, 1000 повторов), разрезанная по часу UTC ЯКОРЯ (момент открытия корзины). Разрез зафиксирован до счёта: asia 22-06, prelondon 06-07 (час, пропущенный в постановке: печатается, в пятёрку не входит), london 07-12, ny 12-16, late 16-21, rollover 21-22 UTC. VR(60|15) и VR(240|60) - по доходностям (p, p+h], целиком лежащим внутри одного блока сессии, решётка по часам UTC; VR(240|60) у часовой сессии не существует.")
    w("ВЕРДИКТ КЛЕТКИ: ДА - нижняя граница 95%% выше нуля; НЕТ - верхняя граница ниже нуля или 80%% мощности заложенного контроля достигаются при чистом выигрыше не выше %.1f спреда; НЕ РАЗЛИЧИМО - иначе; МАЛО СОБЫТИЙ - меньше %d событий на стороне. МДЭ = %.2f x полуширина интервала в средних спредах минут этой сессии. Заложенный контроль (долг T-591): таблица недель клетки сдвинута так, что истинный чистый ход на событие ровно L спредов (L = %s), %d псевдолент перевыборкой недель, на каждой полная статистика со своим бутстрепом (%d повторов); P80 - первый уровень с долей обнаружения не ниже 0.8." % (
        NO_CUT_SPREADS, t584.MIN_EVENTS, t584.POWER80, ", ".join("%g" % x for x in POWER_LEVELS), POWER_DRAWS, POWER_REPS))
    w("НОГИ: 7 живых (AUDCAD EURCAD EURUSD GBPCAD NZDCHF NZDUSD USDJPY); T-584 уже мерил 6 из них по всем часам вместе (EURUSD у T-584 не было; GBPCHF GBPNZD USDCAD T-584 мерил, здесь они только для Q1, которое названо на 9 ногах).")
    w("")
    # parity
    if t584_cells:
        w("0. ПРОВЕРКА ПРОВОДКИ: метка all (все часы) против клетки T-584 (logs/t584_cells; та же мера, те же шаги)")
        bad = 0
        n = 0
        for (leg, era), c in sorted(live.items()):
            old = t584_cells.get((leg, era))
            if not old:
                continue
            e = c["parts"]["all"]["all"].get("ev") or {}
            po = old["primary"]
            same = (e.get("n_buy") == po["n_buy"] and e.get("n_sell") == po["n_sell"] and e.get("net") is not None and po["net"] is not None and abs(e["net"] - po["net"]) < 1e-9)
            n += 1
            bad += 0 if same else 1
            w("   %-7s %-5s T-584 чистый %8s (%d/%d)  здесь %8s (%d/%d)  %s" % (leg, era, _f(po["net"]), po["n_buy"], po["n_sell"], _f(e.get("net")), e.get("n_buy", 0), e.get("n_sell", 0), "совпало" if same else "РАСХОЖДЕНИЕ"))
        w("   совпало %d из %d (число событий и чистый ход до 1e-9; границы бутстрепа отличаются, потому что набор недель здесь только из событий k = 3)" % (n - bad, n))
        w("")
    w("1. ТАБЛИЦА СЕССИЙ (пункты; чистый = благоприятный ход минус издержки минут входа и выхода; граница 95%; спред - средний по минутам сессии; МДЭ и P80 в спредах сессии;")
    w("   'чист_сс' - те же события при спреде сессии на входе и выходе; правый блок 'по часу СОБЫТИЯ' - события, у которых третья ступень пройдена в этой сессии, вход платит спред этой сессии)")
    w("   %-7s %-5s %-9s %5s %5s %6s %-21s %-21s %7s %8s %-17s %6s %5s %-13s %8s | %5s %8s %-17s" % ("нога", "эра", "сессия", "соб_в", "соб_п", "спред", "VR(60|15)", "VR(240|60)", "ход", "чистый", "граница 95%", "МДЭ", "P80", "вердикт", "чист_сс", "соб_в", "чистый", "граница 95%"))
    for leg in LEGS7:
        for era in ERAS:
            c = live.get((leg, era))
            if not c:
                continue
            for s, _a, _b in PARTITIONS["s"]:
                r = c["parts"]["s"][s]
                e = r.get("ev") or {}
                v1, v2 = r["vr"]["60|15"], r["vr"]["240|60"]
                fv = lambda v: ("%.3f (%.2f..%.2f)" % tuple(v)) if v else "-"
                t = r.get("ev_by_event_hour") or {}
                w("   %-7s %-5s %-9s %5d %5d %6.2f %-21s %-21s %7s %8s %-17s %6s %5s %-13s %8s | %5d %8s %-17s" % (
                    leg, era, s, e.get("n_buy", 0), e.get("n_sell", 0), r["spread"] or 0.0, fv(v1), fv(v2), _f(e.get("fav"), "%.2f"), _f(e.get("net"), "%.3f"),
                    ("%.2f..%.2f" % (e["lo"], e["hi"])) if e.get("lo") is not None else "-", _f(e.get("mde"), "%.2f"), _f(e.get("p80"), "%g"), e.get("verdict", "-"),
                    _f(e.get("net_ss"), "%.3f"), t.get("n_buy", 0), _f(t.get("net"), "%.3f"), ("%.2f..%.2f" % (t["lo"], t["hi"])) if t.get("lo") is not None else "-"))
    w("")
    pl = passes(cells)
    w("2. СЧЁТ ПО СЕССИЯМ (живые ноги x 3 эпохи; ДА = чистый > 0 и нижняя граница > 0)")
    for s in MAIN5 + ("prelondon",):
        vs = [((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("verdict")) for leg in LEGS7 for era in ERAS if (leg, era) in live]
        nets = [((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("net")) for leg in LEGS7 for era in ERAS if (leg, era) in live]
        nets = [x for x in nets if x is not None]
        mdes = [((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("mde")) for leg in LEGS7 for era in ERAS if (leg, era) in live]
        mdes = [x for x in mdes if x is not None]
        p80s = [((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("p80")) for leg in LEGS7 for era in ERAS if (leg, era) in live]
        w("   %-9s клеток %2d: ДА %d, НЕТ %d, НЕ РАЗЛИЧИМО %d, МАЛО СОБЫТИЙ %d; чистый > 0 точечно %d; медиана чистого %s пункта; медиана МДЭ %s спреда; P80 не найден (выше 50 спредов) в %d" % (
            s, len(vs), vs.count("ДА"), vs.count("НЕТ"), vs.count("НЕ РАЗЛИЧИМО"), vs.count("МАЛО СОБЫТИЙ"), sum(1 for x in nets if x > 0),
            _f(float(np.median(nets)) if nets else None, "%.2f"), _f(float(np.median(mdes)) if mdes else None, "%.2f"), sum(1 for x in p80s if x is None)))
    n_tests = sum(1 for leg in LEGS7 for era in ERAS for s in MAIN5 if (leg, era) in live and (live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("net") is not None)
    null_rates = [c[0][1] for leg in LEGS7 for era in ERAS for s in MAIN5 if (leg, era) in live for c in [((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("power") or [[0, None]])] if c[0][1] is not None]
    fa = float(np.mean(null_rates)) if null_rates else 0.025
    w("   всего ДА в пятёрке сессий: %d из %d проверок; при нуле везде ожидается %.1f ложных по номиналу (2.5%% одностороннего края) и %.1f по ИЗМЕРЕННОЙ доле ложных тревог прибора %.3f (раздел 3, L = 0)" % (len(pl), n_tests, 0.025 * n_tests, fa * n_tests, fa))
    for leg, era, s in pl:
        e = live[(leg, era)]["parts"]["s"][s]["ev"]
        ha, hb, D, P = e.get("half_a") or {}, e.get("half_b") or {}, e.get("D") or {}, e.get("P") or {}
        w("      ДА: %-7s %-5s %-9s чистый %.3f (%.2f..%.2f); buy %s sell %s; 4 лучшие недели %s%%; P %s (ниж %s); D без недели %s: %s (ниж %s); половины A %s (ниж %s) / B %s (ниж %s)" % (
            leg, era, s, e["net"], e["lo"], e["hi"], _f(e.get("net_buy"), "%.2f"), _f(e.get("net_sell"), "%.2f"), _f(e["top4"] * 100 if e.get("top4") is not None else None, "%.0f"),
            _f(P.get("net"), "%.2f"), _f(P.get("lo"), "%.2f"), t584.week_date(D["week"]) if D.get("week") is not None else "-", _f(D.get("net"), "%.2f"), _f(D.get("lo"), "%.2f"),
            _f(ha.get("net"), "%.2f"), _f(ha.get("lo"), "%.2f"), _f(hb.get("net"), "%.2f"), _f(hb.get("lo"), "%.2f")))
    rep = replicated(pl)
    w("   ПЛАНКА ШАГА 2 (одна нога, одна сессия, 2 эпохи из 3), чтение по часу ЯКОРЯ: %s" % ("; ".join("%s %s (%s)" % (a, b, ",".join(c)) for a, b, c in rep) if rep else "НИКТО"))
    plt = passes(cells, reading="ev_by_event_hour")
    rept = replicated(plt)
    w("   чтение по часу СОБЫТИЯ: ДА %d (%s); планка 2 из 3: %s" % (len(plt), ", ".join("%s %s %s" % x for x in plt) or "никто", "; ".join("%s %s (%s)" % (a, b, ",".join(c)) for a, b, c in rept) if rept else "НИКТО"))
    pss = [(leg, era, s) for leg in LEGS7 for era in ERAS for s in MAIN5 if (leg, era) in live and (live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("lo_ss") is not None
           and live[(leg, era)]["parts"]["s"][s]["ev"]["lo_ss"] > 0 and live[(leg, era)]["parts"]["s"][s]["ev"]["net_ss"] > 0]
    w("   чтение по часу якоря при спреде сессии (чист_сс): ДА %d (%s); планка 2 из 3: %s" % (len(pss), ", ".join("%s %s %s" % x for x in pss) or "никто", "; ".join("%s %s (%s)" % (a, b, ",".join(c)) for a, b, c in replicated(pss)) or "НИКТО"))
    n_pairs = len(LEGS7) * len(MAIN5)
    w("   при нуле вероятность случайного повтора в 2 из 3 эпох у одной пары (нога, сессия) около 3 x p^2: при p = 0.025 на %d парах ожидается %.2f, при измеренной p = %.3f - %.2f (на одно чтение; чтений три)" % (n_pairs, n_pairs * 3 * 0.025 ** 2, fa, n_pairs * 3 * fa ** 2))
    # both directions / readings
    rP = sum(1 for leg in LEGS7 for era in ERAS for s in MAIN5 if (leg, era) in live and ((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("P") or {}).get("lo") is not None
             and live[(leg, era)]["parts"]["s"][s]["ev"]["P"]["lo"] > 0)
    rT = sum(1 for leg in LEGS7 for era in ERAS for s in MAIN5 if (leg, era) in live and (live[(leg, era)]["parts"]["s"][s].get("ev_by_event_hour") or {}).get("lo") is not None
             and live[(leg, era)]["parts"]["s"][s]["ev_by_event_hour"]["lo"] > 0)
    both = sum(1 for leg, era, s in pl if ((live[(leg, era)]["parts"]["s"][s]["ev"].get("half_a") or {}).get("net") or -1) > 0 and ((live[(leg, era)]["parts"]["s"][s]["ev"].get("half_b") or {}).get("net") or -1) > 0)
    w("   другие чтения той же пятёрки: P (нужно только окно 4 часа) ДА в %d; по часу СОБЫТИЯ (а не якоря) ДА в %d; из %d ДА чистый > 0 на ОБЕИХ половинах эпохи (обе стороны разреза) в %d" % (rP, rT, len(pl), both))
    w("")
    w("3. ЗАЛОЖЕННЫЙ КОНТРОЛЬ: доля обнаружения по уровням (медиана по клеткам каждой сессии; L = 0 - ложные тревоги)")
    w("   %-9s %s" % ("сессия", "  ".join("L=%-4g" % x for x in POWER_LEVELS)))
    for s in MAIN5 + ("prelondon",):
        curves = [(live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("power") for leg in LEGS7 for era in ERAS if (leg, era) in live]
        curves = [c for c in curves if c]
        if not curves:
            continue
        med = [float(np.median([c[i][1] for c in curves])) for i in range(len(POWER_LEVELS))]
        w("   %-9s %s" % (s, "  ".join("%-6.2f" % x for x in med)))
    allc = [(c["parts"]["all"]["all"].get("ev") or {}).get("power") for c in live.values()]
    allc = [c for c in allc if c]
    if allc:
        w("   %-9s %s   (все часы, клетка T-584)" % ("all", "  ".join("%-6.2f" % float(np.median([c[i][1] for c in allc])) for i in range(len(POWER_LEVELS)))))
    nulls = [c[0][1] for leg in LEGS7 for era in ERAS for s in MAIN5 if (leg, era) in live for c in [((live[(leg, era)]["parts"]["s"][s].get("ev") or {}).get("power") or [[0, None]])] if c[0][1] is not None]
    if nulls:
        w("   ложные тревоги при L = 0: среднее %.3f по %d клеткам (ожидается около 0.025)" % (float(np.mean(nulls)), len(nulls)))
    w("")
    w("4. СКВОЗНОЙ КОНТРОЛЬ НА СИНТЕТИКЕ (случайное блуждание + возвратная компонента ТОЛЬКО в часы asia; шаг 10, спред 0.8 пункта; доля прогонов с ДА / средний чистый в спредах, по сессиям)")
    if controls:
        for cr in sorted(controls, key=lambda r: r["sigma_x"]):
            for sfx, nm in (("", "по часу якоря"), ("_event", "по часу события")):
                if "rate" + sfx not in cr:
                    continue
                w("   sigma_x %.1f (%d прогонов по %d недель), %s: %s" % (cr["sigma_x"], cr["draws"], cr["weeks"], nm, "; ".join("%s %.2f / %s" % (s, cr["rate" + sfx][s], _f(cr["net_spreads" + sfx][s], "%+.2f")) for s, _a, _b in PARTITIONS["s"])))
    else:
        w("   не прогонялся (--controls)")
    w("")
    w("5. СПРЕД ПО ЧАСУ UTC (пункты, медиана по живым ногам; лето / зима США: ролловер NY 17:00 = 21 UTC летом, 22 UTC зимой)")
    for era in ERAS:
        for half in ("us_summer", "us_winter"):
            prof = [c["spread_by_utc_hour"][half] for (leg, e), c in live.items() if e == era]
            if not prof:
                continue
            med = [float(np.median([p[h] for p in prof if p[h] is not None])) if any(p[h] is not None for p in prof) else None for h in range(24)]
            w("   %-5s %-9s %s" % (era, half, " ".join("%02d:%s" % (h, _f(med[h], "%.2f")) for h in (19, 20, 21, 22, 23, 0, 1, 2, 6, 7, 12, 16))))
    w("")
    sc = score(cells)
    w("6. ПРЕДСКАЗАНИЯ predict_1103 (записаны 03.11 около 05:55 ДО чисел; формулировки не менялись)")
    q1 = sc["q1"]
    w("   (Q1) p=0.60 VR(60|15) в 22-06 UTC ниже, чем в 07-16 UTC, не менее чем у 7 ног из 9 (пул эпох): у 9 ног T-584 %d из %d -> %s; у 7 живых %d из %d" % (
        q1["nine"][0], q1["nine"][1], {True: "СБЫЛОСЬ", False: "МИМО", None: "НЕ ОЦЕНЕНО"}[q1["hit"]], q1["seven"][0], q1["seven"][1]))
    for leg, a, d, lower, n_er in q1["rows"]:
        w("        %-7s asia %.3f  day %.3f  %s; ниже по эпохам %d из 3" % (leg, a, d, "ниже" if lower else "НЕ ниже", n_er))
    q2 = sc["q2"]
    w("   (Q2) p=0.65 в часы возврата (якорь в 22-06 UTC) чистый ход большей частью не отличим от нуля: нижняя граница не выше нуля в %d из %d клеток -> %s (ДА %d, НЕТ %d, НЕ РАЗЛИЧИМО %d); спред asia шире london и ny в %d из %d" % (
        q2["not_pos"], q2["n"], {True: "СБЫЛОСЬ", False: "МИМО", None: "НЕ ОЦЕНЕНО"}[q2["hit"]], q2["verdicts"]["ДА"], q2["verdicts"]["НЕТ"], q2["verdicts"]["НЕ РАЗЛИЧИМО"], q2["wider"], q2["n"]))
    for nm, q in sc["q3"].items():
        w("   (Q3) p=0.55 ролловер %s UTC самый возвратный (VR(60|15) ниже прочих сессий) %d, самый дорогой %d, выпадает по чистому %d, всё три %d из %d клеток -> %s" % (
            nm, q["most_reverting"], q["most_expensive"], q["drops_out"], q["all_three"], q["n"], {True: "СБЫЛОСЬ", False: "МИМО", None: "НЕ ОЦЕНЕНО"}[q["hit"]]))
    q4 = sc["q4"]
    w("   (Q4) p=0.70 если сессия и выживает, то в одной ноге меньше чем в 2 эпохах из 3: ДА-клеток %d, повторов в 2 из 3 %d -> %s" % (
        len(q4["passes"]), len(q4["replicated"]), {True: "СБЫЛОСЬ", False: "МИМО", None: "НЕ ОЦЕНЕНО (выживших нет: условие не наступило)"}[q4["hit"]]))
    w("")
    # 7. what the numbers say, computed from the cells (no hand-typed figures)
    w("7. ЧТО ЭТО ЗНАЧИТ")
    w("   (а) Планка шага 2 accept (нога, сессия, 2 эпохи из 3) по ГЛАВНОМУ чтению (час якоря, фактические издержки минут входа и выхода) НЕ ВЗЯТА: ДА %d из %d при ожидании %.1f по измеренной доле ложных тревог; по часу события ДА %d, планка не взята." % (len(pl), n_tests, fa * n_tests, len(plt)))
    for leg_, ses_, eras_ in replicated(pss):
        rows_ = []
        for era_ in ERAS:
            c_ = live.get((leg_, era_))
            if not c_:
                continue
            r_ = c_["parts"]["s"][ses_]
            e_ = r_.get("ev") or {}
            rows_.append("%s: факт %s (ниж %s), при спреде сессии %s (ниж %s), издержки факт / спред сессии %s, P ниж %s, D ниж %s, по часу события %s (ниж %s)" % (
                era_, _f(e_.get("net"), "%.2f"), _f(e_.get("lo"), "%.2f"), _f(e_.get("net_ss"), "%.2f"), _f(e_.get("lo_ss"), "%.3f"),
                _f((e_["cost"] / r_["spread"]) if e_.get("cost") is not None and r_.get("spread") else None, "%.2f"), _f((e_.get("P") or {}).get("lo"), "%.2f"), _f((e_.get("D") or {}).get("lo"), "%.2f"),
                _f((r_.get("ev_by_event_hour") or {}).get("net"), "%.2f"), _f((r_.get("ev_by_event_hour") or {}).get("lo"), "%.2f")))
        w("   (б) ПОДОЗРЕНИЕ, не проход: при издержках по СРЕДНЕМУ спреду сессии (вторичное чтение, буква постановки) планку берёт %s %s (%s). По эпохам - %s. Это чтение оптимистично: событие с якорем в сессии наступает часами позже и платит спред тех часов. Эпоха ours - окно, на котором подобраны шаги чемпиона (в выборке). Решение, запускать ли шаг 2 (core-digger про поле часов торговли), - за независимым читателем: ДОЛГ T-644 (accept 3, читатель до FINDINGS)." % (
            leg_, ses_, ",".join(eras_), "; ".join(rows_)))
    if controls:
        top = max(controls, key=lambda r: r["sigma_x"])
        mid_ = sorted(controls, key=lambda r: r["sigma_x"])[len(controls) // 2]
        if "rate_event" in top:
            w("   (в) Час ЯКОРЯ не локализует сессию: на синтетике с возвратом ТОЛЬКО в asia доля ДА по часу якоря при sigma_x %.1f: %s; по часу события: %s (при sigma_x %.1f по якорю %s, по событию %s). Окно поиска события 72 часа (T-584): корзина, открытая в london, проходит третью ступень часами позже, часто уже в asia. Правило 'открывать корзины только в часы X' поэтому почти не отбирает возврат; отбирать пришлось бы часы ДОЛИВОК (чтение по часу события)." % (
                top["sigma_x"], ", ".join("%s %.1f" % (s_, top["rate"][s_]) for s_ in MAIN5), ", ".join("%s %.1f" % (s_, top["rate_event"][s_]) for s_ in MAIN5),
                mid_["sigma_x"], ", ".join("%s %.1f" % (s_, mid_["rate"][s_]) for s_ in MAIN5), ", ".join("%s %.1f" % (s_, mid_["rate_event"][s_]) for s_ in MAIN5)))
    w("   (г) Доля ложных тревог прибора при заложенном нуле %.3f против номинальных 0.025: процентильный бутстреп по неделям на тяжёлых хвостах событий (у ДА-клеток четыре лучшие недели дают большую часть чистого) даёт интервалы уже настоящих. Та же машина у T-584: ДОЛГ T-591 (калиброванный интервал - стьюдентизированный или двойной бутстреп - вместе с входом на касании и перебегом)." % fa)
    w("   (д) Ролловер: самый низкий VR(60|15) и самый дорогой час; толкование (НЕ замер этого прибора): низкий VR там - отскок середины при раздутом и несимметричном спреде, а не торгуемый возврат; у часа нет VR(240|60), событий мало, и чистый ход ни в одной клетке не выше нуля по нижней границе. При фиксированном разрезе UTC зимний ролловер США (22 UTC) попадает в первый час asia (раздел 5) - отсюда спред asia выше london и ny.")
    w("   ГРАНИЦА КОРПУСА: спреды эпох early и mid - спреды Dukascopy, не брокера; лента на ногу и эпоху одна, ноги делят даты и валюты (7 ног - меньше 7 путей); шаги чемпиона подобраны на эпохе ours.")
    w("   ДОЛГ T-591: вход на касании уровня и перебег входа не моделируются (как у T-584).")
    w("")
    return "\n".join(L) + "\n"


# --- self-test ---------------------------------------------------------------------------------------------------------------------

def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # the clock: the vectorized conversion equals the measured broker rule of fetch_dukascopy_ticks (EET, European DST)
    import datetime as dt
    import fetch_dukascopy_ticks as fdt
    for s in ("2012-01-10T12:00", "2012-07-10T12:00", "2023-03-20T12:00", "2023-03-27T12:00", "2023-10-30T12:00", "2024-11-04T12:00"):
        m = int(np.datetime64(s, "m").astype("int64"))
        u = int(utc_minutes(np.array([m]))[0])
        off = fdt.broker_offset_hours(dt.datetime.strptime(s, "%Y-%m-%dT%H:%M"))
        check(m - u == 60 * off, "server -> UTC at %s: %d min vs %d h" % (s, m - u, off))
    # US summer time: 2023-03-12 .. 2023-11-05
    um = lambda s: int(np.datetime64(s, "m").astype("int64"))
    check(us_summer(np.array([um("2023-03-11T12:00"), um("2023-03-13T12:00"), um("2023-11-04T12:00"), um("2023-11-06T12:00")])).tolist() == [False, True, True, False], "US DST dates")
    # labels: the 's' partition covers every hour exactly once, asia wraps midnight
    lab = hour_labels(np.arange(24), PARTITIONS["s"])
    names = [PARTITIONS["s"][i][0] for i in lab]
    check(min(lab) >= 0 and names[22] == names[23] == names[0] == names[5] == "asia" and names[6] == "prelondon" and names[7] == "london" and names[11] == "london"
          and names[12] == "ny" and names[15] == "ny" and names[16] == "late" and names[20] == "late" and names[21] == "rollover", "the session split %r" % (names,))
    check(hour_labels(np.arange(24), PARTITIONS["q1"]).tolist().count(-1) == 7 and hour_labels(np.arange(24), PARTITIONS["q3"]).tolist().count(0) == 2, "q1 leaves 06 and 16-21 out, q3 is two hours")
    try:
        hour_labels(np.arange(24), (("a", 0, 10), ("b", 5, 12)))
        check(False, "overlapping labels must be refused")
    except ValueError:
        pass
    # tagged events equal t584.find_events_all for k = 3 on a synthetic tape, and the anchor / event minutes are where the drop is
    g = t584.synth_grid(np.random.default_rng(3), 7200 * 6, 0.75, 0.8, 4.0, 30.0)
    st = {"buy": 6.0, "sell": 8.0}
    mine = find_events_tagged(g, st, 0.0001)
    ref = t584.find_events_all(g, st, 0.0001, ks=(3,))
    for key in (("buy", 3), ("sell", 3)):
        check(np.array_equal(mine[key]["week"], ref[key]["week"]) and np.array_equal(np.isnan(mine[key]["fav"]), np.isnan(ref[key]["fav"]))
              and np.allclose(np.nan_to_num(mine[key]["fav"]), np.nan_to_num(ref[key]["fav"])) and np.allclose(np.nan_to_num(mine[key]["cost"]), np.nan_to_num(ref[key]["cost"])), "tagged events = t584 %r" % (key,))
        check(mine[key]["week"].size > 50 and mine[key]["anchor"].size == mine[key]["week"].size and np.all(mine[key]["tau"] > mine[key]["anchor"]), "anchors precede events %r" % (key,))
    n = 400
    mid = np.zeros(n)
    mid[100:] = -30.0
    hg = dict(mid=mid, spr=np.full(n, 1.0), epoch=np.arange(n, dtype=np.int64) + 4 * 1440, bounds=np.array([(0, n)], dtype=np.int64))
    eh = find_events_tagged(hg, {"buy": 10.0, "sell": 10.0}, 1.0, hs=(60,), w_min=300, stride=60)[("buy", 3)]
    check(eh["anchor"].tolist() == [0, 60] and eh["tau"].tolist() == [100, 100], "anchor and event minutes by hand %r %r" % (eh["anchor"].tolist(), eh["tau"].tolist()))
    # contained variance ratios by hand: one session, labels by minute; a return counts only inside its block
    nn = 300
    gg = dict(mid=np.arange(nn, dtype=float) ** 1.5, spr=np.full(nn, 1.0), epoch=np.arange(nn, dtype=np.int64) + t584.WEEK_SHIFT, bounds=np.array([(0, nn)], dtype=np.int64))
    labm = np.where(np.arange(nn) < 150, 0, 1)
    utc0 = np.arange(nn, dtype=np.int64)
    vt = vr_tables(gg, 1.0, utc0, labm, 2, np.array([0]), horizons=(15, 60))

    def brute(L, h):
        # the literal rule: (p + 1) on the 15-minute clock lattice, every minute of (p, p + h] carries label L
        ps = [p for p in range(nn - h) if (p + 1) % 15 == 0 and all(labm[i] == L for i in range(p + 1, p + h + 1))]
        return sum((gg["mid"][p + h] - gg["mid"][p]) ** 2 for p in ps), len(ps)
    want = [brute(L, h) for L in (0, 1) for h in (15, 60)]
    got = [(vt[L, 0, j], vt[L, 0, 2 + j]) for L in (0, 1) for j in (0, 1)]
    check(all(abs(a_[0] - b_[0]) < 1e-6 and a_[1] == b_[1] for a_, b_ in zip(got, want)) and want[0][1] == 9 and want[1][1] == 6 and want[3][1] == 7, "contained returns by hand %r %r" % (got, want))
    # a return across a tape-session border never counts
    g2 = dict(gg, bounds=np.array([(0, 150), (150, nn)], dtype=np.int64))
    vt2 = vr_tables(g2, 1.0, utc0, np.zeros(nn, dtype=np.int64), 1, np.array([0]), horizons=(15,))
    check(vt2[0, 0, 1] == sum(1 for p in range(14, nn - 15, 15) if (p < 150) == (p + 15 < 150) and (p + 1 < 150) == (p < 150)), "no return across a session border")
    # a random walk: VR near 1 inside a label; a mean-reverting component: below
    rw = t584.synth_grid(np.random.default_rng(5), 7200 * 30, 0.75, 0.8, 0.0, 30.0)
    u_rw = utc_minutes(rw["epoch"])
    lr = hour_labels((u_rw % 1440) // 60, PARTITIONS["q1"])
    uwr = np.unique(t584.week_ids(rw["epoch"]))
    vv = vr_tables(rw, 0.0001, u_rw, lr, 2, uwr)
    r_asia = vr_ratios(vv[0].sum(axis=0, keepdims=True))[0]
    check(np.all(np.abs(r_asia - 1.0) < 0.12), "random walk VR inside asia %r" % (r_asia,))
    # the planted control: L = 0 rarely flags, L = 5 spreads always, and the true net of the shifted table is exactly L spreads
    rng = np.random.default_rng(9)
    W = 120
    tab = np.zeros((W, 6))
    tab[:, 2] = rng.integers(3, 8, W)
    tab[:, 5] = rng.integers(3, 8, W)
    tab[:, 0] = rng.normal(0.0, 6.0, W) * np.sqrt(tab[:, 2])
    tab[:, 3] = rng.normal(0.0, 6.0, W) * np.sqrt(tab[:, 5])
    tab[:, 1] = tab[:, 2] * 1.0
    tab[:, 4] = tab[:, 5] * 1.0
    cur = planted_power(tab, 1.0, levels=(0.0, 5.0), draws=30, reps=100, seed=1)
    check(cur[0][1] <= 0.15 and cur[1][1] >= 0.95, "planted control at 0 and 5 spreads %r" % (cur,))
    net0 = float(t584.net_stat(tab.sum(axis=0, keepdims=True))[0][0])
    t2 = tab.copy()
    t2[:, 0] += (2.0 - net0) * tab[:, 2]
    t2[:, 3] += (2.0 - net0) * tab[:, 5]
    check(abs(float(t584.net_stat(t2.sum(axis=0, keepdims=True))[0][0]) - 2.0) < 1e-9, "the shifted table has a net of exactly L spreads")
    check(power80([[0.0, 0.0], [0.5, 0.3], [1.0, 0.85], [2.0, 1.0]]) == (1.0, 0.5) and power80([[0.0, 0.0], [0.5, 0.9]]) == (0.5, 0.0) and power80([[0.0, 0.0], [1.0, 0.5]]) == (None, 1.0), "power80")
    check(verdict(dict(net=1.0, lo=0.1, hi=2.0)) == "ДА" and verdict(dict(net=-1.0, lo=-2.0, hi=-0.1)) == "НЕТ" and verdict(dict(net=0.1, lo=-1.0, hi=1.0, p80=1.0)) == "НЕТ"
          and verdict(dict(net=0.1, lo=-1.0, hi=1.0, p80=1.5)) == "НЕ РАЗЛИЧИМО" and verdict(dict(net=0.1, lo=-1.0, hi=1.0, p80=None)) == "НЕ РАЗЛИЧИМО" and verdict(dict(net=None)) == "МАЛО СОБЫТИЙ", "verdicts")
    # end to end: a reversion planted in asia only is found in asia and not in london / ny / late; the 'all' label equals t584's cell
    gs = synth_session_grid(np.random.default_rng(21), 26, 0.75, 0.8, 8.0)
    cs = cell_from_grid(gs, {"buy": 10.0, "sell": 10.0}, 0.0001, seed=3, reps=200, power=False, extras=False)
    ea = cs["parts"]["s"]["asia"]["ev"]
    check(ea["net"] is not None and ea["lo"] > 0, "planted asia reversion found %r" % ({k: ea.get(k) for k in ("net", "lo", "hi")},))
    # by the EVENT hour the planted asia reversion stays in asia; by the ANCHOR hour it leaks into every session (an anchor in london
    # reaches its third step hours later, often in asia) - the property the report states, pinned here
    et = cs["parts"]["s"]["asia"]["ev_by_event_hour"]
    check(et["net"] is not None and et["lo"] > 0, "planted asia reversion found by the event hour %r" % (et,))
    for s in ("london", "ny", "late"):
        e = cs["parts"]["s"][s]["ev_by_event_hour"]
        check(e["net"] is None or e["net"] < et["net"] - 5.0, "no planted reversion in %s by the event hour: %r vs asia %r" % (s, e.get("net"), et["net"]))
    check(cs["parts"]["s"]["london"]["ev"]["net"] > 2.0, "the anchor reading leaks the asia reversion into london %r" % (cs["parts"]["s"]["london"]["ev"]["net"],))
    va, vl = cs["parts"]["s"]["asia"]["vr"]["60|15"][0], cs["parts"]["s"]["london"]["vr"]["60|15"][0]
    check(va < 0.85 and abs(vl - 1.0) < 0.12, "VR(60|15) asia below 1, london near 1: %r %r" % (va, vl))
    ref_cell = t584.cell_stats(gs, {"buy": 10.0, "sell": 10.0}, 0.0001, seed=3, reps=50, extras=False)
    eall = cs["parts"]["all"]["all"]["ev"]
    check(eall["n_buy"] == ref_cell["primary"]["n_buy"] and eall["n_sell"] == ref_cell["primary"]["n_sell"] and abs(eall["net"] - ref_cell["primary"]["net"]) < 1e-9, "'all' = the t584 cell %r %r" % (eall["net"], ref_cell["primary"]["net"]))
    n_s = sum(cs["parts"]["s"][s]["ev"]["n_buy"] for s, _a, _b in PARTITIONS["s"] if cs["parts"]["s"][s].get("ev"))
    check(n_s == eall["n_buy"], "the sessions partition the events: %d vs %d" % (n_s, eall["n_buy"]))
    check(cs["parts"]["s"]["rollover"]["vr"]["240|60"] is None, "a one-hour label has no VR(240|60)")
    # the costs are the session's own: a spread raised only in 21-23 UTC raises the cost of the rollover events, not of london
    gs2 = dict(gs)
    u2 = (utc_minutes(gs["epoch"]) % 1440) // 60
    gs2["spr"] = np.where((u2 >= 21) & (u2 < 23), 5 * 0.0001, gs["spr"])
    cs2 = cell_from_grid(gs2, {"buy": 10.0, "sell": 10.0}, 0.0001, seed=3, reps=50, power=False, extras=False)
    r2, r1 = cs2["parts"]["s"]["rollover"], cs["parts"]["s"]["rollover"]
    l2, l1 = cs2["parts"]["s"]["london"], cs["parts"]["s"]["london"]
    check(r2["spread"] > 4.9 and l2["spread"] < 0.81 and r2["ev_by_event_hour"]["cost"] > 2.0 and abs(l2["ev_by_event_hour"]["cost"] - 0.8) < 1e-9
          and abs((r1["ev"]["net_ss"] - r2["ev"]["net_ss"]) - (r2["spread"] - r1["spread"])) < 1e-9 and abs(l2["ev"]["net_ss"] - l1["ev"]["net_ss"]) < 1e-9, "the session pays its own spread")
    # scoring and rendering on a fake world
    def fake_cell(leg, era, asia_lo):
        c = cell_from_grid(gs, {"buy": 10.0, "sell": 10.0}, 0.0001, seed=3, reps=30, power=False, extras=True)
        c["parts"]["s"]["asia"]["ev"].update(lo=asia_lo, net=max(asia_lo + 0.5, 0.5), hi=asia_lo + 1.0)
        c["parts"]["s"]["asia"]["ev"]["verdict"] = verdict(c["parts"]["s"]["asia"]["ev"])
        c.update(leg=leg, era=era, tape="x.parquet")
        return c
    base = fake_cell("AUDCAD", "early", 0.2)
    fw = {}
    for leg in LEGS7:
        for era in ERAS:
            c = json.loads(json.dumps(base))
            lo = 0.2 if (leg == "AUDCAD" and era in ("early", "mid")) else -0.5
            c["parts"]["s"]["asia"]["ev"].update(lo=lo, net=max(lo + 0.5, 0.5) if lo > 0 else -0.1, hi=lo + 1.0)
            c["parts"]["s"]["asia"]["ev"]["verdict"] = verdict(c["parts"]["s"]["asia"]["ev"])
            fw[(leg, era)] = c
    sc = score(fw)
    check(("AUDCAD", "asia", ["early", "mid"]) in sc["q4"]["replicated"] and sc["q4"]["hit"] is False, "Q4 on a planted replication %r" % (sc["q4"]["replicated"],))
    check(sc["q2"]["n"] == 21 and sc["q2"]["not_pos"] == 19 and sc["q2"]["hit"] is True, "Q2 counts %r" % (sc["q2"],))
    check(sc["q1"]["hit"] is None and sc["q1"]["seven"][1] == 7, "Q1 needs nine legs %r" % (sc["q1"]["nine"],))
    txt = render(fw, [e2e_control(0.0, 1, 4)], "Tue Nov  3 08:20:20 RTZ 2026")
    first = txt.split("\n")[0]
    check(first.startswith("ПРОИСХОЖДЕНИЕ:") and "RTZ 2026" in first, "the first line is the provenance")
    check("AUDCAD asia (early,mid)" in txt and "1. ТАБЛИЦА СЕССИЙ" in txt and "(Q4)" in txt, "render")
    import re
    check(not re.search("[\u2212\u00d7\u2248\u2264\u2265\u00b1]", txt), "ASCII math only")
    if bad:
        for x in bad:
            print("СБОЙ САМОПРОВЕРКИ:", x)
        return 1
    print("самопроверка t644_session_reversion: ok")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-644: mean reversion at the grid step split by the UTC session of the anchor")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--legs", default=",".join(LEGS7))
    ap.add_argument("--eras", default=",".join(ERAS))
    ap.add_argument("--vr-only", action="store_true", help="variance ratios only (the Q1 extra legs)")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--controls", action="store_true")
    ap.add_argument("--control-levels", default="0,4,8")
    ap.add_argument("--control-draws", type=int, default=10)
    ap.add_argument("--control-weeks", type=int, default=52)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--stamp", default=None, help="the output of `date` for the provenance line")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        for leg, era in (("AUDCAD", "ours"), ("EURUSD", "ours")):
            st = run_cell(leg, era, write=True)
            e_all = st["parts"]["all"]["all"]["ev"]
            print("%s %s: %.0f s, all: net %s n %d/%d" % (leg, era, st["seconds"], _f(e_all["net"]), e_all["n_buy"], e_all["n_sell"]))
            for s, _x, _y in PARTITIONS["s"]:
                r = st["parts"]["s"][s]
                e = r.get("ev") or {}
                print("   %-9s spread %.2f VR60|15 %s net %s lo %s mde %s p80 %s %s" % (s, r["spread"], r["vr"]["60|15"], _f(e.get("net")), _f(e.get("lo")), _f(e.get("mde")), e.get("p80"), e.get("verdict")))
            old = t584.cell_path(leg, era)
            if os.path.exists(old):
                with io.open(old, encoding="utf-8") as f:
                    o = json.load(f)["primary"]
                print("   T-584 cell: net %s n %d/%d -> %s" % (_f(o["net"]), o["n_buy"], o["n_sell"], "SAME" if abs(o["net"] - e_all["net"]) < 1e-9 and o["n_buy"] == e_all["n_buy"] else "DIFFERENT"))
            sys.stdout.flush()
        return 0
    if a.run:
        for leg in [x for x in a.legs.split(",") if x]:
            for era in [x for x in a.eras.split(",") if x]:
                if os.path.exists(cell_path(leg, era)) and not a.force:
                    print("есть", leg, era)
                    continue
                st = run_cell(leg, era, vr_only=a.vr_only)
                print("%s %s: %.0f s, weeks %d" % (leg, era, st["seconds"], st["n_weeks"]))
                sys.stdout.flush()
        return 0
    if a.controls:
        res = []
        for s in [float(x) for x in a.control_levels.split(",") if x]:
            res.append(e2e_control(s, a.control_draws, a.control_weeks))
            print(res[-1])
            sys.stdout.flush()
        os.makedirs(CELLS, exist_ok=True)
        with io.open(os.path.join(CELLS, "controls.json"), "w", encoding="utf-8") as f:
            json.dump(res, f)
        return 0
    if a.report:
        cells = load_cells()
        cp = os.path.join(CELLS, "controls.json")
        controls = None
        if os.path.exists(cp):
            with io.open(cp, encoding="utf-8") as f:
                controls = json.load(f)
        txt = render(cells, controls, a.stamp or time.strftime("%Y-%m-%d %H:%M (time.strftime, not date)"), t584.load_cells())
        if a.write:
            with io.open(REPORT, "w", encoding="utf-8") as f:
                f.write(txt)
            print("записано", REPORT)
        else:
            sys.stdout.write(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
