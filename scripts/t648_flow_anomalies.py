# -*- coding: utf-8 -*-
"""T-648 FLOW ANOMALIES: three zero-engine screens of STRUCTURAL order-flow anomalies from the literature.

  (A) GOTOBI on USDJPY - Japanese importers buy USD into the Tokyo fix (09:55 JST) on the 5th / 10th / ... / last business day.
  (B) ROUND LEVELS on 9 majors - take-profits cluster AT round numbers, stops just beyond (Osler 2003): reversal at a round level.
  (C) WEEKEND GAP FILL on the 7 live legs - after a weekend gap the price retraces into it.

Each section's definition is fixed in DEFINITION below, stamped by `date` into logs/t648/definition.json and into the report BEFORE any
number is computed (--fix-definition); --report refuses to run if the text changed after the stamp.

DATA. Tick files only: the Dukascopy ONE-MONTH files in D:/Nevod_tick_cache_duka_hist (2008-01..2022-05; USDJPY to 2026-06) and the
Robo tapes in D:/Nevod_tick_cache (the latest 2022-06-01_* file of the pair, chosen by t584.era_files). Both are stored on the broker
SERVER clock (EET +2 / EEST +3 by the European rule); converted to UTC by t587.server_to_utc and CHECKED per tape in section 0 (the
week opens at server Monday 00:00; the USDJPY tick-count peak sits at 00:55 UTC = the Tokyo fix in summer AND winter). Ticks are
reduced to minute rows (first / last / high / low mid, mean / first / last spread, tick count) through t647.read_ticks (row-group
skipping, crop, t584.quote_ok, sort) and cached in logs/t648/min/. One process, numba single thread.

MACHINERY REUSED BY IMPORT (never edited): t647.read_ticks and now_stamp, t643.cluster_counts (the multinomial block bootstrap) and
pip_of, t584.quote_ok (through read_ticks) and era_files (the Robo tape), t587.server_to_utc, leg_or_law.judge (the per-leg word).

    python -X utf8 scripts/t648_flow_anomalies.py --self-test
    python -X utf8 scripts/t648_flow_anomalies.py --fix-definition      # once, before any number
    python -X utf8 scripts/t648_flow_anomalies.py --mini                # judged mini-run: USDJPY 2015-03 from the ticks
    python -X utf8 scripts/t648_flow_anomalies.py --prepare [--pairs ..]  # minute rows of all pairs and tapes (resumable)
    python -X utf8 scripts/t648_flow_anomalies.py --report [--no-write]

table:ok - no engine lever and no baseline arm: every row compares a pre-registered event set with its pre-registered control on the
  same tape and half, carries n (= trades of the rule), gross in pips, the cost from the same tape and the net in spreads.
rank:ok - nothing is selected: every pair, half, family and k is printed; the levels, windows, thresholds and rules were fixed before.
money:ok - no account and no money rule: a rule's result is a gross and a net per trade in spreads, not a ledger.
The per-leg word: leg_or_law.judge is called on the per-pair effects of B and C (A has one leg).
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

import leg_or_law as LL  # noqa: E402
import t584_step_scale_audit as T584  # noqa: E402
import t587_hour_drift as T587  # noqa: E402
import t643_month_end_flow as F643  # noqa: E402
import t647_month_end_continuation as F647  # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T648_flow_anomalies.txt")
WORK = os.path.join(ROOT, "logs", "t648")
MIN_DIR = os.path.join(WORK, "min")
DEF_JSON = os.path.join(WORK, "definition.json")
RES_JSON = os.path.join(WORK, "result.json")
H_DIR = r"<DATA>\tick_cache_duka_hist"
R_DIR = r"<DATA>\tick_cache"

PAIRS_B = ("EURUSD", "USDJPY", "USDCAD", "USDCHF", "NZDUSD", "AUDCAD", "EURCAD", "GBPCAD", "NZDCHF")
LEGS_C = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
TAPES = ("duka", "robo")
HALVES_A = (("H1", "2010-01-01", "2016-01-01", "duka"), ("H2", "2016-01-01", "2022-01-01", "duka"),
            ("D10", "2010-01-01", "2022-01-01", "duka"), ("R", "2022-06-01", "2026-07-01", "robo"),
            ("DK3", "2022-06-01", "2026-07-01", "duka"))
HALVES_BC = (("H1", "2008-01-01", "2015-01-01", "duka"), ("H2", "2015-01-01", "2022-06-01", "duka"),
             ("R", "2022-06-01", "2026-08-01", "robo"))
PIPU = 20                       # mid2 units per pip: mid2 = (bid + ask) / point, point = pip / 10
STALE_MIN = 90                  # a point older than this is refused (the t584 / t647 session gap)
SESSION_GAP = 90                # a longer gap between minute rows ends a tape session
HORIZON = 1440                  # minutes: the outcome horizon of B and C
KS = (5, 10, 20)                # pips, B
K_PRIMARY = 10
FAM = {"R00": (0,), "R50": (50,), "ROUND": (0, 50), "CTRL": (23, 73), "PLANT": (37, 87)}
GAP_MIN = 10.0                  # pips, C
BINS = (10.0, 15.0, 20.0, 30.0, 50.0, 1e9)
CTRL_STALE = 10                 # minutes: a control hourly point older than this is refused
BOOT = 2000
PLACEBO_DRAWS = 500
PLANT_DRAWS = 200
PLANT_BOOT = 400
PLANT_A = (0.0, 1.0, 2.0, 3.0, 5.0, 8.0)        # pips added to y1 on placebo days
PLANT_Q = (0.0, 0.02, 0.05, 0.1, 0.2)           # share of THR turned into REV (B) / of non-fills turned into fills (C)
PLANT_QC = (0.0, 0.05, 0.1, 0.2, 0.3)
SEED = 6480
NS = 10 ** 9

DEFINITION = """\
DEFINITION (T-648; fixed before any number; not to be changed after):
COMMON
  Tapes: Dukascopy one-month tick files D:/Nevod_tick_cache_duka_hist (2008-01..2022-05, USDJPY to 2026-06) and the Robo tape
    D:/Nevod_tick_cache (latest 2022-06-01_* file). Stored on the server clock EET/EEST (EU rule), converted to UTC by
    t587.server_to_utc and checked in section 0. Minute rows: first/last/high/low mid, mean/first/last spread, tick count per minute
    with ticks; non-positive quotes dropped. pip = 0.01 for JPY pairs, 0.0001 otherwise.
  Costs come from the SAME tape at the event minutes (Dukascopy halves pay the Dukascopy spread, R pays the Robo spread).
    net_sp = (mean gross - mean cost) / mean cost, i.e. the net in units of the event's own spread; a rule PAYS = net > 0 at t_net >= 2.
  t = estimate / sd of a block bootstrap, B = 2000, all pairs of a block resampled together (A: calendar month; B, C: Monday-aligned
    UTC week). Halves are never pooled with each other (except D10 of A, the span G1 names).
(A) GOTOBI, USDJPY
  Tokyo business day = Monday-Friday. NO Japanese holiday list is on disk (no `holidays` / `jpholiday` package, no file): weekends only.
  Gotobi days of a month = calendar days 5, 10, 15, 20, 25 and the last business day; a day on a weekend moves to the preceding Friday.
  Other days = every other business day. For a Tokyo date D: p0 = mid at 07:00 JST = 22:00 UTC of D-1, p1 = 09:55 JST = 00:55 UTC of
    D, p2 = 12:00 JST = 03:00 UTC of D (JST = UTC+9, no DST). Point = the last mid of that minute (last tick before T + 60 s),
    refused if older than 90 min. y1 = (p1 - p0)/pip, y2 = (p2 - p1)/pip, USDJPY up positive.
  E1 = mean y1 (gotobi) - mean y1 (other); E2 likewise for y2.
  Rule A1: on gotobi days buy at 07:00 JST, sell at 09:55: gross = y1, cost = (s0 + s1)/2. Rule A2: sell at 09:55, buy at 12:00:
    gross = -y2, cost = (s1 + s2)/2 (s = spread of the point's tick).
  Halves: H1 2010-01..2015-12, H2 2016-01..2021-12, D10 = H1 + H2, R = Robo 2022-06..2026-06; cross-check DK3 = Dukascopy
    2022-06..2026-06 (the same span as R on the other tape).
  Controls: other days; placebo rank of E1 among 500 draws of as many random business days per month as the month has gotobi days;
    planted: s pips added to y1 on the placebo days, s in {0,1,2,3,5,8}, detection share of t >= 2 (200 draws, B = 400).
(B) ROUND LEVELS, EURUSD USDJPY USDCAD USDCHF NZDUSD AUDCAD EURCAD GBPCAD NZDCHF
  Session = one server calendar day. Levels = every whole pip; offset o = level mod 100 pips. R00 = o 0 (the big figure), R50 = o 50,
    ROUND = both, CTRL = o in {23, 73}.
  First touch of L in a session = the first minute row whose [low mid, high mid] contains L; a level inside the session's first row
    is skipped that session. The approach side is the side all earlier prices of the session were on.
  Outcome for k in {5, 10, 20} pips (primary k = 10), scanning from the touch row (the through side only) then forward, at most
    1440 min and not across a gap > 90 min: REV = the mid reaches L - k first (approach from below; mirrored from above), THR = L + k
    first; both in one row = THR; neither = OPEN. p_rev = REV / (REV + THR). Effect = p_rev(family) - p_rev(CTRL), percentage points.
  Fade trade: limit at L against the approach, take at k back, stop at k through, OPEN closed at the last mid of the horizon; gross in
    pips; cost = one spread = the mean spread of the touch minute.
  Halves: H1 2008-01..2014-12, H2 2015-01..2022-05, R 2022-06..2026-07. Per pair and pooled (all 9 pairs).
  Controls: CTRL; placebo rank of R00 and R50 among all 100 offsets (pooled p_rev); planted: in family PLANT = o in {37, 87} a share
    q of the THR outcomes is turned into REV (pnl +k) and PLANT is tested against CTRL, q in {0, .02, .05, .1, .2}, 200 draws, B = 400.
(C) WEEKEND GAP FILL, AUDCAD EURCAD EURUSD GBPCAD NZDCHF NZDUSD USDJPY
  Weekend = a break between consecutive minute rows longer than 24 h, the earlier row on a server Friday, the later on a server
    Sunday or Monday. F = the last mid before (last tick), O = the first mid after (first tick), g = (O - F)/pip; event if |g| >= 10.
  FILL = the mid reaches O - g/2 (half the gap back toward F; minute high/low, the open minute included) within 1440 min of the
    open; an event whose session does not last 1440 min is dropped.
  Control: every full UTC hour t with points p(t), p(t+60) (last mid at or before, refused if older than 10 min, both in one
    session lasting until t+60+1440); m = (p(t+60) - p(t))/pip, |m| >= 10; FILL_c = the mid reaches p(t+60) - m/2 within 1440 min
    after t+60 (rows after the point's minute). Size bins of |g| and |m|: [10,15) [15,20) [20,30) [30,50) [50,inf). Expected fill
    of a gap = the control fill share of its (pair, half, bin); effect = mean(FILL - expected), pp. Bins with < 30 control events
    drop their gaps.
  Fade rule: at the first tick against the gap; take at O - g/2, stop at O + g (a further full gap), both in one row = stop, else
    exit at the last mid at 1440 min; gross in pips (mid to mid); cost = s_open/2 + s_exit/2 (s_open = spread of the first tick,
    s_exit = mean spread of the exit minute). The open spread is printed against the tape's median spread and the spreads at
    +5 / +15 / +60 min. SENSITIVITY (named here, not a test): entry at the first row >= open + 15 min (its last mid and last
    spread), same take and stop levels, skipped if either was hit before.
  Halves: H1 2008-01..2014-12, H2 2015-01..2022-05, R 2022-06..2026-07.
  Planted: a share q of the non-FILL gaps turned into FILL, q in {0, .05, .1, .2, .3}, 200 draws, B = 400.
SCORING (fixed here):
  G1 hit = D10 E1 > 0 at t > 2. G2 hit = on R, E1 is below one mean Robo spread (the mean cost of A1 on R).
  R1 hit = pooled R00 effect (k = 10) > 0 at t > 2 in BOTH H1 and H2. R2 hit = in every half the pooled R00 - CTRL difference of the
    fade gross (k = 10) is below one mean spread of the R00 touches.
  W1 hit = pooled C effect > 0 at t > 2 in BOTH H1 and H2. W2 hit = on R the pooled fade rule does NOT pay (not net > 0 at t_net >= 2).
  X hit = no (pair, rule) pays in H1, H2 and R all three (A1, A2; the B fade of R00 / R50 at each k; the C fade).
"""


# --- small helpers ------------------------------------------------------------------------------------------------------

def def_sha() -> str:
    return hashlib.sha1(DEFINITION.encode("utf-8")).hexdigest()


def digits_of(sym: str) -> int:
    return 3 if sym.endswith("JPY") else 5


def ep_min(s: str) -> int:
    """UTC epoch minute of 'YYYY-MM-DD'."""
    y, m, d = (int(x) for x in s.split("-"))
    return calendar.timegm((y, m, d, 0, 0, 0)) // 60


def week_of_min(utc_min) -> np.ndarray:
    """Monday-aligned week number (1970-01-01 was a Thursday)."""
    return (np.asarray(utc_min, dtype=np.int64) // 1440 + 3) // 7


def server_weekday(smin) -> np.ndarray:
    """Monday = 0 of a server-clock epoch minute."""
    return (np.asarray(smin, dtype=np.int64) // 1440 + 3) % 7


def fmt(v, f="%+.2f"):
    try:
        return (f % v) if v is not None and np.isfinite(v) else "n/a"
    except TypeError:
        return str(v)


# --- ticks to minute rows ---------------------------------------------------------------------------------------------------

FIELDS = ("smin", "f2", "l2", "h2", "o2", "ss", "cnt", "fs", "ls")


def reduce_rows(minute, m2, sp):
    """Sorted ticks (minute, mid2, spread points) -> one row per minute with ticks."""
    if minute.size == 0:
        z = np.zeros(0, dtype=np.int64)
        return tuple(z.copy() for _ in FIELDS)
    change = np.flatnonzero(np.diff(minute))
    starts = np.concatenate(([0], change + 1))
    ends = np.append(change, minute.size - 1)
    return (minute[starts], m2[starts], m2[ends], np.maximum.reduceat(m2, starts), np.minimum.reduceat(m2, starts),
            np.add.reduceat(sp, starts), (ends - starts + 1).astype(np.int64), sp[starts], sp[ends])


def merge_rows(parts):
    """Merge per-chunk minute rows in time order; a minute split between chunks becomes one row."""
    parts = [p for p in parts if p[0].size]
    if not parts:
        return reduce_rows(np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64))
    c = [np.concatenate([p[k] for p in parts]) for k in range(len(FIELDS))]
    mm = c[0]
    if mm.size > 1 and np.any(np.diff(mm) < 0):
        raise ValueError("minute rows are not in time order")
    change = np.flatnonzero(np.diff(mm))
    starts = np.concatenate(([0], change + 1))
    ends = np.append(change, mm.size - 1)
    return (mm[starts], c[1][starts], c[2][ends], np.maximum.reduceat(c[3], starts), np.minimum.reduceat(c[4], starts),
            np.add.reduceat(c[5], starts), np.add.reduceat(c[6], starts), c[7][starts], c[8][ends])


class MinuteAcc:
    """The accumulator t647.read_ticks feeds (it calls .add(tn, bid, ask) in time order)."""

    def __init__(self, digits: int):
        self.scale = 10.0 ** digits
        self.parts = []
        self.rows = 0
        self.nonint = 0

    def add(self, tn, bid, ask):
        if tn.size == 0:
            return
        self.rows += tn.size
        b = bid * self.scale
        a = ask * self.scale
        bi = np.rint(b)
        ai = np.rint(a)
        self.nonint += int(((np.abs(b - bi) > 1e-3) | (np.abs(a - ai) > 1e-3)).sum())
        m2 = (bi + ai).astype(np.int64)
        sp = (ai - bi).astype(np.int64)
        self.parts.append(reduce_rows(tn // (60 * NS), m2, sp))

    def finish(self):
        return merge_rows(self.parts)


def duka_month_files(sym: str, h_dir: str = H_DIR) -> list:
    out = []
    for p in glob.glob(os.path.join(h_dir, "%s_*.parquet" % sym)):
        m = re.match(r"^%s_(\d{4})-(\d{2})-01_(\d{4})-(\d{2})-01_[0-9a-f]+\.parquet$" % sym, os.path.basename(p))
        if not m:
            continue
        y0, m0, y1, m1 = (int(g) for g in m.groups())
        if (y1 * 12 + m1) - (y0 * 12 + m0) != 1:
            continue
        out.append(("%04d-%02d-01" % (y0, m0), "%04d-%02d-01" % (y1, m1), p))
    return sorted(out)


def tape_sources(sym: str, tape: str) -> list:
    if tape == "duka":
        return duka_month_files(sym)
    p = T584.era_files(sym, "ours")[0]
    return [("2022-06-01", "2026-08-01", p)]


def min_path(sym: str, tape: str, d: str = MIN_DIR) -> str:
    return os.path.join(d, "%s_%s.npz" % (sym, tape))


def build_minutes(sym: str, tape: str, sources=None, out=None) -> str:
    out = out or min_path(sym, tape)
    t0 = time.time()
    acc = MinuteAcc(digits_of(sym))
    bad = 0
    srcs = sources if sources is not None else tape_sources(sym, tape)
    for a, b, p in srcs:
        bad += F647.read_ticks(p, a, b, acc)
    rows = acc.finish()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out[:-4] + ".tmp.npz"
    arrs = {k: v.astype(np.int32) for k, v in zip(FIELDS, rows)}
    np.savez_compressed(tmp, files=np.array([os.path.basename(p) for _a, _b, p in srcs]), bad=np.array([bad]),
                        nonint=np.array([acc.nonint]), ticks=np.array([acc.rows]), **arrs)
    os.replace(tmp, out)
    return "%s %s: %d files, %d ticks, %d minute rows, %d bad quotes, %d off-grid prices, %.0f s" % (
        sym, tape, len(srcs), acc.rows, rows[0].size, bad, acc.nonint, time.time() - t0)


class Tape:
    def __init__(self, path=None, rows=None, sym="EURUSD"):
        if path is not None:
            z = np.load(path)
            self.meta = {k: z[k].tolist() for k in ("files", "bad", "nonint", "ticks")}
            rows = [z[k].astype(np.int64) for k in FIELDS]
        else:
            self.meta = {}
        self.sym = sym
        (self.smin, self.f2, self.l2, self.h2, self.o2, self.ss, self.cnt, self.fs, self.ls) = [np.asarray(r, dtype=np.int64) for r in rows]
        self.utc = T587.server_to_utc(self.smin * 60) // 60
        self.spr = self.ss / np.maximum(self.cnt, 1) / 10.0          # mean spread of the minute, pips
        brk = np.flatnonzero(np.diff(self.smin) > SESSION_GAP)
        ends = np.append(brk, self.smin.size - 1)
        seg = np.zeros(self.smin.size, dtype=np.int64)
        if brk.size:
            seg[brk + 1] = 1
        self.seg = np.cumsum(seg)
        self.seg_end = ends[self.seg] if self.smin.size else seg

    def slice(self, lo_utc: int, hi_utc: int) -> "Tape":
        a = int(np.searchsorted(self.utc, lo_utc, side="left"))
        b = int(np.searchsorted(self.utc, hi_utc, side="left"))
        t = Tape(rows=[getattr(self, k)[a:b] for k in FIELDS], sym=self.sym)
        t.meta = self.meta
        return t


def load_tape(sym: str, tape: str, d: str = MIN_DIR) -> Tape:
    return Tape(min_path(sym, tape, d), sym=sym)


def point_at(t: Tape, q_utc: np.ndarray, stale: int = STALE_MIN):
    """Index of the row giving the point at UTC minute q (the last row at or before q), -1 if none or older than `stale`."""
    q = np.asarray(q_utc, dtype=np.int64)
    i = np.searchsorted(t.utc, q, side="right") - 1
    ok = i >= 0
    ii = np.maximum(i, 0)
    ok &= (q - t.utc[ii]) <= stale
    return np.where(ok, i, -1)


# --- block bootstrap --------------------------------------------------------------------------------------------------------

def boot_W(n_blocks: int, B: int, seed: int) -> np.ndarray:
    return F643.cluster_counts(n_blocks, B, np.random.default_rng(seed))


def block_index(blocks: np.ndarray):
    u, inv = np.unique(np.asarray(blocks), return_inverse=True)
    return u, inv


def bsum(inv: np.ndarray, n: int, *cols) -> np.ndarray:
    return np.stack([np.bincount(inv, weights=np.asarray(c, dtype=float), minlength=n) for c in cols], axis=1)


def tstat(point: float, boots: np.ndarray) -> tuple:
    sd = float(np.nanstd(boots))
    return sd, (point / sd if sd > 0 and np.isfinite(point) else float("nan"))


# --- section 0: clock checks ------------------------------------------------------------------------------------------------

def eu_summer_min(utc_min) -> np.ndarray:
    """True where the server keeps EEST (+3), computed from the UTC minute."""
    u = np.asarray(utc_min, dtype=np.int64)
    out = np.zeros(u.shape, dtype=bool)
    if u.size == 0:
        return out
    for y in range(time.gmtime(int(u.min()) * 60).tm_year, time.gmtime(int(u.max()) * 60).tm_year + 1):
        s = calendar.timegm((y, 3, T587.last_sunday(y, 3).day, 1, 0, 0)) // 60
        e = calendar.timegm((y, 10, T587.last_sunday(y, 10).day, 1, 0, 0)) // 60
        out |= (u >= s) & (u < e)
    return out


def clock_check(t: Tape) -> dict:
    """(a) the week open: the server weekday / minute and the UTC hour of the first row after every break > 24 h; (b) the tick count
    per UTC minute of the day on UTC weekdays, summer and winter, and its peak in 00:30-01:30 UTC; (c) the UTC hour of the highest
    mean spread (the rollover)."""
    out = {}
    if t.smin.size < 10:
        return out
    j = np.flatnonzero(np.diff(t.smin) > 1440) + 1
    sm = t.smin[j]
    out["week_opens"] = int(j.size)
    out["open_server_monday_0005"] = float(np.mean((server_weekday(sm) == 0) & (sm % 1440 < 5))) if j.size else float("nan")
    su = eu_summer_min(t.utc[j])
    uh = (t.utc[j] % 1440) // 60
    out["open_utc_hour_winter"] = int(np.bincount(uh[~su], minlength=24).argmax()) if (~su).any() else -1
    out["open_utc_hour_summer"] = int(np.bincount(uh[su], minlength=24).argmax()) if su.any() else -1
    wd = (t.utc // 1440 + 3) % 7
    keep = wd < 5
    su_all = eu_summer_min(t.utc)
    mod = t.utc % 1440
    for name, m in (("winter", keep & ~su_all), ("summer", keep & su_all)):
        c = np.bincount(mod[m], weights=t.cnt[m], minlength=1440)
        win = c[30:91]
        pk = int(np.argmax(win)) + 30
        ref = np.concatenate((c[45:55], c[56:66]))
        out["fix_peak_" + name] = "%02d:%02d" % (pk // 60, pk % 60)
        out["fix_ratio_" + name] = float(c[55] / ref.mean()) if ref.mean() > 0 else float("nan")
        sh = np.bincount(mod[m] // 60, weights=t.spr[m], minlength=24) / np.maximum(np.bincount(mod[m] // 60, minlength=24), 1)
        out["spread_peak_hour_" + name] = int(np.argmax(sh))
    return out


# --- section A: gotobi ------------------------------------------------------------------------------------------------------

def gotobi_days(y: int, m: int) -> set:
    out = set()
    for d in (5, 10, 15, 20, 25):
        x = dt.date(y, m, d)
        while x.weekday() >= 5:
            x -= dt.timedelta(days=1)
        out.add(x)
    x = dt.date(y, m, calendar.monthrange(y, m)[1])
    while x.weekday() >= 5:
        x -= dt.timedelta(days=1)
    out.add(x)
    return out


def gotobi_kind(d: dt.date) -> str:
    """Which nominal gotobi day a gotobi date stands for ('last' wins over the 25th only if both are the same date - never)."""
    ld = dt.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
    while ld.weekday() >= 5:
        ld -= dt.timedelta(days=1)
    if d == ld:
        return "last"
    for k in (5, 10, 15, 20, 25):
        x = dt.date(d.year, d.month, k)
        while x.weekday() >= 5:
            x -= dt.timedelta(days=1)
        if x == d:
            return "d%02d" % k
    return ""


def jst_targets(d: dt.date) -> tuple:
    """UTC epoch minutes of 07:00, 09:55 and 12:00 JST of the Tokyo date d (JST = UTC + 9)."""
    base = calendar.timegm((d.year, d.month, d.day, 0, 0, 0)) // 60
    return base - 9 * 60 + 7 * 60, base - 9 * 60 + 9 * 60 + 55, base - 9 * 60 + 12 * 60


def gotobi_obs(t: Tape, lo: str, hi: str) -> dict:
    a = dt.date.fromisoformat(lo)
    b = dt.date.fromisoformat(hi)
    days = []
    d = a
    while d < b:
        if d.weekday() < 5:
            days.append(d)
        d += dt.timedelta(days=1)
    gset = set()
    for y in range(a.year, b.year + 1):
        for m in range(1, 13):
            gset |= gotobi_days(y, m)
    q = np.array([jst_targets(d) for d in days], dtype=np.int64).reshape(-1, 3)
    pip = F643.pip_of(t.sym)
    idx = [point_at(t, q[:, k]) for k in range(3)]
    ok = (idx[0] >= 0) & (idx[1] >= 0) & (idx[2] >= 0)
    p = [np.where(i >= 0, t.l2[np.maximum(i, 0)], 0) for i in idx]
    s = [np.where(i >= 0, t.ls[np.maximum(i, 0)], 0) / 10.0 for i in idx]
    y1 = (p[1] - p[0]) / PIPU
    y2 = (p[2] - p[1]) / PIPU
    g = np.array([d in gset for d in days], dtype=bool)
    mon = np.array([d.year * 12 + d.month - 1 for d in days], dtype=np.int64)
    kind = np.array([gotobi_kind(d) if d in gset else "" for d in days])
    _ = pip
    return dict(days=np.array([d.toordinal() for d in days], dtype=np.int64)[ok], g=g[ok], mon=mon[ok], y1=y1[ok], y2=y2[ok],
                c1=((s[0] + s[1]) / 2)[ok], c2=((s[1] + s[2]) / 2)[ok], kind=kind[ok], n_days=len(days), n_drop=int((~ok).sum()),
                n_drop_g=int((~ok & g).sum()))


def diff_stat(y, g, blocks, W=None, B: int = BOOT, seed: int = SEED) -> dict:
    """mean y (g) - mean y (not g), block bootstrap."""
    u, inv = block_index(blocks)
    S = bsum(inv, u.size, np.where(g, y, 0.0), g.astype(float), np.where(~g, y, 0.0), (~g).astype(float))
    if W is None:
        W = boot_W(u.size, B, seed)
    T = W @ S
    with np.errstate(invalid="ignore", divide="ignore"):
        eb = T[:, 0] / T[:, 1] - T[:, 2] / T[:, 3]
    e = float(y[g].mean() - y[~g].mean()) if g.any() and (~g).any() else float("nan")
    sd, tt = tstat(e, eb)
    return dict(e=e, sd=sd, t=tt, n_g=int(g.sum()), n_o=int((~g).sum()))


def rule_stat(gross, cost, blocks, B: int = BOOT, seed: int = SEED) -> dict:
    """Mean gross, mean cost, net in spreads, t of gross and net; block bootstrap."""
    gross = np.asarray(gross, dtype=float)
    cost = np.asarray(cost, dtype=float)
    n = gross.size
    if n < 3:
        return dict(n=n, gross=float("nan"), t_g=float("nan"), cost=float("nan"), net_sp=float("nan"), t_net=float("nan"))
    u, inv = block_index(blocks)
    S = bsum(inv, u.size, np.ones(n), gross, cost)
    W = boot_W(u.size, B, seed)
    T = W @ S
    with np.errstate(invalid="ignore", divide="ignore"):
        gb = T[:, 1] / T[:, 0]
        nb = (T[:, 1] - T[:, 2]) / T[:, 0]
    gm, cm = float(gross.mean()), float(cost.mean())
    _sg, tg = tstat(gm, gb)
    _sn, tn = tstat(gm - cm, nb)
    return dict(n=int(n), gross=gm, t_g=tg, cost=cm, net=gm - cm, net_sp=(gm - cm) / cm if cm > 0 else float("nan"), t_net=tn)


def placebo_masks_a(obs: dict, draws: int, seed: int) -> list:
    rng = np.random.default_rng(seed)
    mon = obs["mon"]
    out = []
    groups = [(np.flatnonzero(mon == m_), int(obs["g"][mon == m_].sum())) for m_ in np.unique(mon)]
    for _ in range(draws):
        mk = np.zeros(mon.size, dtype=bool)
        for ix, ng in groups:
            if ng and ix.size > ng:
                mk[rng.choice(ix, ng, replace=False)] = True
        out.append(mk)
    return out


def section_a_half(t: Tape, name: str, lo: str, hi: str, seed: int = SEED) -> dict:
    o = gotobi_obs(t.slice(ep_min(lo) - 1440, ep_min(hi) + 1440), lo, hi)
    g, mon = o["g"], o["mon"]
    res = dict(half=name, lo=lo, hi=hi, n_days=o["n_days"], n_drop=o["n_drop"], n_drop_g=o["n_drop_g"])
    if g.sum() < 5:
        return res
    res["E1"] = diff_stat(o["y1"], g, mon, seed=seed)
    res["E2"] = diff_stat(o["y2"], g, mon, seed=seed + 1)
    res["mean_y1_g"] = float(o["y1"][g].mean())
    res["mean_y1_o"] = float(o["y1"][~g].mean())
    res["mean_y2_g"] = float(o["y2"][g].mean())
    res["mean_y2_o"] = float(o["y2"][~g].mean())
    res["A1"] = rule_stat(o["y1"][g], o["c1"][g], mon[g], seed=seed + 2)
    res["A2"] = rule_stat(-o["y2"][g], o["c2"][g], mon[g], seed=seed + 3)
    res["cost_all_c1"] = float(o["c1"].mean())
    res["by_kind"] = {k: (int((o["kind"] == k).sum()), float(o["y1"][o["kind"] == k].mean()) if (o["kind"] == k).any() else float("nan"))
                      for k in ("d05", "d10", "d15", "d20", "d25", "last")}
    masks = placebo_masks_a(o, PLACEBO_DRAWS, seed + 4)
    pe = np.array([o["y1"][m].mean() - o["y1"][~m].mean() for m in masks])
    e = res["E1"]["e"]
    res["placebo"] = dict(draws=len(masks), rank_above=float(np.mean(pe >= e)), p_two=float(np.mean(np.abs(pe) >= abs(e))),
                          sd=float(pe.std()))
    # planted: s pips added to y1 on the placebo days, judged by the same bootstrap t
    u, inv = block_index(mon)
    W = boot_W(u.size, PLANT_BOOT, seed + 5)
    det = {}
    for s in PLANT_A:
        hits = 0
        for m in masks[:PLANT_DRAWS]:
            y = o["y1"] + np.where(m, s, 0.0)
            st = diff_stat(y, m, mon, W=W)
            hits += int(st["t"] >= 2)
        det["%g" % s] = hits / float(min(PLANT_DRAWS, len(masks)))
    res["plant"] = det
    res["plant_in_spreads"] = {k: float(k) / res["cost_all_c1"] for k in det} if res["cost_all_c1"] > 0 else {}
    return res


def section_a(tapes: dict, seed: int = SEED) -> dict:
    out = {}
    for name, lo, hi, tp in HALVES_A:
        t = tapes.get(("USDJPY", tp))
        if t is None:
            continue
        out[name] = section_a_half(t, name, lo, hi, seed)
    return out


# --- section B: round levels ------------------------------------------------------------------------------------------------

@njit(cache=False)
def level_events(day, h2, o2, pipu):
    """First touches of whole-pip levels per session (a run of equal `day`): returns rows, levels (pips), sides (+1 from below)."""
    n = day.size
    cnt = 0
    i = 0
    while i < n:
        j = i
        H = h2[i]
        L = o2[i]
        j = i + 1
        while j < n and day[j] == day[i]:
            if h2[j] > H:
                cnt += h2[j] // pipu - H // pipu
                H = h2[j]
            if o2[j] < L:
                cnt += (L - 1) // pipu - (o2[j] - 1) // pipu
                L = o2[j]
            j += 1
        i = j
    rows = np.empty(cnt, dtype=np.int64)
    lev = np.empty(cnt, dtype=np.int64)
    side = np.empty(cnt, dtype=np.int64)
    c = 0
    i = 0
    while i < n:
        H = h2[i]
        L = o2[i]
        j = i + 1
        while j < n and day[j] == day[i]:
            if h2[j] > H:
                for lv in range(H // pipu + 1, h2[j] // pipu + 1):
                    rows[c] = j
                    lev[c] = lv
                    side[c] = 1
                    c += 1
                H = h2[j]
            if o2[j] < L:
                # levels lv with o2[j] <= lv * pipu < L
                for lv in range((o2[j] - 1) // pipu + 1, (L - 1) // pipu + 1):
                    rows[c] = j
                    lev[c] = lv
                    side[c] = -1
                    c += 1
                L = o2[j]
            j += 1
        i = j
    return rows, lev, side


@njit(cache=False)
def level_outcomes(rows, lev, side, h2, o2, l2, utc, seg_end, ks, pipu, horizon):
    """code 1 = REV, 2 = THR, 0 = OPEN; pnl of the fade trade in pips."""
    ne = rows.size
    nk = ks.size
    code = np.zeros((ne, nk), dtype=np.int8)
    pnl = np.zeros((ne, nk), dtype=np.float64)
    for e in range(ne):
        i = rows[e]
        L2 = lev[e] * pipu
        s = side[e]
        last = seg_end[i]
        tmax = utc[i] + horizon
        for kk in range(nk):
            k2 = ks[kk] * pipu
            thr = L2 + s * k2
            rev = L2 - s * k2
            res = 0
            # touch row: the through side only
            if (s == 1 and h2[i] >= thr) or (s == -1 and o2[i] <= thr):
                res = 2
            jend = i
            j = i + 1
            while res == 0 and j <= last and utc[j] <= tmax:
                if s == 1:
                    hit_t = h2[j] >= thr
                    hit_r = o2[j] <= rev
                else:
                    hit_t = o2[j] <= thr
                    hit_r = h2[j] >= rev
                if hit_t:
                    res = 2
                elif hit_r:
                    res = 1
                jend = j
                j += 1
            code[e, kk] = res
            if res == 1:
                pnl[e, kk] = ks[kk]
            elif res == 2:
                pnl[e, kk] = -ks[kk]
            else:
                pnl[e, kk] = s * (L2 - l2[jend]) / pipu
    return code, pnl


def b_events(t: Tape) -> dict:
    if t.smin.size == 0:
        z = np.zeros(0, dtype=np.int64)
        return dict(week=z, off=z, code=np.zeros((0, len(KS)), dtype=np.int8), pnl=np.zeros((0, len(KS))), cost=np.zeros(0))
    day = t.smin // 1440
    rows, lev, side = level_events(day, t.h2, t.o2, PIPU)
    code, pnl = level_outcomes(rows, lev, side, t.h2, t.o2, t.l2, t.utc, t.seg_end, np.array(KS, dtype=np.int64), PIPU, HORIZON)
    return dict(week=week_of_min(t.utc[rows]), off=lev % 100, code=code, pnl=pnl, cost=t.spr[rows], rows=rows, lev=lev, side=side)


def b_tables(ev_by_pair: dict, pairs: list) -> dict:
    """Per (week, pair, offset, k): REV, THR, OPEN, sum pnl, sum cost. Returns the array and the week ids."""
    weeks = np.unique(np.concatenate([ev_by_pair[p]["week"] for p in pairs] + [np.zeros(0, dtype=np.int64)]))
    nW, nP, nK = weeks.size, len(pairs), len(KS)
    A = np.zeros((nW, nP, 100, nK, 5))
    for pi, p in enumerate(pairs):
        e = ev_by_pair[p]
        if e["week"].size == 0:
            continue
        wi = np.searchsorted(weeks, e["week"])
        for kk in range(nK):
            key = (wi * nP + pi) * 100 + e["off"]
            c = e["code"][:, kk]
            n_ = nW * nP * 100
            for col, w in ((0, c == 1), (1, c == 2), (2, c == 0)):
                A[:, :, :, kk, col] += np.bincount(key, weights=w.astype(float), minlength=n_).reshape(nW, nP, 100)
            A[:, :, :, kk, 3] += np.bincount(key, weights=e["pnl"][:, kk], minlength=n_).reshape(nW, nP, 100)
            A[:, :, :, kk, 4] += np.bincount(key, weights=e["cost"], minlength=n_).reshape(nW, nP, 100)
    return dict(A=A, weeks=weeks, pairs=list(pairs))


def fam_sums(A: np.ndarray, fam: str) -> np.ndarray:
    """(weeks, pairs, k, 5) summed over the family's offsets."""
    return A[:, :, list(FAM[fam]), :, :].sum(axis=2)


def p_rev(S):
    rv, th = S[..., 0], S[..., 1]
    with np.errstate(invalid="ignore", divide="ignore"):
        return rv / (rv + th)


def b_cell(F_: np.ndarray, C_: np.ndarray, W: np.ndarray) -> dict:
    """F_, C_: (weeks, 5) sums of a family and of CTRL. Effect in pp, fade gross / cost / net, differences with CTRL."""
    tf, tc = F_.sum(axis=0), C_.sum(axis=0)
    n = tf[0] + tf[1] + tf[2]
    nc = tc[0] + tc[1] + tc[2]
    if n < 5 or nc < 5:
        return dict(n=int(n))
    Bf, Bc = W @ F_, W @ C_
    eff = 100 * (p_rev(tf) - p_rev(tc))
    effb = 100 * (p_rev(Bf) - p_rev(Bc))
    nb = Bf[:, 0] + Bf[:, 1] + Bf[:, 2]
    ncb = Bc[:, 0] + Bc[:, 1] + Bc[:, 2]
    with np.errstate(invalid="ignore", divide="ignore"):
        gross, cost = tf[3] / n, tf[4] / n
        grossb, netb = Bf[:, 3] / nb, (Bf[:, 3] - Bf[:, 4]) / nb
        dg, dgb = gross - tc[3] / nc, grossb - Bc[:, 3] / ncb
    _s, t_eff = tstat(eff, effb)
    _s, t_g = tstat(gross, grossb)
    _s, t_net = tstat(gross - cost, netb)
    _s, t_dg = tstat(dg, dgb)
    return dict(n=int(n), n_ctrl=int(nc), p_rev=float(100 * p_rev(tf)), p_rev_ctrl=float(100 * p_rev(tc)), eff=float(eff), t=t_eff,
                open_share=float(tf[2] / n), gross=float(gross), t_g=t_g, cost=float(cost), net_sp=float((gross - cost) / cost) if cost > 0 else float("nan"),
                t_net=t_net, dgross=float(dg), t_dg=t_dg, dgross_sp=float(dg / cost) if cost > 0 else float("nan"))


def section_b_half(tb: dict, seed: int = SEED) -> dict:
    A, weeks, pairs = tb["A"], tb["weeks"], tb["pairs"]
    if weeks.size < 10:
        return {}
    W = boot_W(weeks.size, BOOT, seed)
    ctrl = fam_sums(A, "CTRL")
    out = {"n_weeks": int(weeks.size), "cells": {}}
    for fam in ("R00", "R50", "ROUND"):
        F_ = fam_sums(A, fam)
        for kk, k in enumerate(KS):
            out["cells"]["%s|k%d|POOLED" % (fam, k)] = b_cell(F_[:, :, kk, :].sum(axis=1), ctrl[:, :, kk, :].sum(axis=1), W)
            for pi, p in enumerate(pairs):
                out["cells"]["%s|k%d|%s" % (fam, k, p)] = b_cell(F_[:, pi, kk, :], ctrl[:, pi, kk, :], W)
    # CTRL itself as a rule (its fade gross and net) for reference
    for kk, k in enumerate(KS):
        c = ctrl[:, :, kk, :].sum(axis=1)
        tc = c.sum(axis=0)
        n = tc[0] + tc[1] + tc[2]
        out["cells"]["CTRL|k%d|POOLED" % k] = dict(n=int(n), p_rev=float(100 * p_rev(tc)), gross=float(tc[3] / n) if n else float("nan"),
                                                   cost=float(tc[4] / n) if n else float("nan"))
    # placebo rank of R00 and R50 among the 100 offsets, pooled
    pr = {}
    for kk, k in enumerate(KS):
        S = A[:, :, :, kk, :].sum(axis=(0, 1))          # (100, 5)
        pv = 100 * p_rev(S)
        order = np.argsort(-pv)
        rank = np.empty(100, dtype=np.int64)
        rank[order] = np.arange(1, 101)
        pr["k%d" % k] = dict(rank_R00=int(rank[0]), rank_R50=int(rank[50]), p_R00=float(pv[0]), p_R50=float(pv[50]),
                             med=float(np.median(pv)), lo=float(pv.min()), hi=float(pv.max()), sd=float(pv.std()),
                             sd_binom=float(100 * np.sqrt(0.25 / np.mean(S[:, 0] + S[:, 1]))),
                             near=float(np.mean(pv[[o for o in range(100) if min(o % 50, 50 - o % 50) <= 3]])),
                             far=float(np.mean(pv[[o for o in range(100) if min(o % 50, 50 - o % 50) >= 10]])))
    out["placebo"] = pr
    # planted: PLANT vs CTRL with THR -> REV at share q, k = 10, pooled
    kk = KS.index(K_PRIMARY)
    P_ = fam_sums(A, "PLANT")[:, :, kk, :].sum(axis=1)
    C_ = ctrl[:, :, kk, :].sum(axis=1)
    rng = np.random.default_rng(seed + 7)
    W2 = boot_W(weeks.size, PLANT_BOOT, seed + 8)
    det = {}
    for q in PLANT_Q:
        hits, shifts = 0, []
        for _ in range(PLANT_DRAWS):
            f = rng.binomial(P_[:, 1].astype(np.int64), q).astype(float)
            X = P_.copy()
            X[:, 0] += f
            X[:, 1] -= f
            X[:, 3] += 2 * K_PRIMARY * f
            c = b_cell(X, C_, W2)
            hits += int(c.get("t", 0) >= 2)
            shifts.append(c.get("eff", np.nan))
        det["%g" % q] = dict(share=hits / float(PLANT_DRAWS), eff=float(np.nanmean(shifts)))
    out["plant"] = det
    return out


def section_b(tapes: dict, seed: int = SEED) -> dict:
    out = {}
    for name, lo, hi, tp in HALVES_BC:
        ev = {}
        pairs = []
        for p in PAIRS_B:
            t = tapes.get((p, tp))
            if t is None:
                continue
            ev[p] = b_events(t.slice(ep_min(lo), ep_min(hi)))
            pairs.append(p)
        if not pairs:
            continue
        out[name] = section_b_half(b_tables(ev, pairs), seed)
        out[name]["events"] = {p: int(ev[p]["week"].size) for p in pairs}
    return out


# --- section C: weekend gap fill --------------------------------------------------------------------------------------------

@njit(cache=False)
def reach(i0, i1, target, down, h2, o2):
    """First row in [i0, i1] whose low (down) / high (up) reaches target, -1 if none."""
    for j in range(i0, i1 + 1):
        if down:
            if o2[j] <= target:
                return j
        else:
            if h2[j] >= target:
                return j
    return -1


@njit(cache=False)
def reach_many(i0s, i1s, targets, downs, h2, o2):
    out = np.empty(i0s.size, dtype=np.int64)
    for e in range(i0s.size):
        if i0s[e] > i1s[e]:
            out[e] = -1
        else:
            out[e] = reach(i0s[e], i1s[e], targets[e], downs[e], h2, o2)
    return out


def horizon_end(t: Tape, i: np.ndarray, t_from: np.ndarray) -> tuple:
    """Last row index at or before t_from + HORIZON and whether the session lasts that long."""
    i = np.asarray(i, dtype=np.int64)
    end = np.searchsorted(t.utc, np.asarray(t_from) + HORIZON, side="right") - 1
    se = t.seg_end[i]
    full = (se > end) | (t.utc[se] >= np.asarray(t_from) + HORIZON - SESSION_GAP)
    return np.minimum(end, se), full


def size_bin(x) -> np.ndarray:
    return np.searchsorted(np.array(BINS[1:-1]), np.abs(np.asarray(x, dtype=float)), side="right")


def gap_events(t: Tape) -> dict:
    sm = t.smin
    if sm.size < 2:
        return {}
    j = np.flatnonzero((np.diff(sm) > 1440) & (server_weekday(sm[:-1]) == 4) & np.isin(server_weekday(sm[1:]), (6, 0))) + 1
    F_, O_ = t.l2[j - 1], t.f2[j]
    g2 = O_ - F_
    gp = g2 / PIPU
    keep = np.abs(gp) >= GAP_MIN
    out = dict(n_weekends=int(j.size), gaps_all=gp)
    j, F_, O_, g2, gp = j[keep], F_[keep], O_[keep], g2[keep], gp[keep]
    end, full = horizon_end(t, j, t.utc[j])
    j, F_, O_, g2, gp, end = j[full], F_[full], O_[full], g2[full], gp[full], end[full]
    up = g2 > 0
    # FILL: half the gap back
    tgt = np.where(up, O_ - (g2 + 1) // 2, O_ - (g2 // 2))   # integer mid2 level at or beyond the half (rounded toward F)
    hit = reach_many(j, end, tgt, up, t.h2, t.o2)
    fill = hit >= 0
    # fade: TP at the half level, stop at O + g
    sl = O_ + g2
    hit_sl = reach_many(j, end, sl, ~up, t.h2, t.o2)
    tp_first = fill & ((hit_sl < 0) | (hit < hit_sl))
    sl_first = (hit_sl >= 0) & ~tp_first
    exit_i = np.where(tp_first, hit, np.where(sl_first, hit_sl, end))
    sgn = np.where(up, -1.0, 1.0)                               # the fade direction: short a gap up
    gross = np.where(tp_first, np.abs(O_ - tgt) / PIPU, np.where(sl_first, -np.abs(g2) / PIPU, sgn * (t.l2[end] - O_) / PIPU))
    s_open = t.fs[j] / 10.0
    cost = s_open / 2 + t.spr[exit_i] / 2
    sp_at = {}
    for dm in (5, 15, 60):
        k = np.searchsorted(t.utc, t.utc[j] + dm, side="left")
        k = np.minimum(k, t.utc.size - 1)
        sp_at[dm] = t.spr[k]
    # sensitivity: entry 15 minutes after the open
    k15 = np.minimum(np.searchsorted(t.utc, t.utc[j] + 15, side="left"), t.utc.size - 1)
    pre_tp = reach_many(j, k15 - 1, tgt, up, t.h2, t.o2)
    pre_sl = reach_many(j, k15 - 1, sl, ~up, t.h2, t.o2)
    ok15 = (pre_tp < 0) & (pre_sl < 0) & (k15 < end)
    e15 = t.l2[k15]
    h_tp = reach_many(k15 + 1, end, tgt, up, t.h2, t.o2)
    h_sl = reach_many(k15 + 1, end, sl, ~up, t.h2, t.o2)
    tp15 = (h_tp >= 0) & ((h_sl < 0) | (h_tp < h_sl))
    sl15 = (h_sl >= 0) & ~tp15
    x15 = np.where(tp15, h_tp, np.where(sl15, h_sl, end))
    xp = np.where(tp15, tgt, np.where(sl15, sl, t.l2[end]))
    g15 = sgn * (xp - e15) / PIPU
    c15 = t.ls[k15] / 10.0 / 2 + t.spr[x15] / 2
    out.update(row=j, week=week_of_min(t.utc[j]), gap=gp, fill=fill, gross=gross, cost=cost, s_open=s_open, sp5=sp_at[5],
               sp15=sp_at[15], sp60=sp_at[60], tp=tp_first, sl=sl_first, ok15=ok15, g15=g15, c15=c15,
               book_med=float(np.median(t.spr[(server_weekday(t.smin) < 5)])) if t.smin.size else float("nan"))
    return out


def gap_diag(t: Tape) -> dict:
    """DIAGNOSTIC added after the first numbers (not a test): (i) minutes from the open to the half-fill of the defined events;
    (ii) the gap RE-MEASURED with the mid at open + 15 min (O15 - F, |g15| >= 10), its half-fill from O15 within the open's 24 h."""
    sm = t.smin
    if sm.size < 2:
        return {}
    j = np.flatnonzero((np.diff(sm) > 1440) & (server_weekday(sm[:-1]) == 4) & np.isin(server_weekday(sm[1:]), (6, 0))) + 1
    end, full = horizon_end(t, j, t.utc[j])
    j, end = j[full], end[full]
    F_, O_ = t.l2[j - 1], t.f2[j]
    g2 = O_ - F_
    keep = np.abs(g2) >= GAP_MIN * PIPU
    up = g2 > 0
    tgt = np.where(up, O_ - (g2 + 1) // 2, O_ - (g2 // 2))
    hit = reach_many(j, end, tgt, up, t.h2, t.o2)
    mins = np.where(hit >= 0, t.utc[np.maximum(hit, 0)] - t.utc[j], -1)[keep]
    k15 = np.minimum(np.searchsorted(t.utc, t.utc[j] + 15, side="left"), t.utc.size - 1)
    O15 = t.l2[k15]
    g15 = O15 - F_
    k_ = (np.abs(g15) >= GAP_MIN * PIPU) & (k15 < end)
    up15 = g15 > 0
    tgt15 = np.where(up15, O15 - (g15 + 1) // 2, O15 - (g15 // 2))
    hit15 = reach_many(k15 + 1, end, tgt15, up15, t.h2, t.o2)
    return dict(fill_min=mins, g15=(g15 / PIPU)[k_], fill15=(hit15 >= 0)[k_], week15=week_of_min(t.utc[j])[k_])


def control_moves(t: Tape) -> dict:
    """Hourly moves >= GAP_MIN pips at every full UTC hour and their half-retrace within HORIZON."""
    if t.utc.size < 100:
        return dict(bin=np.zeros(0, dtype=np.int64), fill=np.zeros(0, dtype=bool))
    h0 = (int(t.utc[0]) // 60 + 1) * 60
    h1 = (int(t.utc[-1]) // 60) * 60 - 60 - HORIZON
    if h1 <= h0:
        return dict(bin=np.zeros(0, dtype=np.int64), fill=np.zeros(0, dtype=bool))
    q0 = np.arange(h0, h1, 60, dtype=np.int64)
    i0 = point_at(t, q0, CTRL_STALE)
    i1 = point_at(t, q0 + 60, CTRL_STALE)
    ok = (i0 >= 0) & (i1 >= 0)
    q0, i0, i1 = q0[ok], i0[ok], i1[ok]
    ok = t.seg[i0] == t.seg[i1]
    q0, i0, i1 = q0[ok], i0[ok], i1[ok]
    m2 = t.l2[i1] - t.l2[i0]
    ok = np.abs(m2) >= GAP_MIN * PIPU
    q0, i0, i1, m2 = q0[ok], i0[ok], i1[ok], m2[ok]
    end, full = horizon_end(t, i1, q0 + 60)
    q0, i0, i1, m2, end = q0[full], i0[full], i1[full], m2[full], end[full]
    up = m2 > 0
    P = t.l2[i1]
    tgt = np.where(up, P - (m2 + 1) // 2, P - (m2 // 2))
    hit = reach_many(i1 + 1, end, tgt, up, t.h2, t.o2)
    return dict(bin=size_bin(m2 / PIPU), fill=hit >= 0, move=m2 / PIPU)


def section_c_half(evs: dict, ctrls: dict, legs: list, seed: int = SEED, diags=None) -> dict:
    out = {"legs": {}, "spreads": {}}
    dg_w, dg_d, dg_f, dg_min = [], [], [], []
    all_w, all_d, all_g, all_c, all_leg, all_fill = [], [], [], [], [], []
    all_g15, all_c15, all_w15 = [], [], []
    for p in legs:
        e, c = evs.get(p) or {}, ctrls.get(p) or {}
        if not e or "row" not in e:
            continue
        rate = np.full(len(BINS) - 1, np.nan)
        nb = np.bincount(c["bin"], minlength=len(BINS) - 1)
        fb = np.bincount(c["bin"], weights=c["fill"].astype(float), minlength=len(BINS) - 1)
        good = nb >= 30
        rate[good] = fb[good] / nb[good]
        b = size_bin(e["gap"])
        ex = rate[b]
        keep = np.isfinite(ex)
        d = e["fill"][keep].astype(float) - ex[keep]
        all_w.append(e["week"][keep]); all_d.append(d); all_fill.append(e["fill"][keep])
        all_g.append(e["gross"][keep]); all_c.append(e["cost"][keep]); all_leg.append(np.full(int(keep.sum()), p))
        dgx = (diags or {}).get(p) or {}
        if dgx:
            ex15 = rate[size_bin(dgx["g15"])]
            k2 = np.isfinite(ex15)
            dg_w.append(dgx["week15"][k2]); dg_d.append(dgx["fill15"][k2].astype(float) - ex15[k2]); dg_f.append(dgx["fill15"][k2])
            dg_min.append(dgx["fill_min"])
        k15 = keep & e["ok15"]
        all_g15.append(e["g15"][k15]); all_c15.append(e["c15"][k15]); all_w15.append(e["week"][k15])
        out["legs"][p] = dict(n_weekends=e["n_weekends"], n_gaps=int(e["gap"].size), n_used=int(keep.sum()),
                              ctrl_n=nb.tolist(), ctrl_rate=[None if not np.isfinite(r) else float(r) for r in rate])
        out["spreads"][p] = dict(open=float(np.median(e["s_open"])), p5=float(np.median(e["sp5"])), p15=float(np.median(e["sp15"])),
                                 p60=float(np.median(e["sp60"])), book=e["book_med"])
    if not all_w:
        return out
    W_ = np.concatenate(all_w); D_ = np.concatenate(all_d); G_ = np.concatenate(all_g); C_ = np.concatenate(all_c)
    LG = np.concatenate(all_leg); FL = np.concatenate(all_fill)
    out["pooled"] = c_cell(W_, D_, FL, G_, C_, seed)
    for p in legs:
        m = LG == p
        if m.sum() >= 5:
            out["legs"][p].update(c_cell(W_[m], D_[m], FL[m], G_[m], C_[m], seed))
    if dg_w:
        dW, dD, dF, dM = np.concatenate(dg_w), np.concatenate(dg_d), np.concatenate(dg_f), np.concatenate(dg_min)
        u_, inv_ = block_index(dW)
        T_ = boot_W(u_.size, BOOT, seed + 12) @ bsum(inv_, u_.size, np.ones(dD.size), dD)
        _s, t15 = tstat(float(100 * dD.mean()), 100 * T_[:, 1] / T_[:, 0])
        filled = dM[dM >= 0]
        out["diag"] = dict(n15=int(dD.size), fill15=float(100 * dF.mean()), eff15=float(100 * dD.mean()), t15=t15,
                           n_fills=int(filled.size), within1=float(np.mean(filled <= 1)) if filled.size else float("nan"),
                           within5=float(np.mean(filled <= 5)) if filled.size else float("nan"),
                           within60=float(np.mean(filled <= 60)) if filled.size else float("nan"))
    g15, c15, w15 = np.concatenate(all_g15), np.concatenate(all_c15), np.concatenate(all_w15)
    out["sens15"] = rule_stat(g15, c15, w15, seed=seed + 9) if g15.size >= 3 else dict(n=int(g15.size))
    # planted: share q of the non-fills turned into fills, pooled
    u, inv = block_index(W_)
    W2 = boot_W(u.size, PLANT_BOOT, seed + 10)
    rng = np.random.default_rng(seed + 11)
    nonfill = ~FL
    det = {}
    for q in PLANT_QC:
        hits = 0
        for _ in range(PLANT_DRAWS):
            flip = nonfill & (rng.random(FL.size) < q)
            d = D_ + flip
            S = bsum(inv, u.size, np.ones(d.size), d)
            T = W2 @ S
            sd, tt = tstat(float(d.mean()), T[:, 1] / T[:, 0])
            hits += int(tt >= 2)
        det["%g" % q] = dict(share=hits / float(PLANT_DRAWS), eff=float(100 * (D_.mean() + q * nonfill.mean())))
    out["plant"] = det
    return out


def c_cell(W_, D_, FL, G_, C_, seed) -> dict:
    u, inv = block_index(W_)
    n = D_.size
    S = bsum(inv, u.size, np.ones(n), D_, G_, C_)
    W = boot_W(u.size, BOOT, seed)
    T = W @ S
    eff = float(100 * D_.mean())
    _s, te = tstat(eff, 100 * T[:, 1] / T[:, 0])
    gm, cm = float(G_.mean()), float(C_.mean())
    _s, tg = tstat(gm, T[:, 2] / T[:, 0])
    _s, tn = tstat(gm - cm, (T[:, 2] - T[:, 3]) / T[:, 0])
    return dict(n=int(n), fill=float(100 * FL.mean()), exp=float(100 * (FL.mean() - D_.mean())), eff=eff, t=te, gross=gm, t_g=tg,
                cost=cm, net=gm - cm, net_sp=(gm - cm) / cm if cm > 0 else float("nan"), t_net=tn)


def section_c(tapes: dict, seed: int = SEED) -> dict:
    out = {}
    for name, lo, hi, tp in HALVES_BC:
        evs, ctrls, diags, legs = {}, {}, {}, []
        for p in LEGS_C:
            t = tapes.get((p, tp))
            if t is None:
                continue
            ts = t.slice(ep_min(lo), ep_min(hi))
            evs[p] = gap_events(ts)
            ctrls[p] = control_moves(ts)
            diags[p] = gap_diag(ts)
            legs.append(p)
        if legs:
            out[name] = section_c_half(evs, ctrls, legs, seed, diags)
    return out


# --- scoring ------------------------------------------------------------------------------------------------------------------

def pays(c: dict) -> bool:
    return bool(c) and np.isfinite(c.get("net_sp", np.nan)) and c.get("net_sp", -1) > 0 and c.get("t_net", 0) >= 2


def score(res: dict) -> dict:
    A, Bs, C = res.get("A", {}), res.get("B", {}), res.get("C", {})
    sc = {}
    d10 = A.get("D10", {}).get("E1", {})
    sc["G1"] = dict(hit=bool(d10.get("e", np.nan) > 0 and d10.get("t", 0) > 2), e=d10.get("e"), t=d10.get("t"))
    r = A.get("R", {})
    e_r, c_r = r.get("E1", {}).get("e", np.nan), r.get("A1", {}).get("cost", np.nan)
    sc["G2"] = dict(hit=bool(np.isfinite(e_r) and np.isfinite(c_r) and e_r < c_r), e=e_r, spread=c_r)
    key = "R00|k%d|POOLED" % K_PRIMARY
    r1 = [Bs.get(h, {}).get("cells", {}).get(key, {}) for h in ("H1", "H2")]
    sc["R1"] = dict(hit=all(c.get("eff", np.nan) > 0 and c.get("t", 0) > 2 for c in r1),
                    eff=[c.get("eff") for c in r1], t=[c.get("t") for c in r1])
    r2 = [Bs.get(h, {}).get("cells", {}).get(key, {}) for h in ("H1", "H2", "R")]
    sc["R2"] = dict(hit=all(np.isfinite(c.get("dgross", np.nan)) and c.get("dgross") < c.get("cost") for c in r2),
                    dgross=[c.get("dgross") for c in r2], spread=[c.get("cost") for c in r2])
    w1 = [C.get(h, {}).get("pooled", {}) for h in ("H1", "H2")]
    sc["W1"] = dict(hit=all(c.get("eff", np.nan) > 0 and c.get("t", 0) > 2 for c in w1), eff=[c.get("eff") for c in w1],
                    t=[c.get("t") for c in w1])
    w2 = C.get("R", {}).get("pooled", {})
    sc["W2"] = dict(hit=bool(w2) and not pays(w2), net_sp=w2.get("net_sp"), t_net=w2.get("t_net"))
    cands = []
    for rule in ("A1", "A2"):
        if all(pays(A.get(h, {}).get(rule, {})) for h in ("H1", "H2", "R")):
            cands.append("A %s USDJPY" % rule)
    for fam in ("R00", "R50"):
        for k in KS:
            for p in PAIRS_B:
                kk = "%s|k%d|%s" % (fam, k, p)
                if all(pays(Bs.get(h, {}).get("cells", {}).get(kk, {})) for h in ("H1", "H2", "R")):
                    cands.append("B " + kk)
    for p in LEGS_C:
        if all(pays(C.get(h, {}).get("legs", {}).get(p, {})) for h in ("H1", "H2", "R")):
            cands.append("C fade " + p)
    sc["X"] = dict(hit=not cands, candidates=cands)
    return sc


def leg_words(res: dict) -> dict:
    out = {}
    for h in ("H1", "H2", "R"):
        cells = res.get("B", {}).get(h, {}).get("cells", {})
        eff = {p: cells.get("R00|k%d|%s" % (K_PRIMARY, p), {}).get("dgross_sp", np.nan) for p in PAIRS_B}
        out["B_R00_k%d_%s" % (K_PRIMARY, h)] = LL.judge(eff, material=1.0, name="B R00 minus CTRL fade gross, spreads, %s" % h)
        legs = res.get("C", {}).get(h, {}).get("legs", {})
        eff = {p: legs.get(p, {}).get("net_sp", np.nan) for p in LEGS_C}
        out["C_fade_%s" % h] = LL.judge(eff, material=1.0, name="C fade net, spreads, %s" % h)
    return out


# --- analysis and report -------------------------------------------------------------------------------------------------------

def load_all(need) -> dict:
    tapes = {}
    for sym, tp in need:
        p = min_path(sym, tp)
        if os.path.exists(p):
            tapes[(sym, tp)] = load_tape(sym, tp)
    return tapes


def analyse(seed: int = SEED) -> dict:
    need = sorted({(p, tp) for p in PAIRS_B for tp in TAPES})
    res = {"clock": {}, "meta": {}}
    tapes = {}
    for key in need:
        p = min_path(*key)
        if not os.path.exists(p):
            res["meta"]["%s_%s" % key] = "MISSING"
            continue
        tapes[key] = load_tape(*key)
        t = tapes[key]
        res["meta"]["%s_%s" % key] = dict(files=len(t.meta["files"]), first=t.meta["files"][0], last=t.meta["files"][-1],
                                          ticks=int(t.meta["ticks"][0]), rows=int(t.smin.size), bad=int(t.meta["bad"][0]),
                                          nonint=int(t.meta["nonint"][0]))
        res["clock"]["%s_%s" % key] = clock_check(t)
    t0 = time.time()
    res["A"] = section_a(tapes, seed)
    print("A done %.0f s" % (time.time() - t0), flush=True)
    res["B"] = section_b(tapes, seed)
    print("B done %.0f s" % (time.time() - t0), flush=True)
    res["C"] = section_c(tapes, seed)
    print("C done %.0f s" % (time.time() - t0), flush=True)
    res["score"] = score(res)
    res["words"] = leg_words(res)
    return res


LIMITS = (
    "DEBT (owner T-648): A uses weekends only - no Japanese holiday list is on disk. A gotobi date that is a Japanese holiday (Golden",
    "  Week, the 31 Dec - 3 Jan bank closure, Happy Mondays) should move to the preceding Tokyo business day and the holiday itself",
    "  should leave the 'other' set. A re-run with a holiday list cures it; it can only blur the gotobi set, not create an effect.",
    "ГРАНИЦА КОРПУСА: the order of ticks inside one minute row is unknown; B counts a row that reaches both k-levels as THR and C counts",
    "  a row that reaches both take and stop as a stop (against the hypothesis in both cases, equally for event and control).",
    "ГРАНИЦА КОРПУСА: the Dukascopy halves pay the Dukascopy spread of the same tape, not the Robo book's; only R is in the book's money.",
    "ГРАНИЦА КОРПУСА: a backtest fills the gap fade at the first quoted tick; the real Monday open has latency and slippage no tape shows.",
    "ГРАНИЦА КОРПУСА: the server clock is EET/EEST by the EU rule, so in the weeks when US DST has started and EU DST has not, the tape's",
    "  week opens at server Sunday 23:00 (the 'Mon00' share below 1 in section 0); UTC times are unaffected (checked by the fix peak).",
)


def render(res: dict, stamp: str, dstamp: str) -> str:
    L = []
    w = L.append
    w("ПРОИСХОЖДЕНИЕ: scripts/t648_flow_anomalies.py --report, %s (time by date); tapes = Dukascopy one-month tick files "
      "D:/Nevod_tick_cache_duka_hist 2008-01..2022-05 (USDJPY to 2026-06) and Robo tapes D:/Nevod_tick_cache 2022-06..2026-07 "
      "(files in section 0); clock = broker server EET/EEST by the EU rule -> UTC by t587.server_to_utc, checked per tape in "
      "section 0; zero engine; definition fixed %s, sha1 %s" % (stamp, dstamp, def_sha()[:12]))
    w("T-648 FLOW ANOMALIES: GOTOBI (USDJPY), ROUND LEVELS (9 majors), WEEKEND GAP FILL (7 live legs)")
    w("The definition below was fixed and stamped %s (time by date) into logs/t648/definition.json BEFORE any number was computed;" % dstamp)
    w("the report refuses to render if the text changed. All math in ASCII.")
    w("")
    w(DEFINITION)
    w("== 0. TAPES AND CLOCK ==")
    w("  tape            files  first file -> last file                                              ticks        rows  bad  offgrid")
    for k, m in res["meta"].items():
        if m == "MISSING":
            w("  %-15s MISSING" % k)
            continue
        w("  %-15s %5d  %s -> %s  %11d %10d %4d %5d" % (k, m["files"], m["first"][:30], m["last"][:30], m["ticks"], m["rows"], m["bad"], m["nonint"]))
    w("")
    w("  clock: week opens = rows after a break > 24 h; share at server Monday 00:00-00:04; their UTC hour (winter / summer, expected 22 / 21);")
    w("  tick-count peak in 00:30-01:30 UTC on weekdays (the Tokyo fix is 00:55 UTC all year: a wrong offset moves it by an hour in")
    w("  one season); count at 00:55 over the mean of 00:45-01:05; the UTC hour of the highest mean spread (the rollover).")
    w("  tape            opens  Mon00  UTCh w/s  fix peak w / s   ratio w / s    spread-peak hour w / s")
    for k, c in res["clock"].items():
        if not c:
            continue
        w("  %-15s %5d  %5.2f   %2d / %2d   %s / %s    %5.2f / %5.2f       %2d / %2d" % (
            k, c["week_opens"], c["open_server_monday_0005"], c["open_utc_hour_winter"], c["open_utc_hour_summer"], c["fix_peak_winter"],
            c["fix_peak_summer"], c["fix_ratio_winter"], c["fix_ratio_summer"], c["spread_peak_hour_winter"], c["spread_peak_hour_summer"]))
    w("")
    # A
    w("== A. GOTOBI, USDJPY (pips; t = month-block bootstrap; cost = the spread at the window ends, same tape) ==")
    w("  half  span                   days  drop(g)  n_g   n_o   E1 07:00-09:55     t     E2 09:55-12:00     t    y1 g / other")
    for h, r in res["A"].items():
        if "E1" not in r:
            w("  %-4s %s..%s  too few days" % (h, r["lo"], r["hi"]))
            continue
        w("  %-4s  %s..%s  %5d  %3d(%2d)  %4d  %4d   %+7.2f        %+6.2f   %+7.2f        %+6.2f   %+6.2f / %+6.2f" % (
            h, r["lo"], r["hi"], r["n_days"], r["n_drop"], r["n_drop_g"], r["E1"]["n_g"], r["E1"]["n_o"], r["E1"]["e"], r["E1"]["t"],
            r["E2"]["e"], r["E2"]["t"], r["mean_y1_g"], r["mean_y1_o"]))
    w("")
    w("  rules on gotobi days: A1 buy 07:00 -> sell 09:55 JST; A2 sell 09:55 -> buy 12:00 JST")
    w("  half  rule    n   gross pips   t_g    cost pips   net pips   net in spreads   t_net   E1 in spreads")
    for h, r in res["A"].items():
        if "A1" not in r:
            continue
        for rule in ("A1", "A2"):
            s = r[rule]
            w("  %-4s  %s  %4d   %+7.2f    %+6.2f    %6.2f    %+7.2f     %+7.2f        %+6.2f    %s" % (
                h, rule, s["n"], s["gross"], s["t_g"], s["cost"], s["net"], s["net_sp"], s["t_net"],
                fmt(r["E1"]["e"] / s["cost"]) if rule == "A1" else ""))
    w("")
    w("  controls: placebo rank of E1 (500 draws of random business days, as many per month as gotobi days); planted s pips on y1")
    w("  half  P(placebo >= E1)  P(|placebo| >= |E1|)  placebo sd   detection of t>=2 at s = " + " ".join("%g" % s for s in PLANT_A) + " pips")
    for h, r in res["A"].items():
        if "placebo" not in r:
            continue
        pl = r["placebo"]
        w("  %-4s      %5.3f              %5.3f            %5.2f       %s   (1 pip = %s spreads)" % (
            h, pl["rank_above"], pl["p_two"], pl["sd"], " ".join("%4.2f" % r["plant"][k] for k in r["plant"]),
            fmt(1.0 / r["cost_all_c1"], "%.2f") if r.get("cost_all_c1") else "n/a"))
    w("")
    w("  mean y1 by gotobi kind (reference, n / pips):")
    for h, r in res["A"].items():
        if "by_kind" in r:
            w("  %-4s  " % h + "  ".join("%s %d / %+5.2f" % (k, v[0], v[1]) for k, v in r["by_kind"].items()))
    w("")
    # B
    w("== B. ROUND LEVELS (first touch per server day; p_rev = REV / (REV + THR), pp; effect vs CTRL = o 23 / 73; t = week bootstrap;")
    w("   fade gross in pips; cost = one spread at the touch minute, same tape; dgross = fade gross minus CTRL fade gross) ==")
    for h, r in res["B"].items():
        if not r:
            continue
        w("  -- half %s: %d weeks; events (all offsets) %s" % (h, r["n_weeks"], " ".join("%s %d" % kv for kv in r["events"].items())))
        w("  fam   k  pair       n    p_rev  ctrl   effect pp    t     gross   t_g    cost   net_sp  t_net   dgross   t_d   dgross_sp")
        for fam in ("R00", "R50", "ROUND"):
            for k in KS:
                for p in ("POOLED",) + PAIRS_B:
                    c = r["cells"].get("%s|k%d|%s" % (fam, k, p), {})
                    if "eff" not in c:
                        continue
                    if p != "POOLED" and not (k == K_PRIMARY and fam != "ROUND"):
                        continue
                    w("  %-5s %2d  %-7s %6d   %5.1f  %5.1f   %+6.2f   %+6.2f   %+6.2f %+6.2f   %5.2f  %+6.2f %+6.2f   %+6.2f %+6.2f   %+6.2f" % (
                        fam, k, p, c["n"], c["p_rev"], c["p_rev_ctrl"], c["eff"], c["t"], c["gross"], c["t_g"], c["cost"], c["net_sp"],
                        c["t_net"], c["dgross"], c["t_dg"], c["dgross_sp"]))
        w("  CTRL as a rule (pooled): " + "  ".join("k%d n %d p_rev %.1f gross %+.2f cost %.2f" % (
            k, r["cells"]["CTRL|k%d|POOLED" % k]["n"], r["cells"]["CTRL|k%d|POOLED" % k]["p_rev"], r["cells"]["CTRL|k%d|POOLED" % k]["gross"],
            r["cells"]["CTRL|k%d|POOLED" % k]["cost"]) for k in KS))
        w("  placebo rank among the 100 offsets (1 = highest p_rev, pooled): " + "  ".join(
            "k%s R00 #%d (%.1f) R50 #%d (%.1f) range %.1f..%.1f sd %.2f" % (kk[1:], v["rank_R00"], v["p_R00"], v["rank_R50"], v["p_R50"], v["lo"], v["hi"], v["sd"])
            for kk, v in r["placebo"].items()))
        w("  DIAGNOSTIC (added after the first numbers, not a test): sd of p_rev across the 100 offsets vs the binomial sd of one offset, and"
          " the mean p_rev of offsets within 3 pips of 00/50 vs 10+ pips away: " + "  ".join(
              "k%s sd %.2f vs %.2f, near %.1f far %.1f" % (kk[1:], v["sd"], v["sd_binom"], v["near"], v["far"]) for kk, v in r["placebo"].items()))
        w("  planted (PLANT o 37/87 vs CTRL, k = %d, THR -> REV at share q): " % K_PRIMARY + "  ".join(
            "q %s: eff %+.2f pp detect %.2f" % (q, v["eff"], v["share"]) for q, v in r["plant"].items()))
        w("")
    # C
    w("== C. WEEKEND GAP FILL (|gap| >= 10 pips; FILL = half the gap back within 24 h; expected = the size-binned control fill of the")
    w("   same pair and half; effect pp; fade: take half the gap, stop a further gap, 24 h; cost = s_open/2 + s_exit/2, same tape) ==")
    for h, r in res["C"].items():
        if "pooled" not in r:
            continue
        w("  -- half %s" % h)
        w("  pair      weekends gaps used  fill%  exp%   effect pp   t     gross   t_g    cost   net    net_sp  t_net")
        for p in ("POOLED",) + LEGS_C:
            c = r["pooled"] if p == "POOLED" else r["legs"].get(p, {})
            if "eff" not in c:
                continue
            lg = r["legs"].get(p, {})
            w("  %-7s   %5s   %4s %4d  %5.1f  %5.1f   %+6.2f   %+6.2f  %+7.2f %+6.2f  %6.2f %+7.2f  %+6.2f %+6.2f" % (
                p, lg.get("n_weekends", ""), lg.get("n_gaps", ""), c["n"], c["fill"], c["exp"], c["eff"], c["t"], c["gross"], c["t_g"],
                c["cost"], c["net"], c["net_sp"], c["t_net"]))
        w("  spreads, median pips: pair open / +5 / +15 / +60 min / tape median")
        w("  " + "  ".join("%s %.1f/%.1f/%.1f/%.1f/%.2f" % (p, s["open"], s["p5"], s["p15"], s["p60"], s["book"]) for p, s in r["spreads"].items()))
        s15 = r.get("sens15", {})
        if "gross" in s15:
            w("  SENSITIVITY entry at open + 15 min (pooled): n %d gross %+.2f (t %+.2f) cost %.2f net %+.2f = %+.2f spreads (t %+.2f)" % (
                s15["n"], s15["gross"], s15["t_g"], s15["cost"], s15["net"], s15["net_sp"], s15["t_net"]))
        dg = r.get("diag")
        if dg:
            w("  DIAGNOSTIC (added after the first numbers, not a test): of %d defined fills, %.2f came within 1 min of the open, %.2f within 5,"
              " %.2f within 60; the gap re-measured at open + 15 min (n %d): fill %.1f%%, effect vs the same control %+.2f pp (t %+.2f)" % (
                  dg["n_fills"], dg["within1"], dg["within5"], dg["within60"], dg["n15"], dg["fill15"], dg["eff15"], dg["t15"]))
        w("  planted (non-fill -> fill at share q, pooled): " + "  ".join("q %s: eff %+.1f pp detect %.2f" % (q, v["eff"], v["share"])
                                                                     for q, v in r["plant"].items()))
        w("  control hourly moves per size bin (pooled n): " + " ".join(
            "%d" % sum(r["legs"][p]["ctrl_n"][b] for p in r["legs"]) for b in range(len(BINS) - 1)))
        w("")
    # words
    w("== PER-LEG WORD (scripts/leg_or_law.py judge, material = 1 spread) ==")
    for k, v in res["words"].items():
        w("  %-22s %s; legs %d, positive %d of %d, p_sign %s, top %s %s" % (
            k, v["verdict"], v["n_legs"], v["pos"], v["n_signed"], fmt(v["p_sign"], "%.3f"), v["top_leg"], fmt(v["top_effect"])))
    w("")
    w("== LIMITS, EACH NAMED BY ITS KIND ==")
    for line in LIMITS:
        w("  " + line)
    w("")
    w("== PREDICTIONS (T-648 predict_1103, written 03.11 09:06 before any number) ==")
    sc = res["score"]
    w("  G1 p=0.55 D10 E1 > 0 at t > 2: %s (E1 %s pips, t %s)" % ("HIT" if sc["G1"]["hit"] else "MISS", fmt(sc["G1"]["e"]), fmt(sc["G1"]["t"])))
    w("  G2 p=0.65 R E1 below one Robo spread: %s (E1 %s pips, spread %s)" % ("HIT" if sc["G2"]["hit"] else "MISS", fmt(sc["G2"]["e"]), fmt(sc["G2"]["spread"])))
    w("  R1 p=0.50 pooled R00 effect k=10 > 0 at t > 2 in H1 and H2: %s (eff %s pp, t %s)" % (
        "HIT" if sc["R1"]["hit"] else "MISS", "/".join(fmt(x) for x in sc["R1"]["eff"]), "/".join(fmt(x) for x in sc["R1"]["t"])))
    w("  R2 p=0.70 R00 - CTRL fade gross below one spread in H1, H2, R: %s (dgross %s pips vs spread %s)" % (
        "HIT" if sc["R2"]["hit"] else "MISS", "/".join(fmt(x) for x in sc["R2"]["dgross"]), "/".join(fmt(x) for x in sc["R2"]["spread"])))
    w("  W1 p=0.60 pooled gap-fill effect > 0 at t > 2 in H1 and H2: %s (eff %s pp, t %s)" % (
        "HIT" if sc["W1"]["hit"] else "MISS", "/".join(fmt(x) for x in sc["W1"]["eff"]), "/".join(fmt(x) for x in sc["W1"]["t"])))
    w("  W2 p=0.65 the fade rule does not pay on R: %s (net %s spreads, t_net %s)" % (
        "HIT" if sc["W2"]["hit"] else "MISS", fmt(sc["W2"]["net_sp"]), fmt(sc["W2"]["t_net"])))
    w("  X  p=0.80 no (pair, rule) pays in H1, H2 and R: %s (candidates: %s)" % (
        "HIT" if sc["X"]["hit"] else "MISS", ", ".join(sc["X"]["candidates"]) or "none"))
    w("")
    return "\n".join(L) + "\n"


def clean(o):
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return clean(o.tolist())
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def write_definition() -> int:
    os.makedirs(WORK, exist_ok=True)
    if os.path.exists(DEF_JSON):
        with open(DEF_JSON, encoding="utf-8") as f:
            d = json.load(f)
        if d["sha1"] != def_sha():
            print("REFUSED: the definition was fixed %s with sha1 %s and the text changed since" % (d["stamp"], d["sha1"]))
            return 1
        print("definition already fixed %s, sha1 %s" % (d["stamp"], d["sha1"]))
        return 0
    stamp = F647.now_stamp()
    with open(DEF_JSON, "w", encoding="utf-8") as f:
        json.dump(dict(stamp=stamp, sha1=def_sha(), text=DEFINITION), f, indent=1)
    head = ("ПРОИСХОЖДЕНИЕ: scripts/t648_flow_anomalies.py --fix-definition, %s (time by date); definition only, no number computed "
            "yet; sha1 %s\n\n" % (stamp, def_sha()[:12])) + DEFINITION + "\n(results pending: --report replaces this file and keeps the definition verbatim)\n"
    with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write(head)
    print(head)
    return 0


def run_report(write: bool) -> int:
    if not os.path.exists(DEF_JSON):
        print("REFUSED: run --fix-definition first")
        return 1
    with open(DEF_JSON, encoding="utf-8") as f:
        d = json.load(f)
    if d["sha1"] != def_sha():
        print("REFUSED: the definition text changed after it was fixed (%s)" % d["stamp"])
        return 1
    res = analyse()
    txt = render(res, F647.now_stamp(), d["stamp"])
    print(txt)
    if write:
        with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        with open(RES_JSON, "w", encoding="utf-8") as f:
            json.dump(clean(res), f, indent=1)
        print("written", OUT_TXT, RES_JSON)
    return 0


def run_prepare(only=None) -> int:
    for s in PAIRS_B:
        if only and s not in only:
            continue
        for tp in TAPES:
            if os.path.exists(min_path(s, tp)):
                print("%s %s: cached" % (s, tp), flush=True)
                continue
            print(build_minutes(s, tp), flush=True)
    return 0


def run_mini() -> int:
    """Judged mini-run: USDJPY 2015-03 from one Dukascopy month file through the whole path; prints numbers that exist only if
    the ticks were read, the clock converted and each section's event finder fired."""
    d = os.path.join(WORK, "mini")
    srcs = [x for x in duka_month_files("USDJPY") if x[0] in ("2015-02-01", "2015-03-01", "2015-04-01")]
    print(build_minutes("USDJPY", "duka", sources=srcs, out=min_path("USDJPY", "duka", d)), flush=True)
    t = load_tape("USDJPY", "duka", d)
    print("clock:", json.dumps(clock_check(t)))
    o = gotobi_obs(t, "2015-03-01", "2015-04-01")
    for k in range(o["days"].size):
        print("  %s gotobi %d y1 %+.1f y2 %+.1f cost %.2f" % (dt.date.fromordinal(int(o["days"][k])), int(o["g"][k]), o["y1"][k], o["y2"][k], o["c1"][k]))
    e = b_events(t.slice(ep_min("2015-03-01"), ep_min("2015-04-01")))
    print("B events %d, offsets 0: %d, 23/73: %d; k10 codes REV/THR/OPEN of offset 0: %s" % (
        e["week"].size, int((e["off"] == 0).sum()), int(np.isin(e["off"], (23, 73)).sum()),
        np.bincount(e["code"][e["off"] == 0, 1].astype(np.int64), minlength=3).tolist()))
    g = gap_events(t)
    print("C weekends %d, gaps >= 10 pips %d: %s" % (g.get("n_weekends", 0), g.get("gap", np.zeros(0)).size,
                                                    np.round(g.get("gaps_all", np.zeros(0)), 1).tolist()))
    c = control_moves(t)
    print("C control moves %d, fill share %.3f" % (c["fill"].size, float(c["fill"].mean()) if c["fill"].size else float("nan")))
    return 0


# --- self-test -----------------------------------------------------------------------------------------------------------------

def _synth_tape(rng, days: int, reflect: float = 0.0, start2: int = 2 * 110000, sd_pips: float = 0.8, sym: str = "EURUSD",
                push_pips: float = 0.5, push_min: int = 60) -> Tape:
    """Minute rows of a synthetic tape on the server clock: weekdays only, 1440 rows a day, a walk in mid2 units. PLANTED REVERSAL: when
    a step crosses a big figure, with probability `reflect` a drift of `push_pips` per minute back toward the approach side is added
    for the next `push_min` minutes. Rows carry high/low = max/min of the last mids of the minute and the previous minute."""
    base = calendar.timegm((2015, 3, 2, 0, 0, 0)) // 60
    big = 100 * PIPU
    sm, l2 = [], []
    x = start2
    d = 0
    k = 0
    push, left = 0.0, 0
    while k < days:
        wd = (base // 1440 + d + 3) % 7
        if wd < 5:
            st = rng.normal(0, sd_pips * PIPU, 1440)
            for m in range(1440):
                nx = x + int(round(st[m] + (push * PIPU if left > 0 else 0.0)))
                left -= 1
                lo, hi = min(x, nx), max(x, nx)
                c = (hi // big) * big
                if reflect > 0 and lo < c <= hi and x != c and rng.random() < reflect:
                    push, left = (-push_pips if nx > x else push_pips), push_min
                x = nx
                sm.append(base + (d * 1440) + m)
                l2.append(x)
            k += 1
        d += 1
    sm = np.array(sm, dtype=np.int64)
    l2 = np.array(l2, dtype=np.int64)
    prev = np.concatenate(([l2[0]], l2[:-1]))
    h2 = np.maximum(l2, prev)
    o2 = np.minimum(l2, prev)
    n = sm.size
    sp = np.full(n, 10, dtype=np.int64)
    return Tape(rows=[sm, prev, l2, h2, o2, sp, np.ones(n, dtype=np.int64), sp, sp], sym=sym)


def self_test() -> int:
    fails = []

    def check(name, cond, info=""):
        if not cond:
            fails.append("%s %s" % (name, info))

    # 1. clock: server -> UTC, JST targets
    s = calendar.timegm((2015, 3, 2, 0, 0, 0)) // 60
    check("winter offset", int(T587.server_to_utc(np.array([s * 60]))[0] // 60) == s - 120)
    s = calendar.timegm((2015, 7, 1, 0, 0, 0)) // 60
    check("summer offset", int(T587.server_to_utc(np.array([s * 60]))[0] // 60) == s - 180)
    a, b, c = jst_targets(dt.date(2024, 2, 5))
    check("07:00 JST", time.strftime("%Y-%m-%d %H:%M", time.gmtime(a * 60)) == "2024-02-04 22:00")
    check("09:55 JST", time.strftime("%Y-%m-%d %H:%M", time.gmtime(b * 60)) == "2024-02-05 00:55")
    check("12:00 JST", time.strftime("%Y-%m-%d %H:%M", time.gmtime(c * 60)) == "2024-02-05 03:00")
    check("eu summer", bool(eu_summer_min(np.array([calendar.timegm((2015, 7, 1, 0, 0, 0)) // 60]))[0])
          and not bool(eu_summer_min(np.array([calendar.timegm((2015, 1, 1, 0, 0, 0)) // 60]))[0]))
    check("weekday", int(server_weekday(np.array([calendar.timegm((2015, 3, 6, 12, 0, 0)) // 60]))[0]) == 4)
    # 2. gotobi calendar: Feb 2024 = 5 Mon, 10 Sat -> 9, 15 Thu, 20 Tue, 25 Sun -> 23, last bd 29 Thu
    gd = sorted(gotobi_days(2024, 2))
    check("gotobi Feb 2024", [x.day for x in gd] == [5, 9, 15, 20, 23, 29], str(gd))
    gd = sorted(gotobi_days(2026, 5))      # 5 Tue, 10 Sun -> 8, 15 Fri, 20 Wed, 25 Mon, last 29 Fri
    check("gotobi May 2026", [x.day for x in gd] == [5, 8, 15, 20, 25, 29], str(gd))
    check("gotobi kind", gotobi_kind(dt.date(2024, 2, 9)) == "d10" and gotobi_kind(dt.date(2024, 2, 29)) == "last")
    # 3. minute rows: chunked = one shot
    rng = np.random.default_rng(1)
    tn = np.sort(rng.integers(0, 50 * 60 * NS, 3000)).astype(np.int64)
    bid = 1.1 + np.round(rng.normal(0, 1e-4, tn.size).cumsum(), 5)
    ask = bid + 0.00012
    acc1 = MinuteAcc(5); acc1.add(tn, bid, ask)
    acc2 = MinuteAcc(5)
    for a_, b_ in ((0, 777), (777, 1500), (1500, 3000)):
        acc2.add(tn[a_:b_], bid[a_:b_], ask[a_:b_])
    r1, r2 = acc1.finish(), acc2.finish()
    check("chunk merge", all(np.array_equal(x, y) for x, y in zip(r1, r2)))
    mm = tn // (60 * NS)
    k0 = mm == mm[0]
    m2 = np.rint(bid[k0] * 1e5) + np.rint(ask[k0] * 1e5)
    check("row fields", r1[1][0] == m2[0] and r1[2][0] == m2[-1] and r1[3][0] == m2.max() and r1[4][0] == m2.min()
          and r1[6][0] == k0.sum() and r1[5][0] == 12 * k0.sum() and acc1.nonint == 0)
    # 4. level events = brute force
    t = _synth_tape(np.random.default_rng(2), 6, sd_pips=1.5)
    day = t.smin // 1440
    rows, lev, side = level_events(day, t.h2, t.o2, PIPU)
    got = set(zip(rows.tolist(), lev.tolist(), side.tolist()))
    bf = set()
    for dd in np.unique(day):
        ix = np.flatnonzero(day == dd)
        lo0, hi0 = t.o2[ix[0]], t.h2[ix[0]]
        lvls = range(int(t.o2[ix].min()) // PIPU - 1, int(t.h2[ix].max()) // PIPU + 2)
        for lv in lvls:
            L2 = lv * PIPU
            if lo0 <= L2 <= hi0:
                continue
            hit = [i for i in ix if t.o2[i] <= L2 <= t.h2[i]]
            if hit:
                bf.add((hit[0], lv, 1 if L2 > hi0 else -1))
    check("level events brute", got == bf, "%d vs %d" % (len(got), len(bf)))
    # 5. outcomes = brute force
    code, pnl = level_outcomes(rows, lev, side, t.h2, t.o2, t.l2, t.utc, t.seg_end, np.array(KS, dtype=np.int64), PIPU, HORIZON)
    bad = 0
    for e in range(0, rows.size, max(1, rows.size // 300)):
        i, L2, sd = rows[e], lev[e] * PIPU, side[e]
        for kk, k in enumerate(KS):
            res = 0
            if (sd == 1 and t.h2[i] >= L2 + k * PIPU) or (sd == -1 and t.o2[i] <= L2 - k * PIPU):
                res = 2
            j = i + 1
            last = i
            while res == 0 and j <= t.seg_end[i] and t.utc[j] <= t.utc[i] + HORIZON:
                up_hit = t.h2[j] >= L2 + k * PIPU
                dn_hit = t.o2[j] <= L2 - k * PIPU
                thr, rev = (up_hit, dn_hit) if sd == 1 else (dn_hit, up_hit)
                res = 2 if thr else (1 if rev else 0)
                last = j
                j += 1
            p_ = k if res == 1 else (-k if res == 2 else sd * (L2 - t.l2[last]) / PIPU)
            bad += int(code[e, kk] != res or abs(pnl[e, kk] - p_) > 1e-9)
    check("outcomes brute", bad == 0, str(bad))
    # 6. end to end: a walk with reflection at the big figure shows R00 above CTRL; the plain walk does not
    def b_run(tp):
        ev = b_events(tp)
        r = section_b_half(b_tables({"EURUSD": ev}, ["EURUSD"]), SEED)
        return r["cells"]["R00|k10|POOLED"]
    global PLANT_DRAWS
    keep_pd = PLANT_DRAWS
    PLANT_DRAWS = 5
    try:
        c_ref = b_run(_synth_tape(np.random.default_rng(3), 140, reflect=0.7, sd_pips=1.2))
        c_nul = b_run(_synth_tape(np.random.default_rng(4), 140, reflect=0.0, sd_pips=1.2))
    finally:
        PLANT_DRAWS = keep_pd
    check("planted reflection found", c_ref.get("eff", 0) > 3 and c_ref.get("t", 0) > 2, str(c_ref.get("eff")) + " " + str(c_ref.get("t")))
    check("null walk quiet", abs(c_nul.get("t", 9)) < 3, str(c_nul.get("t")))
    # 7. bootstrap: vectorized diff = naive resample
    rng = np.random.default_rng(5)
    y = rng.normal(0, 1, 60); g = rng.random(60) < 0.3; bl = np.repeat(np.arange(12), 5)
    W = boot_W(12, 50, 7)
    st = diff_stat(y, g, bl, W=W)
    nb = []
    for r_ in range(50):
        idx = np.concatenate([np.flatnonzero(bl == b_) for b_ in np.repeat(np.arange(12), W[r_].astype(int))])
        nb.append(y[idx][g[idx]].mean() - y[idx][~g[idx]].mean())
    check("bootstrap = naive", abs(np.std(nb) - st["sd"]) < 1e-9, "%g %g" % (np.std(nb), st["sd"]))
    # 8. weekend gaps on a synthetic tape: a gap up of 30 pips that fills, the fade takes 15 pips
    base = calendar.timegm((2015, 3, 6, 23, 0, 0)) // 60      # Friday 23:00 server
    fri = np.arange(base, base + 59)
    mon = np.arange(base + 49 * 60 + 1, base + 49 * 60 + 1 + 1500)
    sm = np.concatenate((fri, mon))
    l2 = np.concatenate((np.full(fri.size, 220000), 220000 + 30 * PIPU - np.minimum(np.arange(mon.size), 20 * PIPU)))
    f2 = l2.copy(); h2 = l2.copy(); o2 = l2.copy()
    n = sm.size
    sp = np.full(n, 20, dtype=np.int64); sp[fri.size] = 60
    tg = Tape(rows=[sm, f2, l2, h2, o2, sp, np.ones(n, dtype=np.int64), sp, sp], sym="EURUSD")
    ge = gap_events(tg)
    check("gap found", ge.get("gap", np.zeros(0)).size == 1 and abs(ge["gap"][0] - 30) < 1e-9, str(ge.get("gaps_all")))
    if ge.get("gap", np.zeros(0)).size == 1:
        check("gap fill", bool(ge["fill"][0]) and bool(ge["tp"][0]) and abs(ge["gross"][0] - 15) < 1e-9, str(ge["gross"]))
        check("gap cost", abs(ge["cost"][0] - (6.0 / 2 + 2.0 / 2)) < 1e-9 and abs(ge["s_open"][0] - 6.0) < 1e-9, str(ge["cost"]))
    # a gap down that runs on: the fade is stopped at a further full gap
    l2b = np.concatenate((np.full(fri.size, 220000), 220000 - 12 * PIPU - np.minimum(np.arange(mon.size), 15 * PIPU)))
    tg2 = Tape(rows=[sm, l2b.copy(), l2b, l2b.copy(), l2b.copy(), sp, np.ones(n, dtype=np.int64), sp, sp], sym="EURUSD")
    ge2 = gap_events(tg2)
    check("gap stop", ge2.get("gap", np.zeros(0)).size == 1 and bool(ge2["sl"][0]) and abs(ge2["gross"][0] + 12) < 1e-9,
          str(ge2.get("gross")))
    # 9. control moves on a tape whose every hour moves 12 pips up then retraces: all fill
    k = np.arange(3 * 1440)
    smc = calendar.timegm((2015, 3, 3, 0, 0, 0)) // 60 + k
    l2c = 220000 + ((k // 60) % 2) * 12 * PIPU
    tc = Tape(rows=[smc, l2c.copy(), l2c, l2c.copy(), l2c.copy(), np.full(k.size, 10), np.ones(k.size, dtype=np.int64),
                    np.full(k.size, 10), np.full(k.size, 10)], sym="EURUSD")
    cm = control_moves(tc)
    check("control moves", cm["fill"].size > 10 and bool(cm["fill"].all()) and np.all(np.abs(cm["move"]) == 12), str(cm["fill"].size))
    # 10. gotobi end to end: a synthetic USDJPY tape with +6 pips into 00:55 UTC on gotobi days
    rng = np.random.default_rng(8)
    d0 = dt.date(2015, 1, 1)
    smm, l2m = [], []
    x = 2 * 120000
    gs = set()
    qs = []
    for y_ in (2015, 2016):
        for m_ in range(1, 13):
            gs |= gotobi_days(y_, m_)
    for dd in range(730):
        dday = d0 + dt.timedelta(days=dd)
        a_, b_, c_ = jst_targets(dday)
        for q in (a_, b_, c_):
            x += int(rng.normal(0, 8 * PIPU))
            if q == b_ and dday in gs and dday.weekday() < 5:
                x += 6 * PIPU
            smm.append(F643.utc_to_server(q * 60) // 60); l2m.append(x); qs.append(q)
    o_ = np.argsort(smm, kind="stable")
    smm = np.array(smm, dtype=np.int64)[o_]; l2m = np.array(l2m, dtype=np.int64)[o_]
    nn = smm.size
    tj = Tape(rows=[smm, l2m, l2m, l2m, l2m, np.full(nn, 15), np.ones(nn, dtype=np.int64), np.full(nn, 15), np.full(nn, 15)], sym="USDJPY")
    check("synthetic utc round trip", np.array_equal(tj.utc, np.sort(np.array(qs, dtype=np.int64))))
    ob = gotobi_obs(tj, "2015-01-05", "2016-12-01")
    st = diff_stat(ob["y1"], ob["g"], ob["mon"])
    check("gotobi planted found", st["e"] > 3 and st["t"] > 2, "%s %s" % (st["e"], st["t"]))
    st2 = diff_stat(ob["y2"], ob["g"], ob["mon"])
    check("gotobi y2 quiet", abs(st2["t"]) < 3, str(st2["t"]))
    check("gotobi cost", abs(float(ob["c1"].mean()) - 1.5) < 1e-9)
    # 11. scoring on a stub
    stub = {"A": {"D10": {"E1": {"e": 1.0, "t": 2.5}}, "R": {"E1": {"e": 0.1}, "A1": {"cost": 0.3}}},
            "B": {h: {"cells": {"R00|k10|POOLED": {"eff": 1.0, "t": 3.0, "dgross": 0.1, "cost": 0.5}}} for h in ("H1", "H2", "R")},
            "C": {"H1": {"pooled": {"eff": 2, "t": 1}}, "H2": {"pooled": {"eff": 2, "t": 3}}, "R": {"pooled": {"net_sp": -0.5, "t_net": -3}}}}
    sc = score(stub)
    check("score", sc["G1"]["hit"] and sc["G2"]["hit"] and sc["R1"]["hit"] and sc["R2"]["hit"] and not sc["W1"]["hit"] and sc["W2"]["hit"]
          and sc["X"]["hit"], json.dumps(clean(sc)))
    stub["A"]["D10"]["E1"]["t"] = 1.0
    stub["B"]["R"]["cells"]["R00|k10|POOLED"]["dgross"] = 0.9
    sc = score(stub)
    check("score miss", not sc["G1"]["hit"] and not sc["R2"]["hit"])
    # 12. the definition is ASCII
    check("definition ascii", all(ord(ch) < 128 for ch in DEFINITION))
    check("size bins", size_bin(np.array([10, 14.9, 15, 29, 30, 49, 50, 500])).tolist() == [0, 0, 1, 2, 3, 3, 4, 4])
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
