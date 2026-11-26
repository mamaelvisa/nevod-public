# -*- coding: utf-8 -*-
"""T-649 OUT OF PAIR: the two post-hoc patterns of T-648 put on data the screens never touched.

  (B) ROUND-LEVEL CONTINUATION AND BREAKOUT on the 17 Robo pairs outside the 9 of T-648 (2022-06..2026-07):
      (B-a) the reversal share at .x00 / .x50 against the far offsets (>= 10 pips from a round level) by RANK, per pair and pooled;
      (B-b) the breakout rule (first touch per session, enter at the next minute at ask / bid in the direction of the touch, take k
            beyond the level, stop k back, timeout 24 h, k = 10 and 20) with the same rule at the far offsets as the control.
  (F) GOTOBI POST-FIX FADE on the JPY crosses AUDJPY CADJPY CHFJPY GBPJPY NZDJPY (Robo 2022-26), USDJPY for reference: the move
      09:55-12:00 JST on gotobi days against other business days of the same weekday, with the Japanese holiday list; the fade rule.

The rules are in DEFINITION below; --fix-definition stamps it by `date` with its sha1 into logs/t649/definition.json BEFORE any
out-of-pair tape is read; --mini, --prepare and --report refuse to run without that stamp or if the text changed after it.

DATA. The Robo tick tape of each pair in D:/Nevod_tick_cache (the file named <PAIR>_<start>_<end>_<hash>.parquet with start <=
2022-06-01 and end >= 2026-07-01, the latest end), cropped to 2022-06-01..2026-08-01 on the stored clock, reduced to minute rows by
t648.build_minutes (t647.read_ticks underneath) and cached in logs/t649/min/. USDJPY (reference of F only) is read from the T-648
cache logs/t648/min/USDJPY_robo.npz. One process, numba single thread.

MACHINERY REUSED BY IMPORT (never edited): t648 (minute rows, Tape, the clock conversion and checks, first touches of whole-pip
levels, REV / THR outcomes, point_at, jst_targets, the block bootstrap helpers diff_stat / rule_stat / boot_W / block_index / bsum /
tstat, ep_min, week_of_min, fmt, clean), and through it t647.read_ticks / now_stamp, t643.cluster_counts, t587.server_to_utc,
leg_or_law.judge (the per-leg word).

    python -X utf8 scripts/t649_out_of_pair.py --self-test
    python -X utf8 scripts/t649_out_of_pair.py --fix-definition      # once, before any out-of-pair tape is read
    python -X utf8 scripts/t649_out_of_pair.py --mini                # judged mini-run: AUDJPY 2023-03 through the whole path
    python -X utf8 scripts/t649_out_of_pair.py --prepare [--pairs ..]  # minute rows of the 17 tapes (resumable)
    python -X utf8 scripts/t649_out_of_pair.py --report [--no-write]

table:ok - no engine lever and no baseline arm: every row compares a pre-registered event set with its pre-registered control on the
  same tape, carries n (= trades of the rule), gross in pips, the cost from the same tape and the net in spreads.
rank:ok - nothing is selected: every pair, family and k is printed; the ranks are placebo ranks of a fixed family among fixed
  control offsets (an inference, not a selection), the levels, windows, thresholds and rules were fixed before the tapes were read.
money:ok - no account and no money rule: a rule's result is a gross and a net per trade in spreads, not a ledger.
The per-leg word: leg_or_law.judge is called on the per-pair effects of B-a, B-b and F.
"""
from __future__ import annotations

import os

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

import argparse  # noqa: E402
import calendar  # noqa: E402
import datetime as dt  # noqa: E402
import glob  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402
from numba import njit  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t648_flow_anomalies as F648  # noqa: E402

LL = F648.LL
F647 = F648.F647
F643 = F648.F643
T587 = F648.T587

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T649_out_of_pair.txt")
WORK = os.path.join(ROOT, "logs", "t649")
MIN_DIR = os.path.join(WORK, "min")
DEF_JSON = os.path.join(WORK, "definition.json")
RES_JSON = os.path.join(WORK, "result.json")
R_DIR = F648.R_DIR

PAIRS_B = ("AUDCHF", "AUDJPY", "AUDNZD", "AUDUSD", "CADCHF", "CADJPY", "CHFJPY", "EURCHF", "EURGBP", "EURNZD", "GBPAUD", "GBPCHF",
           "GBPJPY", "GBPNZD", "GBPUSD", "NZDCAD", "NZDJPY")
CROSSES_F = ("AUDJPY", "CADJPY", "CHFJPY", "GBPJPY", "NZDJPY")
REF_F = "USDJPY"
TAPE_LO, TAPE_HI = "2022-06-01", "2026-08-01"     # crop of the Robo tapes (stored clock)
F_LO, F_HI = "2022-06-01", "2026-07-01"           # Tokyo dates of section F
MIN_ROWS = 1200000                                 # a tape with fewer minute rows is SHORT and skipped
PIPU = F648.PIPU
HORIZON = 1440
KS_A = (5, 10, 20)
K_PRIMARY = 10
KS_B = (10, 20)
FAR = tuple(o for o in range(100) if min(o % 50, 50 - o % 50) >= 10)          # 62 offsets
FAR_PAIRS = tuple(o for o in range(10, 41))                                      # (o, o + 50): 31 pairs
PLANT_OFF = 37
PLANT_Q_A = (0.0, 0.02, 0.05, 0.1, 0.2)
PLANT_Q_B = (0.0, 0.02, 0.05, 0.1, 0.2)
PLANT_F = (0.0, 1.0, 2.0, 3.0, 5.0, 8.0)
PLACEBO_DRAWS = 500
PLANT_DRAWS = 200
PLANT_BOOT = 400
BOOT = F648.BOOT
SEED = 6490

DEFINITION = """\
DEFINITION (T-649; fixed before any out-of-pair tape is read; not to be changed after):
COMMON
  Tapes: for each of AUDCHF AUDJPY AUDNZD AUDUSD CADCHF CADJPY CHFJPY EURCHF EURGBP EURNZD GBPAUD GBPCHF GBPJPY GBPNZD GBPUSD
    NZDCAD NZDJPY the Robo tick file D:/Nevod_tick_cache/<PAIR>_<start>_<end>_<hash>.parquet with start <= 2022-06-01 and
    end >= 2026-07-01 (the latest end; on a tie the latest start), cropped to 2022-06-01..2026-08-01 of the stored clock. A pair
    with no such file is MISSING, a tape with fewer than 1200000 minute rows is SHORT; both are skipped and named. USDJPY (F
    reference only) = the T-648 minute cache logs/t648/min/USDJPY_robo.npz (in-sample for T-648, printed, never scored).
  Clock: stored = broker server EET/EEST (EU rule), converted to UTC by t587.server_to_utc; checked on every tape: the UTC hour of
    the week open (expected 21 summer / 22 winter), the share of week opens in server Monday 00:00-00:14, the hour of the widest
    spread, and on the JPY pairs the tick-count peak in 00:30-01:30 UTC (expected 00:55 = the Tokyo fix).
  Minute rows (t648.build_minutes): first / last / high / low mid, mean / first / last spread, tick count. pip = 0.01 JPY pairs,
    0.0001 otherwise. Units: pips of the mid; spreads in pips from the SAME tape.
  Bootstrap: B = 2000, blocks = Monday-aligned UTC weeks (B) / calendar months (F), all pairs of a block resampled together.
    A rule PAYS = net > 0 at t_net >= 2 (net_sp = (mean gross - mean cost) / mean cost).
(B-a) ROUND-LEVEL REVERSAL SHARE (the T-648 machine, unchanged)
  Session = one server calendar day; levels = every whole pip; offset o = level mod 100 pips; R00 = o 0, R50 = o 50, ROUND = both.
  First touch of L in a session = first minute row whose [low, high] mid contains L (a level inside the session's first row is
  skipped); the approach side = the side all earlier prices of the session were on. k in {5, 10, 20} (primary 10): REV = the mid
  reaches L - k first (from below; mirrored), THR = L + k first, both in one row = THR, the touch row counts for THR only; scan at
  most 1440 min, not across a gap > 90 min. p_rev = REV / (REV + THR).
  FAR = the 62 offsets with distance >= 10 pips from 00 and 50 (o 10..40, 60..90). INFERENCE = RANK, not the week bootstrap:
    p_low(X) = (1 + #{far offsets o : p_rev(o) <= p_rev(X)}) / 63 for X = R00, R50 (z = (p_rev(X) - mean far) / sd far);
    ROUND against the 31 far PAIRS (o, o + 50), o = 10..40: p_low = (1 + #{pairs <= ROUND}) / 32. Per pair and pooled (counts of
    all available pairs summed per offset).
  Planted: in offset 37 (pooled, k = 10) a share q of the REV outcomes is turned into THR, q in {0, .02, .05, .1, .2}, 200 draws;
    detection = p_low of offset 37 among the other 60 far offsets (37 and 87 out) <= 0.05.
(B-b) BREAKOUT RULE
  Events = the same first touches (all offsets). Entry at the NEXT minute row of the same session (none: skipped, 'no entry'),
    at its first mid E: buy at ask (approach from below) / sell at bid (from above), i.e. in the direction of the touch.
  For k in {10, 20}: take T = L + k (buy; L - k sell), stop S = L - k (buy; L + k sell), both relative to the LEVEL. If E is not
    strictly between S and T the event is skipped ('outside'). Scan from the entry row (included) to at most 1440 min after the
    entry row and not past the session end (gap > 90 min): stop if the row reaches S, else take if it reaches T (both in one row =
    stop); exit price = the level; neither = timeout at the last mid of the last scanned row.
  gross = (exit - E) in pips, signed by the trade direction (mid to mid). Costs, two of them, both from the same tape:
    cost_act = first spread of the entry row / 2 + (mean spread of the exit row (take, stop) or its last spread (timeout)) / 2;
    cost_touch = one mean spread of the touch minute (the T-648 fade convention, the one prediction B2 names).
  Per pair and pooled: n, take / stop / timeout shares, mean gross, net_sp under both costs with week-bootstrap t (printed; the
    T-648 reader showed it is overstated up to 1.5x for levels, so it serves only the pay test). CONTROL = the same rule at the FAR
    offsets: mean gross of FAR pooled; rank p_high(X) = (1 + #{far offsets with mean gross >= X}) / 63 for R00, R50 and ROUND
    against the 31 far pairs (/ 32); z against the far distribution.
  Planted: in offset 37 (pooled) a share q of the stop outcomes becomes a take (gross + 2k), q in {0, .02, .05, .1, .2}, 200 draws,
    k = 10 and 20; detection = p_high of 37 among the other 60 far offsets <= 0.05.
(F) GOTOBI POST-FIX FADE, AUDJPY CADJPY CHFJPY GBPJPY NZDJPY (+ USDJPY reference)
  Japanese holidays (no package or file on disk; the rules of the Cabinet Office national-holiday law as known to the builder,
    no download): Jan 1, Coming of Age (2nd Mon Jan), Feb 11, Feb 23 (2020+), the vernal equinox (Mar 20/21 by year), Apr 29,
    May 3/4/5, Marine Day (3rd Mon Jul; 2020 Jul 23, 2021 Jul 22), Mountain Day Aug 11 (2016+; 2020 Aug 10, 2021 Aug 8), Respect
    for the Aged (3rd Mon Sep), the autumnal equinox (Sep 22/23 by year), Sports Day (2nd Mon Oct; 2020 Jul 24, 2021 Jul 23),
    Nov 3, Nov 23, the Emperor's birthday Dec 23 (to 2018), 2019 Apr 30 / May 1 / May 2 / Oct 22; a weekday between two holidays
    is a holiday; a holiday on a Sunday moves to the next non-holiday day; plus the bank closure Dec 31, Jan 2, Jan 3.
  Tokyo business day = Mon-Fri and not a holiday / bank closure. Gotobi days of a month = days 5, 10, 15, 20, 25 and the last
    business day, each moved back to the preceding business day when it is not one. Other days = the remaining business days.
  Tokyo date D: p1 = mid at 09:55 JST = 00:55 UTC of D, p2 = 12:00 JST = 03:00 UTC of D; point = the last mid of that minute,
    refused if older than 90 min (t648.point_at); y2 = (p2 - p1) / pip (cross up positive); y1 = 07:00-09:55 JST, reference.
  E2 = the gotobi-minus-other mean of y2 on the SAME weekday, weighted by the gotobi count of each weekday (primary); the plain
    difference printed beside it. Window: Tokyo dates 2022-06-01..2026-06-30. Per cross and pooled over the 5 crosses (rows =
    (cross, day), month blocks).
  Fade rule on gotobi days: sell at 09:55 JST (bid), buy back at 12:00 (ask): gross = -y2, cost = (s1 + s2) / 2 with s the last
    spread of the point's minute.
  Placebo: 500 draws, in every (month, weekday) as many random business days as it has gotobi days; p_low = share of draws with
    E2 <= the real one, p_two by |E2|; the same day masks for all crosses (pooled). Planted: s pips subtracted from y2 on the
    placebo days, s in {0, 1, 2, 3, 5, 8}, 200 draws, B = 400, detection = share of t <= -2 (pooled crosses).
SCORING (fixed here; predictions of T-649 predict_1103):
  B1 hit = pooled k = 10: p_low(R00) <= 0.05 AND p_low(R50) <= 0.05 among the 62 far offsets.
  B2 hit = for k = 10 AND k = 20 the pooled ROUND breakout does NOT pay under EITHER cost (cost_touch, cost_act).
  F1 hit = pooled crosses E2 (weekday-matched) < 0 at t < -2.
  F2 hit = no one of the 5 crosses has the fade net > 0 at t_net >= 2.
  Z hit = none of: (i) F2 missed; (ii) B1 hit AND at k = 10 or k = 20 the pooled ROUND breakout gross has p_high <= 0.05 among the
    31 far pairs AND ROUND minus FAR mean gross > 0 on at least 12 of the scored pairs (a candidate for a grid geometry question).
"""


def def_sha() -> str:
    return hashlib.sha1(DEFINITION.encode("utf-8")).hexdigest()


def definition_fixed() -> tuple:
    if not os.path.exists(DEF_JSON):
        return False, "REFUSED: run --fix-definition first (no out-of-pair tape may be read before the rules are hashed)"
    with open(DEF_JSON, encoding="utf-8") as f:
        d = json.load(f)
    if d["sha1"] != def_sha():
        return False, "REFUSED: the definition text changed after it was fixed (%s, sha1 %s)" % (d["stamp"], d["sha1"])
    return True, d["stamp"]


# --- tapes -------------------------------------------------------------------------------------------------------------------------

def robo_tape_path(sym: str, d: str = R_DIR):
    best = None
    for p in glob.glob(os.path.join(d, "%s_*.parquet" % sym)):
        m = re.match(r"^%s_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]+\.parquet$" % sym, os.path.basename(p))
        if not m:
            continue
        a, b = m.group(1), m.group(2)
        if a <= "2022-06-01" and b >= "2026-07-01":
            key = (b, a)
            if best is None or key > best[0]:
                best = (key, p)
    return best[1] if best else None


def min_path(sym: str, d: str = MIN_DIR) -> str:
    return os.path.join(d, "%s_robo.npz" % sym)


def load_pair(sym: str):
    """(Tape or None, status)."""
    if sym == REF_F:
        p = F648.min_path("USDJPY", "robo")
    else:
        p = min_path(sym)
    if not os.path.exists(p):
        return None, "MISSING (no minute cache; tape %s)" % (robo_tape_path(sym) or "none")
    t = F648.Tape(p, sym=sym)
    if t.smin.size < MIN_ROWS:
        return None, "SHORT (%d minute rows)" % t.smin.size
    return t, "ok"


def clock_check(t) -> dict:
    out = F648.clock_check(t)
    j = np.flatnonzero(np.diff(t.smin) > 1440) + 1
    sm = t.smin[j]
    if j.size:
        out["open_server_monday_0014"] = float(np.mean((F648.server_weekday(sm) == 0) & (sm % 1440 < 15)))
    return out


# --- B: breakout kernel --------------------------------------------------------------------------------------------------------

@njit(cache=False)
def breakout_outcomes(rows, lev, side, f2, h2, o2, l2, fs, ls, spr, utc, seg, seg_end, ks, pipu, horizon):
    """code: 1 take, 2 stop, 3 timeout, 0 no entry row, 4 entry outside (S, T). gross / cost_act in pips; ent = (E - L) / pip."""
    ne = rows.size
    nk = ks.size
    n = utc.size
    code = np.zeros((ne, nk), dtype=np.int8)
    gross = np.zeros((ne, nk), dtype=np.float64)
    cost = np.zeros((ne, nk), dtype=np.float64)
    ent = np.zeros(ne, dtype=np.float64)
    for e in range(ne):
        i = rows[e]
        j0 = i + 1
        if j0 >= n or seg[j0] != seg[i]:
            continue
        L2 = lev[e] * pipu
        s = side[e]
        E = f2[j0]
        se = fs[j0] / 10.0
        ent[e] = (E - L2) / pipu
        last = seg_end[i]
        tmax = utc[j0] + horizon
        for kk in range(nk):
            k2 = ks[kk] * pipu
            T = L2 + s * k2
            S = L2 - s * k2
            if s == 1:
                inside = (E > S) and (E < T)
            else:
                inside = (E < S) and (E > T)
            if not inside:
                code[e, kk] = 4
                continue
            res = 3
            j = j0
            jend = j0
            while j <= last and utc[j] <= tmax:
                if s == 1:
                    hs = o2[j] <= S
                    ht = h2[j] >= T
                else:
                    hs = h2[j] >= S
                    ht = o2[j] <= T
                jend = j
                if hs:
                    res = 2
                    break
                if ht:
                    res = 1
                    break
                j += 1
            if res == 1:
                X = T
                sx = spr[jend]
            elif res == 2:
                X = S
                sx = spr[jend]
            else:
                X = l2[jend]
                sx = ls[jend] / 10.0
            code[e, kk] = res
            gross[e, kk] = s * (X - E) / pipu
            cost[e, kk] = se / 2.0 + sx / 2.0
    return code, gross, cost, ent


def pair_events(t) -> dict:
    """B-a counts per offset and B-b trade arrays of one tape."""
    day = t.smin // 1440
    rows, lev, side = F648.level_events(day, t.h2, t.o2, PIPU)
    code, _pnl = F648.level_outcomes(rows, lev, side, t.h2, t.o2, t.l2, t.utc, t.seg_end, np.array(KS_A, dtype=np.int64), PIPU,
                                     HORIZON)
    off = (lev % 100).astype(np.int64)
    cnt = np.zeros((100, len(KS_A), 3))
    for kk in range(len(KS_A)):
        for col, c in ((0, 1), (1, 2), (2, 0)):
            cnt[:, kk, col] = np.bincount(off, weights=(code[:, kk] == c).astype(float), minlength=100)
    bc, bg, bcost, ent = breakout_outcomes(rows, lev, side, t.f2, t.h2, t.o2, t.l2, t.fs, t.ls, t.spr, t.utc, t.seg, t.seg_end,
                                           np.array(KS_B, dtype=np.int64), PIPU, HORIZON)
    week = F648.week_of_min(t.utc[rows])
    out = dict(cnt=cnt, n_events=int(rows.size), trades={}, spr_med=float(np.median(t.spr)))
    for kk, k in enumerate(KS_B):
        c = bc[:, kk]
        tr = (c >= 1) & (c <= 3)
        out["trades"][k] = dict(off=off[tr].astype(np.int8), week=week[tr].astype(np.int32), code=c[tr].astype(np.int8),
                                gross=bg[tr, kk].astype(np.float64), cost_act=bcost[tr, kk].astype(np.float64),
                                cost_touch=t.spr[rows[tr]].astype(np.float64), sday=(t.smin[rows[tr]] // 1440).astype(np.int32),
                                uhour=((t.utc[rows[tr]] % 1440) // 60).astype(np.int8))
        out["trades"][k]["n_noentry"] = int((c == 0).sum())
        out["trades"][k]["n_outside"] = int((c == 4).sum())
    out["ent_mean_abs"] = float(np.mean(np.abs(ent))) if ent.size else float("nan")
    return out


# --- B: rank inference ----------------------------------------------------------------------------------------------------------

def rank_low(value: float, dist: np.ndarray) -> float:
    d = np.asarray(dist, dtype=float)
    d = d[np.isfinite(d)]
    return (1.0 + float(np.sum(d <= value))) / (d.size + 1.0)


def rank_high(value: float, dist: np.ndarray) -> float:
    d = np.asarray(dist, dtype=float)
    d = d[np.isfinite(d)]
    return (1.0 + float(np.sum(d >= value))) / (d.size + 1.0)


def zscore(value: float, dist: np.ndarray) -> float:
    d = np.asarray(dist, dtype=float)
    d = d[np.isfinite(d)]
    sd = d.std()
    return float((value - d.mean()) / sd) if sd > 0 else float("nan")


def prev_of(cnt_k: np.ndarray) -> np.ndarray:
    """cnt_k (100, 3) -> p_rev per offset, percent."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return 100.0 * cnt_k[:, 0] / (cnt_k[:, 0] + cnt_k[:, 1])


def ba_cell(cnt: np.ndarray, kk: int) -> dict:
    c = cnt[:, kk, :]
    pv = prev_of(c)
    far = pv[list(FAR)]
    pair_c = c[list(FAR_PAIRS), :] + c[[o + 50 for o in FAR_PAIRS], :]
    pv_pairs = prev_of(pair_c)
    rc = c[0] + c[50]
    with np.errstate(invalid="ignore", divide="ignore"):
        p_round = 100.0 * rc[0] / (rc[0] + rc[1])
    n_far_mean = float(np.mean(c[list(FAR), 0] + c[list(FAR), 1]))
    return dict(n00=int(c[0, 0] + c[0, 1]), n50=int(c[50, 0] + c[50, 1]), n_far_mean=n_far_mean,
                p00=float(pv[0]), p50=float(pv[50]), p_round=float(p_round), far_mean=float(np.nanmean(far)), far_sd=float(np.nanstd(far)),
                eff00=float(pv[0] - np.nanmean(far)), eff50=float(pv[50] - np.nanmean(far)),
                plow00=rank_low(pv[0], far), plow50=rank_low(pv[50], far), z00=zscore(pv[0], far), z50=zscore(pv[50], far),
                plow_round=rank_low(p_round, pv_pairs), z_round=zscore(p_round, pv_pairs),
                sd_binom=float(100 * np.sqrt(0.25 / max(n_far_mean, 1.0))))


def plant_ba(cnt_pooled: np.ndarray, seed: int) -> dict:
    kk = KS_A.index(K_PRIMARY)
    c = cnt_pooled[:, kk, :].copy()
    others = [o for o in FAR if o not in (PLANT_OFF, PLANT_OFF + 50)]
    rng = np.random.default_rng(seed)
    out = {}
    for q in PLANT_Q_A:
        hits, effs = 0, []
        for _ in range(PLANT_DRAWS):
            x = c.copy()
            f = rng.binomial(int(x[PLANT_OFF, 0]), q)
            x[PLANT_OFF, 0] -= f
            x[PLANT_OFF, 1] += f
            pv = prev_of(x)
            hits += int(rank_low(pv[PLANT_OFF], pv[others]) <= 0.05)
            effs.append(pv[PLANT_OFF] - np.nanmean(pv[others]))
        out["%g" % q] = dict(share=hits / float(PLANT_DRAWS), eff=float(np.mean(effs)))
    return out


def bb_offsets(tr: dict) -> tuple:
    """Per-offset trade count and gross sum."""
    off = tr["off"].astype(np.int64)
    return np.bincount(off, minlength=100).astype(float), np.bincount(off, weights=tr["gross"], minlength=100)


def bb_cell(tr: dict, k: int, seed: int) -> dict:
    off = tr["off"].astype(np.int64)
    n_o, g_o = bb_offsets(tr)
    with np.errstate(invalid="ignore", divide="ignore"):
        mg = g_o / n_o
        pair_mg = (g_o[list(FAR_PAIRS)] + g_o[[o + 50 for o in FAR_PAIRS]]) / (n_o[list(FAR_PAIRS)] + n_o[[o + 50 for o in FAR_PAIRS]])
    far = mg[list(FAR)]
    out = dict(k=k)
    for fam, offs in (("R00", (0,)), ("R50", (50,)), ("ROUND", (0, 50)), ("FAR", FAR)):
        m = np.isin(off, offs)
        if m.sum() < 5:
            out[fam] = dict(n=int(m.sum()))
            continue
        g = tr["gross"][m]
        ca, ct = tr["cost_act"][m], tr["cost_touch"][m]
        wk = tr["week"][m]
        c = tr["code"][m]
        ra = F648.rule_stat(g, ca, wk, seed=seed)
        rt = F648.rule_stat(g, ct, wk, seed=seed)
        out[fam] = dict(n=int(m.sum()), take=float(np.mean(c == 1)), stop=float(np.mean(c == 2)), tout=float(np.mean(c == 3)),
                        gross=ra["gross"], t_g=ra["t_g"], cost_act=ra["cost"], net_sp_act=ra["net_sp"], t_net_act=ra["t_net"],
                        cost_touch=rt["cost"], net_sp_touch=rt["net_sp"], t_net_touch=rt["t_net"])
    if "gross" in out.get("R00", {}):
        out["R00"]["phigh"] = rank_high(out["R00"]["gross"], far)
        out["R00"]["z"] = zscore(out["R00"]["gross"], far)
    if "gross" in out.get("R50", {}):
        out["R50"]["phigh"] = rank_high(out["R50"]["gross"], far)
        out["R50"]["z"] = zscore(out["R50"]["gross"], far)
    if "gross" in out.get("ROUND", {}):
        out["ROUND"]["phigh"] = rank_high(out["ROUND"]["gross"], pair_mg)
        out["ROUND"]["z"] = zscore(out["ROUND"]["gross"], pair_mg)
        if "gross" in out.get("FAR", {}):
            out["ROUND"]["d_far"] = out["ROUND"]["gross"] - out["FAR"]["gross"]
            out["ROUND"]["d_far_sp"] = out["ROUND"]["d_far"] / out["ROUND"]["cost_act"] if out["ROUND"]["cost_act"] > 0 else float("nan")
    out["far_sd"] = float(np.nanstd(far))
    out["n_noentry"] = int(tr.get("n_noentry", 0))
    out["n_outside"] = int(tr.get("n_outside", 0))
    return out


def plant_bb(tr: dict, k: int, seed: int) -> dict:
    off = tr["off"].astype(np.int64)
    n_o, g_o = bb_offsets(tr)
    stops = np.flatnonzero((off == PLANT_OFF) & (tr["code"] == 2))
    others = [o for o in FAR if o not in (PLANT_OFF, PLANT_OFF + 50)]
    rng = np.random.default_rng(seed)
    out = {}
    for q in PLANT_Q_B:
        hits, effs = 0, []
        for _ in range(PLANT_DRAWS):
            f = rng.binomial(stops.size, q)
            g = g_o.copy()
            g[PLANT_OFF] += 2.0 * k * f
            with np.errstate(invalid="ignore", divide="ignore"):
                mg = g / n_o
            hits += int(rank_high(mg[PLANT_OFF], mg[others]) <= 0.05)
            effs.append(mg[PLANT_OFF] - np.nanmean(mg[others]))
        out["%g" % q] = dict(share=hits / float(PLANT_DRAWS), eff=float(np.mean(effs)))
    return out


ROT_DRAWS = 20


def plant_ba_rot(cnt_pooled: np.ndarray, seed: int) -> dict:
    """SUPPLEMENT (added after the mini-run, not in the fixed definition): the B-a plant rotated over EVERY far offset o, ranked among
    the far offsets other than o and o +- 50, ROT_DRAWS draws each; the q = 0 row is the false-alarm rate of the rank test."""
    kk = KS_A.index(K_PRIMARY)
    c = cnt_pooled[:, kk, :]
    rng = np.random.default_rng(seed)
    out = {}
    for q in PLANT_Q_A:
        hits, n_ = 0, 0
        for o in FAR:
            others = [x for x in FAR if x not in (o, (o + 50) % 100)]
            for _ in range(ROT_DRAWS):
                x = c.copy()
                f = rng.binomial(int(x[o, 0]), q)
                x[o, 0] -= f
                x[o, 1] += f
                pv = prev_of(x)
                hits += int(rank_low(pv[o], pv[others]) <= 0.05)
                n_ += 1
        out["%g" % q] = hits / float(n_)
    return out


def plant_bb_rot(tr: dict, k: int, seed: int) -> dict:
    """SUPPLEMENT: the B-b plant rotated over every far offset (stops -> takes), as plant_ba_rot."""
    off = tr["off"].astype(np.int64)
    n_o, g_o = bb_offsets(tr)
    n_stop = np.bincount(off[tr["code"] == 2], minlength=100)
    rng = np.random.default_rng(seed)
    out = {}
    for q in PLANT_Q_B:
        hits, n_ = 0, 0
        for o in FAR:
            others = [x for x in FAR if x not in (o, (o + 50) % 100)]
            for _ in range(ROT_DRAWS):
                g = g_o.copy()
                g[o] += 2.0 * k * rng.binomial(int(n_stop[o]), q)
                with np.errstate(invalid="ignore", divide="ignore"):
                    mg = g / n_o
                hits += int(rank_high(mg[o], mg[others]) <= 0.05)
                n_ += 1
        out["%g" % q] = hits / float(n_)
    return out


def concat_trades(parts: list) -> dict:
    keys = ("off", "week", "code", "gross", "cost_act", "cost_touch", "sday", "uhour")
    out = {k: np.concatenate([p[k] for p in parts]) for k in keys}
    out["n_noentry"] = sum(p["n_noentry"] for p in parts)
    out["n_outside"] = sum(p["n_outside"] for p in parts)
    return out


def section_b(evs: dict, seed: int = SEED) -> dict:
    """evs: {pair: pair_events(...)} of the available pairs, in PAIRS_B order."""
    out = {"pairs": {}, "pooled": {}}
    pairs = [p for p in PAIRS_B if p in evs]
    if not pairs:
        return out
    for p in pairs:
        e = evs[p]
        out["pairs"][p] = dict(n_events=e["n_events"], ent_mean_abs=e["ent_mean_abs"],
                               ba={"k%d" % k: ba_cell(e["cnt"], kk) for kk, k in enumerate(KS_A)},
                               bb={"k%d" % k: bb_cell(e["trades"][k], k, seed) for k in KS_B})
    cnt = sum(evs[p]["cnt"] for p in pairs)
    out["pooled"]["ba"] = {"k%d" % k: ba_cell(cnt, kk) for kk, k in enumerate(KS_A)}
    out["pooled"]["plant_ba"] = plant_ba(cnt, seed + 1)
    out["pooled"]["plant_ba_rot"] = plant_ba_rot(cnt, seed + 4)
    out["pooled"]["plant_bb_rot"] = {}
    out["pooled"]["bb"] = {}
    out["pooled"]["plant_bb"] = {}
    for k in KS_B:
        tr = concat_trades([evs[p]["trades"][k] for p in pairs])
        out["pooled"]["bb"]["k%d" % k] = bb_cell(tr, k, seed + 2)
        out["pooled"]["plant_bb"]["k%d" % k] = plant_bb(tr, k, seed + 3)
        out["pooled"]["plant_bb_rot"]["k%d" % k] = plant_bb_rot(tr, k, seed + 5)
    out["scored_pairs"] = pairs
    out["diag"] = b_diag(evs, pairs, seed + 6)
    return out


BAD_DAYS = {"AUDNZD": ("2026-02-23",)}       # server days with a stuck bid found after the run (diagnostic only)


def sub_trades(tr: dict, m: np.ndarray) -> dict:
    out = {k: tr[k][m] for k in ("off", "week", "code", "gross", "cost_act", "cost_touch", "sday", "uhour")}
    out["n_noentry"] = 0
    out["n_outside"] = 0
    return out


def b_diag(evs: dict, pairs: list, seed: int) -> dict:
    """POST-HOC DIAGNOSTICS (not in the definition, not scored): the breakout without touches in wide-spread minutes (touch-minute spread
    > 2x the pair's median minute spread) and without the 20-22 UTC hours; AUDNZD without its stuck-bid day; the share of such touches."""
    out = {}
    for k in KS_B:
        parts_n, parts_h, share_w, share_h = [], [], {}, {}
        for p in pairs:
            tr = evs[p]["trades"][k]
            narrow = tr["cost_touch"] <= 2.0 * evs[p]["spr_med"]
            share_w[p] = float(1.0 - narrow.mean())
            hrs = ~np.isin(tr["uhour"], (20, 21, 22))
            share_h[p] = float(1.0 - hrs.mean())
            parts_n.append(sub_trades(tr, narrow))
            parts_h.append(sub_trades(tr, hrs))
        out["k%d" % k] = dict(narrow=bb_cell(concat_trades(parts_n), k, seed), no2022=bb_cell(concat_trades(parts_h), k, seed),
                              share_wide=share_w, share_2022=share_h)
    for p, days in BAD_DAYS.items():
        if p not in evs:
            continue
        bad = np.array([(dt.date.fromisoformat(d) - dt.date(1970, 1, 1)).days for d in days], dtype=np.int32)
        out["bad_" + p] = {}
        for k in KS_B:
            tr = evs[p]["trades"][k]
            m = ~np.isin(tr["sday"], bad)
            out["bad_" + p]["k%d" % k] = dict(n_dropped=int((~m).sum()), cell=bb_cell(sub_trades(tr, m), k, seed))
    return out


# --- F: Japanese calendar and gotobi -----------------------------------------------------------------------------------------------

VERNAL = {2009: 20, 2010: 21, 2011: 21, 2012: 20, 2013: 20, 2014: 21, 2015: 21, 2016: 20, 2017: 20, 2018: 21, 2019: 21,
          2020: 20, 2021: 20, 2022: 21, 2023: 21, 2024: 20, 2025: 20, 2026: 20, 2027: 21}
AUTUMN = {2009: 23, 2010: 23, 2011: 23, 2012: 22, 2013: 23, 2014: 23, 2015: 23, 2016: 22, 2017: 23, 2018: 23, 2019: 23,
          2020: 22, 2021: 23, 2022: 23, 2023: 23, 2024: 22, 2025: 23, 2026: 23, 2027: 23}


def nth_monday(y: int, m: int, n: int) -> dt.date:
    d = dt.date(y, m, 1)
    d += dt.timedelta(days=(7 - d.weekday()) % 7)
    return d + dt.timedelta(days=7 * (n - 1))


def jp_national_holidays(y: int) -> set:
    h = {dt.date(y, 1, 1), dt.date(y, 2, 11), dt.date(y, 4, 29), dt.date(y, 5, 3), dt.date(y, 5, 4), dt.date(y, 5, 5),
         dt.date(y, 11, 3), dt.date(y, 11, 23), nth_monday(y, 1, 2), nth_monday(y, 9, 3), dt.date(y, 3, VERNAL[y]),
         dt.date(y, 9, AUTUMN[y])}
    if y <= 2018:
        h.add(dt.date(y, 12, 23))
    if y >= 2020:
        h.add(dt.date(y, 2, 23))
    if y == 2020:
        h |= {dt.date(2020, 7, 23), dt.date(2020, 7, 24), dt.date(2020, 8, 10)}
    elif y == 2021:
        h |= {dt.date(2021, 7, 22), dt.date(2021, 7, 23), dt.date(2021, 8, 8)}
    else:
        h.add(nth_monday(y, 7, 3))
        h.add(nth_monday(y, 10, 2))
        if y >= 2016:
            h.add(dt.date(y, 8, 11))
    if y == 2019:
        h |= {dt.date(2019, 4, 30), dt.date(2019, 5, 1), dt.date(2019, 5, 2), dt.date(2019, 10, 22)}
    for d in sorted(h):                      # citizens' holiday: a weekday between two holidays
        mid = d + dt.timedelta(days=1)
        if (d + dt.timedelta(days=2)) in h and mid not in h and mid.weekday() != 6:
            h.add(mid)
    for d in sorted(h):                      # substitute holiday
        if d.weekday() == 6:
            x = d + dt.timedelta(days=1)
            while x in h:
                x += dt.timedelta(days=1)
            h.add(x)
    return h


_HOL_CACHE: dict = {}


def jp_closed(d: dt.date) -> bool:
    """A Japanese national holiday or the bank closure Dec 31 / Jan 2 / Jan 3."""
    y = d.year
    if y not in _HOL_CACHE:
        _HOL_CACHE[y] = jp_national_holidays(y) | {dt.date(y, 12, 31), dt.date(y, 1, 2), dt.date(y, 1, 3)}
    return d in _HOL_CACHE[y]


def tokyo_biz(d: dt.date) -> bool:
    return d.weekday() < 5 and not jp_closed(d)


def gotobi_days_j(y: int, m: int) -> dict:
    out = {}
    for k in (5, 10, 15, 20, 25):
        x = dt.date(y, m, k)
        while not tokyo_biz(x):
            x -= dt.timedelta(days=1)
        out.setdefault(x, "d%02d" % k)
    x = dt.date(y, m, calendar.monthrange(y, m)[1])
    while not tokyo_biz(x):
        x -= dt.timedelta(days=1)
    out[x] = "last"
    return out


def gotobi_obs_j(t, lo: str, hi: str) -> dict:
    a = dt.date.fromisoformat(lo)
    b = dt.date.fromisoformat(hi)
    days = []
    d = a
    while d < b:
        if tokyo_biz(d):
            days.append(d)
        d += dt.timedelta(days=1)
    gset = set()
    for y in range(a.year, b.year + 1):
        for m in range(1, 13):
            gset |= set(gotobi_days_j(y, m))
    q = np.array([F648.jst_targets(x) for x in days], dtype=np.int64).reshape(-1, 3)
    idx = [F648.point_at(t, q[:, k]) for k in range(3)]
    # y2 needs p1 and p2 only (the definition); a missing p0 (winter Mondays: Robo opens the week at server 00:05 = 22:05 UTC, after
    # 07:00 JST) blanks the reference y1 but keeps the day (found by the mini-run, 03.11)
    ok = (idx[1] >= 0) & (idx[2] >= 0)
    p = [np.where(i >= 0, t.l2[np.maximum(i, 0)], 0) for i in idx]
    s = [np.where(i >= 0, t.ls[np.maximum(i, 0)], 0) / 10.0 for i in idx]
    y1 = np.where(idx[0] >= 0, (p[1] - p[0]) / PIPU, np.nan)
    y2 = (p[2] - p[1]) / PIPU
    g = np.array([x in gset for x in days], dtype=bool)
    mon = np.array([x.year * 12 + x.month - 1 for x in days], dtype=np.int64)
    wd = np.array([x.weekday() for x in days], dtype=np.int64)
    return dict(days=np.array([x.toordinal() for x in days], dtype=np.int64)[ok], g=g[ok], mon=mon[ok], wd=wd[ok], y1=y1[ok],
                y2=y2[ok], c1=((s[0] + s[1]) / 2)[ok], c2=((s[1] + s[2]) / 2)[ok], n_days=len(days), n_drop=int((~ok).sum()),
                n_drop_g=int((~ok & g).sum()), n_g_all=int(g.sum()), n_no_p0=int((ok & (idx[0] < 0)).sum()))


def strat_parts(y, g, wd, blocks):
    """Per (block, weekday) sums: (n_blocks, 5 * 4) of sum_g, n_g, sum_o, n_o."""
    u, inv = F648.block_index(blocks)
    S = np.zeros((u.size, 5, 4))
    for w in range(5):
        m = wd == w
        S[:, w, 0] = np.bincount(inv[m], weights=np.where(g[m], y[m], 0.0), minlength=u.size)
        S[:, w, 1] = np.bincount(inv[m], weights=g[m].astype(float), minlength=u.size)
        S[:, w, 2] = np.bincount(inv[m], weights=np.where(~g[m], y[m], 0.0), minlength=u.size)
        S[:, w, 3] = np.bincount(inv[m], weights=(~g[m]).astype(float), minlength=u.size)
    return u, S.reshape(u.size, 20)


def strat_from_totals(T: np.ndarray) -> np.ndarray:
    """T (..., 20) -> weekday-matched difference weighted by the gotobi count."""
    T = T.reshape(T.shape[:-1] + (5, 4))
    with np.errstate(invalid="ignore", divide="ignore"):
        dw = T[..., 0] / T[..., 1] - T[..., 2] / T[..., 3]
    ok = (T[..., 1] > 0) & (T[..., 3] > 0)
    w = np.where(ok, T[..., 1], 0.0)
    num = np.where(ok, dw * w, 0.0).sum(axis=-1)
    den = w.sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return num / den


def strat_stat(y, g, wd, blocks, W=None, B: int = BOOT, seed: int = SEED) -> dict:
    y = np.asarray(y, dtype=float)
    g = np.asarray(g, dtype=bool)
    u, S = strat_parts(y, g, wd, blocks)
    e = float(strat_from_totals(S.sum(axis=0)))
    if W is None:
        W = F648.boot_W(u.size, B, seed)
    eb = strat_from_totals(W @ S)
    sd, tt = F648.tstat(e, eb)
    return dict(e=e, sd=sd, t=tt, n_g=int(g.sum()), n_o=int((~g).sum()))


def placebo_masks_f(day_ord: np.ndarray, g: np.ndarray, draws: int, seed: int) -> list:
    """Masks over DAYS (unique ordinals): in each (month, weekday) as many random business days as it has gotobi days."""
    rng = np.random.default_rng(seed)
    dd = [dt.date.fromordinal(int(x)) for x in day_ord]
    key = np.array([(x.year * 12 + x.month) * 10 + x.weekday() for x in dd], dtype=np.int64)
    groups = [(np.flatnonzero(key == k_), int(g[key == k_].sum())) for k_ in np.unique(key)]
    out = []
    for _ in range(draws):
        mk = np.zeros(day_ord.size, dtype=bool)
        for ix, ng in groups:
            if ng and ix.size >= ng:
                mk[rng.choice(ix, ng, replace=False)] = True
        out.append(mk)
    return out


def f_block(obs_list: list, seed: int, plant: bool) -> dict:
    """Stats on stacked rows of one or more crosses (each obs dict); placebo masks on the union of days."""
    y2 = np.concatenate([o["y2"] for o in obs_list])
    y1 = np.concatenate([o["y1"] for o in obs_list])
    g = np.concatenate([o["g"] for o in obs_list])
    wd = np.concatenate([o["wd"] for o in obs_list])
    mon = np.concatenate([o["mon"] for o in obs_list])
    days = np.concatenate([o["days"] for o in obs_list])
    c2 = np.concatenate([o["c2"] for o in obs_list])
    res = dict(n_rows=int(y2.size), n_g=int(g.sum()), n_o=int((~g).sum()))
    if g.sum() < 5:
        return res
    res["E2"] = strat_stat(y2, g, wd, mon, seed=seed)
    res["E2_plain"] = F648.diff_stat(y2, g, mon, seed=seed + 1)
    m1 = np.isfinite(y1)
    res["E1"] = strat_stat(y1[m1], g[m1], wd[m1], mon[m1], seed=seed + 2)
    res["mean_y2_g"] = float(y2[g].mean())
    res["mean_y2_o"] = float(y2[~g].mean())
    res["fade"] = F648.rule_stat(-y2[g], c2[g], mon[g], seed=seed + 3)
    res["cost_all"] = float(c2.mean())
    ud, inv = np.unique(days, return_inverse=True)
    gd = np.zeros(ud.size, dtype=bool)
    gd[inv[g]] = True
    masks = placebo_masks_f(ud, gd, PLACEBO_DRAWS, seed + 4)
    u, S0 = strat_parts(y2, g, wd, mon)
    pe = []
    for mk in masks:
        m = mk[inv]
        _u, S = strat_parts(y2, m, wd, mon)
        pe.append(float(strat_from_totals(S.sum(axis=0))))
    pe = np.array(pe)
    e = res["E2"]["e"]
    res["placebo"] = dict(draws=len(masks), p_low=float(np.mean(pe <= e)), p_two=float(np.mean(np.abs(pe) >= abs(e))),
                          sd=float(np.nanstd(pe)))
    if plant:
        W = F648.boot_W(u.size, PLANT_BOOT, seed + 5)
        det = {}
        for s in PLANT_F:
            hits = 0
            for mk in masks[:PLANT_DRAWS]:
                m = mk[inv]
                st = strat_stat(y2 - np.where(m, s, 0.0), m, wd, mon, W=W)
                hits += int(st["t"] <= -2)
            det["%g" % s] = hits / float(min(PLANT_DRAWS, len(masks)))
        res["plant"] = det
    return res


def f_obs(t) -> dict:
    return gotobi_obs_j(t.slice(F648.ep_min(F_LO) - 1440, F648.ep_min(F_HI) + 1440), F_LO, F_HI)


def section_f(obs: dict, seed: int = SEED) -> dict:
    """obs: {pair: f_obs(tape)} of the available crosses and USDJPY."""
    out = {"crosses": {}, "obs_meta": {}}
    for p in CROSSES_F + (REF_F,):
        o = obs.get(p)
        if o is None:
            continue
        out["obs_meta"][p] = dict(n_days=o["n_days"], n_drop=o["n_drop"], n_drop_g=o["n_drop_g"], n_g_all=o["n_g_all"], n_no_p0=o["n_no_p0"])
        out["crosses"][p] = f_block([o], seed, plant=False)
    have = [p for p in CROSSES_F if p in obs]
    if have:
        out["pooled"] = f_block([obs[p] for p in have], seed + 10, plant=True)
        out["pooled_pairs"] = have
        out["diag"] = f_diag(obs, have, seed + 20)
    return out


def f_diag(obs: dict, have: list, seed: int) -> dict:
    """POST-HOC DIAGNOSTICS (not in the definition, not scored): pooled E2 and fade without 2024-08-05 (a gotobi Monday, the JPY
    unwind); pooled E2 per calendar year; the correlation of each cross's y2 with USDJPY's y2 on the same days."""
    out = {}
    drop = dt.date(2024, 8, 5).toordinal()
    sub = []
    for p in have:
        o = obs[p]
        m = o["days"] != drop
        sub.append({k: (v[m] if isinstance(v, np.ndarray) and v.shape[:1] == m.shape else v) for k, v in o.items()})
    y = np.concatenate([o["y2"] for o in sub])
    g = np.concatenate([o["g"] for o in sub])
    wd = np.concatenate([o["wd"] for o in sub])
    mon = np.concatenate([o["mon"] for o in sub])
    c2 = np.concatenate([o["c2"] for o in sub])
    out["no_20240805"] = dict(E2=strat_stat(y, g, wd, mon, seed=seed), fade=F648.rule_stat(-y[g], c2[g], mon[g], seed=seed + 1),
                              n_dropped=int(sum((obs[p]["days"] == drop).sum() for p in have)))
    y = np.concatenate([obs[p]["y2"] for p in have])
    g = np.concatenate([obs[p]["g"] for p in have])
    wd = np.concatenate([obs[p]["wd"] for p in have])
    mon = np.concatenate([obs[p]["mon"] for p in have])
    yr = mon // 12
    out["by_year"] = {}
    for y_ in np.unique(yr):
        m = yr == y_
        if g[m].sum() >= 10:
            out["by_year"][str(int(y_))] = strat_stat(y[m], g[m], wd[m], mon[m], seed=seed + 2)
    if REF_F in obs:
        r = obs[REF_F]
        out["corr_usdjpy"] = {}
        for p in have:
            o = obs[p]
            common, ia, ib = np.intersect1d(o["days"], r["days"], return_indices=True)
            out["corr_usdjpy"][p] = float(np.corrcoef(o["y2"][ia], r["y2"][ib])[0, 1]) if common.size > 10 else float("nan")
    return out


# --- scoring -------------------------------------------------------------------------------------------------------------------------

def pays(net_sp, t_net) -> bool:
    return bool(net_sp is not None and t_net is not None and np.isfinite(net_sp) and np.isfinite(t_net) and net_sp > 0 and t_net >= 2)


def score(res: dict) -> dict:
    B, F = res.get("B", {}), res.get("F", {})
    sc = {}
    pa = B.get("pooled", {}).get("ba", {}).get("k%d" % K_PRIMARY, {})
    sc["B1"] = dict(hit=bool(pa) and pa.get("plow00", 1) <= 0.05 and pa.get("plow50", 1) <= 0.05,
                    plow00=pa.get("plow00"), plow50=pa.get("plow50"), z00=pa.get("z00"), z50=pa.get("z50"))
    paid = []
    for k in KS_B:
        r = B.get("pooled", {}).get("bb", {}).get("k%d" % k, {}).get("ROUND", {})
        for cst in ("touch", "act"):
            if pays(r.get("net_sp_" + cst), r.get("t_net_" + cst)):
                paid.append("k%d %s" % (k, cst))
    have_b = bool(B.get("pooled", {}).get("bb"))
    sc["B2"] = dict(hit=have_b and not paid, paid=paid,
                    cells={"k%d" % k: {c: (B.get("pooled", {}).get("bb", {}).get("k%d" % k, {}).get("ROUND", {}).get("net_sp_" + c),
                                           B.get("pooled", {}).get("bb", {}).get("k%d" % k, {}).get("ROUND", {}).get("t_net_" + c))
                                       for c in ("touch", "act")} for k in KS_B})
    e2 = F.get("pooled", {}).get("E2", {})
    sc["F1"] = dict(hit=bool(e2) and e2.get("e", 0) < 0 and e2.get("t", 0) < -2, e=e2.get("e"), t=e2.get("t"))
    paid_f = [p for p in CROSSES_F if pays(F.get("crosses", {}).get(p, {}).get("fade", {}).get("net_sp"),
                                           F.get("crosses", {}).get(p, {}).get("fade", {}).get("t_net"))]
    have_f = any(p in F.get("crosses", {}) for p in CROSSES_F)
    sc["F2"] = dict(hit=have_f and not paid_f, paid=paid_f)
    cand = []
    if have_f and paid_f:
        cand.append("F fade pays on " + ",".join(paid_f))
    if sc["B1"]["hit"]:
        pairs = B.get("scored_pairs", [])
        for k in KS_B:
            r = B.get("pooled", {}).get("bb", {}).get("k%d" % k, {}).get("ROUND", {})
            npos = sum(1 for p in pairs if B["pairs"][p]["bb"]["k%d" % k].get("ROUND", {}).get("d_far", -1) > 0)
            if r.get("phigh", 1) <= 0.05 and npos >= 12:
                cand.append("B ROUND breakout k%d above the far pairs (p_high %.3f, %d of %d pairs positive)" % (
                    k, r.get("phigh"), npos, len(pairs)))
    sc["Z"] = dict(hit=not cand, candidates=cand)
    return sc


def leg_words(res: dict) -> dict:
    out = {}
    B, F = res.get("B", {}), res.get("F", {})
    pairs = B.get("scored_pairs", [])
    if pairs:
        eff = {p: B["pairs"][p]["ba"]["k%d" % K_PRIMARY]["eff00"] for p in pairs}
        out["Ba_R00_k10"] = LL.judge(eff, material=None, name="B-a R00 p_rev minus far mean, pp, k = 10")
        eff = {p: B["pairs"][p]["ba"]["k%d" % K_PRIMARY]["eff50"] for p in pairs}
        out["Ba_R50_k10"] = LL.judge(eff, material=None, name="B-a R50 p_rev minus far mean, pp, k = 10")
        for k in KS_B:
            eff = {p: B["pairs"][p]["bb"]["k%d" % k].get("ROUND", {}).get("d_far_sp", float("nan")) for p in pairs}
            out["Bb_ROUND_k%d" % k] = LL.judge(eff, material=1.0, name="B-b ROUND minus FAR breakout gross, spreads, k = %d" % k)
    cr = [p for p in CROSSES_F if p in F.get("crosses", {})]
    if cr:
        eff = {p: F["crosses"][p].get("E2", {}).get("e", float("nan")) for p in cr}
        out["F_E2"] = LL.judge(eff, material=None, name="F E2 weekday-matched, pips")
        eff = {p: F["crosses"][p].get("fade", {}).get("net_sp", float("nan")) for p in cr}
        out["F_fade"] = LL.judge(eff, material=1.0, name="F fade net, spreads")
    return out


# --- analysis and report ---------------------------------------------------------------------------------------------------------------

def analyse(seed: int = SEED) -> dict:
    """One tape in memory at a time: its meta, clock, B events and F observations are kept, the minute rows dropped."""
    res = {"meta": {}, "clock": {}}
    evs, obs = {}, {}
    t0 = time.time()
    for p in PAIRS_B + (REF_F,):
        t, st = load_pair(p)
        if t is None:
            res["meta"][p] = dict(status=st)
            print("%s: %s" % (p, st), flush=True)
            continue
        res["meta"][p] = dict(status="ok", files=list(t.meta.get("files", [])), ticks=int(t.meta["ticks"][0]), rows=int(t.smin.size),
                              bad=int(t.meta["bad"][0]), nonint=int(t.meta["nonint"][0]),
                              first=time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(t.utc[0]) * 60)),
                              last=time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(t.utc[-1]) * 60)),
                              spread_med=float(np.median(t.spr)))
        res["clock"][p] = clock_check(t)
        if p in PAIRS_B:
            evs[p] = pair_events(t.slice(F648.ep_min(TAPE_LO), F648.ep_min(TAPE_HI)))
        if p in CROSSES_F or p == REF_F:
            obs[p] = f_obs(t)
        print("%s: %d rows, %d B events, %.0f s" % (p, t.smin.size, evs.get(p, {}).get("n_events", 0), time.time() - t0), flush=True)
        del t
    res["B"] = section_b(evs, seed)
    print("B done %.0f s" % (time.time() - t0), flush=True)
    res["F"] = section_f(obs, seed)
    print("F done %.0f s" % (time.time() - t0), flush=True)
    res["score"] = score(res)
    res["words"] = leg_words(res)
    return res


fmt = F648.fmt


def render(res: dict, stamp: str, dstamp: str) -> str:
    L = []
    ok_pairs = [p for p in PAIRS_B if res["meta"].get(p, {}).get("status") == "ok"]
    skipped = ["%s %s" % (p, res["meta"].get(p, {}).get("status")) for p in PAIRS_B if res["meta"].get(p, {}).get("status") != "ok"]
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t649_out_of_pair.py --report, %s (time by date); definition fixed %s, sha1 %s; Robo tick tapes "
             "D:/Nevod_tick_cache of %d out-of-pair pairs (2022-06-01..2026-08-01 stored clock, minute rows logs/t649/min/), USDJPY "
             "reference from logs/t648/min/USDJPY_robo.npz; clock: server EET/EEST -> UTC by t587.server_to_utc, checked below; "
             "zero engine; units: pips of the mid and spreads of the same tape" % (stamp, dstamp, def_sha()[:12], len(ok_pairs)))
    L.append("T-649 OUT OF PAIR: ROUND-LEVEL CONTINUATION / BREAKOUT (B) AND GOTOBI POST-FIX FADE ON THE JPY CROSSES (F)")
    L.append("")
    L.append("SKIPPED PAIRS: " + ("; ".join(skipped) if skipped else "none (all 17 tapes present and long enough)"))
    L.append("")
    L.append("== 0. TAPES AND CLOCK ==")
    L.append("  pair     ticks        rows     first(UTC)        last(UTC)         med.spr  open UTC h w/s  Mon00-14  spr-peak h w/s  fix peak w/s")
    for p in PAIRS_B + (REF_F,):
        m = res["meta"].get(p, {})
        if m.get("status") != "ok":
            L.append("  %-7s  %s" % (p, m.get("status")))
            continue
        c = res["clock"].get(p, {})
        fx = ("%s/%s" % (c.get("fix_peak_winter"), c.get("fix_peak_summer"))) if p.endswith("JPY") else "-"
        L.append("  %-7s  %11d  %8d  %s  %s  %6.2f   %2s/%-2s           %5.2f     %2s/%-2s           %s" % (
            p, m["ticks"], m["rows"], m["first"], m["last"], m["spread_med"], c.get("open_utc_hour_winter"), c.get("open_utc_hour_summer"),
            c.get("open_server_monday_0014", float("nan")), c.get("spread_peak_hour_winter"), c.get("spread_peak_hour_summer"), fx))
    L.append("  (expected: week open 22 UTC winter / 21 summer; Robo opens the week at server Monday 00:05, hence the 00:00-00:14 share;")
    L.append("   the JPY fix peak 00:55 UTC in both seasons; spread peak = the NY 17:00 rollover, 22 winter / 21 summer)")
    L.append("")
    B = res.get("B", {})
    if B.get("pooled"):
        L.append("== B-a. REVERSAL SHARE AT ROUND LEVELS vs THE 62 FAR OFFSETS (rank; k = 10 primary) ==")
        L.append("  p_rev in percent; eff = p_rev minus far mean (pp); p_low = (1 + #far <= X) / 63 (ROUND: 31 far pairs, / 32); z vs far")
        for kk in ("k10", "k5", "k20"):
            L.append("  -- %s --" % kk)
            L.append("  pair      n00    n50   n_far  p00   p50   far(sd)      eff00  eff50  p_low00 p_low50 z00    z50    ROUND p_low  z")
            rows = [(p, B["pairs"][p]["ba"][kk]) for p in B.get("scored_pairs", [])] + [("POOLED", B["pooled"]["ba"][kk])]
            for p, c in rows:
                L.append("  %-7s %6d %6d %7.0f  %5.1f %5.1f %5.1f(%4.2f)  %+6.2f %+6.2f  %6.3f  %6.3f %+6.2f %+6.2f  %6.3f %+6.2f" % (
                    p, c["n00"], c["n50"], c["n_far_mean"], c["p00"], c["p50"], c["far_mean"], c["far_sd"], c["eff00"], c["eff50"],
                    c["plow00"], c["plow50"], c["z00"], c["z50"], c["plow_round"], c["z_round"]))
        pl = B["pooled"]["plant_ba"]
        L.append("  planted (offset 37 pooled, share q of REV -> THR, k = 10): " + "; ".join(
            "q %s: eff %+.2f pp, detect %.2f" % (q, v["eff"], v["share"]) for q, v in pl.items()))
        L.append("  SUPPLEMENT (added after the mini-run, not in the fixed definition): the same plant rotated over all 62 far offsets,")
        L.append("    %d draws each, detect share (q = 0 = false-alarm rate of the rank test): " % ROT_DRAWS + "; ".join(
            "q %s: %.3f" % (q, v) for q, v in B["pooled"]["plant_ba_rot"].items()))
        L.append("")
        L.append("== B-b. BREAKOUT RULE (enter next minute in the touch direction, take k beyond L, stop k back, 24 h) ==")
        L.append("  gross pips mid-to-mid; net_sp = (gross - cost) / cost: 'act' = half spread at entry + half at exit, 'touch' = one spread of")
        L.append("  the touch minute; t = week bootstrap (pay test only); p_high / z: R00, R50 among 62 far offsets, ROUND among 31 far pairs;")
        L.append("  d_far = ROUND minus FAR (all far offsets pooled) gross, in spreads (act)")
        for k in KS_B:
            kk = "k%d" % k
            L.append("  -- k = %d --" % k)
            L.append("  pair     n_ROUND take stop tout gross  cost_a net_a  t_a    net_t  t_t   | R00 g  p_hi  | R50 g  p_hi  | ROUND p_hi  z     "
                     "| FAR n   gross  net_a   t_a   | d_far_sp skip_out")
            rows = [(p, B["pairs"][p]["bb"][kk]) for p in B.get("scored_pairs", [])] + [("POOLED", B["pooled"]["bb"][kk])]
            for p, c in rows:
                r, f = c.get("ROUND", {}), c.get("FAR", {})
                r0, r5 = c.get("R00", {}), c.get("R50", {})
                if "gross" not in r or "gross" not in f:
                    L.append("  %-7s  n %s" % (p, r.get("n")))
                    continue
                L.append("  %-7s %7d %4.2f %4.2f %4.2f %+6.2f %6.2f %+6.2f %+6.2f %+6.2f %+5.2f | %+6.2f %5.3f | %+6.2f %5.3f | %5.3f %+5.2f "
                         "| %6d %+6.2f %+6.2f %+6.2f | %+7.3f %6d" % (
                             p, r["n"], r["take"], r["stop"], r["tout"], r["gross"], r["cost_act"], r["net_sp_act"], r["t_net_act"],
                             r["net_sp_touch"], r["t_net_touch"], r0.get("gross", np.nan), r0.get("phigh", np.nan), r5.get("gross", np.nan),
                             r5.get("phigh", np.nan), r["phigh"], r["z"], f["n"], f["gross"], f["net_sp_act"], f["t_net_act"],
                             r.get("d_far_sp", np.nan), c["n_outside"]))
            pl = B["pooled"]["plant_bb"][kk]
            L.append("  planted (offset 37 pooled, share q of stops -> takes): " + "; ".join(
                "q %s: +%.2f pips, detect %.2f" % (q, v["eff"], v["share"]) for q, v in pl.items()))
            L.append("  SUPPLEMENT rotating plant over all 62 far offsets: " + "; ".join(
                "q %s: %.3f" % (q, v) for q, v in B["pooled"]["plant_bb_rot"][kk].items()))
        L.append("")
    if B.get("diag"):
        D = B["diag"]
        L.append("== B-diag. POST-HOC DIAGNOSTICS (added after the run, not in the definition, not scored) ==")
        L.append("  The breakout cost is 3-5x the pairs' median minute spread: touches cluster in wide-spread minutes. Pooled, the same cells")
        L.append("  without touches whose touch-minute spread > 2x the pair's median ('narrow') and without touches at 20-22 UTC ('no2022'):")
        L.append("  k   subset     n_ROUND  ROUND gross cost_a net_a  t_a   p_hi  | FAR n    gross  cost_a net_a | d_far_sp")
        for k in KS_B:
            for nm in ("narrow", "no2022"):
                c = D["k%d" % k][nm]
                r, f = c["ROUND"], c["FAR"]
                L.append("  %-3d %-9s %8d  %+6.2f     %5.2f %+6.2f %+6.2f %5.3f | %7d %+6.2f %5.2f  %+6.2f | %+6.3f" % (
                    k, nm, r["n"], r["gross"], r["cost_act"], r["net_sp_act"], r["t_net_act"], r["phigh"], f["n"], f["gross"],
                    f["cost_act"], f["net_sp_act"], r.get("d_far_sp", np.nan)))
        sw = D["k10"]["share_wide"]
        sh = D["k10"]["share_2022"]
        L.append("  share of k = 10 trades in wide-spread touch minutes / at 20-22 UTC: " + "; ".join(
            "%s %.2f/%.2f" % (p, sw[p], sh[p]) for p in sw))
        for key, v in D.items():
            if key.startswith("bad_"):
                for kk, c in v.items():
                    r = c["cell"].get("ROUND", {})
                    f = c["cell"].get("FAR", {})
                    L.append("  %s without the stuck-bid server day %s, %s: %d trades dropped; ROUND gross %s cost_a %s net_a %s, FAR gross %s" % (
                        key[4:], ",".join(BAD_DAYS[key[4:]]), kk, c["n_dropped"], fmt(r.get("gross")), fmt(r.get("cost_act")),
                        fmt(r.get("net_sp_act")), fmt(f.get("gross"))))
        L.append("")
    F = res.get("F", {})
    if F.get("crosses"):
        L.append("== F. GOTOBI POST-FIX LEG 09:55-12:00 JST, ROBO %s..%s, WITH THE JAPANESE HOLIDAY LIST ==" % (F_LO, F_HI))
        L.append("  E2 = gotobi minus other, same weekday (weighted by gotobi counts), pips; plain = unmatched; t = month bootstrap;")
        L.append("  placebo p_low / sd = weekday-matched random days; fade = sell 09:55, buy 12:00, gotobi days, cost (s1 + s2) / 2")
        L.append("  cross    n_g  n_o   y2_g   y2_o   E2     t      plain  t      plc p_low  plc sd | fade gross  cost  net_sp t_net | E1 ref  t")
        rows = [(p, F["crosses"][p]) for p in CROSSES_F if p in F["crosses"]]
        if F.get("pooled"):
            rows.append(("POOLED5", F["pooled"]))
        if REF_F in F["crosses"]:
            rows.append((REF_F + "*", F["crosses"][REF_F]))
        for p, c in rows:
            if "E2" not in c:
                L.append("  %-8s n_g %s" % (p, c.get("n_g")))
                continue
            e, pl_, fd, e1 = c["E2"], c["E2_plain"], c["fade"], c["E1"]
            L.append("  %-8s %4d %4d  %+6.2f %+6.2f %+6.2f %+6.2f  %+6.2f %+6.2f  %5.3f    %4.2f  | %+6.2f    %5.2f %+6.2f %+5.2f | %+6.2f %+5.2f" % (
                p, e["n_g"], e["n_o"], c["mean_y2_g"], c["mean_y2_o"], e["e"], e["t"], pl_["e"], pl_["t"], c["placebo"]["p_low"],
                c["placebo"]["sd"], fd["gross"], fd["cost"], fd["net_sp"], fd["t_net"], e1["e"], e1["t"]))
        L.append("  (* USDJPY = the T-648 in-sample tape, reference only; POOLED5 = the five crosses, rows (cross, day), month blocks)")
        if F.get("pooled", {}).get("plant"):
            L.append("  planted (pooled crosses, s pips off y2 on placebo days, detection t <= -2): " + "; ".join(
                "s %s: %.2f" % (s, v) for s, v in F["pooled"]["plant"].items()))
        if F.get("diag"):
            D = F["diag"]
            a = D["no_20240805"]
            L.append("  POST-HOC DIAGNOSTICS (not in the definition, not scored): pooled without 2024-08-05 (%d rows): E2 %s t %s, fade net_sp %s t %s;" % (
                a["n_dropped"], fmt(a["E2"]["e"]), fmt(a["E2"]["t"]), fmt(a["fade"]["net_sp"]), fmt(a["fade"]["t_net"])))
            L.append("    pooled E2 by year: " + "; ".join("%s %s (t %s, n_g %d)" % (y_, fmt(v["e"]), fmt(v["t"]), v["n_g"])
                                                       for y_, v in D["by_year"].items()))
            if D.get("corr_usdjpy"):
                L.append("    corr of the cross y2 with USDJPY y2, same days: " + "; ".join("%s %.2f" % (p, v) for p, v in D["corr_usdjpy"].items()))
        om = F.get("obs_meta", {})
        L.append("  days: " + "; ".join("%s %d business days, %d dropped (%d gotobi), %d without the 07:00 JST point (y1 only)" % (
            p, v["n_days"], v["n_drop"], v["n_drop_g"], v["n_no_p0"]) for p, v in om.items()))
        L.append("")
    sc = res.get("score", {})
    L.append("== SCORES (predict_1103, scoring fixed in the definition) ==")
    b1 = sc.get("B1", {})
    L.append("  B1 (p=0.60) %s: pooled k = 10 p_low R00 %s, R50 %s (z %s / %s)" % (
        "HIT" if b1.get("hit") else "MISS", fmt(b1.get("plow00"), "%.3f"), fmt(b1.get("plow50"), "%.3f"), fmt(b1.get("z00")), fmt(b1.get("z50"))))
    b2 = sc.get("B2", {})
    L.append("  B2 (p=0.75) %s: pooled ROUND breakout net_sp / t: %s; paying cells: %s" % (
        "HIT" if b2.get("hit") else "MISS", "; ".join("%s %s %s / %s" % (k, c, fmt(v[0]), fmt(v[1])) for k, d in b2.get("cells", {}).items()
                                                       for c, v in d.items()), ", ".join(b2.get("paid", [])) or "none"))
    f1 = sc.get("F1", {})
    L.append("  F1 (p=0.45) %s: pooled crosses E2 %s pips, t %s" % ("HIT" if f1.get("hit") else "MISS", fmt(f1.get("e")), fmt(f1.get("t"))))
    f2 = sc.get("F2", {})
    L.append("  F2 (p=0.80) %s: crosses whose fade pays: %s" % ("HIT" if f2.get("hit") else "MISS", ", ".join(f2.get("paid", [])) or "none"))
    z = sc.get("Z", {})
    L.append("  Z  (p=0.85) %s: candidates: %s" % ("HIT" if z.get("hit") else "MISS", "; ".join(z.get("candidates", [])) or "none"))
    L.append("")
    L.append("== PER-LEG WORD (leg_or_law.judge) ==")
    for k, v in res.get("words", {}).items():
        L.append("  %-12s %s  (%s; sign %s of %s, p %s, top %s)" % (k, v.get("verdict"), v.get("name", ""), v.get("pos"),
                                                                   v.get("n_signed"), fmt(v.get("p_sign"), "%.3f"), v.get("top_leg")))
    L.append("")
    L.append("== LIMITS ==")
    L.extend(LIMITS)
    L.append("")
    L.append(DEFINITION)
    return "\n".join(L) + "\n"


LIMITS = (
    "DEBT (owner T-649, its reader): B is computed on minute rows; the order of ticks inside a row is unknown, so a row reaching both",
    "  levels counts THR (B-a) / stop (B-b). The T-648 reader's tick rebuild moved the B cells by at most 0.8 pp; a tick-level recount",
    "  of a sample of pairs cures it.",
    "DEBT (owner T-649, its reader): the take and the stop exit AT the level (no slippage past it); a stop row that gaps through S is",
    "  booked at S, in the rule's favour, equally for ROUND and FAR.",
    "ГРАНИЦА КОРПУСА: one Robo tape of about 4 years per pair; the 17 pairs share currencies and dates (five carry JPY, five GBP), so",
    "  17 legs are fewer than 17 independent paths; the JPY crosses of F are not independent of each other nor of USDJPY.",
    "ГРАНИЦА КОРПУСА: the Japanese holiday list is the builder's statement of the Cabinet Office rules (no package or file on disk, no",
    "  download); the self-test pins it against the explicit 2022-2026 list.",
)


# --- runs ----------------------------------------------------------------------------------------------------------------------------

def write_definition() -> int:
    os.makedirs(WORK, exist_ok=True)
    if os.path.exists(DEF_JSON):
        ok, msg = definition_fixed()
        print(("definition already fixed %s, sha1 %s" % (msg, def_sha())) if ok else msg)
        return 0 if ok else 1
    stamp = F647.now_stamp()
    with open(DEF_JSON, "w", encoding="utf-8") as f:
        json.dump(dict(stamp=stamp, sha1=def_sha(), text=DEFINITION), f, indent=1)
    head = ("ПРОИСХОЖДЕНИЕ: scripts/t649_out_of_pair.py --fix-definition, %s (time by date); definition only, no out-of-pair tape "
            "read yet; sha1 %s\n\n" % (stamp, def_sha()[:12])) + DEFINITION + "\n(results pending: --report replaces this file and keeps the definition verbatim)\n"
    with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write(head)
    print(head)
    return 0


def run_prepare(only=None) -> int:
    ok, msg = definition_fixed()
    if not ok:
        print(msg)
        return 1
    for s in PAIRS_B:
        if only and s not in only:
            continue
        if os.path.exists(min_path(s)):
            print("%s: cached" % s, flush=True)
            continue
        p = robo_tape_path(s)
        if p is None:
            print("%s: MISSING (no Robo tape covering 2022-06-01..2026-07-01)" % s, flush=True)
            continue
        print(F648.build_minutes(s, "robo", sources=[(TAPE_LO, TAPE_HI, p)], out=min_path(s)), flush=True)
    return 0


def run_mini() -> int:
    """Judged mini-run: AUDJPY 2023-02..2023-04 from the Robo tape through the whole path; prints numbers that exist only if the ticks
    were read, the clock converted, the breakout kernel and the gotobi calendar fired."""
    ok, msg = definition_fixed()
    if not ok:
        print(msg)
        return 1
    d = os.path.join(WORK, "mini")
    p = robo_tape_path("AUDJPY")
    print(F648.build_minutes("AUDJPY", "robo", sources=[("2023-02-01", "2023-05-01", p)], out=min_path("AUDJPY", d)), flush=True)
    t = F648.Tape(min_path("AUDJPY", d), sym="AUDJPY")
    print("clock:", json.dumps(F648.clean(clock_check(t))))
    e = pair_events(t)
    c = e["cnt"][:, KS_A.index(10), :]
    print("B events %d; k10 offset 0 REV/THR/OPEN %s; far mean p_rev %.1f" % (e["n_events"], c[0].astype(int).tolist(),
                                                                             float(np.nanmean(prev_of(c)[list(FAR)]))))
    for k in KS_B:
        tr = e["trades"][k]
        print("B-b k%d: %d trades (no entry %d, outside %d), take/stop/tout %s, mean gross %+.2f, cost_act %.2f, cost_touch %.2f" % (
            k, tr["gross"].size, tr["n_noentry"], tr["n_outside"], np.bincount(tr["code"].astype(np.int64), minlength=4)[1:].tolist(),
            float(tr["gross"].mean()), float(tr["cost_act"].mean()), float(tr["cost_touch"].mean())))
    o = gotobi_obs_j(t, "2023-02-01", "2023-05-01")
    for i in range(o["days"].size):
        dd = dt.date.fromordinal(int(o["days"][i]))
        if o["g"][i] or dd.day in (3, 4, 5, 6, 20, 21, 22):
            print("  %s %s gotobi %d y2 %+.1f c2 %.2f" % (dd, dd.strftime("%a"), int(o["g"][i]), o["y2"][i], o["c2"][i]))
    print("F days %d (dropped %d), gotobi %d" % (o["n_days"], o["n_drop"], int(o["g"].sum())))
    return 0


def run_report(write: bool) -> int:
    ok, dstamp = definition_fixed()
    if not ok:
        print(dstamp)
        return 1
    res = analyse()
    txt = render(res, F647.now_stamp(), dstamp)
    print(txt)
    if write:
        with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        with open(RES_JSON, "w", encoding="utf-8") as f:
            json.dump(F648.clean(res), f, indent=1)
        print("written", OUT_TXT, RES_JSON)
    return 0


# --- self-test -----------------------------------------------------------------------------------------------------------------------

JP_2022_2026 = {
    2022: "01-01 01-10 02-11 02-23 03-21 04-29 05-03 05-04 05-05 07-18 08-11 09-19 09-23 10-10 11-03 11-23",
    2023: "01-01 01-02 01-09 02-11 02-23 03-21 04-29 05-03 05-04 05-05 07-17 08-11 09-18 09-23 10-09 11-03 11-23",
    2024: "01-01 01-08 02-11 02-12 02-23 03-20 04-29 05-03 05-04 05-05 05-06 07-15 08-11 08-12 09-16 09-22 09-23 10-14 11-03 11-04 11-23",
    2025: "01-01 01-13 02-11 02-23 02-24 03-20 04-29 05-03 05-04 05-05 05-06 07-21 08-11 09-15 09-23 10-13 11-03 11-23 11-24",
    2026: "01-01 01-12 02-11 02-23 03-20 04-29 05-03 05-04 05-05 05-06 07-20 08-11 09-21 09-22 09-23 10-12 11-03 11-23",
}


def _synth_rows(l2, start_min, spread=10):
    """Minute rows from a path of last mids: high/low over the previous and this minute, one row per minute."""
    l2 = np.asarray(l2, dtype=np.int64)
    n = l2.size
    sm = start_min + np.arange(n, dtype=np.int64)
    prev = np.concatenate(([l2[0]], l2[:-1]))
    sp = np.full(n, spread, dtype=np.int64)
    return F648.Tape(rows=[sm, prev, l2, np.maximum(l2, prev), np.minimum(l2, prev), sp, np.ones(n, dtype=np.int64), sp, sp])


def _brute_breakout(t, rows, lev, side, k):
    out = []
    for e in range(rows.size):
        i = rows[e]
        j0 = i + 1
        if j0 >= t.utc.size or t.seg[j0] != t.seg[i]:
            out.append((0, 0.0, 0.0))
            continue
        L2 = lev[e] * PIPU
        s = side[e]
        E = t.f2[j0]
        T, S = L2 + s * k * PIPU, L2 - s * k * PIPU
        if not (min(S, T) < E < max(S, T)):
            out.append((4, 0.0, 0.0))
            continue
        res, X, sx = 3, None, None
        j = j0
        last = j0
        while j <= t.seg_end[i] and t.utc[j] <= t.utc[j0] + HORIZON:
            last = j
            lo, hi = t.o2[j], t.h2[j]
            stop_hit = (lo <= S) if s == 1 else (hi >= S)
            take_hit = (hi >= T) if s == 1 else (lo <= T)
            if stop_hit:
                res, X, sx = 2, S, t.spr[j]
                break
            if take_hit:
                res, X, sx = 1, T, t.spr[j]
                break
            j += 1
        if res == 3:
            X, sx = t.l2[last], t.ls[last] / 10.0
        out.append((res, s * (X - E) / PIPU, t.fs[j0] / 20.0 + sx / 2.0))
    return out


def self_test() -> int:
    fails = []

    def check(name, cond, info=""):
        if not cond:
            fails.append("%s %s" % (name, info))

    # 1. Japanese holidays 2022-2026 = the explicit list; 2019 / 2020 / 2021 specials; the bank closure
    for y, s in JP_2022_2026.items():
        want = {dt.date(y, int(x[:2]), int(x[3:])) for x in s.split()}
        got = jp_national_holidays(y)
        check("holidays %d" % y, got == want, "extra %s missing %s" % (sorted(got - want), sorted(want - got)))
    h19 = jp_national_holidays(2019)
    check("2019 golden week", all(dt.date(2019, 4, d_) in h19 for d_ in (29, 30)) and all(dt.date(2019, 5, d_) in h19 for d_ in range(1, 7)))
    h20 = jp_national_holidays(2020)
    check("2020 olympics", {dt.date(2020, 7, 23), dt.date(2020, 7, 24), dt.date(2020, 8, 10)} <= h20 and dt.date(2020, 10, 12) not in h20)
    check("2021 aug 9 substitute", dt.date(2021, 8, 9) in jp_national_holidays(2021))
    check("bank closure", jp_closed(dt.date(2024, 12, 31)) and jp_closed(dt.date(2025, 1, 2)) and jp_closed(dt.date(2025, 1, 3))
          and not jp_closed(dt.date(2025, 1, 6)))
    # 2. gotobi with holidays: May 2025 (5 Mon holiday, 6 substitute -> 2 Fri; 10 Sat -> 9; 15 Thu; 20 Tue; 25 Sun -> 23; last 30 Fri)
    gd = sorted(gotobi_days_j(2025, 5))
    check("gotobi May 2025", [x.day for x in gd] == [2, 9, 15, 20, 23, 30], str(gd))
    gd = sorted(gotobi_days_j(2024, 12))      # 5 Thu, 10 Tue, 15 Sun -> 13, 20 Fri, 25 Wed, last: 31 closed -> 30 Mon
    check("gotobi Dec 2024", [x.day for x in gd] == [5, 10, 13, 20, 25, 30], str(gd))
    gd = sorted(gotobi_days_j(2026, 9))       # 5 Sat -> 4, 10 Thu, 15 Tue, 20 Sun -> 18 Fri, 25 Fri, last 30 Wed
    check("gotobi Sep 2026", [x.day for x in gd] == [4, 10, 15, 18, 25, 30], str(gd))
    gd = sorted(gotobi_days_j(2023, 1))       # 5 Thu, 10 Tue, 15 Sun -> 13, 20 Fri, 25 Wed, last 31 Tue
    check("gotobi Jan 2023", [x.day for x in gd] == [5, 10, 13, 20, 25, 31], str(gd))
    check("tokyo biz", not tokyo_biz(dt.date(2024, 5, 6)) and tokyo_biz(dt.date(2024, 5, 7)) and not tokyo_biz(dt.date(2024, 5, 4)))
    # 3. breakout kernel = brute force on a random walk (two sessions, a gap)
    rng = np.random.default_rng(11)
    base = calendar.timegm((2023, 3, 6, 0, 0, 0)) // 60
    walk = 2 * 90000 + np.cumsum(rng.normal(0, 1.6 * PIPU, 3 * 1440)).astype(np.int64)
    t = _synth_rows(walk, base)
    keep = np.ones(t.smin.size, dtype=bool)
    keep[2000:2200] = False                                   # a 200-minute gap ends a session
    t = F648.Tape(rows=[getattr(t, f)[keep] for f in F648.FIELDS], sym="EURUSD")
    day = t.smin // 1440
    rows, lev, side = F648.level_events(day, t.h2, t.o2, PIPU)
    code, gross, cost, _ent = breakout_outcomes(rows, lev, side, t.f2, t.h2, t.o2, t.l2, t.fs, t.ls, t.spr, t.utc, t.seg, t.seg_end,
                                                np.array(KS_B, dtype=np.int64), PIPU, HORIZON)
    bad = 0
    for kk, k in enumerate(KS_B):
        bf = _brute_breakout(t, rows, lev, side, k)
        for e, (c_, g_, s_) in enumerate(bf):
            bad += int(code[e, kk] != c_ or (c_ in (1, 2, 3) and (abs(gross[e, kk] - g_) > 1e-9 or abs(cost[e, kk] - s_) > 1e-9)))
    check("breakout brute", bad == 0 and rows.size > 100, "%d bad of %d" % (bad, rows.size))
    check("breakout codes used", set(np.unique(code).tolist()) >= {1, 2}, str(np.unique(code)))
    # 4. a hand-made breakout: up through L, entry 2 pips above, take at +10 -> gross 8; a reversal -> stop -> gross -12
    L2 = 50 * 100 * PIPU
    path = [L2 - 5 * PIPU, L2 - 3 * PIPU, L2 - 1 * PIPU, L2 + 1 * PIPU, L2 + 2 * PIPU] + [L2 + 2 * PIPU + i * PIPU for i in range(1, 12)]
    th = _synth_rows(path, base)
    r_, l_, s_ = F648.level_events(th.smin // 1440, th.h2, th.o2, PIPU)
    e0 = [i for i in range(r_.size) if l_[i] * PIPU == L2]
    c_, g_, k_, _ = breakout_outcomes(r_, l_, s_, th.f2, th.h2, th.o2, th.l2, th.fs, th.ls, th.spr, th.utc, th.seg, th.seg_end,
                                      np.array([10], dtype=np.int64), PIPU, HORIZON)
    check("hand take", len(e0) == 1 and c_[e0[0], 0] == 1 and abs(g_[e0[0], 0] - 9.0) < 1e-9 and abs(k_[e0[0], 0] - 1.0) < 1e-9,
          "%s %s %s" % (c_[e0[0]] if e0 else None, g_[e0[0]] if e0 else None, k_[e0[0]] if e0 else None))
    path2 = path[:5] + [L2 - i * PIPU for i in range(0, 14)]
    th2 = _synth_rows(path2, base)
    r_, l_, s_ = F648.level_events(th2.smin // 1440, th2.h2, th2.o2, PIPU)
    e0 = [i for i in range(r_.size) if l_[i] * PIPU == L2]
    c_, g_, k_, _ = breakout_outcomes(r_, l_, s_, th2.f2, th2.h2, th2.o2, th2.l2, th2.fs, th2.ls, th2.spr, th2.utc, th2.seg, th2.seg_end,
                                      np.array([10], dtype=np.int64), PIPU, HORIZON)
    check("hand stop", len(e0) == 1 and c_[e0[0], 0] == 2 and abs(g_[e0[0], 0] + 11.0) < 1e-9, "%s %s" % (
        c_[e0[0]] if e0 else None, g_[e0[0]] if e0 else None))
    # one row spanning both the take and the stop counts as a stop
    th3 = _synth_rows(path[:6], base)
    th3.h2[5] = L2 + 15 * PIPU
    th3.o2[5] = L2 - 15 * PIPU
    r_, l_, s_ = F648.level_events(th3.smin // 1440, th3.h2, th3.o2, PIPU)
    e0 = [i for i in range(r_.size) if l_[i] * PIPU == L2]
    c_, g_, k_, _ = breakout_outcomes(r_, l_, s_, th3.f2, th3.h2, th3.o2, th3.l2, th3.fs, th3.ls, th3.spr, th3.utc, th3.seg, th3.seg_end,
                                      np.array([10], dtype=np.int64), PIPU, HORIZON)
    check("both in one row = stop", len(e0) == 1 and c_[e0[0], 0] == 2 and abs(g_[e0[0], 0] + 11.0) < 1e-9, "%s %s" % (
        c_[e0[0]] if e0 else None, g_[e0[0]] if e0 else None))
    # 5. B-a rank on a synthetic count table: offset 0 with a low p_rev ranks at the floor, a typical one does not
    cnt = np.zeros((100, len(KS_A), 3))
    rr = np.random.default_rng(12)
    cnt[:, :, 0] = rr.binomial(2000, 0.5, (100, len(KS_A)))
    cnt[:, :, 1] = 2000 - cnt[:, :, 0]
    cnt[0, :, 0], cnt[0, :, 1] = 800, 1200
    cnt[50, :, 0], cnt[50, :, 1] = 1000, 1000
    c = ba_cell(cnt, 1)
    check("rank floor", abs(c["plow00"] - 1.0 / 63) < 1e-12 and c["z00"] < -5, str(c["plow00"]))
    check("rank typical", c["plow50"] > 0.05, str(c["plow50"]))
    check("far set", len(FAR) == 62 and 9 not in FAR and 10 in FAR and 40 in FAR and 41 not in FAR and 60 in FAR and 91 not in FAR)
    check("rank helpers", rank_low(1.0, np.array([2.0, 3.0])) == 1.0 / 3 and rank_high(1.0, np.array([0.0, 2.0])) == 2.0 / 3)
    # 6. B-a plant detects a 10 pp continuation and stays at about the floor rate without one
    pl = plant_ba(cnt, 13)
    plr = plant_ba_rot(cnt, 19)
    check("plant ba rot", plr["0"] < 0.12 and plr["0.2"] > 0.9, json.dumps(plr))
    check("plant ba", pl["0.2"]["share"] > 0.9 and pl["0"]["share"] < 0.2, json.dumps(pl))
    # 7. B-b cell on synthetic trades: offset 0 and 50 with +3 pips, the rest 0 -> ROUND ranks top, d_far > 0
    n = 40000
    off = rr.integers(0, 100, n)
    gr = rr.normal(0, 5, n) + np.where(np.isin(off, (0, 50)), 3.0, 0.0)
    tr = dict(off=off.astype(np.int8), week=rr.integers(0, 200, n).astype(np.int32), code=np.where(gr > 0, 1, 2).astype(np.int8),
              gross=gr, cost_act=np.full(n, 1.0), cost_touch=np.full(n, 1.2), n_noentry=0, n_outside=0)
    cb = bb_cell(tr, 10, 14)
    check("bb planted round", cb["ROUND"]["phigh"] <= 1.0 / 32 + 1e-12 and cb["ROUND"]["d_far"] > 2 and cb["R00"]["phigh"] < 0.05,
          json.dumps(F648.clean(cb["ROUND"])))
    check("bb net", abs(cb["FAR"]["net_sp_act"] - (cb["FAR"]["gross"] - 1.0) / 1.0) < 1e-9
          and abs(cb["FAR"]["net_sp_touch"] - (cb["FAR"]["gross"] - 1.2) / 1.2) < 1e-9)
    pb = plant_bb(tr, 10, 15)
    pbr = plant_bb_rot(tr, 10, 20)
    check("plant bb rot", pbr["0"] < 0.12 and pbr["0.2"] > 0.9, json.dumps(pbr))
    check("plant bb", pb["0.2"]["share"] > 0.9 and pb["0"]["share"] < 0.2, json.dumps(pb))
    # 8. weekday-matched difference: closed form and bootstrap = naive resample
    y = rr.normal(0, 1, 400)
    wd = rr.integers(0, 5, 400)
    g = rr.random(400) < 0.25
    bl = np.repeat(np.arange(40), 10)
    ws = [g[wd == w].sum() for w in range(5)]
    want = sum(ws[w] * (y[(wd == w) & g].mean() - y[(wd == w) & ~g].mean()) for w in range(5)) / sum(ws)
    W = F648.boot_W(40, 60, 16)
    st = strat_stat(y, g, wd, bl, W=W)
    check("strat point", abs(st["e"] - want) < 1e-12, "%g %g" % (st["e"], want))
    nb = []
    for r_ in range(60):
        idx = np.concatenate([np.flatnonzero(bl == b_) for b_ in np.repeat(np.arange(40), W[r_].astype(int))])
        yy, gg, ww = y[idx], g[idx], wd[idx]
        num = den = 0.0
        for w in range(5):
            a_, b_ = (ww == w) & gg, (ww == w) & ~gg
            if a_.any() and b_.any():
                num += a_.sum() * (yy[a_].mean() - yy[b_].mean())
                den += a_.sum()
        nb.append(num / den)
    check("strat bootstrap = naive", abs(np.std(nb) - st["sd"]) < 1e-9, "%g %g" % (np.std(nb), st["sd"]))
    # 9. gotobi end to end on a synthetic JPY cross: -6 pips 00:55 -> 03:00 UTC on gotobi days (J calendar), quiet otherwise; also
    #    a Friday-heavy confound (+4 on every Friday) must not show up in the weekday-matched E2
    rng = np.random.default_rng(17)
    d0 = dt.date(2022, 6, 1)
    smm, l2m = [], []
    x = 2 * 90000
    gs = set()
    for y_ in range(2022, 2026):
        for m_ in range(1, 13):
            gs |= set(gotobi_days_j(y_, m_))
    for dd in range(1200):
        dday = d0 + dt.timedelta(days=dd)
        a_, b_, c_ = F648.jst_targets(dday)
        for q in (a_, b_, c_):
            x += int(rng.normal(0, 8 * PIPU))
            if q == c_ and dday.weekday() < 5:
                if dday in gs:
                    x -= 6 * PIPU
                if dday.weekday() == 4:
                    x += 4 * PIPU
            smm.append(F643.utc_to_server(q * 60) // 60)
            l2m.append(x)
    o_ = np.argsort(smm, kind="stable")
    smm = np.array(smm, dtype=np.int64)[o_]
    l2m = np.array(l2m, dtype=np.int64)[o_]
    nn = smm.size
    tj = F648.Tape(rows=[smm, l2m, l2m, l2m, l2m, np.full(nn, 15), np.ones(nn, dtype=np.int64), np.full(nn, 15), np.full(nn, 15)],
                   sym="AUDJPY")
    ob = gotobi_obs_j(tj, "2022-06-01", "2025-08-01")
    st = strat_stat(ob["y2"], ob["g"], ob["wd"], ob["mon"])
    check("gotobi planted found", abs(st["e"] + 6) < 2.5 and st["t"] < -2, "%s %s" % (st["e"], st["t"]))
    st1 = strat_stat(ob["y1"], ob["g"], ob["wd"], ob["mon"])
    check("gotobi y1 quiet", abs(st1["t"]) < 3, str(st1["t"]))
    check("gotobi cost", abs(float(ob["c2"].mean()) - 1.5) < 1e-9)
    check("holidays out of both sets", not any(jp_closed(dt.date.fromordinal(int(v))) for v in ob["days"]))
    a07 = np.array([F648.jst_targets(dt.date.fromordinal(int(v)))[0] for v in ob["days"] if dt.date.fromordinal(int(v)).weekday() == 0])
    km = ~np.isin(tj.utc, a07)
    tj2 = F648.Tape(rows=[getattr(tj, f)[km] for f in F648.FIELDS], sym="AUDJPY")
    ob2 = gotobi_obs_j(tj2, "2022-06-01", "2025-08-01")
    check("missing p0 keeps the day", ob2["days"].size == ob["days"].size and ob2["n_no_p0"] == a07.size
          and np.array_equal(ob2["y2"], ob["y2"]) and int(np.isnan(ob2["y1"]).sum()) == a07.size, "%d %d %d" % (
              ob2["days"].size, ob["days"].size, ob2["n_no_p0"]))
    # the Friday confound: with no gotobi effect at all, the plain difference is biased up, the matched one is not
    y2f = np.where(ob["wd"] == 4, 4.0, 0.0) + rng.normal(0, 0.5, ob["wd"].size)
    pl_ = F648.diff_stat(y2f, ob["g"], ob["mon"])
    sm_ = strat_stat(y2f, ob["g"], ob["wd"], ob["mon"])
    check("friday confound", pl_["e"] > 0.5 and abs(sm_["e"]) < 0.3, "%s %s" % (pl_["e"], sm_["e"]))
    global PLANT_DRAWS, PLACEBO_DRAWS
    keep_pd, keep_pl = PLANT_DRAWS, PLACEBO_DRAWS
    PLANT_DRAWS, PLACEBO_DRAWS = 20, 40
    try:
        fb = f_block([ob], 18, plant=True)
    finally:
        PLANT_DRAWS, PLACEBO_DRAWS = keep_pd, keep_pl
    check("placebo ranks the planted", fb["placebo"]["p_low"] <= 0.05, json.dumps(F648.clean(fb["placebo"])))
    check("fade gross", fb["fade"]["gross"] > 3 and abs(fb["fade"]["cost"] - 1.5) < 1e-9, json.dumps(F648.clean(fb["fade"])))
    check("plant f monotone", fb["plant"]["8"] >= fb["plant"]["0"], json.dumps(fb["plant"]))
    # 10. scoring on a stub, both ways
    stub = {"B": {"scored_pairs": ["AUDCHF"],
                  "pairs": {"AUDCHF": {"bb": {"k10": {"ROUND": {"d_far": 1.0}}, "k20": {"ROUND": {"d_far": 1.0}}}}},
                  "pooled": {"ba": {"k10": {"plow00": 0.016, "plow50": 0.03, "z00": -3, "z50": -2.5}},
                             "bb": {"k10": {"ROUND": {"net_sp_touch": -0.5, "t_net_touch": -3, "net_sp_act": -0.4, "t_net_act": -2, "phigh": 0.5}},
                                    "k20": {"ROUND": {"net_sp_touch": 0.1, "t_net_touch": 1.0, "net_sp_act": 0.2, "t_net_act": 1.5, "phigh": 0.5}}}}},
            "F": {"crosses": {"AUDJPY": {"fade": {"net_sp": 0.5, "t_net": 1.0}}}, "pooled": {"E2": {"e": -2.0, "t": -2.5}}}}
    sc = score(stub)
    check("score hit", sc["B1"]["hit"] and sc["B2"]["hit"] and sc["F1"]["hit"] and sc["F2"]["hit"] and sc["Z"]["hit"],
          json.dumps(F648.clean(sc)))
    stub["B"]["pooled"]["bb"]["k20"]["ROUND"]["t_net_act"] = 2.5
    stub["B"]["pooled"]["ba"]["k10"]["plow50"] = 0.2
    stub["F"]["crosses"]["AUDJPY"]["fade"]["t_net"] = 2.1
    stub["F"]["pooled"]["E2"]["t"] = -1.0
    sc = score(stub)
    check("score miss", not sc["B1"]["hit"] and not sc["B2"]["hit"] and not sc["F1"]["hit"] and not sc["F2"]["hit"] and not sc["Z"]["hit"],
          json.dumps(F648.clean(sc)))
    # 11. the definition is ASCII; the tape chooser picks the covering file with the latest end
    check("definition ascii", all(ord(ch) < 128 for ch in DEFINITION))
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        for nm in ("AUDUSD_2022-01-01_2026-07-28_aa.parquet", "AUDUSD_2022-06-01_2026-07-15_bb.parquet",
                   "AUDUSD_2022-06-01_2023-07-09_cc.parquet", "AUDUSD_H1_2022-06-01_2026-07-15_dd_rates.parquet"):
            open(os.path.join(td, nm), "w").close()
        check("tape chooser", os.path.basename(robo_tape_path("AUDUSD", td) or "") == "AUDUSD_2022-01-01_2026-07-28_aa.parquet")
        check("tape chooser none", robo_tape_path("GBPUSD", td) is None)
    if fails:
        print("SELF-TEST FAILED (%d):" % len(fails))
        for f_ in fails:
            print("  " + f_)
        return 1
    print("self-test OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fix-definition", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--pairs", nargs="*")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.fix_definition:
        return write_definition()
    if a.mini:
        return run_mini()
    if a.prepare:
        return run_prepare(a.pairs)
    if a.report:
        return run_report(not a.no_write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
