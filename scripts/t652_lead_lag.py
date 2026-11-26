# -*- coding: utf-8 -*-
"""T-652 CROSS-MARKET LEAD-LAG: does the US equity index (minutes) or oil (hours) move first and an FX pair follow?

  (I)  INDEX -> FX, minute scale: leader US500 (Dukascopy USA500IDXUSD ticks -> minute mids), followers USDJPY, AUDCAD, NZDUSD,
       EURUSD, USDCAD (Dukascopy FX ticks -> minute mids), bars of 5, 15 and 60 minutes aligned in UTC.
  (O)  OIL -> CAD, H1: leader WTI (Dukascopy LIGHTCMDUSD H1 bars, UTC), followers USDCAD, AUDCAD, EURCAD (minute mids -> H1).
  (IH) supplementary, not scored: US500 H1 bars -> the five (I) followers over the span of the bars (2011-09..2022-05).

The regression of every cell: r_F(t+1) = a + b r_L(t) + c r_F(t) (the follower's OWN lag as the control regressor), per year and per
half, with a block bootstrap by UTC day, a shifted-leader control and a planted effect; and a one-trade rule gross and net of the
follower tape's own spread. The definition is fixed in DEFINITION below and stamped by `date` into logs/t652/definition.json
(--fix-definition) BEFORE any return is computed; --report refuses to run if the text changed after the stamp.

MACHINERY REUSED BY IMPORT (never edited): t648.MinuteAcc / Tape / load_tape / min_path (ticks -> minute rows, server clock -> UTC
through t587.server_to_utc) and the FX minute rows t648 already cached in logs/t648/min/<SYM>_duka.npz (built from the
D:/Nevod_tick_cache_duka_hist one-month files), t648.duka_month_files (the Robo-free month file finder), t647.read_ticks and
now_stamp, t643.cluster_counts (the multinomial day bootstrap) and us_dst, t637.load_bars (the H1 bar loader: traded rows, mid of
BID and ASK), t587.server_to_utc.

    python -X utf8 scripts/t652_lead_lag.py --self-test
    python -X utf8 scripts/t652_lead_lag.py --prepare            # index minute rows (resumable); no return computed
    python -X utf8 scripts/t652_lead_lag.py --coverage           # coverage per month and the clock check; no return computed
    python -X utf8 scripts/t652_lead_lag.py --fix-definition     # once, before any return
    python -X utf8 scripts/t652_lead_lag.py --mini               # judged mini-run: one dense month, one follower, all horizons
    python -X utf8 scripts/t652_lead_lag.py --report [--no-write]

table:ok - no engine lever and no baseline arm: every row is a pre-registered regression of one follower on one leader at one
  horizon and half, with n (bars), and the rule rows carry n (= trades), gross in pips, the cost from the same tape and the net in spreads.
rank:ok - nothing is selected: every leader, follower, horizon, year and half is printed; signs, threshold and horizons were fixed before.
money:ok - no account and no money rule: a rule's result is a gross and a net per trade in pips and spreads, not a ledger.
leg:ok - the verdict is per leader x follower x horizon cell; no pooled number is formed.
"""
from __future__ import annotations

import os

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "3")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "3")
os.environ.setdefault("MKL_NUM_THREADS", "3")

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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t587_hour_drift as T587  # noqa: E402
import t637_index_passport as T637  # noqa: E402
import t643_month_end_flow as F643  # noqa: E402
import t647_month_end_continuation as F647  # noqa: E402
import t648_flow_anomalies as T648  # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T652_lead_lag.txt")
WORK = os.path.join(ROOT, "logs", "t652")
MIN_DIR = os.path.join(WORK, "min")
DEF_JSON = os.path.join(WORK, "definition.json")
COV_JSON = os.path.join(WORK, "coverage.json")
RES_JSON = os.path.join(WORK, "result.json")
IDX_DIR = r"<DATA>\tick_cache_duka_idx"
IDX_FEED = "USA500IDXUSD"
BARS = r"<DATA>\duka_bars\bars"
FX_MIN_DIR = os.path.join(ROOT, "logs", "t648", "min")
IDX_DIGITS = 3                               # point 0.001 (t638 MARKETS)

FOLLOW_I = ("USDJPY", "AUDCAD", "NZDUSD", "EURUSD", "USDCAD")
FOLLOW_O = ("USDCAD", "AUDCAD", "EURCAD")
HORIZONS_I = (5, 15, 60)
# the PRIOR sign of the follower's move on a leader UP move (risk-on: JPY and USD weaker, AUD / NZD stronger, CAD stronger)
PRIOR_I = {"USDJPY": 1, "AUDCAD": 1, "NZDUSD": 1, "EURUSD": 1, "USDCAD": -1}
PRIOR_O = {"USDCAD": -1, "AUDCAD": -1, "EURCAD": -1}
SPAN_O = ("2011-09-01", "2022-06-01")
HALVES_O = (("H1", "2011-09-01", "2017-01-01"), ("H2", "2017-01-01", "2022-06-01"))
Q_RULE = 0.80                                # |leader move| above its 80th percentile triggers the rule
BOOT = 2000
SHIFT_DRAWS = 200
SHIFT_WEEKS = (1, 52)                        # the leader is shifted by +- 7..364 days (whole weeks: weekday and time of day kept)
PLANT_RHO = (0.0, 0.01, 0.02, 0.03, 0.05)    # planted b = rho x sd(y) / sd(x) added to y on a shifted (null) leader
PLANT_BASES = 20
DENSE_SHARE = 0.90                           # coverage rule, see DEFINITION
DENSE_RUN = 12
SEED = 6520
NS = 10 ** 9

DEFINITION = """\
T-652 DEFINITION (fixed before any return was computed; sha1 of this text is stamped in logs/t652/definition.json)

DATA AND CLOCKS
  Leader (I): Dukascopy USA500IDXUSD ticks, D:/Nevod_tick_cache_duka_idx, one parquet per month as published by
    scripts/t638_duka_idx_fetch.py (a month counts only with its .quality.json beside it; the file list is frozen in
    definition.json). Stored on the broker SERVER clock (EET +2 / EEST +3, European rule), converted to UTC by t587.server_to_utc;
    the conversion is CHECKED against the UTC H1 bars D:/Nevod_duka_bars/bars/US500_H1.parquet (+ ASK): the last minute mid of
    every UTC hour vs the bar close mid, offsets -3..+3 h, the offset 0 must give the smallest median gap (printed).
  Followers: the Dukascopy FX minute rows t648 cached in logs/t648/min/<SYM>_duka.npz (from the one-month files of
    D:/Nevod_tick_cache_duka_hist, server clock, converted to UTC the same way). No Robo follower: the index ticks end before the
    Robo tape starts (2022-06) and the WTI bars end 2022-06, so AUDJPY / AUDUSD on Robo have no overlap with any leader.
  Leader (O) and (IH): t637.load_bars(WTI / US500): traded H1 rows, mid of BID and ASK close where the ASK bar traded, BID alone
    otherwise; time = the UTC start of the hour, the close is the last tick of the hour.
  Minute price: the LAST mid of a UTC minute (field l2 of a minute row). Entry price of the rule: the FIRST mid of the minute after
    the signal bar (f2), with its first spread (fs); exit: the last mid of the follower bar's last minute (l2) with its last
    spread (ls).

THE COVERAGE CUT (I) - read before any return (logs/t652/coverage.json, printed by --coverage)
  A month of the index tape is DENSE when, over the US cash session (09:30-16:00 New York, by t643.us_dst) of the UTC weekdays on
  which the index printed at least one tick, the share of minutes carrying a tick is >= 0.90. The 2013 tape is thin (55-200
  thousand ticks a month, often cash hours only) and dense months there are isolated. The CUT: span (I) starts at the first
  month that opens a run of >= 12 consecutive dense months and takes EVERY published month from there on (a later thin month is
  not skipped: the closing-minute rule below removes the stale bars). The month list is frozen in definition.json. HALVES (I) =
  the span's months split in time order into two equal counts (the earlier half gets the extra month). The months before the cut
  are printed as one supplementary row SPARSE, never scored.

BARS AND RETURNS
  (I) bars of k = 5, 15, 60 minutes aligned on UTC epoch minutes (minute // k). The boundary T of a bar is its end minute; the
    price P(T) = l2 of the minute row at UTC minute T - 1 (the bar's closing minute) - a bar boundary WITHOUT a closing-minute row
    is missing (this guards against stale prices on either side). r(t) = ln P(T_t) - ln P(T_t - k).
  (O) and (IH) bars of 60 minutes: leader r_L(t) = ln close(h) - ln close(h - 1) for consecutive traded H1 bars; follower P(T) as
    in (I) with k = 60, T = the end of the leader's hour.
  An OBSERVATION t exists when r_L(t), r_F(t) and r_F(t+1) all exist ("both markets trade": the closing minute rows of both
    markets at T_t - k and T_t, of the follower at T_t + k; for bars, the two traded leader hours).
  Regression: r_F(t+1) = a + b r_L(t) + c r_F(t) by OLS on log returns in bp. Reported: b, its t, c, its t, n.
  Uncertainty: the block bootstrap by UTC day of the signal bar (t643.cluster_counts, BOOT = 2000 multinomial day weights); the
    t is the point estimate over the bootstrap sd. Also printed: the day-clustered sandwich t.
  Cells: per leader x follower x horizon; the SPAN, the two HALVES, and every calendar year. The scored cells are named in the
    predictions L1-L3 (USDJPY 5 and 60 minutes, USDCAD on WTI H1).

CONTROLS
  Shifted leader: the leader series is shifted by a random whole number of weeks in +-[1, 52] (7..364 days; weekday and time of
    day kept; circular inside the span's whole-week range, a shift equal to a whole circle is redrawn), SHIFT_DRAWS = 200 draws
    per cell (seeded), on the span only, the same regression; reported: the share of draws with |t_shift| >=
    |t_real| (day-clustered t on both) and the sd of b over the draws.
  Planted effect: on 20 shifted (null) leaders, y' = y + b_p x with b_p = rho sd(y) / sd(x), rho in 0, 0.01, 0.02, 0.03, 0.05;
    reported: the median t of b and the share of the 20 with t > 2, and the planted gross of the rule in pips
    (b_p x E|r_L| over the rule's trades x the follower price in pips).

THE ONE-TRADE RULE (fixed before)
  On every observation with |r_L(t)| above the 80th percentile of |r_L| among the cell-half's observations (a leader-only
    quantity), trade the follower over bar t+1: direction = s x sign(r_L(t)), entry f2 at minute T, exit l2 at minute T + k - 1
    (both rows must exist). The 80th percentile is computed per half. Two sign sources: CROSS (the primary row) = every trade
    takes the sign of b estimated on the OTHER half than the one it lies in (span and year rows are unions of such trades);
    PRIOR = the fixed economic sign (US500 up: USDJPY +, AUDCAD +, NZDUSD +, EURUSD +, USDCAD -; WTI up: USDCAD -, AUDCAD -,
    EURCAD -).
  Also printed beside the regression: b_e = the slope when the follower's next return is measured from the rule's entry price
    (f2 of minute T) instead of the close of minute T - 1, so a lead that lives only in the closing tick is visible.
  A CASH row (signal bars whose closing minute lies in the US cash session) is printed for the span of (I) beside ALL.
  Gross per trade in pips = direction x (exit mid - entry mid); cost per trade = (fs at entry + ls at exit) / 2 = one round-trip
    spread of the same tape at those minutes; net = gross - cost; "in spreads" = mean gross / mean cost. The day bootstrap gives
    the t of the mean gross. One Robo spread (for L4) = the median minute-mean spread of the pair on the Robo tape
    (logs/t648/min/<SYM>_robo.npz, weekdays, all hours); Robo's commission is not added (it would only lower the net).

SCORING (the predictions of docs/tasks.yaml T-652 predict_1103, verbatim intent)
  L1 hit: US500 -> USDJPY, k = 5, span (I): b > 0 and t > 2 (bootstrap).
  L2 hit: the same at k = 60.
  L3 hit: WTI -> USDCAD H1, span (O): b < 0 and t < -2.
  L4 hit: on every (I) and (O) cell (follower x horizon, span) the rule's mean gross per trade (primary CROSS sign, and also the
    PRIOR sign) is below one Robo spread of the follower.
  L5 hit: no cell yields a rule whose NET (tape spread) is > 0 with t > 2 on BOTH halves - nothing to carry to a grid lever.
"""


def def_sha() -> str:
    return hashlib.sha1(DEFINITION.encode("utf-8")).hexdigest()


def fmt(v, f="%+.3f"):
    try:
        return (f % v) if v is not None and np.isfinite(v) else "n/a"
    except TypeError:
        return str(v)


# --- the index minute rows ------------------------------------------------------------------------------------------------

def idx_month_files(d: str = IDX_DIR) -> list:
    """(from, to, path) of the published one-month index files: the parquet AND its .quality.json must exist."""
    out = []
    for p in glob.glob(os.path.join(d, "%s_*.parquet" % IDX_FEED)):
        m = re.match(r"^%s_(\d{4})-(\d{2})-01_(\d{4})-(\d{2})-01_[0-9a-f]+\.parquet$" % IDX_FEED, os.path.basename(p))
        if not m or not os.path.exists(p + ".quality.json"):
            continue
        y0, m0, y1, m1 = (int(g) for g in m.groups())
        if (y1 * 12 + m1) - (y0 * 12 + m0) != 1:
            continue
        out.append(("%04d-%02d-01" % (y0, m0), "%04d-%02d-01" % (y1, m1), p))
    return sorted(out)


def month_npz(month: str, d: str = MIN_DIR) -> str:
    return os.path.join(d, "US500_%s.npz" % month[:7])


def build_idx_month(src: tuple, out: str) -> str:
    a, b, p = src
    acc = T648.MinuteAcc(IDX_DIGITS)
    bad = F647.read_ticks(p, a, b, acc)
    rows = acc.finish()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out[:-4] + ".tmp.npz"
    np.savez_compressed(tmp, files=np.array([os.path.basename(p)]), bad=np.array([bad]), nonint=np.array([acc.nonint]),
                        ticks=np.array([acc.rows]), size=np.array([os.path.getsize(p)]),
                        **{k: v.astype(np.int64) for k, v in zip(T648.FIELDS, rows)})
    os.replace(tmp, out)
    return "%s: %d ticks, %d minute rows, %d bad, %d off-grid" % (a[:7], acc.rows, rows[0].size, bad, acc.nonint)


def run_prepare() -> int:
    for src in idx_month_files():
        out = month_npz(src[0])
        if os.path.exists(out):
            with np.load(out) as z:
                if str(z["files"][0]) == os.path.basename(src[2]) and int(z["size"][0]) == os.path.getsize(src[2]):
                    continue
        print(build_idx_month(src, out), flush=True)
    print("index minute rows: %d months in %s" % (len(glob.glob(os.path.join(MIN_DIR, "US500_*.npz"))), MIN_DIR))
    return 0


def load_idx(months=None, d: str = MIN_DIR) -> T648.Tape:
    """The index minute rows of the given months (YYYY-MM list; all cached when None) as one t648.Tape (UTC via t587)."""
    paths = sorted(glob.glob(os.path.join(d, "US500_*.npz")))
    if months is not None:
        want = set(months)
        paths = [p for p in paths if os.path.basename(p)[6:13] in want]
    parts = []
    for p in paths:
        with np.load(p) as z:
            parts.append(tuple(z[k].astype(np.int64) for k in T648.FIELDS))
    if not parts:
        rows = [np.zeros(0, dtype=np.int64) for _ in T648.FIELDS]
    else:
        rows = [np.concatenate([q[i] for q in parts]) for i in range(len(T648.FIELDS))]
    return T648.Tape(rows=rows, sym="US500")


# --- coverage and the clock check (no return is computed here) -----------------------------------------------------------

def us_cash_mask(utc_min) -> np.ndarray:
    """True for UTC minutes inside 09:30-16:00 New York (EST = UTC-5, EDT = UTC-4 by t643.us_dst) on weekdays."""
    u = np.asarray(utc_min, dtype=np.int64)
    day = u // 1440
    if u.size == 0:
        return np.zeros(u.shape, dtype=bool)
    uniq = np.unique(day)
    off = {int(dd): (4 if F643.us_dst(dt.date(1970, 1, 1) + dt.timedelta(days=int(dd))) else 5) for dd in uniq}
    offs = np.array([off[int(dd)] for dd in uniq], dtype=np.int64)[np.searchsorted(uniq, day)]
    mod = u % 1440
    lo = 9 * 60 + 30 + offs * 60
    hi = 16 * 60 + offs * 60
    wd = (day + 3) % 7
    return (wd < 5) & (mod >= lo) & (mod < hi)


def coverage(t: T648.Tape) -> list:
    """Per month: weekdays with a tick, ticks, minute rows, share of US cash-session minutes with a tick, share of the other
    weekday minutes with a tick."""
    out = []
    if t.utc.size == 0:
        return out
    days = t.utc // 1440
    day_u = np.unique(days)
    mon_of_day = np.array([(dt.date(1970, 1, 1) + dt.timedelta(days=int(d))).strftime("%Y-%m") for d in day_u])
    mon = mon_of_day[np.searchsorted(day_u, days)]
    cash = us_cash_mask(t.utc)
    wd = (days + 3) % 7
    for m in sorted(set(mon_of_day.tolist())):
        sel = mon == m
        nd = int(np.sum((mon_of_day == m) & ((day_u + 3) % 7 < 5)))
        out.append(dict(month=m, days=nd, ticks=int(t.cnt[sel].sum()), rows=int(sel.sum()),
                        cash_share=(int((sel & cash).sum()) / (nd * 390.0)) if nd else float("nan"),
                        off_share=(int((sel & ~cash & (wd < 5)).sum()) / (nd * 1050.0)) if nd else float("nan")))
    return out


def is_dense(c: dict, share: float = DENSE_SHARE) -> bool:
    return c["days"] > 0 and np.isfinite(c["cash_share"]) and c["cash_share"] >= share


def span_months(cov: list, share: float = DENSE_SHARE, run: int = DENSE_RUN) -> list:
    """The CUT: from the first month that opens a run of >= `run` consecutive dense months, every month to the last one."""
    for i in range(len(cov)):
        if len(cov) - i >= run and all(is_dense(c, share) for c in cov[i:i + run]):
            return [c["month"] for c in cov[i:]]
    return []


def halves_of(months: list) -> tuple:
    h = (len(months) + 1) // 2
    return months[:h], months[h:]


def clock_check_bars(t: T648.Tape, bars: dict, scale: float = 2.0 * 10 ** IDX_DIGITS) -> dict:
    """Median |last minute mid of the UTC hour - H1 bar close mid| in index points, for tape offsets -3..+3 h. Offset 0 = the
    t587 server -> UTC conversion is right."""
    res = {}
    if t.utc.size == 0:
        return res
    hour = t.utc // 60
    last = np.flatnonzero(np.diff(np.append(hour, hour[-1] + 1)) != 0)          # last row of every UTC hour with ticks
    h_end = hour[last]
    px = t.l2[last] / scale
    bt = np.asarray(bars["time"], dtype=np.int64) // 3600
    bc = np.asarray(bars["close"], dtype=float)
    for s in range(-3, 4):
        k = np.searchsorted(bt, h_end + s)
        k = np.minimum(k, bt.size - 1)
        ok = bt[k] == h_end + s
        res[s] = (float(np.median(np.abs(px[ok] - bc[k[ok]]))) if ok.any() else float("nan"), int(ok.sum()))
    return res


def run_coverage(write: bool = True) -> int:
    t = load_idx()
    cov = coverage(t)
    bars = T637.load_bars("US500", BARS)
    ck = clock_check_bars(t, bars)
    print("CLOCK CHECK US500 tick minutes (server -> UTC by t587) vs US500 H1 bars (UTC): median |gap| in index points by offset")
    for s, (g, n) in sorted(ck.items()):
        print("  offset %+d h: %.3f over %d hours" % (s, g, n))
    print("COVERAGE per month: weekday days, ticks, minute rows, share of US cash-session minutes with a tick, share of other weekday minutes")
    for c in cov:
        print("  %s days %2d ticks %9d rows %6d cash %.3f off %.3f %s" % (c["month"], c["days"], c["ticks"], c["rows"], c["cash_share"],
                                                                         c["off_share"], "DENSE" if is_dense(c) else "-"))
    sp = span_months(cov)
    nd = sum(1 for c in cov if is_dense(c))
    print("dense months (cash share >= %.2f): %d of %d; the CUT (first run of %d dense months): %s .. %s, %d months" % (
        DENSE_SHARE, nd, len(cov), DENSE_RUN, sp[0] if sp else "-", sp[-1] if sp else "-", len(sp)))
    if write:
        os.makedirs(WORK, exist_ok=True)
        with open(COV_JSON, "w", encoding="utf-8") as f:
            json.dump(dict(stamp=F647.now_stamp(), coverage=cov, clock={str(k): v for k, v in ck.items()}, span=sp), f, indent=1)
    return 0


# --- frozen inputs and the definition stamp ---------------------------------------------------------------------------------

def ep_min(s: str) -> int:
    """UTC epoch minute of 'YYYY-MM-DD' or 'YYYY-MM' (the first of the month)."""
    p = [int(x) for x in s.split("-")]
    y, m, d = (p + [1])[:3] if len(p) == 2 else p
    return calendar.timegm((y, m, d, 0, 0, 0)) // 60


def next_month(ym: str) -> str:
    y, m = (int(x) for x in ym.split("-"))
    return "%04d-%02d" % (y + m // 12, m % 12 + 1)


def freeze_inputs() -> dict:
    """The input set the report may read: index month files (name, size, cached), the coverage, the cut, the halves, the FX minute
    caches and the bar files (size, raw sha from the meta). Reads coverage and clocks only - no return."""
    files = []
    for a, _b, p in idx_month_files():
        out = month_npz(a)
        if not os.path.exists(out):
            raise SystemExit("REFUSED: %s is not cached, run --prepare" % a[:7])
        with np.load(out) as z:
            if str(z["files"][0]) != os.path.basename(p) or int(z["size"][0]) != os.path.getsize(p):
                raise SystemExit("REFUSED: the cache of %s is stale, run --prepare" % a[:7])
        files.append(dict(month=a[:7], file=os.path.basename(p), size=os.path.getsize(p)))
    months = [f["month"] for f in files]
    t = load_idx(months)
    cov = coverage(t)
    span = span_months(cov)
    h1, h2 = halves_of(span)
    ck = clock_check_bars(t, T637.load_bars("US500", BARS))
    fx = {}
    for s in sorted(set(FOLLOW_I + FOLLOW_O)):
        for tp in ("duka", "robo"):
            p = T648.min_path(s, tp, FX_MIN_DIR)
            fx["%s_%s" % (s, tp)] = dict(file=os.path.relpath(p, ROOT).replace("\\", "/"), size=os.path.getsize(p))
    bars = {}
    for b in ("US500_H1", "US500_ASK_H1", "WTI_H1", "WTI_ASK_H1"):
        with open(os.path.join(BARS, b + ".meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
        bars[b] = dict(size=os.path.getsize(os.path.join(BARS, b + ".parquet")), raw_sha256=meta.get("raw_sha256"))
    return dict(idx_files=files, coverage=cov, span=span, h1=h1, h2=h2, sparse=[m for m in months if span and m < span[0]],
                clock={str(k): v for k, v in ck.items()}, fx=fx, bars=bars)


def load_definition() -> dict:
    if not os.path.exists(DEF_JSON):
        raise SystemExit("REFUSED: run --fix-definition first")
    with open(DEF_JSON, encoding="utf-8") as f:
        d = json.load(f)
    if d["sha1"] != def_sha():
        raise SystemExit("REFUSED: the definition text changed after it was fixed (%s, sha1 %s)" % (d["stamp"], d["sha1"][:12]))
    return d


def write_definition() -> int:
    os.makedirs(WORK, exist_ok=True)
    if os.path.exists(DEF_JSON):
        d = load_definition()
        print("definition already fixed %s, sha1 %s" % (d["stamp"], d["sha1"]))
        return 0
    inp = freeze_inputs()
    stamp = F647.now_stamp()
    with open(DEF_JSON, "w", encoding="utf-8") as f:
        json.dump(dict(stamp=stamp, sha1=def_sha(), text=DEFINITION, inputs=inp), f, indent=1)
    head = ("ПРОИСХОЖДЕНИЕ: scripts/t652_lead_lag.py --fix-definition, %s (time by date); definition only, no return computed yet; "
            "sha1 %s; index months %s .. %s (cut), %d months\n\n" % (stamp, def_sha()[:12], inp["span"][0], inp["span"][-1], len(inp["span"])))
    with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + DEFINITION + "\n(results pending: --report replaces this file and keeps the definition verbatim)\n")
    print(head)
    return 0


# --- bar series ---------------------------------------------------------------------------------------------------------

def week_floor_min(u: int) -> int:
    """UTC epoch minute of the Monday 00:00 starting the week of minute u (1970-01-01 was a Thursday)."""
    w = (u // 1440 + 3) // 7
    return (7 * w - 3) * 1440


def bar_range(lo_min: int, hi_min: int, k: int) -> tuple:
    """Boundary ids [b_lo, b_hi) covering whole Monday-aligned weeks around [lo_min, hi_min) (so a circular shift by whole weeks
    keeps the weekday and the time of day)."""
    a = week_floor_min(lo_min)
    b = week_floor_min(hi_min - 1) + 7 * 1440
    return a // k, b // k


def minute_series(t: T648.Tape, k: int, b_lo: int, b_hi: int, lo_min=None, hi_min=None) -> dict:
    """Dense arrays over the bar boundaries B in [b_lo, b_hi) (boundary minute T = B k): c2 / cs = the mid2 / last spread of the
    closing-minute row (UTC minute T - 1), e2 / es = the first mid2 / first spread of the entry row (minute T); nan = no row.
    lp = ln c2. Rows outside [lo_min, hi_min) are ignored."""
    n = b_hi - b_lo
    out = {f: np.full(n, np.nan) for f in ("c2", "cs", "e2", "es")}
    u = t.utc
    keep = np.ones(u.size, dtype=bool)
    if lo_min is not None:
        keep &= u >= lo_min
    if hi_min is not None:
        keep &= u < hi_min
    m = keep & ((u + 1) % k == 0)
    B = (u[m] + 1) // k - b_lo
    ok = (B >= 0) & (B < n)
    out["c2"][B[ok]] = t.l2[m][ok]
    out["cs"][B[ok]] = t.ls[m][ok]
    m = keep & (u % k == 0)
    B = u[m] // k - b_lo
    ok = (B >= 0) & (B < n)
    out["e2"][B[ok]] = t.f2[m][ok]
    out["es"][B[ok]] = t.fs[m][ok]
    with np.errstate(divide="ignore", invalid="ignore"):
        out["lp"] = np.log(out["c2"])
    out.update(b_lo=b_lo, n=n, k=k)
    return out


def bar_series(bars: dict, b_lo: int, b_hi: int, lo_min=None, hi_min=None) -> dict:
    """The leader from H1 bars (time = UTC start of the hour, close = the hour's last tick): lp at boundary B = time / 3600 + 1."""
    n = b_hi - b_lo
    lp = np.full(n, np.nan)
    tm = np.asarray(bars["time"], dtype=np.int64)
    c = np.asarray(bars["close"], dtype=float)
    keep = np.isfinite(c) & (c > 0)
    if lo_min is not None:
        keep &= tm // 60 >= lo_min
    if hi_min is not None:
        keep &= tm // 60 + 60 <= hi_min
    B = tm[keep] // 3600 + 1 - b_lo
    ok = (B >= 0) & (B < n)
    lp[B[ok]] = np.log(c[keep][ok])
    return dict(lp=lp, b_lo=b_lo, n=n, k=60)


def observations(L: dict, F: dict, shift: int = 0) -> dict:
    """Every signal bar t ending at boundary B with r_L(t), r_F(t), r_F(t+1) all present. Returns in bp of log price. `shift` =
    the leader is read `shift` boundaries earlier, circularly (np.roll)."""
    assert L["b_lo"] == F["b_lo"] and L["n"] == F["n"] and L["k"] == F["k"]
    n = F["n"]
    lpl = np.roll(L["lp"], shift) if shift else L["lp"]
    B = np.arange(1, n - 1)
    x = lpl[B] - lpl[B - 1]
    f0 = F["lp"][B] - F["lp"][B - 1]
    y = F["lp"][B + 1] - F["lp"][B]
    v = np.isfinite(x) & np.isfinite(f0) & np.isfinite(y)
    B = B[v]
    with np.errstate(divide="ignore", invalid="ignore"):
        ye = np.log(F["c2"][B + 1]) - np.log(F["e2"][B])
    return dict(B=B + F["b_lo"], k=F["k"], x=1e4 * x[v], f0=1e4 * f0[v], y=1e4 * y[v], ye=1e4 * ye,
                gross2=F["c2"][B + 1] - F["e2"][B], cost=0.5 * (F["es"][B] + F["cs"][B + 1]), p2=F["c2"][B],
                dropped=int(np.isfinite(x).sum() - v.sum()))


def day_of(o: dict) -> np.ndarray:
    return (o["B"] * o["k"] - 1) // 1440


def year_of(o: dict) -> np.ndarray:
    return ((o["B"] * o["k"] - 1) * 60).astype("datetime64[s]").astype("datetime64[Y]").astype(np.int64) + 1970


# --- statistics ------------------------------------------------------------------------------------------------------------

def ols_cluster(X: np.ndarray, y: np.ndarray, g: np.ndarray) -> tuple:
    """OLS of y on X with the cluster (day) sandwich variance; returns (beta, se)."""
    A = X.T @ X
    beta = np.linalg.solve(A, X.T @ y)
    e = y - X @ beta
    _u, inv = np.unique(g, return_inverse=True)
    nc = _u.size
    G = np.stack([np.bincount(inv, weights=X[:, j] * e, minlength=nc) for j in range(X.shape[1])], axis=1)
    Ai = np.linalg.inv(A)
    V = Ai @ (G.T @ G) @ Ai * (nc / (nc - 1.0) if nc > 1 else 1.0)
    return beta, np.sqrt(np.maximum(np.diag(V), 0.0))


def ols_boot(X: np.ndarray, y: np.ndarray, g: np.ndarray, B: int = BOOT, seed: int = SEED, W=None) -> np.ndarray:
    """The day block bootstrap of the OLS coefficients: multinomial day weights (t643.cluster_counts) on per-day sums of X'X and
    X'y. Returns (B, p)."""
    _u, inv = np.unique(g, return_inverse=True)
    nd, p = _u.size, X.shape[1]
    D = np.zeros((nd, p * p + p))
    for i in range(p):
        for j in range(p):
            D[:, i * p + j] = np.bincount(inv, weights=X[:, i] * X[:, j], minlength=nd)
        D[:, p * p + i] = np.bincount(inv, weights=X[:, i] * y, minlength=nd)
    if W is None:
        W = F643.cluster_counts(nd, B, np.random.default_rng(seed))
    S = W @ D
    A = S[:, :p * p].reshape(-1, p, p)
    r = S[:, p * p:]
    return np.linalg.solve(A, r[..., None])[..., 0]


def boot_mean(v: np.ndarray, g: np.ndarray, B: int = BOOT, seed: int = SEED) -> np.ndarray:
    _u, inv = np.unique(g, return_inverse=True)
    nd = _u.size
    s = np.bincount(inv, weights=v, minlength=nd)
    c = np.bincount(inv, minlength=nd).astype(float)
    W = F643.cluster_counts(nd, B, np.random.default_rng(seed))
    return (W @ s) / np.maximum(W @ c, 1.0)


def design(o: dict, m: np.ndarray) -> tuple:
    X = np.column_stack((np.ones(int(m.sum())), o["x"][m], o["f0"][m]))
    return X, o["y"][m]


def reg_row(o: dict, m: np.ndarray, seed: int) -> dict:
    n = int(m.sum())
    if n < 50:
        return dict(n=n)
    X, y = design(o, m)
    g = day_of(o)[m]
    beta, se = ols_cluster(X, y, g)
    bb = ols_boot(X, y, g, seed=seed)
    sd = bb.std(axis=0)
    me = m & np.isfinite(o["ye"])
    be, see = ols_cluster(np.column_stack((np.ones(int(me.sum())), o["x"][me], o["f0"][me])), o["ye"][me], day_of(o)[me])
    return dict(n=n, days=int(np.unique(g).size), b=float(beta[1]), t=float(beta[1] / sd[1]) if sd[1] > 0 else float("nan"),
                t_cl=float(beta[1] / se[1]) if se[1] > 0 else float("nan"), c=float(beta[2]),
                t_c=float(beta[2] / sd[2]) if sd[2] > 0 else float("nan"), b_e=float(be[1]),
                t_e=float(be[1] / see[1]) if see[1] > 0 else float("nan"), sd_x=float(np.std(o["x"][m])), sd_y=float(np.std(y)))


def rule_trades(o: dict, half: np.ndarray, b_half: tuple, prior: int) -> dict:
    """The one-trade rule on every observation above the per-half 80th percentile of |r_L| with an entry row: direction CROSS =
    sign(b of the other half) x sign(r_L), PRIOR = prior x sign(r_L). Gross / cost in pips."""
    ax = np.abs(o["x"])
    tr = np.zeros(ax.size, dtype=bool)
    s_cross = np.zeros(ax.size)
    for h in (0, 1):
        m = half == h
        if not m.any():
            continue
        q = np.quantile(ax[m], Q_RULE)
        t = m & (ax > q) & np.isfinite(o["gross2"]) & np.isfinite(o["cost"])
        tr |= t
        bo = b_half[1 - h]
        s_cross[t] = (np.sign(bo) if bo is not None and np.isfinite(bo) else 0.0) * np.sign(o["x"][t])
    move = o["gross2"] / T648.PIPU
    return dict(trade=tr, g_cross=s_cross * move, g_prior=prior * np.sign(o["x"]) * move, cost=o["cost"] / 10.0,
                absx=ax, p_pips=o["p2"] / T648.PIPU)


def rule_row(rt: dict, m: np.ndarray, g: np.ndarray, key: str, robo: float, seed: int) -> dict:
    m = m & rt["trade"]
    n = int(m.sum())
    if n < 30:
        return dict(n=n)
    gr = rt[key][m]
    co = rt["cost"][m]
    bg = boot_mean(gr, g[m], seed=seed)
    bn = boot_mean(gr - co, g[m], seed=seed + 1)
    G, C = float(gr.mean()), float(co.mean())
    return dict(n=n, gross=G, t=G / float(bg.std()) if bg.std() > 0 else float("nan"), cost=C, net=G - C,
                t_net=(G - C) / float(bn.std()) if bn.std() > 0 else float("nan"), in_sp=G / C if C > 0 else float("nan"),
                in_robo=G / robo if robo and robo > 0 else float("nan"))


def shift_control(L: dict, F: dict, real_tcl: float, draws: int, seed: int) -> dict:
    """The shifted-leader null (+-[1, 52] whole weeks, circular) and the planted effect on the first PLANT_BASES shifts."""
    rng = np.random.default_rng(seed)
    per = 10080 // F["k"]
    nweeks = F["n"] // per
    ws = rng.integers(SHIFT_WEEKS[0], SHIFT_WEEKS[1] + 1, draws) * rng.choice((-1, 1), draws)
    for i in range(ws.size):                       # a shift by a whole circle would return the real leader
        while nweeks and ws[i] % nweeks == 0:
            ws[i] = rng.integers(SHIFT_WEEKS[0], SHIFT_WEEKS[1] + 1) * rng.choice((-1, 1))
    bs, ts = [], []
    plant = {r: [] for r in PLANT_RHO}
    for i, w in enumerate(ws):
        o = observations(L, F, shift=int(w) * per)
        if o["x"].size < 50:
            continue
        g = day_of(o)
        X = np.column_stack((np.ones(o["x"].size), o["x"], o["f0"]))
        beta, se = ols_cluster(X, o["y"], g)
        bs.append(beta[1])
        ts.append(beta[1] / se[1] if se[1] > 0 else np.nan)
        if i < PLANT_BASES:
            sx, sy = o["x"].std(), o["y"].std()
            for r in PLANT_RHO:
                bp = r * sy / sx if sx > 0 else 0.0
                b2, s2 = ols_cluster(X, o["y"] + bp * o["x"], g)
                plant[r].append((b2[1] / s2[1] if s2[1] > 0 else np.nan, bp))
    ts = np.array(ts)
    bs = np.array(bs)
    pl = {}
    for r, v in plant.items():
        if not v:
            continue
        tv = np.array([a for a, _ in v])
        pl[str(r)] = dict(t_med=float(np.nanmedian(tv)), share_t2=float(np.mean(tv > 2.0)), b=float(np.median([b for _, b in v])))
    return dict(draws=int(ts.size), share_ge=float(np.mean(np.abs(ts) >= abs(real_tcl))) if ts.size and np.isfinite(real_tcl) else float("nan"),
                sd_b=float(bs.std()) if bs.size else float("nan"), mean_b=float(bs.mean()) if bs.size else float("nan"),
                false_t2=float(np.mean(np.abs(ts) > 2.0)) if ts.size else float("nan"), plant=pl)


def cell(L: dict, F: dict, half_min: int, prior: int, robo: float, seed: int, cash: bool = False, controls: bool = True) -> dict:
    o = observations(L, F)
    out = dict(n_obs=int(o["x"].size), dropped=o["dropped"], rows={}, rule={})
    if o["x"].size < 100:
        return out
    k = F["k"]
    half = (o["B"] * k > half_min).astype(np.int64)        # the signal bar's closing minute is B k - 1: H2 when >= half_min
    g = day_of(o)
    yr = year_of(o)
    allm = np.ones(o["x"].size, dtype=bool)
    masks = [("span", allm), ("H1", half == 0), ("H2", half == 1)] + [(str(y), yr == y) for y in np.unique(yr)]
    if cash:
        masks.insert(3, ("CASH", us_cash_mask(o["B"] * k - 1)))
    for i, (name, m) in enumerate(masks):
        out["rows"][name] = reg_row(o, m, seed + 11 * i)
    bh = (out["rows"]["H1"].get("b"), out["rows"]["H2"].get("b"))
    rt = rule_trades(o, half, bh, prior)
    for key in ("g_cross", "g_prior"):
        out["rule"][key] = {name: rule_row(rt, m, g, key, robo, seed + 7 * i) for i, (name, m) in enumerate(masks) if name != "CASH"}
    tr = rt["trade"]
    out["rule_absx"] = float(rt["absx"][tr].mean()) if tr.any() else float("nan")
    out["rule_p_pips"] = float(rt["p_pips"][tr].mean()) if tr.any() else float("nan")
    if controls:
        out["ctrl"] = shift_control(L, F, out["rows"]["span"].get("t_cl", float("nan")), SHIFT_DRAWS, seed + 5)
        for r, v in out["ctrl"]["plant"].items():
            v["gross_pips"] = v["b"] * out["rule_absx"] / 1e4 * out["rule_p_pips"]
    return out


def robo_spread(sym: str) -> float:
    t = T648.load_tape(sym, "robo", FX_MIN_DIR)
    wd = (t.utc // 1440 + 3) % 7
    return float(np.median(t.spr[wd < 5]))


def seed_of(*parts) -> int:
    import zlib
    return SEED + zlib.crc32("|".join(str(p) for p in parts).encode()) % 100000


# --- the analysis ----------------------------------------------------------------------------------------------------------

def analyse(defn: dict, followers=None, horizons=HORIZONS_I, controls: bool = True, log=print) -> dict:
    inp = defn["inputs"]
    span, h2 = inp["span"], inp["h2"]
    lo_I, hi_I, half_I = ep_min(span[0]), ep_min(next_month(span[-1])), ep_min(h2[0])
    lo_O, hi_O, half_O = ep_min(SPAN_O[0]), ep_min(SPAN_O[1]), ep_min(HALVES_O[1][1])
    idx = load_idx(span)
    sparse = load_idx(inp["sparse"]) if inp["sparse"] else None
    lo_S = ep_min(inp["sparse"][0]) if sparse is not None else None
    bars = {"WTI": T637.load_bars("WTI", BARS), "US500": T637.load_bars("US500", BARS)}
    res = dict(I={}, O={}, IH={}, SPARSE={}, robo={}, meta={})
    fol = [s for s in dict.fromkeys(FOLLOW_I + FOLLOW_O) if followers is None or s in followers]
    for sym in fol:
        t0 = time.time()
        F_tape = T648.load_tape(sym, "duka", FX_MIN_DIR)
        res["robo"][sym] = robo_spread(sym)
        if sym in FOLLOW_I:
            for k in horizons:
                a, b = bar_range(lo_I, hi_I, k)
                L = minute_series(idx, k, a, b, lo_I, hi_I)
                F = minute_series(F_tape, k, a, b, lo_I, hi_I)
                res["I"]["%s|%d" % (sym, k)] = cell(L, F, half_I, PRIOR_I[sym], res["robo"][sym], seed_of("I", sym, k), cash=True, controls=controls)
                if sparse is not None:
                    a, b = bar_range(lo_S, lo_I, k)
                    Ls = minute_series(sparse, k, a, b, lo_S, lo_I)
                    Fs = minute_series(F_tape, k, a, b, lo_S, lo_I)
                    os_ = observations(Ls, Fs)
                    res["SPARSE"]["%s|%d" % (sym, k)] = reg_row(os_, np.ones(os_["x"].size, dtype=bool), seed_of("S", sym, k)) if os_["x"].size else dict(n=0)
            a, b = bar_range(lo_O, hi_O, 60)
            L = bar_series(bars["US500"], a, b, lo_O, hi_O)
            F = minute_series(F_tape, 60, a, b, lo_O, hi_O)
            res["IH"][sym] = cell(L, F, half_O, PRIOR_I[sym], res["robo"][sym], seed_of("IH", sym), controls=controls)
        if sym in FOLLOW_O:
            a, b = bar_range(lo_O, hi_O, 60)
            L = bar_series(bars["WTI"], a, b, lo_O, hi_O)
            F = minute_series(F_tape, 60, a, b, lo_O, hi_O)
            res["O"][sym] = cell(L, F, half_O, PRIOR_O[sym], res["robo"][sym], seed_of("O", sym), controls=controls)
        del F_tape
        log("  %s done in %.0f s" % (sym, time.time() - t0))
    res["meta"] = dict(span_I=(span[0], span[-1], len(span)), halves_I=(inp["h1"][0], inp["h1"][-1], h2[0], h2[-1]),
                       sparse=(inp["sparse"][0], inp["sparse"][-1]) if inp["sparse"] else None)
    return res


# --- scoring -----------------------------------------------------------------------------------------------------------------

def _row(res, sec, key, name="span"):
    c = res.get(sec, {}).get(key)
    return (c or {}).get("rows", {}).get(name, {})


def score(res: dict) -> dict:
    out = {}
    r = _row(res, "I", "USDJPY|5")
    out["L1"] = dict(hit=bool(r.get("b", 0) > 0 and r.get("t", 0) > 2), b=r.get("b"), t=r.get("t"))
    r = _row(res, "I", "USDJPY|60")
    out["L2"] = dict(hit=bool(r.get("b", 0) > 0 and r.get("t", 0) > 2), b=r.get("b"), t=r.get("t"))
    r = _row(res, "O", "USDCAD")
    out["L3"] = dict(hit=bool(r.get("b", 0) < 0 and r.get("t", 0) < -2), b=r.get("b"), t=r.get("t"))
    worst, ok = None, True
    for sec in ("I", "O"):
        for key, c in res.get(sec, {}).items():
            for sk in ("g_cross", "g_prior"):
                rr = c.get("rule", {}).get(sk, {}).get("span", {})
                if "in_robo" not in rr or not np.isfinite(rr["in_robo"]):
                    continue
                if rr["in_robo"] >= 1.0:
                    ok = False
                if worst is None or rr["in_robo"] > worst[0]:
                    worst = (rr["in_robo"], sec, key, sk, rr["gross"])
    out["L4"] = dict(hit=ok, worst=worst)
    found = []
    for sec in ("I", "O", "IH"):
        for key, c in res.get(sec, {}).items():
            for sk in ("g_cross", "g_prior"):
                ru = c.get("rule", {}).get(sk, {})
                h = [ru.get(n, {}) for n in ("H1", "H2")]
                if all(x.get("net", -1) > 0 and x.get("t_net", 0) > 2 for x in h):
                    found.append((sec, key, sk))
    out["L5"] = dict(hit=not found, found=found)
    return out


# --- the report --------------------------------------------------------------------------------------------------------------

def _reg_line(name: str, r: dict) -> str:
    if r.get("n", 0) < 50:
        return "    %-6s n %7d  (too few)" % (name, r.get("n", 0))
    return "    %-6s n %7d days %5d  b %s t %s (cl %s)  c %s t %s  b_e %s t_e %s" % (
        name, r["n"], r["days"], fmt(r["b"], "%+.4f"), fmt(r["t"], "%+5.2f"), fmt(r["t_cl"], "%+5.2f"), fmt(r["c"], "%+.4f"),
        fmt(r["t_c"], "%+6.2f"), fmt(r["b_e"], "%+.4f"), fmt(r["t_e"], "%+5.2f"))


def _rule_line(name: str, r: dict) -> str:
    if r.get("n", 0) < 30:
        return "      %-6s trades %6d  (too few)" % (name, r.get("n", 0))
    return "      %-6s trades %6d  gross %s pips t %s  cost %s  net %s t %s  gross = %s tape spreads = %s Robo spreads" % (
        name, r["n"], fmt(r["gross"], "%+.3f"), fmt(r["t"], "%+5.2f"), fmt(r["cost"], "%.3f"), fmt(r["net"], "%+.3f"),
        fmt(r["t_net"], "%+6.2f"), fmt(r["in_sp"], "%+.3f"), fmt(r["in_robo"], "%+.3f"))


def _cell_block(title: str, c: dict) -> list:
    L = ["  %s   (observations %d; bars dropped by the closing-minute rule on the follower side %d)" % (title, c.get("n_obs", 0), c.get("dropped", 0))]
    rows = c.get("rows", {})
    for name in ("span", "H1", "H2", "CASH"):
        if name in rows:
            L.append(_reg_line(name, rows[name]))
    yrs = [k for k in rows if k.isdigit()]
    if yrs:
        L.append("    years: " + "  ".join("%s b %s t %s" % (y, fmt(rows[y].get("b"), "%+.4f"), fmt(rows[y].get("t"), "%+.1f")) for y in sorted(yrs)))
    for key, lab in (("g_cross", "rule CROSS sign"), ("g_prior", "rule PRIOR sign")):
        ru = c.get("rule", {}).get(key, {})
        if not ru:
            continue
        L.append("    %s:" % lab)
        for name in ("span", "H1", "H2"):
            if name in ru:
                L.append(_rule_line(name, ru[name]))
        yrs = [k for k in ru if k.isdigit()]
        L.append("      years net (pips): " + "  ".join("%s %s" % (y, fmt(ru[y].get("net"), "%+.2f")) for y in sorted(yrs)))
    ct = c.get("ctrl")
    if ct:
        L.append("    shifted leader (%d draws): share |t| >= |t_real| %s, false |t| > 2 %s, sd(b) %s, mean(b) %s" % (
            ct["draws"], fmt(ct["share_ge"], "%.3f"), fmt(ct["false_t2"], "%.3f"), fmt(ct["sd_b"], "%.4f"), fmt(ct["mean_b"], "%+.4f")))
        L.append("    planted (on %d shifted leaders): " % PLANT_BASES + "  ".join(
            "rho %s: b %s t_med %s P(t>2) %s gross %s pips" % (r, fmt(v["b"], "%.4f"), fmt(v["t_med"], "%+.1f"), fmt(v["share_t2"], "%.2f"),
                                                             fmt(v.get("gross_pips"), "%.3f")) for r, v in ct["plant"].items()))
    return L


def render(res: dict, defn: dict, stamp: str) -> str:
    inp = defn["inputs"]
    sc = score(res)
    m = res["meta"]
    L = []
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t652_lead_lag.py --report, %s (time by date). Tapes: leader (I) Dukascopy USA500IDXUSD ticks "
             "D:/Nevod_tick_cache_duka_idx %s .. %s (%d files frozen in logs/t652/definition.json), server clock EET/EEST -> UTC by "
             "t587 (checked on the UTC H1 bars: offset 0 median gap %s points); followers: Dukascopy FX minute rows logs/t648/min/<SYM>_duka.npz "
             "(D:/Nevod_tick_cache_duka_hist one-month files, server clock -> UTC); leaders (O)/(IH): D:/Nevod_duka_bars/bars WTI_H1 / US500_H1 "
             "(+ASK, UTC). Robo spread from logs/t648/min/<SYM>_robo.npz. Definition fixed %s, sha1 %s. Zero engine." % (
                 stamp, inp["idx_files"][0]["month"], inp["idx_files"][-1]["month"], len(inp["idx_files"]),
                 fmt(inp["clock"]["0"][0], "%.3f"), defn["stamp"], defn["sha1"][:12]))
    L.append("")
    L.append("T-652 CROSS-MARKET LEAD-LAG: index and oil -> FX. All math ASCII; b in bp of the follower per bp of the leader.")
    L.append("")
    L.append("SCORES (predictions written 03.11 13:41 before any number)")
    for k_, txt in (("L1", "p=0.55 US500 5-min predicts next 5-min USDJPY, t > 2"), ("L2", "p=0.35 the same at 60 min"),
                    ("L3", "p=0.45 WTI H1 predicts next H1 USDCAD, negative, t < -2")):
        s = sc[k_]
        L.append("  %s %s: %s (b %s, bootstrap t %s)" % (k_, txt, "HIT" if s["hit"] else "MISS", fmt(s["b"], "%+.4f"), fmt(s["t"], "%+.2f")))
    w = sc["L4"]["worst"]
    L.append("  L4 p=0.85 rule gross below one Robo spread on every pair and horizon: %s (the largest gross: %s Robo spreads, %s %s %s, %s pips)" % (
        "HIT" if sc["L4"]["hit"] else "MISS", fmt(w[0], "%+.3f") if w else "n/a", w[1] if w else "", w[2] if w else "",
        w[3] if w else "", fmt(w[4], "%+.3f") if w else ""))
    L.append("  L5 p=0.90 nothing becomes a grid lever (no rule net > 0 with t > 2 on BOTH halves): %s%s" % (
        "HIT" if sc["L5"]["hit"] else "MISS", "" if sc["L5"]["hit"] else " " + str(sc["L5"]["found"])))
    L.append("")
    L.append("INPUTS AND CUT")
    L.append("  clock check (median |last minute mid of the UTC hour - H1 close| in index points by tape offset): " +
             "  ".join("%s h %s" % (k_, fmt(v[0], "%.3f")) for k_, v in sorted(inp["clock"].items(), key=lambda kv: int(kv[0]))))
    nd = sum(1 for c in inp["coverage"] if is_dense(c))
    L.append("  coverage: %d published months %s .. %s, %d dense (cash-minute share >= %.2f). CUT = first run of %d dense months: span (I) "
             "%s .. %s (%d months); halves H1 %s .. %s, H2 %s .. %s; months before the cut (SPARSE, not scored) %s" % (
                 len(inp["coverage"]), inp["coverage"][0]["month"], inp["coverage"][-1]["month"], nd, DENSE_SHARE, DENSE_RUN,
                 m["span_I"][0], m["span_I"][1], m["span_I"][2], m["halves_I"][0], m["halves_I"][1], m["halves_I"][2], m["halves_I"][3],
                 "%s .. %s" % m["sparse"] if m["sparse"] else "none"))
    L.append("  thin months after the cut (kept, cash share < %.2f): %s" % (DENSE_SHARE, ", ".join(
        "%s %.3f" % (c["month"], c["cash_share"]) for c in inp["coverage"] if c["month"] in inp["span"] and not is_dense(c)) or "none"))
    L.append("  (O) and (IH) span %s .. %s, halves at %s." % (SPAN_O[0], SPAN_O[1], HALVES_O[1][1]))
    L.append("  Robo spread (median minute-mean, weekdays, pips): " + "  ".join("%s %.2f" % (s, v) for s, v in res["robo"].items()))
    L.append("")
    L.append("(I) US500 ticks -> FX, minute bars (row: n, days, b with day-bootstrap t and cluster t, own-lag c and t, b_e from the entry price)")
    for key, c in res["I"].items():
        sym, k = key.split("|")
        L += _cell_block("US500 -> %s  k = %s min" % (sym, k), c)
    if res.get("SPARSE"):
        L.append("  SPARSE months (before the cut, not scored): " + "  ".join(
            "%s b %s t %s n %d" % (k_.replace("|", " k"), fmt(r.get("b"), "%+.4f"), fmt(r.get("t"), "%+.1f"), r.get("n", 0)) for k_, r in res["SPARSE"].items()))
    L.append("")
    L.append("(O) WTI H1 bars -> CAD pairs, H1")
    for sym, c in res["O"].items():
        L += _cell_block("WTI -> %s  H1" % sym, c)
    L.append("")
    L.append("(IH) supplementary, not scored: US500 H1 bars -> FX, H1, %s .. %s" % SPAN_O)
    for sym, c in res["IH"].items():
        L += _cell_block("US500 bars -> %s  H1" % sym, c)
    L.append("")
    L.append("LIMITS")
    L.append("  ГРАНИЦА КОРПУСА: (I) covers %d months of one index feed; 15 (I) cells + 3 (O) cells are tested, so about one |t| > 2 is "
             "expected by chance among them - the shifted-leader share and both halves are the guard, not the single t." % m["span_I"][2])
    L.append("  ГРАНИЦА КОРПУСА: the index price is a Dukascopy CFD quote, not the exchange print; the lead measured is the lead of "
             "that quote over the FX quotes of the same feed.")
    L.append("  ГРАНИЦА КОРПУСА: the WTI bar close is the last tick of the hour, its minute is unknown; a stale WTI close biases toward "
             "FX leading, not toward WTI leading.")
    L.append("  ГРАНИЦА КОРПУСА: Robo's ECN commission is not in the cost; adding it only lowers every net.")
    L.append("")
    L.append(DEFINITION)
    return "\n".join(L) + "\n"


def clean(o):
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def run_report(write: bool, followers=None) -> int:
    d = load_definition()
    res = analyse(d, followers=followers)
    txt = render(res, d, F647.now_stamp())
    print(txt)
    if write:
        with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        with open(RES_JSON, "w", encoding="utf-8") as f:
            json.dump(clean(res), f, indent=1)
        print("written", OUT_TXT, RES_JSON)
    return 0


def run_mini() -> int:
    """Judged mini-run: the first month of H2 of the cut, follower USDJPY, all three horizons and (O) on one year, no controls; prints
    numbers that exist only if the index ticks were read on the right clock, the closing-minute rule fired and the rule traded."""
    d = load_definition()
    m0 = d["inputs"]["h2"][0]
    m1 = next_month(next_month(m0))
    idx = load_idx([m0, next_month(m0)])
    lo, hi = ep_min(m0), ep_min(m1)
    print("mini: index rows %d over %s .. %s; clock offset 0 gap %s" % (idx.utc.size, m0, m1, d["inputs"]["clock"]["0"][0]))
    F_tape = T648.load_tape("USDJPY", "duka", FX_MIN_DIR)
    for k in HORIZONS_I:
        a, b = bar_range(lo, hi, k)
        L = minute_series(idx, k, a, b, lo, hi)
        F = minute_series(F_tape, k, a, b, lo, hi)
        c = cell(L, F, ep_min(next_month(m0)), 1, robo_spread("USDJPY"), SEED, cash=True, controls=(k == 5))
        r = c["rows"].get("span", {})
        ru = c["rule"].get("g_cross", {}).get("span", {})
        print("  k %2d: leader closes %d, follower closes %d, observations %d, dropped %d, b %s t %s, trades %d, gross %s cost %s" % (
            k, int(np.isfinite(L["lp"]).sum()), int(np.isfinite(F["lp"]).sum()), c["n_obs"], c["dropped"], fmt(r.get("b"), "%+.4f"),
            fmt(r.get("t"), "%+.2f"), ru.get("n", 0), fmt(ru.get("gross"), "%+.3f"), fmt(ru.get("cost"), "%.3f")))
        if "ctrl" in c:
            print("        shifted draws %d, false |t|>2 %s, planted rho 0.05 t_med %s" % (
                c["ctrl"]["draws"], fmt(c["ctrl"]["false_t2"], "%.3f"), fmt(c["ctrl"]["plant"].get("0.05", {}).get("t_med"), "%+.1f")))
    lo, hi = ep_min("2016-01-01"), ep_min("2017-01-01")
    a, b = bar_range(lo, hi, 60)
    Lw = bar_series(T637.load_bars("WTI", BARS), a, b, lo, hi)
    Fc = minute_series(T648.load_tape("USDCAD", "duka", FX_MIN_DIR), 60, a, b, lo, hi)
    c = cell(Lw, Fc, ep_min("2016-07-01"), -1, robo_spread("USDCAD"), SEED, controls=False)
    r = c["rows"].get("span", {})
    print("  (O) WTI -> USDCAD 2016: WTI hours %d, USDCAD closes %d, observations %d, b %s t %s" % (
        int(np.isfinite(Lw["lp"]).sum()), int(np.isfinite(Fc["lp"]).sum()), c["n_obs"], fmt(r.get("b"), "%+.4f"), fmt(r.get("t"), "%+.2f")))
    return 0


# --- the out-of-sample re-run (--oos D0 D1): the SAME hashed definition, only the month list changes ---------------------------
# The DEFINITION text above is not touched (its sha1 is checked by load_definition). --oos replaces the frozen in-sample month list
# by the published index months D0..D1 (YYYY-MM, both inclusive, every month must be published = parquet + .quality.json, no gap)
# and applies the definition's coverage CUT to them (span_months: from the first month opening a run of 12 dense months); the halves
# are halves_of(span) as in the definition. Only the cells named in OOS_CELLS are run (the two that passed the multiplicity
# correction in T-652.1). SUPPLEMENTARY rows, not part of the hashed definition and named as such in the report: the slope WITHOUT
# the follower's own lag (the reader's correction of T-652.1) and the reader's UTC session split of the signal bar's closing minute
# (ASIA 22-07, EUROPE 07-13, US 13-20, LATE 20-22 UTC); both are also computed on the in-sample span by the same code as a reference.

OOS_TXT = os.path.join(ROOT, "docs", "reports", "T652_lead_lag_oos.txt")
OOS_JSON = os.path.join(WORK, "result_oos.json")
OOS_CELLS = (("USDJPY", 5), ("USDCAD", 5))
SESS_UTC = (("ASIA", 22, 7), ("EUROPE", 7, 13), ("US", 13, 20), ("LATE", 20, 22))


def oos_months(files: list, d0: str, d1: str) -> list:
    """The published months D0..D1 (YYYY-MM) from idx_month_files() rows; refuses an empty window, a month not published or a gap."""
    have = {a[:7] for a, _b, _p in files}
    if d1 < d0:
        raise SystemExit("REFUSED: --oos window %s .. %s is empty" % (d0, d1))
    want, m = [], d0
    while m <= d1:
        want.append(m)
        m = next_month(m)
    miss = [m for m in want if m not in have]
    if miss:
        raise SystemExit("REFUSED: --oos months not published (parquet + .quality.json): %s" % ", ".join(miss))
    return want


def sess_mask(o: dict, h0: int, h1: int) -> np.ndarray:
    """UTC hour of the signal bar's closing minute (B k - 1) in [h0, h1), wrapping over midnight when h0 > h1."""
    hr = ((o["B"] * o["k"] - 1) % 1440) // 60
    return ((hr >= h0) & (hr < h1)) if h0 < h1 else ((hr >= h0) | (hr < h1))


def reg_plain(o: dict, m: np.ndarray, seed: int) -> dict:
    """r_F(t+1) = a + b r_L(t) WITHOUT the own lag (supplementary): b, day-bootstrap t, cluster t."""
    n = int(m.sum())
    if n < 50:
        return dict(n=n)
    X = np.column_stack((np.ones(n), o["x"][m]))
    y = o["y"][m]
    g = day_of(o)[m]
    beta, se = ols_cluster(X, y, g)
    sd = ols_boot(X, y, g, seed=seed).std(axis=0)
    return dict(n=n, b=float(beta[1]), t=float(beta[1] / sd[1]) if sd[1] > 0 else float("nan"),
                t_cl=float(beta[1] / se[1]) if se[1] > 0 else float("nan"))


def oos_cell(L: dict, F: dict, half_min: int, prior: int, robo: float, seed: int, controls: bool) -> dict:
    """cell() of the definition (span, halves, CASH, years, rule, shifted leader) plus the supplementary rows."""
    c = cell(L, F, half_min, prior, robo, seed, cash=True, controls=controls)
    o = observations(L, F)
    if o["x"].size < 100:
        return c
    half = (o["B"] * o["k"] > half_min)
    masks = [("span", np.ones(o["x"].size, dtype=bool)), ("H1", ~half), ("H2", half)]
    sm = [(nm, sess_mask(o, a, b)) for nm, a, b in SESS_UTC]
    c["plain"] = {nm: reg_plain(o, m, seed + 101 + 13 * i) for i, (nm, m) in enumerate(masks + sm)}
    c["sess"] = {nm: reg_row(o, m, seed + 211 + 13 * i) for i, (nm, m) in enumerate(sm)}
    for key in ("g_cross", "g_prior"):
        for nm, r in c["rule"].get(key, {}).items():
            if "gross" in r:
                r["net_robo"] = r["gross"] - robo
    return c


def oos_inputs(d0: str, d1: str) -> dict:
    """Frozen inputs of the OOS run: the index files (name, size, cached), coverage, the cut, the halves, the clock check."""
    files = idx_month_files()
    months = oos_months(files, d0, d1)
    byname = {a[:7]: p for a, _b, p in files}
    rec = []
    for mo in months:
        p = byname[mo]
        out = month_npz(mo)
        if not os.path.exists(out):
            raise SystemExit("REFUSED: %s is not cached, run --prepare" % mo)
        with np.load(out) as z:
            if str(z["files"][0]) != os.path.basename(p) or int(z["size"][0]) != os.path.getsize(p):
                raise SystemExit("REFUSED: the cache of %s is stale, run --prepare" % mo)
            ticks = int(z["ticks"][0])
        rec.append(dict(month=mo, file=os.path.basename(p), size=os.path.getsize(p), ticks=ticks))
    # the CUT is a rule on the WHOLE published tape (its start is where the first run of 12 dense months opens; every later month
    # is taken, a later thin month included); so it is recomputed on every published month and intersected with the window
    allm = [a[:7] for a, _b, _p in files]
    for mo in allm:
        if not os.path.exists(month_npz(mo)):
            raise SystemExit("REFUSED: %s is not cached, run --prepare" % mo)
    cov_all = coverage(load_idx(allm))
    span_all = span_months(cov_all)
    cov = [c for c in cov_all if c["month"] in set(months)]
    span = [m for m in months if m in set(span_all)]
    if not span:
        raise SystemExit("REFUSED: no month of %s .. %s lies inside the definition's cut" % (d0, d1))
    h1, h2 = halves_of(span)
    t = load_idx(months)
    ck = clock_check_bars(t, T637.load_bars("US500", BARS))
    return dict(window=(d0, d1), idx_files=rec, coverage=cov, span=span, h1=h1, h2=h2, cut_start=span_all[0] if span_all else None,
                cut_dropped=[m for m in months if m not in set(span_all)], clock={str(k): v for k, v in ck.items()})


FOLLOWER_TAPES = ("duka", "robo")
ROBO_TXT = os.path.join(ROOT, "docs", "reports", "T652_lead_lag_robo.txt")
ROBO_JSON = os.path.join(WORK, "result_robo.json")


def oos_paths(tape: str) -> tuple:
    """Report and result paths of an --oos run by follower tape (duka keeps the 03.11 paths)."""
    if tape not in FOLLOWER_TAPES:
        raise SystemExit("REFUSED: --follower-tape must be one of %s, got %s" % (", ".join(FOLLOWER_TAPES), tape))
    return (OOS_TXT, OOS_JSON) if tape == "duka" else (ROBO_TXT, ROBO_JSON)


def release_spike(t: T648.Tape, lo: int, hi: int) -> dict:
    """An EXTERNAL clock check of a follower tape: the mean |1-minute return| (bp) by UTC minute of 10:00-16:00 on weekdays, split
    by US summer time (t643.us_dst); the 08:30 New York releases put the peak at 12:30 UTC (EDT days) and 13:30 UTC (EST days)."""
    m = (t.utc >= lo) & (t.utc < hi)
    u, l2 = t.utc[m], t.l2[m].astype(float)
    ok = np.diff(u) == 1
    r = np.abs(np.diff(np.log(l2)))[ok] * 1e4
    uu = u[1:][ok]
    mod = uu % 1440
    day = uu // 1440
    sel = ((day + 3) % 7 < 5) & (mod >= 600) & (mod < 960)
    uniq = np.unique(day[sel])
    dst = {int(dd): F643.us_dst(dt.date(1970, 1, 1) + dt.timedelta(days=int(dd))) for dd in uniq}
    is_dst = np.array([dst.get(int(dd), False) for dd in day[sel]], dtype=bool)
    out = {}
    for nm, g in (("EDT", is_dst), ("EST", ~is_dst)):
        mm = mod[sel][g] - 600
        if mm.size == 0:
            continue
        s = np.bincount(mm, weights=r[sel][g], minlength=360)
        c = np.bincount(mm, minlength=360)
        mean = s / np.maximum(c, 1)
        j = int(np.argmax(mean))
        out[nm] = dict(peak="%02d:%02d" % ((600 + j) // 60, (600 + j) % 60), bp=float(mean[j]),
                       median_bp=float(np.median(mean[c > 0])), days=int(np.unique(day[sel][g]).size))
    return out


def tape_gap(t_a: T648.Tape, t_b: T648.Tape, lo: int, hi: int) -> dict:
    """A RELATIVE clock check of two tapes of one pair: the median |last minute mid of A at UTC minute m + 60 h - that of B at m|
    in pips, h = -3..+3; offset 0 must be the smallest."""
    ma = (t_a.utc >= lo) & (t_a.utc < hi)
    mb = (t_b.utc >= lo) & (t_b.utc < hi)
    ua, pa = t_a.utc[ma], t_a.l2[ma] / float(T648.PIPU)
    ub, pb = t_b.utc[mb], t_b.l2[mb] / float(T648.PIPU)
    out = {}
    for h in range(-3, 4):
        k = np.searchsorted(ua, ub + 60 * h)
        k = np.minimum(k, ua.size - 1)
        hit = ua[k] == ub + 60 * h
        out[str(h)] = (float(np.median(np.abs(pa[k[hit]] - pb[hit]))) if hit.any() else float("nan"), int(hit.sum()))
    return out


def oos_analyse(span: list, h2_first: str, tag: str, controls: bool, log=print, tape: str = "duka") -> dict:
    lo, hi, half = ep_min(span[0]), ep_min(next_month(span[-1])), ep_min(h2_first)
    idx = load_idx(span)
    out = {}
    for sym, k in OOS_CELLS:
        t0 = time.time()
        F_tape = T648.load_tape(sym, tape, FX_MIN_DIR)
        robo = robo_spread(sym)
        a, b = bar_range(lo, hi, k)
        L = minute_series(idx, k, a, b, lo, hi)
        F = minute_series(F_tape, k, a, b, lo, hi)
        seed = seed_of("I", sym, k) if tag == "IS" else seed_of(tag, sym, k)
        out["%s|%d" % (sym, k)] = dict(robo=robo, **oos_cell(L, F, half, PRIOR_I[sym], robo, seed, controls))
        del F_tape
        log("  %s %s k %d done in %.0f s" % (tag, sym, k, time.time() - t0))
    return out


def _oos_reg(name: str, r: dict, p: dict) -> str:
    if r.get("n", 0) < 50:
        return "    %-7s n %7d  (too few)" % (name, r.get("n", 0))
    return "    %-7s n %7d  WITH own lag: b %s t %s (cl %s) c %s b_e %s t_e %s | WITHOUT own lag: b %s t %s (cl %s)" % (
        name, r["n"], fmt(r["b"], "%+.4f"), fmt(r["t"], "%+5.2f"), fmt(r["t_cl"], "%+5.2f"), fmt(r.get("c"), "%+.4f"),
        fmt(r.get("b_e"), "%+.4f"), fmt(r.get("t_e"), "%+5.2f"), fmt(p.get("b"), "%+.4f"), fmt(p.get("t"), "%+5.2f"), fmt(p.get("t_cl"), "%+5.2f"))


def _oos_block(title: str, c: dict) -> list:
    L = ["  %s   (observations %d; Robo median spread %.3f pips)" % (title, c.get("n_obs", 0), c.get("robo", float("nan")))]
    rows, pl, ss = c.get("rows", {}), c.get("plain", {}), c.get("sess", {})
    for nm in ("span", "H1", "H2"):
        if nm in rows:
            L.append(_oos_reg(nm, rows[nm], pl.get(nm, {})))
    if "CASH" in rows:
        L.append(_oos_reg("CASH", rows["CASH"], {}) + "   (definition: 09:30-16:00 New York)")
    for nm, _a, _b in SESS_UTC:
        if nm in ss:
            L.append(_oos_reg(nm, ss[nm], pl.get(nm, {})) + "   (supplementary, UTC %02d-%02d)" % (_a, _b))
    yrs = sorted(k for k in rows if k.isdigit())
    if yrs:
        L.append("    years (with own lag): " + "  ".join("%s b %s t %s n %d" % (y, fmt(rows[y].get("b"), "%+.4f"), fmt(rows[y].get("t"), "%+.2f"),
                                                                           rows[y].get("n", 0)) for y in yrs))
    for key, lab in (("g_cross", "rule CROSS sign (other OOS half's b)"), ("g_prior", "rule PRIOR sign (= the in-sample sign of b)")):
        ru = c.get("rule", {}).get(key, {})
        if not ru:
            continue
        L.append("    %s:" % lab)
        for nm in ("span", "H1", "H2"):
            r = ru.get(nm, {})
            if r.get("n", 0) < 30:
                L.append("      %-5s trades %6d  (too few)" % (nm, r.get("n", 0)))
                continue
            L.append("      %-5s trades %6d  gross %s pips t %s | tape cost %s net %s t %s | Robo %s net %s | gross = %s Robo spreads" % (
                nm, r["n"], fmt(r["gross"], "%+.3f"), fmt(r["t"], "%+5.2f"), fmt(r["cost"], "%.3f"), fmt(r["net"], "%+.3f"),
                fmt(r["t_net"], "%+6.2f"), fmt(c.get("robo"), "%.3f"), fmt(r.get("net_robo"), "%+.3f"), fmt(r["in_robo"], "%+.3f")))
    ct = c.get("ctrl")
    if ct:
        L.append("    shifted leader (%d draws, +-1..52 whole weeks): share |t_cl| >= |t_cl real| %s, false |t| > 2 %s, sd(b) %s, mean(b) %s" % (
            ct["draws"], fmt(ct["share_ge"], "%.3f"), fmt(ct["false_t2"], "%.3f"), fmt(ct["sd_b"], "%.4f"), fmt(ct["mean_b"], "%+.4f")))
        L.append("    planted (on %d shifted leaders): " % PLANT_BASES + "  ".join(
            "rho %s: b %s t_med %s P(t>2) %s" % (r, fmt(v["b"], "%.4f"), fmt(v["t_med"], "%+.1f"), fmt(v["share_t2"], "%.2f"))
            for r, v in ct["plant"].items()))
    return L


def oos_score(oos: dict) -> dict:
    j = oos.get("USDJPY|5", {}).get("rows", {}).get("span", {})
    c = oos.get("USDCAD|5", {}).get("rows", {}).get("span", {})
    worst = None
    for key, cc in oos.items():
        for sk in ("g_cross", "g_prior"):
            r = cc.get("rule", {}).get(sk, {}).get("span", {})
            if "in_robo" in r and np.isfinite(r["in_robo"]) and (worst is None or r["in_robo"] > worst[0]):
                worst = (r["in_robo"], key, sk, r["gross"])
    return dict(O1=dict(hit=bool(j.get("b", 0) > 0 and j.get("t", 0) > 2), b=j.get("b"), t=j.get("t")),
                O2=dict(hit=bool(c.get("b", 0) < 0 and c.get("t", 0) < -2), b=c.get("b"), t=c.get("t")),
                O3=dict(hit=bool(worst is not None and worst[0] < 1.0), worst=worst))


def robo_score(oos: dict) -> dict:
    """R1-R3 of predict_robo_1104: the Robo-follower window."""
    j = oos.get("USDJPY|5", {}).get("rows", {}).get("span", {})
    c = oos.get("USDCAD|5", {}).get("rows", {}).get("span", {})
    best = None
    for key, cc in oos.items():
        for sk in ("g_cross", "g_prior"):
            r = cc.get("rule", {}).get(sk, {}).get("span", {})
            if "net" in r and np.isfinite(r["net"]) and (best is None or r["net"] > best[0]):
                best = (r["net"], key, sk, r["gross"], r["cost"], r.get("in_sp"))
    return dict(R1=dict(hit=bool(c.get("b", 0) < 0 and c.get("t", 0) < -2), b=c.get("b"), t=c.get("t")),
                R2=dict(hit=bool(j.get("b", 0) > 0 and j.get("t", 0) > 2), b=j.get("b"), t=j.get("t")),
                R3=dict(hit=bool(best is not None and best[0] <= 0.0), best=best))


def oos_render(oos: dict, isr: dict, inp: dict, defn: dict, ref: dict, stamp: str, tape: str = "duka", fclock=None) -> str:
    if tape == "robo":
        return robo_render(oos, isr, inp, defn, ref, stamp, fclock or {})
    sc = oos_score(oos)
    L = []
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t652_lead_lag.py --oos %s %s, %s (time by date). The SAME hashed definition (logs/t652/definition.json, "
             "fixed %s, sha1 %s, text unchanged - load_definition checked it); only the month list differs. Leader: Dukascopy USA500IDXUSD "
             "ticks D:/Nevod_tick_cache_duka_idx, published months %s .. %s (%d files, parquet + .quality.json, names and sizes in "
             "logs/t652/result_oos.json), server clock -> UTC by t587 (checked on the UTC H1 bars: offset 0 median gap %s points). "
             "Followers: Dukascopy minute rows logs/t648/min/USDJPY_duka.npz and USDCAD_duka.npz (sizes equal to the frozen ones, "
             "D:/Nevod_tick_cache_duka_hist one-month files, contiguous over the window). Robo spread from logs/t648/min/<SYM>_robo.npz. "
             "Zero engine." % (inp["window"][0], inp["window"][1], stamp, defn["stamp"], defn["sha1"][:12], inp["idx_files"][0]["month"],
                               inp["idx_files"][-1]["month"], len(inp["idx_files"]), fmt(inp["clock"]["0"][0], "%.3f")))
    L.append("")
    L.append("T-652 OUT OF SAMPLE: the two cells that passed the multiplicity correction (US500 -> USDJPY and US500 -> USDCAD, 5 minutes).")
    L.append("All math ASCII; b in bp of the follower per bp of the index; t = day-block bootstrap (2000 multinomial day weights), cl = day-")
    L.append("clustered sandwich t. WITH own lag = the definition's regression r_F(t+1) = a + b r_L(t) + c r_F(t); WITHOUT own lag and the")
    L.append("UTC session rows are SUPPLEMENTARY (the reader's corrections of T-652.1), not part of the hashed definition. b_e / t_e = the")
    L.append("definition's slope from the rule's ENTRY price (first mid of minute T) instead of the close of minute T - 1 (cluster t).")
    L.append("")
    L.append("SCORES (predict_oos_1103, written 03.11 21:38 before the out-of-sample number)")
    for k_, txt in (("O1", "p=0.50 US500 -> USDJPY 5 min keeps its sign (b > 0) at t > 2 with the own-lag control"),
                    ("O2", "p=0.40 US500 -> USDCAD 5 min does the same (b < 0, t < -2)")):
        s = sc[k_]
        L.append("  %s %s: %s (span b %s, bootstrap t %s)" % (k_, txt, "HIT" if s["hit"] else "MISS", fmt(s["b"], "%+.4f"), fmt(s["t"], "%+.2f")))
    w = sc["O3"]["worst"]
    L.append("  O3 p=0.90 the one-trade rule still does not pay one Robo spread on either (gross < 1 Robo spread, CROSS and PRIOR sign): "
             "%s (the largest gross: %s Robo spreads, %s %s, %s pips)" % ("HIT" if sc["O3"]["hit"] else "MISS", fmt(w[0], "%+.3f") if w else "n/a",
                                                                         w[1] if w else "", w[2] if w else "", fmt(w[3], "%+.3f") if w else ""))
    L.append("")
    L.append("THE TABLE (span and halves; trades = rule trades; gross / net in pips per trade)")
    L.append("  window  cell            n_obs    b own   t own   b plain t plain  trades  gross   t_g    net_tape net_Robo")
    for tag, R in (("IS", isr), ("OOS", oos)):
        for key in ("USDJPY|5", "USDCAD|5"):
            c = R.get(key, {})
            for nm in ("span", "H1", "H2"):
                r = c.get("rows", {}).get(nm, {})
                p = c.get("plain", {}).get(nm, {})
                ru = c.get("rule", {}).get("g_prior", {}).get(nm, {})
                L.append("  %-4s %-4s US500>%-6s %7d  %s %s  %s %s  %6d  %s %s  %s  %s" % (
                    tag, nm, key.split("|")[0], r.get("n", 0), fmt(r.get("b"), "%+.4f"), fmt(r.get("t"), "%+6.2f"),
                    fmt(p.get("b"), "%+.4f"), fmt(p.get("t"), "%+6.2f"), ru.get("n", 0), fmt(ru.get("gross"), "%+.3f"),
                    fmt(ru.get("t"), "%+5.2f"), fmt(ru.get("net"), "%+.3f"), fmt(ru.get("net_robo"), "%+.3f")))
    L.append("  (rule columns: PRIOR sign = the in-sample sign of b for both cells, so it is the genuinely out-of-sample rule; IS rows are")
    L.append("   this code on the frozen in-sample span, without the shifted-leader control)")
    L += _oos_tail(oos, isr, inp, defn, ref)
    return "\n".join(L) + "\n"


def _oos_tail(oos: dict, isr: dict, inp: dict, defn: dict, ref: dict, oos_name: str = "OUT OF SAMPLE") -> list:
    L = []
    L.append("")
    L.append("REFERENCE CHECK (this code on the frozen in-sample span vs logs/t652/result.json, with own lag, span): " + "; ".join(
        "%s b %s vs %s, t %s vs %s" % (k_, fmt(v[0], "%+.5f"), fmt(v[1], "%+.5f"), fmt(v[2], "%+.2f"), fmt(v[3], "%+.2f")) for k_, v in ref.items()))
    L.append("")
    L.append("INPUTS AND CUT (the definition's coverage rule applied to the OOS months)")
    L.append("  clock check (median |last minute mid of the UTC hour - H1 close| in index points by tape offset): " +
             "  ".join("%s h %s" % (k_, fmt(v[0], "%.3f")) for k_, v in sorted(inp["clock"].items(), key=lambda kv: int(kv[0]))))
    nd = sum(1 for c in inp["coverage"] if is_dense(c))
    L.append("  %d published months %s .. %s, %d dense (cash-minute share >= %.2f); the CUT recomputed on the whole published tape starts at %s"
             " (= the frozen start); span %s .. %s (%d months), dropped by the cut: %s;" % (
        len(inp["coverage"]), inp["coverage"][0]["month"], inp["coverage"][-1]["month"], nd, DENSE_SHARE, inp["cut_start"], inp["span"][0],
        inp["span"][-1], len(inp["span"]), ", ".join(inp["cut_dropped"]) or "none"))
    L.append("  halves H1 %s .. %s, H2 %s .. %s; thin months kept after the cut: %s" % (
        inp["h1"][0], inp["h1"][-1], inp["h2"][0], inp["h2"][-1], ", ".join(
            "%s %.3f" % (c["month"], c["cash_share"]) for c in inp["coverage"] if c["month"] in inp["span"] and not is_dense(c)) or "none"))
    L.append("  coverage per month (cash share): " + "  ".join("%s %.3f" % (c["month"], c["cash_share"]) for c in inp["coverage"]))
    L.append("")
    L.append("%s %s .. %s, all rows of the definition plus the supplementary ones" % (oos_name, inp["span"][0], inp["span"][-1]))
    for key, c in oos.items():
        L += _oos_block("US500 -> %s  k = %s min" % tuple(key.split("|")), c)
    L.append("")
    L.append("IN SAMPLE %s .. %s by the same code (reference; shifted-leader control in docs/reports/T652_lead_lag.txt)" % (
        defn["inputs"]["span"][0], defn["inputs"]["span"][-1]))
    for key, c in isr.items():
        L += _oos_block("US500 -> %s  k = %s min" % tuple(key.split("|")), c)
    L.append("")
    return L


def robo_render(oos: dict, isr: dict, inp: dict, defn: dict, ref: dict, stamp: str, fclock: dict) -> str:
    sc = robo_score(oos)
    L = []
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t652_lead_lag.py --oos %s %s --follower-tape robo, %s (time by date). The SAME hashed definition "
             "(logs/t652/definition.json, fixed %s, sha1 %s, text unchanged - load_definition checked it); only the FOLLOWER TAPE and the "
             "month list differ. Leader: Dukascopy USA500IDXUSD ticks D:/Nevod_tick_cache_duka_idx, published months %s .. %s (%d files, "
             "parquet + .quality.json, names and sizes in logs/t652/result_robo.json), server clock -> UTC by t587 (checked on the UTC H1 "
             "bars: offset 0 median gap %s points). Followers: the ROBO tapes, as t648 minute rows logs/t648/min/USDJPY_robo.npz and "
             "USDCAD_robo.npz (built from D:/Nevod_tick_cache/%s and %s, sizes equal to the ones frozen in definition.json), broker server "
             "clock -> UTC by the same t587 conversion, the clock checked below. Rule cost = the Robo tape's own spread at the actual entry "
             "and exit minutes. Zero engine." % (
                 inp["window"][0], inp["window"][1], stamp, defn["stamp"], defn["sha1"][:12], inp["idx_files"][0]["month"],
                 inp["idx_files"][-1]["month"], len(inp["idx_files"]), fmt(inp["clock"]["0"][0], "%.3f"),
                 fclock.get("files", {}).get("USDJPY", "?"), fclock.get("files", {}).get("USDCAD", "?")))
    L.append("")
    L.append("T-652 ROBO-FOLLOWER WINDOW: the two cells that passed the multiplicity correction (US500 -> USDJPY and US500 -> USDCAD, 5 minutes).")
    L.append("All math ASCII; b in bp of the follower per bp of the index; t = day-block bootstrap (2000 multinomial day weights), cl = day-")
    L.append("clustered sandwich t. WITH own lag = the definition's regression r_F(t+1) = a + b r_L(t) + c r_F(t); WITHOUT own lag and the")
    L.append("UTC session rows are SUPPLEMENTARY (the reader's corrections of T-652.1), not part of the hashed definition. b_e / t_e = the")
    L.append("definition's slope from the rule's ENTRY price (first mid of minute T) instead of the close of minute T - 1 (cluster t).")
    L.append("")
    L.append("SCORES (predict_robo_1104, written 04.11 10:42 before the number)")
    for k_, txt in (("R1", "p=0.40 US500 -> USDCAD 5 min keeps its sign at t < -2 with the own-lag control"),
                    ("R2", "p=0.30 US500 -> USDJPY 5 min is positive at t > 2")):
        s_ = sc[k_]
        L.append("  %s %s: %s (span b %s, bootstrap t %s)" % (k_, txt, "HIT" if s_["hit"] else "MISS", fmt(s_["b"], "%+.4f"), fmt(s_["t"], "%+.2f")))
    w = sc["R3"]["best"]
    L.append("  R3 p=0.90 neither one-trade rule pays one Robo spread net (no span rule row, CROSS or PRIOR sign, has net > 0 after the Robo "
             "spread at its own entry / exit minutes): %s (the best net: %s pips, %s %s, gross %s, cost %s, gross = %s Robo spreads)" % (
                 "HIT" if sc["R3"]["hit"] else "MISS", fmt(w[0], "%+.3f") if w else "n/a", w[1] if w else "", w[2] if w else "",
                 fmt(w[3], "%+.3f") if w else "", fmt(w[4], "%.3f") if w else "", fmt(w[5], "%+.3f") if w else ""))
    L.append("")
    L.append("THE TABLE (span and halves; trades = rule trades; gross / net in pips per trade; IS rows = Dukascopy followers)")
    L.append("  window  cell            n_obs    b own   t own   b plain t plain  trades  gross   t_g    net_tape net_RoboMed")
    for tag, R in (("IS", isr), ("ROBO", oos)):
        for key in ("USDJPY|5", "USDCAD|5"):
            c = R.get(key, {})
            for nm in ("span", "H1", "H2"):
                r = c.get("rows", {}).get(nm, {})
                p = c.get("plain", {}).get(nm, {})
                ru = c.get("rule", {}).get("g_prior", {}).get(nm, {})
                L.append("  %-4s %-4s US500>%-6s %7d  %s %s  %s %s  %6d  %s %s  %s  %s" % (
                    tag, nm, key.split("|")[0], r.get("n", 0), fmt(r.get("b"), "%+.4f"), fmt(r.get("t"), "%+6.2f"),
                    fmt(p.get("b"), "%+.4f"), fmt(p.get("t"), "%+6.2f"), ru.get("n", 0), fmt(ru.get("gross"), "%+.3f"),
                    fmt(ru.get("t"), "%+5.2f"), fmt(ru.get("net"), "%+.3f"), fmt(ru.get("net_robo"), "%+.3f")))
    L.append("  (rule columns: PRIOR sign = the in-sample sign of b for both cells; on the ROBO rows net_tape is the net after the Robo")
    L.append("   spread at the trade's own minutes, net_RoboMed after the median Robo minute spread)")
    L.append("")
    L.append("FOLLOWER CLOCK CHECK (Robo server clock -> UTC by t587)")
    for sym, v in fclock.get("spike", {}).items():
        L.append("  %s: the 08:30 New York release peak of mean |1-min return| (10:00-16:00 UTC weekdays): " % sym + "  ".join(
            "%s days at %s UTC (%.2f bp vs median minute %.2f bp, %d days)" % (nm, x["peak"], x["bp"], x["median_bp"], x["days"])
            for nm, x in v["res"].items()) + "  (expected EDT 12:30, EST 13:30)")
    for yr, g in fclock.get("gap", {}).items():
        L.append("  USDJPY Robo vs Dukascopy minute mids %s: median |gap| pips by Robo offset: " % yr + "  ".join(
            "%s h %s" % (h, fmt(x[0], "%.3f")) for h, x in sorted(g.items(), key=lambda kv: int(kv[0]))) + "  (n at 0: %d)" % g["0"][1])
    L += _oos_tail(oos, isr, inp, defn, ref, oos_name="ROBO FOLLOWERS")
    return "\n".join(L) + "\n"


def follower_clock(span: list) -> dict:
    """The Robo follower clock: the release spike on both Robo tapes (and Dukascopy USDJPY) and the Robo vs Dukascopy USDJPY mid gap
    per year."""
    lo, hi = ep_min(span[0]), ep_min(next_month(span[-1]))
    out = dict(spike={}, gap={}, files={})
    for sym, _k in OOS_CELLS:
        t = T648.load_tape(sym, "robo", FX_MIN_DIR)
        out["files"][sym] = str(t.meta["files"][0])
        out["spike"]["%s robo" % sym] = dict(tape="robo", res=release_spike(t, lo, hi))
        if sym == "USDJPY":
            d = T648.load_tape(sym, "duka", FX_MIN_DIR)
            out["spike"]["USDJPY duka"] = dict(tape="duka", res=release_spike(d, lo, hi))
            for y in range(int(span[0][:4]), int(span[-1][:4]) + 1):
                a, b = max(lo, ep_min("%d-01" % y)), min(hi, ep_min("%d-01" % (y + 1)))
                if b > a:
                    out["gap"][str(y)] = tape_gap(t, d, a, b)
            del d
        del t
    return out


def run_oos(d0: str, d1: str, write: bool, with_is: bool = True, tape: str = "duka") -> int:
    out_txt, out_json = oos_paths(tape)
    for s in (d0, d1):
        if not re.match(r"^\d{4}-\d{2}$", s):
            raise SystemExit("REFUSED: --oos takes YYYY-MM YYYY-MM, got %s" % s)
    d = load_definition()
    inp = oos_inputs(d0, d1)
    if inp["cut_start"] != d["inputs"]["span"][0]:
        raise SystemExit("REFUSED: the cut recomputed on the whole published tape starts at %s, the frozen one at %s" % (
            inp["cut_start"], d["inputs"]["span"][0]))
    if set(inp["span"]) & set(d["inputs"]["span"]):
        raise SystemExit("REFUSED: the --oos window overlaps the frozen in-sample span %s .. %s" % (d["inputs"]["span"][0], d["inputs"]["span"][-1]))
    print("OOS: span %s .. %s (%d months), halves at %s, clock offset 0 gap %s" % (
        inp["span"][0], inp["span"][-1], len(inp["span"]), inp["h2"][0], fmt(inp["clock"]["0"][0], "%.3f")), flush=True)
    fclock = None
    if tape == "robo":
        for sym, _k in OOS_CELLS:
            p = T648.min_path(sym, "robo", FX_MIN_DIR)
            if os.path.getsize(p) != d["inputs"]["fx"]["%s_robo" % sym]["size"]:
                raise SystemExit("REFUSED: %s changed after the definition was fixed" % p)
        fclock = follower_clock(inp["span"])
    oos = oos_analyse(inp["span"], inp["h2"][0], "OOS" if tape == "duka" else "ROBO", controls=True, tape=tape)
    isr = oos_analyse(d["inputs"]["span"], d["inputs"]["h2"][0], "IS", controls=False) if with_is else {}
    ref = {}
    if with_is and os.path.exists(RES_JSON):
        with open(RES_JSON, encoding="utf-8") as f:
            old = json.load(f)
        for key in isr:
            a, b = isr[key]["rows"]["span"], old["I"][key]["rows"]["span"]
            ref[key] = (a["b"], b["b"], a["t"], b["t"])
    txt = oos_render(oos, isr, inp, d, ref, F647.now_stamp(), tape=tape, fclock=fclock)
    print(txt)
    if write:
        with open(out_txt, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(clean(dict(inputs=inp, tape=tape, fclock=fclock, oos=oos, is_ref=isr, ref=ref,
                                 score=oos_score(oos) if tape == "duka" else robo_score(oos))), f, indent=1)
        print("written", out_txt, out_json)
    return 0


# --- self-test ---------------------------------------------------------------------------------------------------------------

def _synth(rng, n_days: int, start_utc_min: int, plant: float = 0.0, k: int = 5, stale_follow: bool = False, sd=(2.0, 1.0)):
    """A leader and a follower minute tape (rows as t648 FIELDS, server clock = UTC + 2 h, winter) over weekdays 00:00-22:00 UTC;
    the follower's k-bar return after a leader k-bar return gets `plant` x that return (bp per bp)."""
    mins = []
    d0 = start_utc_min // 1440
    for d in range(d0, d0 + n_days):
        if (d + 3) % 7 < 5:
            mins.append(d * 1440 + np.arange(0, 22 * 60))
    u = np.concatenate(mins)
    nL = rng.normal(0, sd[0], u.size)
    nF = rng.normal(0, sd[1], u.size)
    # leader bar return over the bar ending at boundary B is the sum of its minute returns; plant spreads it over the next bar
    bar = u // k
    lb = np.bincount(bar - bar[0], weights=nL)
    nxt = np.zeros(u.size)
    idx = bar - bar[0] - 1
    okk = idx >= 0
    nxt[okk] = plant * lb[idx[okk]] / k
    lpL = 7.6 + np.cumsum(nL) * 1e-4
    lpF = 4.7 + np.cumsum(nF + nxt) * 1e-4
    rows = []
    for lp, scale in ((lpL, 1000.0), (lpF, 1000.0)):
        m2 = np.rint(2 * np.exp(lp) * scale).astype(np.int64)
        sp = np.full(u.size, 10, dtype=np.int64)
        rows.append([u + 120, m2, m2, m2, m2, sp, np.ones(u.size, dtype=np.int64), sp, sp])
    if stale_follow:
        keep = (u + 1) % k != 0
        rows[1] = [r[keep] for r in rows[1]]
    return T648.Tape(rows=rows[0], sym="US500"), T648.Tape(rows=rows[1], sym="USDJPY")


def self_test() -> int:
    fails = []

    def ok(cond, msg):
        print(("  ok   " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)

    rng = np.random.default_rng(1)
    # 1. the US cash session in UTC, winter and summer; weekends refused
    w = ep_min("2016-01-12")
    s = ep_min("2016-07-12")
    ok(bool(us_cash_mask([w + 14 * 60 + 30])[0]) and not us_cash_mask([w + 14 * 60 + 29])[0] and not us_cash_mask([w + 21 * 60])[0],
       "cash session 14:30-21:00 UTC in January")
    ok(bool(us_cash_mask([s + 13 * 60 + 30])[0]) and not us_cash_mask([s + 20 * 60])[0], "cash session 13:30-20:00 UTC in July")
    ok(not us_cash_mask([ep_min("2016-01-16") + 15 * 60])[0], "Saturday is not a cash minute")
    # 2. the cut and the halves
    cov = [dict(month="m%02d" % i, days=20, cash_share=v, ticks=1, rows=1, off_share=0) for i, v in
           enumerate([0.95, 0.80, 0.95] + [0.92] * 12 + [0.85, 0.97])]
    sp = span_months(cov, run=12)
    ok(sp[0] == "m02" and sp[-1] == "m16" and len(sp) == 15, "the cut opens at the first run of 12 dense months and keeps the later thin month")
    h1, h2 = halves_of(sp)
    ok(len(h1) == 8 and len(h2) == 7 and h1 + h2 == sp, "halves split in time order, the earlier half gets the extra month")
    ok(span_months(cov[:5], run=12) == [], "no run of 12 -> empty span")
    # 3. month string helpers and the week grid
    ok(next_month("2019-12") == "2020-01" and next_month("2019-03") == "2019-04", "next_month rolls the year")
    ok(ep_min("2016-03") == ep_min("2016-03-01"), "ep_min of YYYY-MM is the first of the month")
    wf = week_floor_min(ep_min("2016-03-10") + 77)
    ok(wf == ep_min("2016-03-07") and (wf // 1440 + 3) % 7 == 0, "week_floor_min is the Monday 00:00 UTC")
    a, b = bar_range(ep_min("2016-03-01"), ep_min("2016-04-01"), 5)
    ok((b - a) % (10080 // 5) == 0 and a * 5 <= ep_min("2016-03-01") and b * 5 >= ep_min("2016-04-01"), "bar range covers whole weeks")
    # 4. minute series and observations by hand: the closing minute, the entry minute, a missing closing minute drops the bar
    u = ep_min("2016-01-12") + 600 + np.arange(0, 20)
    l2 = 2000 + 2 * np.arange(20)
    rows = [u + 120, l2 - 1, l2, l2, l2, np.full(20, 10), np.ones(20, dtype=np.int64), np.full(20, 8), np.full(20, 12)]
    tF = T648.Tape(rows=rows, sym="EURUSD")
    a, b = u[0] // 5, u[-1] // 5 + 3
    F = minute_series(tF, 5, a, b)
    B1 = (u[4] + 1) // 5 - a
    ok(F["c2"][B1] == l2[4] and F["cs"][B1] == 12 and F["e2"][B1] == l2[5] - 1 and F["es"][B1] == 8,
       "closing-minute mid / last spread and entry-minute first mid / first spread")
    ok(np.isclose(tF.utc[0], u[0]), "server minute -> UTC by t587 (winter + 2 h)")
    keep = np.arange(20) != 9
    tG = T648.Tape(rows=[r[keep] for r in rows], sym="EURUSD")
    G = minute_series(tG, 5, a, b)
    ok(np.isnan(G["c2"][(u[9] + 1) // 5 - a]) and np.isfinite(G["c2"][(u[14] + 1) // 5 - a]), "no closing-minute row -> the boundary is missing")
    Lx = dict(lp=F["lp"].copy(), b_lo=F["b_lo"], n=F["n"], k=5)
    o = observations(Lx, F)
    ok(o["x"].size == 2 and np.allclose(o["x"], o["f0"]), "observations need three consecutive boundaries (20 minutes -> 2)")
    j = 0
    Bj = o["B"][j] - a
    ok(np.isclose(o["y"][j], 1e4 * (np.log(F["c2"][Bj + 1]) - np.log(F["c2"][Bj]))) and o["gross2"][j] == F["c2"][Bj + 1] - F["e2"][Bj]
       and np.isclose(o["cost"][j], 0.5 * (8 + 12)), "y, gross from the entry first mid to the exit last mid, cost = (fs + ls) / 2")
    # 5. the rule arithmetic: gross pips = mid2 / 20, cost = points / 10, cross sign from the other half
    xs = np.array([1.0, 2, 3, 4, 5, 6, 7, 8, 9, -10, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100])   # half 0: 1..10, half 1: 10..100
    g2 = np.zeros(20)
    g2[[8, 9, 18, 19]] = (40.0, 40.0, -20.0, 60.0)
    oo = dict(x=xs, gross2=g2, cost=np.full(20, 10.0), p2=np.full(20, 200000.0))
    half = np.repeat([0, 1], 10)
    rt = rule_trades(oo, half, (0.1, -0.2), 1)
    ok(np.flatnonzero(rt["trade"]).tolist() == [8, 9, 18, 19], "rule trades above the per-half 80th percentile of |r_L| (8.2 and 82)")
    ok(np.allclose(rt["g_cross"][[8, 9, 18, 19]], [-2.0, 2.0, -1.0, 3.0]) and np.allclose(rt["g_prior"][[8, 9, 18, 19]], [2.0, -2.0, -1.0, 3.0])
       and np.allclose(rt["cost"][8], 1.0), "cross sign = sign of the OTHER half's b; prior sign fixed; gross in pips, cost in pips")
    rr = rule_row(rt, np.ones(20, dtype=bool), np.arange(20), "g_prior", 2.0, 1)
    ok(rr["n"] == 4 and rr.get("gross") is None, "fewer than 30 trades -> no rule statistic")
    # 6. OLS: cluster and bootstrap agree with lstsq; unit weights give the point estimate
    X = np.column_stack((np.ones(3000), rng.normal(size=3000), rng.normal(size=3000)))
    y = X @ np.array([0.1, 0.3, -0.2]) + rng.normal(size=3000)
    g = np.repeat(np.arange(300), 10)
    be, se = ols_cluster(X, y, g)
    ok(np.allclose(be, np.linalg.lstsq(X, y, rcond=None)[0]), "OLS = lstsq")
    bb = ols_boot(X, y, g, W=np.ones((1, 300)))
    ok(np.allclose(bb[0], be), "bootstrap with unit day weights = the point estimate")
    bb = ols_boot(X, y, g, B=600, seed=3)
    ok(abs(bb[:, 1].std() / se[1] - 1.0) < 0.2, "bootstrap sd of b ~ cluster se (%.3f vs %.3f)" % (bb[:, 1].std(), se[1]))
    bm = boot_mean(np.arange(10.0), np.arange(10), B=500, seed=1)
    ok(abs(bm.mean() - 4.5) < 0.3, "boot_mean centres on the mean")
    # 7. a planted world is found, a null world is not, the shifted leader kills the planted one, a stale follower is guarded
    d0 = ep_min("2016-01-04")
    tL, tF = _synth(np.random.default_rng(7), 120, d0, plant=0.08)
    a, b = bar_range(d0, d0 + 120 * 1440, 5)
    L = minute_series(tL, 5, a, b)
    F = minute_series(tF, 5, a, b)
    c = cell(L, F, d0 + 60 * 1440, 1, 1.0, 11, cash=True, controls=True)
    r = c["rows"]["span"]
    ok(r["t"] > 4 and abs(r["b"] - 0.08) < 0.03, "planted b 0.08 found: b %.4f t %.1f" % (r["b"], r["t"]))
    ok(c["ctrl"]["share_ge"] < 0.02 and abs(c["ctrl"]["mean_b"]) < 0.02, "shifted leader removes it (share %.3f, mean b %+.4f)" % (
        c["ctrl"]["share_ge"], c["ctrl"]["mean_b"]))
    ok(c["ctrl"]["plant"]["0.05"]["share_t2"] > 0.8 and c["ctrl"]["plant"]["0.0"]["share_t2"] < 0.3, "planted rho 0.05 detected, rho 0 not")
    ok(c["rule"]["g_cross"]["span"]["gross"] > 0, "the rule earns gross on the planted world (%.3f pips)" % c["rule"]["g_cross"]["span"]["gross"])
    tL0, tF0 = _synth(np.random.default_rng(8), 120, d0, plant=0.0)
    c0 = cell(minute_series(tL0, 5, a, b), minute_series(tF0, 5, a, b), d0 + 60 * 1440, 1, 1.0, 12, controls=False)
    ok(abs(c0["rows"]["span"]["t"]) < 3.0, "null world: |t| %.2f < 3" % abs(c0["rows"]["span"]["t"]))
    tL1, tF1 = _synth(np.random.default_rng(9), 30, d0, plant=0.0, stale_follow=True)
    c1 = cell(minute_series(tL1, 5, a, b), minute_series(tF1, 5, a, b), d0 + 15 * 1440, 1, 1.0, 13, controls=False)
    ok(c1["n_obs"] == 0, "a follower without closing-minute rows gives no observation")
    # 8. bar series of a leader and the clock check of the tape against UTC bars (a 1 h shift is seen)
    tb = np.array([ep_min("2016-01-12") * 60 + 3600 * h for h in range(30)], dtype=np.int64)
    bars = dict(time=tb, close=np.exp(7.6 + 1e-3 * np.arange(30)))
    Lb = bar_series(bars, tb[0] // 3600, tb[-1] // 3600 + 3)
    ok(np.isclose(Lb["lp"][1], 7.6) and np.isclose(Lb["lp"][30], 7.6 + 0.029), "bar close sits at the boundary of the hour's end")
    um = ep_min("2016-01-12") + np.arange(30 * 60)
    px = np.repeat(np.exp(7.6 + 1e-3 * np.arange(30)), 60)
    m2 = np.rint(px * 2000).astype(np.int64)
    tt = T648.Tape(rows=[um + 120, m2, m2, m2, m2, m2 * 0, m2 * 0 + 1, m2 * 0, m2 * 0], sym="US500")
    ck = clock_check_bars(tt, bars)
    ok(ck[0][0] < 1e-3 and ck[1][0] > 1.0 and ck[-1][0] > 1.0, "clock check: offset 0 matches, +-1 h do not")
    tt2 = T648.Tape(rows=[um + 180, m2, m2, m2, m2, m2 * 0, m2 * 0 + 1, m2 * 0, m2 * 0], sym="US500")
    ck2 = clock_check_bars(tt2, bars)
    ok(ck2[-1][0] < 1e-3 and ck2[0][0] > 1.0, "a tape one hour off is seen at offset -1")
    # 9. scoring on a stub, both ways
    def stub(b, t, gross, net, tn):
        rr = dict(n=100, b=b, t=t)
        ru = {k_: dict(n=100, gross=gross, in_robo=gross / 1.0, net=net, t_net=tn) for k_ in ("span", "H1", "H2")}
        return dict(rows={"span": rr}, rule={"g_cross": ru, "g_prior": ru})
    st = dict(I={"USDJPY|5": stub(0.01, 3.0, 0.1, -0.5, -3), "USDJPY|60": stub(0.01, 1.0, 0.1, -0.5, -3)},
              O={"USDCAD": stub(-0.02, -2.5, 0.2, -0.3, -2)}, IH={})
    s1 = score(st)
    ok(s1["L1"]["hit"] and not s1["L2"]["hit"] and s1["L3"]["hit"] and s1["L4"]["hit"] and s1["L5"]["hit"], "scoring: L1 L3 L4 L5 hit, L2 miss")
    st["O"]["USDCAD"] = stub(0.02, 2.5, 1.5, 0.4, 2.5)
    s2 = score(st)
    ok(not s2["L3"]["hit"] and not s2["L4"]["hit"] and not s2["L5"]["hit"], "scoring: a wrong sign, a gross above one Robo spread, a net on both halves")
    # 9b. the --oos mode: month list, refusals, the session mask, the plain slope
    fl = [("%s-01" % m, "", "p") for m in ("2019-10", "2019-11", "2019-12", "2020-02")]
    ok(oos_months(fl, "2019-10", "2019-12") == ["2019-10", "2019-11", "2019-12"], "--oos month list D0..D1 inclusive")
    for d0_, d1_ in (("2019-11", "2020-02"), ("2019-12", "2019-10")):
        try:
            oos_months(fl, d0_, d1_)
            ok(False, "--oos refuses a gap or an empty window (%s .. %s)" % (d0_, d1_))
        except SystemExit:
            ok(True, "--oos refuses a gap or an empty window (%s .. %s)" % (d0_, d1_))
    d_ = ep_min("2016-01-12")
    os_ = dict(B=np.array([d_ + 23 * 60 + 1, d_ + 6 * 60 + 59 + 1, d_ + 7 * 60 + 1, d_ + 21 * 60 + 1]), k=1)
    ok(sess_mask(os_, 22, 7).tolist() == [True, True, False, False] and sess_mask(os_, 7, 13).tolist() == [False, False, True, False]
       and sess_mask(os_, 20, 22).tolist() == [False, False, False, True], "UTC session mask of the closing minute, wrapping midnight")
    xp = rng.normal(size=4000)
    op = dict(x=xp, y=0.05 * xp + rng.normal(size=4000), f0=rng.normal(size=4000), B=np.arange(4000) * 288 // 40 + 10 ** 6, k=5)
    rp = reg_plain(op, np.ones(4000, dtype=bool), 3)
    ok(np.isclose(rp["b"], np.polyfit(xp, op["y"], 1)[0]) and rp["t"] > 2, "plain slope (no own lag) = OLS of y on x alone")
    # 9c. --follower-tape: the paths, the refusal, the release-spike clock check and the relative tape gap
    ok(oos_paths("robo") == (ROBO_TXT, ROBO_JSON) and oos_paths("duka") == (OOS_TXT, OOS_JSON), "--follower-tape robo / duka report paths")
    try:
        oos_paths("alfa")
        ok(False, "--follower-tape refuses an unknown tape")
    except SystemExit:
        ok(True, "--follower-tape refuses an unknown tape")
    days = [ep_min("2016-07-%02d" % dd) for dd in (11, 12, 13)] + [ep_min("2016-01-%02d" % dd) for dd in (11, 12, 13)]
    um = np.concatenate([d_ + np.arange(600, 960) for d_ in days])
    lp = 4.7 + np.cumsum(rng.normal(0, 1e-5, um.size))
    jump = (((um % 1440) == 12 * 60 + 30) & (um >= ep_min("2016-07-01"))) | (((um % 1440) == 13 * 60 + 30) & (um < ep_min("2016-02-01")))
    lp = lp + np.cumsum(np.where(jump, 2e-3, 0.0))
    m2 = np.rint(2 * np.exp(lp) * 1000).astype(np.int64)
    one = np.ones(um.size, dtype=np.int64)
    srv = np.where(um >= ep_min("2016-07-01"), um + 180, um + 120)                 # EEST + 3 h in July, EET + 2 h in January
    tr = T648.Tape(rows=[srv, m2, m2, m2, m2, one * 10, one, one * 10, one * 10], sym="USDJPY")
    rs = release_spike(tr, ep_min("2016-01-01"), ep_min("2017-01-01"))
    ok(rs["EDT"]["peak"] == "12:30" and rs["EST"]["peak"] == "13:30", "release spike: EDT 12:30, EST 13:30 UTC (%s, %s)" % (
        rs["EDT"]["peak"], rs["EST"]["peak"]))
    tr2 = T648.Tape(rows=[srv + 60, m2, m2, m2, m2, one * 10, one, one * 10, one * 10], sym="USDJPY")
    g_ = tape_gap(tr2, tr, ep_min("2016-01-01"), ep_min("2017-01-01"))
    ok(g_["1"][0] < 1e-9 and g_["0"][0] > g_["1"][0], "tape gap: a tape one hour late is matched at offset +1, not 0")
    # 10. the definition is ASCII outside the Cyrillic words and the stamp refuses a changed text
    bad = [ch for ch in DEFINITION if ord(ch) > 127]
    ok(not bad, "definition text is ASCII")
    ok(len(def_sha()) == 40, "definition sha1")
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--fix-definition", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--followers", nargs="*")
    ap.add_argument("--oos", nargs=2, metavar=("D0", "D1"), help="out-of-sample months YYYY-MM YYYY-MM, same hashed definition")
    ap.add_argument("--no-is", action="store_true", help="with --oos: skip the in-sample reference rows")
    ap.add_argument("--follower-tape", default="duka", help="with --oos: duka (Dukascopy minute rows) or robo (the Robo tapes)")
    a = ap.parse_args()
    if a.oos:
        return run_oos(a.oos[0], a.oos[1], not a.no_write, with_is=not a.no_is, tape=a.follower_tape)
    if a.self_test:
        return self_test()
    if a.prepare:
        return run_prepare()
    if a.coverage:
        return run_coverage()
    if a.fix_definition:
        return write_definition()
    if a.mini:
        return run_mini()
    if a.report:
        return run_report(not a.no_write, a.followers)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
