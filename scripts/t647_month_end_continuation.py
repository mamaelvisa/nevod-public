# -*- coding: utf-8 -*-
"""T-647 MONTH-END USD CONTINUATION, OUT OF SAMPLE: on the last London business day of the month, does the USD continue its own
month-to-date move in the London 08-16 window, and does one trade a month in that direction pay one Robo spread? ZERO engine.

ORIGIN. The T-643 independent reader (docs/reports/T643_reader_recount.txt, check 4c) found, on the data T-643 asked a DIFFERENT
question of, that the pair's own month USD move predicts the last-day 08-16 move: +3.58 bp per 1 pct, t +3.38 pooled 2011-2022, as the
second regressor next to the equity signal. A pattern found while looking at something else is a hypothesis (CLAUDE.md ranking rule);
this instrument fixes its definition (DEFINITION below, stamped by `date` into logs/t647/definition.json and into the report BEFORE any
out-of-sample number) and asks it on data the finder did not see: Dukascopy FX ticks 2008-01..2011-09. The in-sample 2011-10..2022-04 is
recomputed (and the reader's +3.58 / t +3.38 reproduced with the reader's own definitions as a check of this code), the Robo half
2022-06..2026-06 is computed alone. The halves are NEVER pooled with each other.

DATA. Tick files only (no bars): Dukascopy covering merges in D:/Nevod_tick_cache_duka_hist (SOURCES below; stored on the broker
SERVER clock EET/EEST by the European rule - measured here per span in section 1, not assumed), the Robo tapes in D:/Nevod_tick_cache.
From 2011-08-01 the sources are exactly the reader's (logs/t643_reader/fx_points.py). A point = the mid of the last tick strictly
before target + 60 s ('the last mid of minute hh:00', as the t584 minute grid that t643 reads), refused if that tick is older than 90
minutes (the t584 session gap). Ticks with a non-positive quote are dropped (t584.quote_ok). One process, one core.
The equity signal of the two-regressor check is t643's (load_equity, Equity.signal), imported unchanged.

    python -X utf8 scripts/t647_month_end_continuation.py --self-test
    python -X utf8 scripts/t647_month_end_continuation.py --fix-definition   # once, before any out-of-sample number
    python -X utf8 scripts/t647_month_end_continuation.py --mini             # judged mini-run: EURUSD 2008-01..2008-07 from the ticks
    python -X utf8 scripts/t647_month_end_continuation.py --prepare          # points of all pairs from the ticks (resumable)
    python -X utf8 scripts/t647_month_end_continuation.py --report [--no-write]

table:ok - no lever and no baseline arm: the rows are regressions of a market move on a pre-registered regressor; every row carries n
  months (= trades of the one-trade rule); the gross is decomposed into bp, pips and spreads and the cost is printed separately.
rank:ok - nothing is selected or ranked: every pair and half is printed; the regressor, window and rule were fixed before the run.
leg:ok - the unit is the pair: every verdict is per pair and half first; the pooled number is a reference, as the leg rule says.
money:ok - no account and no money rule: the one-trade rule is a gross per trade in spreads, not a ledger.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t643_month_end_flow as F  # noqa: E402  (imported, never edited)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T647_month_end_continuation.txt")
WORK = os.path.join(ROOT, "logs", "t647")
PTS = os.path.join(WORK, "points")
DEF_JSON = os.path.join(WORK, "definition.json")
RES_JSON = os.path.join(WORK, "result.json")
H = r"<DATA>\tick_cache_duka_hist"
R = r"<DATA>\tick_cache"

DEFINITION = """\
DEFINITION (T-647; fixed before any out-of-sample number; not to be changed after):
  Day T = the LAST LONDON BUSINESS DAY of the month (weekday, not an England-and-Wales bank holiday).
  A = the last London business day of the previous month; B = the London business day before T.
  Close of a day d = the mid at 21:00 UTC of d (the last mid of minute 21:00 UTC, from ticks, the t643 equity cut hour).
  REGRESSOR m = the USD month-to-date move, bp, USD-up positive: s x (close(B) / close(A) - 1) x 1e4, s = -1 for EURUSD GBPUSD
    NZDUSD, +1 for USDJPY USDCAD USDCHF. Both closes and the window below come from the SAME tape; a month whose A is not on that
    tape is dropped (2008-01 on Dukascopy, 2022-06 on Robo).
  DEPENDENT y = the USD move on T from 08:00 to 16:00 LONDON (mid to mid), bp (and pips), USD-up positive.
  SLOPE beta = OLS of y (bp) on m in percent (bp per 1 pct of month-to-date move); continuation = beta > 0.
  RULE = one trade per month: at 08:00 London on T buy USD if m > 0, sell USD if m < 0; exit 16:00 London. gross = sign(m) x y.
    net = gross / spread - 1 in spreads of the Robo book (docs/reports/T215_tape_spreads.json median; USDCHF = the median hourly mean
    spread of its own Robo tape, as t643.book_spreads takes it). Pays = net > 0 at t_g >= 2 (t of the gross; t of the net printed too).
  t = estimate / sd of a MONTH-BLOCK bootstrap (all pairs of a month resampled together, B = 2000). Pooled = all pair-months, y in bp.
  PAIRS: EURUSD USDJPY USDCAD USDCHF NZDUSD (+ GBPUSD on Robo only).
  HALVES, reported separately, never pooled: OOS T in 2008-01..2011-09 (Dukascopy ticks); IS T in 2011-10..2022-04 (Dukascopy ticks);
    ROBO T in 2022-06..2026-06 (Robo tapes).
  CONTROLS: (a) the MID-MONTH day D = the first London business day on or after the 15th, with its own m (A..the business day before
    D) and its own 08-16 move; (a2) placebo rank: 500 draws of one random London business day per month (excluding the first 3 and the
    last 3 business days), the same day for all pairs, each with its own month-to-date m; (b) planted: s bp added in the sign(m)
    direction (constant) or s bp per 1 sd of m (slope) on the placebo draws, detection of t >= 2.
  CHECK OF THE CODE (not a test of the hypothesis): the reader's +3.58 bp per 1 pct, t +3.38 (two regressors: t643's equity signal x and
    the own month move from 20:00 London of the previous month's last WEEKDAY to 20:00 London of the weekday before T, 2011-10..2022-05
    minus 2014-12 and 2022-05) is recomputed with the reader's definitions.
  PREDICTIONS (T-647 predict_1103, written before): M1 p=0.40 OOS pooled same sign as 2011-2022 at t > 2; M2 p=0.35 ROBO alone same
    sign at t > 2; M3 p=0.80 in neither OOS nor ROBO does the rule pay one Robo spread at t >= 2 on any pair; M4 p=0.85 nothing here
    becomes a grid lever.
"""

PAIRS_HIST = F.PAIRS_HIST
PAIRS_ALL = F.PAIRS_ALL
USD_SIGN = F.USD_SIGN
HALVES = (("OOS", "2008-01-01", "2011-10-01"), ("IS", "2011-10-01", "2022-05-01"), ("ROBO", "2022-06-01", "2026-07-01"))
ROBO_FROM = dt.date(2022, 6, 1)
# (path, lo, hi) in the stored (server) clock; from 2011-08-01 exactly the reader's sources
SOURCES = {
    "EURUSD": [(H + r"\EURUSD_2008-01-01_2010-04-01_a5af81eaa07b62f4.parquet", "2008-01-01", "2010-04-01"),
               (H + r"\EURUSD_2010-04-01_2010-05-01_1b0b71cd9d1a577f.parquet", "2010-04-01", "2010-05-01"),
               (H + r"\EURUSD_2010-05-01_2015-03-01_53ac58dc92325730.parquet", "2010-05-01", "2014-06-01"),
               (H + r"\EURUSD_2014-03-01_2022-06-01_f815f807e84de421.parquet", "2014-06-01", "2022-06-01"),
               (R + r"\EURUSD_2022-06-01_2026-07-28_525658ac9e53cf12.parquet", "2022-06-01", "2026-07-16")],
    "USDJPY": [(H + r"\USDJPY_2008-01-01_2009-06-01_c37425bd6c3f94ff.parquet", "2008-01-01", "2009-06-01"),
               (H + r"\USDJPY_2009-06-01_2009-07-01_f383f18b80268d67.parquet", "2009-06-01", "2009-07-01"),
               (H + r"\USDJPY_2009-07-01_2016-02-01_0701c36134e08191.parquet", "2009-07-01", "2015-06-01"),
               (H + r"\USDJPY_2015-01-01_2022-06-01_83fc088f39c39913.parquet", "2015-06-01", "2022-06-01"),
               (R + r"\USDJPY_2022-06-01_2026-07-28_c59a3e9d507ff38a.parquet", "2022-06-01", "2026-07-16")],
    "USDCAD": [(H + r"\USDCAD_2008-01-01_2015-03-01_949ef1040ca7df3b.parquet", "2008-01-01", "2011-08-01"),
               (H + r"\USDCAD_2011-01-01_2018-06-01_d7c7caa29799e71a.parquet", "2011-08-01", "2018-01-01"),
               (H + r"\USDCAD_2014-03-01_2022-06-01_012fd2571a025fff.parquet", "2018-01-01", "2022-06-01"),
               (R + r"\USDCAD_2022-06-01_2026-07-28_25ae7348aae80df5.parquet", "2022-06-01", "2026-07-16")],
    "USDCHF": [(H + r"\USDCHF_2008-01-01_2015-03-01_dba5d8afee007f41.parquet", "2008-01-01", "2011-08-01"),
               (H + r"\USDCHF_2011-01-01_2018-06-01_f3e2542bb4ccaffe.parquet", "2011-08-01", "2018-01-01"),
               (H + r"\USDCHF_2015-01-01_2022-06-01_03aea321b14ee3e4.parquet", "2018-01-01", "2022-06-01"),
               (R + r"\USDCHF_2022-06-01_2026-07-28_81205cd7ecde9820.parquet", "2022-06-01", "2026-07-16")],
    "NZDUSD": [(H + r"\NZDUSD_2008-01-01_2015-03-01_196901ae0f93ef47.parquet", "2008-01-01", "2011-08-01"),
               (H + r"\NZDUSD_2011-01-01_2018-06-01_99a9da5b5f6a477a.parquet", "2011-08-01", "2018-01-01"),
               (H + r"\NZDUSD_2014-03-01_2022-06-01_772782236e49514d.parquet", "2018-01-01", "2022-06-01"),
               (R + r"\NZDUSD_2022-06-01_2026-07-15_d7eafe1c459f438a.parquet", "2022-06-01", "2026-07-16")],
    "GBPUSD": [(R + r"\GBPUSD_2022-06-01_2026-07-28_6893fa4a3f6d5c8b.parquet", "2022-06-01", "2026-07-16")],
}
# the seam at 2011-08-01 where the OOS file and the reader's file are different merges: both read over 2011-01..2011-08
SEAM = {"USDCAD": SOURCES["USDCAD"][1][0], "USDCHF": SOURCES["USDCHF"][1][0], "NZDUSD": SOURCES["NZDUSD"][1][0]}
TAGS = ("L00", "L08", "L16", "L20", "U21")       # London 00, 08, 16, 20 and 21:00 UTC
STALE_NS = 90 * 60 * 10 ** 9
BOOT = 2000
PLACEBO_DRAWS = 500
PLANT_DRAWS = 200
PLANT_BOOT = 400
PLANT_LEVELS = (0.0, 1.0, 2.0, 4.0, 8.0, 16.0)
PAIR_PLANT_LEVELS = (0.0, 4.0, 8.0, 16.0, 32.0)
SEED = 6470
NS = 10 ** 9


def def_sha() -> str:
    return hashlib.sha1(DEFINITION.encode("utf-8")).hexdigest()


def now_stamp() -> str:
    try:
        s = subprocess.run(["date", "+%Y-%m-%d %H:%M"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        s = ""
    return s or time.strftime("%Y-%m-%d %H:%M (python clock)")


# --- London business-day calendar (England and Wales) ----------------------------------------------------------

def easter(y: int) -> dt.date:
    a = y % 19; b = y // 100; c = y % 100; d = b // 4; e = b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30; i = c // 4; k = c % 4; l_ = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l_) // 451
    return dt.date(y, (h + l_ - 7 * m + 114) // 31, ((h + l_ - 7 * m + 114) % 31) + 1)


def _sub(d: dt.date, taken: set) -> dt.date:
    while d.weekday() >= 5 or d in taken:
        d += dt.timedelta(days=1)
    return d


def uk_holidays(y: int) -> set:
    """England-and-Wales bank holidays with substitute days and the one-off ones 2008-2026."""
    out = set()
    out.add(_sub(dt.date(y, 1, 1), set()))
    e = easter(y)
    out |= {e - dt.timedelta(days=2), e + dt.timedelta(days=1)}
    may1 = dt.date(y, 5, 1)
    early = may1 + dt.timedelta(days=(7 - may1.weekday()) % 7)
    out.add(dt.date(2020, 5, 8) if y == 2020 else early)
    lm = dt.date(y, 5, 31); lm -= dt.timedelta(days=lm.weekday())
    out.add({2012: dt.date(2012, 6, 4), 2022: dt.date(2022, 6, 2)}.get(y, lm))
    la = dt.date(y, 8, 31); la -= dt.timedelta(days=la.weekday())
    out.add(la)
    c1 = _sub(dt.date(y, 12, 25), set())
    out.add(c1)
    out.add(_sub(dt.date(y, 12, 26), {c1}))
    out |= {x for x in (dt.date(2011, 4, 29), dt.date(2012, 6, 5), dt.date(2022, 6, 3), dt.date(2022, 9, 19), dt.date(2023, 5, 8))
            if x.year == y}
    return out


_HOL: dict = {}


def is_bd(d: dt.date) -> bool:
    if d.year not in _HOL:
        _HOL[d.year] = uk_holidays(d.year)
    return d.weekday() < 5 and d not in _HOL[d.year]


def last_bd(y: int, m: int) -> dt.date:
    d = dt.date(y, m, calendar.monthrange(y, m)[1])
    while not is_bd(d):
        d -= dt.timedelta(days=1)
    return d


def prev_bd(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while not is_bd(d):
        d -= dt.timedelta(days=1)
    return d


def month_bds(y: int, m: int) -> list:
    return [dt.date(y, m, k) for k in range(1, calendar.monthrange(y, m)[1] + 1) if is_bd(dt.date(y, m, k))]


def mid_month_day(y: int, m: int) -> dt.date:
    d = dt.date(y, m, 15)
    while not is_bd(d):
        d += dt.timedelta(days=1)
    return d


def prev_month(y: int, m: int) -> tuple:
    return (y, m - 1) if m > 1 else (y - 1, 12)


def half_of(d: dt.date):
    s = d.isoformat()
    for name, a, b in HALVES:
        if a <= s < b:
            return name
    return None


def months(lo: dt.date, hi: dt.date):
    y, m = lo.year, lo.month
    while (y, m) < (hi.year, hi.month):
        yield y, m
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)


# --- point targets and tick extraction ---------------------------------------------------------------------------

def target_server(d: dt.date, tag: str) -> int:
    """Server epoch SECONDS of the target: London hour (t643.london_to_server) or 21:00 UTC (t643.utc_to_server)."""
    if tag == "U21":
        return F.utc_to_server(calendar.timegm((d.year, d.month, d.day, 21, 0, 0)))
    return F.london_to_server(d, int(tag[1:]))


def targets(lo: dt.date, hi: dt.date):
    days, tags, q = [], [], []
    d = lo
    while d < hi:
        if d.weekday() < 5:
            for k, tg in enumerate(TAGS):
                days.append(d.toordinal()); tags.append(k); q.append(target_server(d, tg) * NS)
        d += dt.timedelta(days=1)
    return np.array(days, dtype=np.int64), np.array(tags, dtype=np.int64), np.array(q, dtype=np.int64)


class Acc:
    """Accumulates, over tick chunks in time order: the point at each target (last tick strictly before target + 60 s), the last tick
    of every server date, the mean spread per (rollover night, server hour 20..01) and the minute mids on first Fridays 11-19 server."""

    def __init__(self, q: np.ndarray):
        self.q = q
        self.m = np.full(q.size, np.nan); self.t = np.zeros(q.size, dtype=np.int64); self.s = np.full(q.size, np.nan)
        self.day_last = {}
        self.roll = {}
        self.nfp = {}
        self.rows = 0

    def add(self, tn: np.ndarray, bid: np.ndarray, ask: np.ndarray):
        if tn.size == 0:
            return
        self.rows += tn.size
        mid = 0.5 * (bid + ask)
        spr = ask - bid
        i = np.searchsorted(tn, self.q + 60 * NS, side="left") - 1
        ok = i >= 0
        ii = np.maximum(i, 0)
        ok &= tn[ii] > self.t
        self.m[ok] = mid[ii[ok]]; self.t[ok] = tn[ii[ok]]; self.s[ok] = spr[ii[ok]]
        dd = tn // (86400 * NS)
        ends = np.append(np.flatnonzero(np.diff(dd)), dd.size - 1)
        for e in ends:
            k = int(dd[e])
            self.day_last[k] = max(self.day_last.get(k, 0), int(tn[e]))
        hr = (tn // (3600 * NS)) % 24
        sel = (hr >= 20) | (hr <= 1)
        if sel.any():
            key = (tn[sel] - 20 * 3600 * NS) // (86400 * NS)
            code = key * 24 + hr[sel]
            u, inv = np.unique(code, return_inverse=True)
            sm = np.bincount(inv, weights=spr[sel]); ct = np.bincount(inv)
            for c, a, b in zip(u.tolist(), sm.tolist(), ct.tolist()):
                o = self.roll.get(c, (0.0, 0))
                self.roll[c] = (o[0] + a, o[1] + b)
        d0 = dt.date(1970, 1, 1) + dt.timedelta(days=int(dd[0])); d1 = dt.date(1970, 1, 1) + dt.timedelta(days=int(dd[-1]))
        x = d0
        while x <= d1:
            if x.weekday() == 4 and x.day <= 7:
                a = (x - dt.date(1970, 1, 1)).days * 86400 * NS + 11 * 3600 * NS
                s_ = (tn >= a) & (tn < a + 8 * 3600 * NS)
                if s_.any():
                    mi = (tn[s_] - a) // (60 * NS)
                    lst = np.append(np.flatnonzero(np.diff(mi)), mi.size - 1)
                    dct = self.nfp.setdefault(x.toordinal(), {})
                    for mm, vv in zip(mi[lst].tolist(), mid[s_][lst].tolist()):
                        dct[mm] = vv
            x += dt.timedelta(days=1)

    def points(self):
        ok = np.isfinite(self.m) & (self.t > 0) & ((self.q + 60 * NS - self.t) <= STALE_NS)
        m = np.where(ok, self.m, np.nan)
        return m, np.where(ok, self.s, np.nan)


def read_ticks(path: str, lo: str, hi: str, acc: Acc) -> int:
    """Feed the ticks of one file cropped to [lo, hi) (stored clock) into acc; row groups outside the crop are skipped by their
    statistics. Returns the number of dropped non-positive quotes."""
    import pyarrow.parquet as pq
    import t584_step_scale_audit as T
    lo_ns = int(np.datetime64(lo + "T00:00:00", "ns").astype("int64"))
    hi_ns = int(np.datetime64(hi + "T00:00:00", "ns").astype("int64"))
    f = pq.ParquetFile(path)
    bad = 0
    names = f.schema_arrow.names
    ti = names.index("time")
    for g in range(f.metadata.num_row_groups):
        st = f.metadata.row_group(g).column(ti).statistics
        if st is not None and st.has_min_max:
            mn = int(np.datetime64(st.min, "ns").astype("int64")); mx = int(np.datetime64(st.max, "ns").astype("int64"))
            if mx < lo_ns or mn >= hi_ns:
                continue
        t = f.read_row_group(g, columns=["time", "bid", "ask"])
        tn = t.column("time").to_numpy().astype("datetime64[ns]").astype("int64")
        if tn.size == 0 or tn[-1] < lo_ns or tn[0] >= hi_ns:
            continue
        bid = t.column("bid").to_numpy(); ask = t.column("ask").to_numpy()
        k = (tn >= lo_ns) & (tn < hi_ns)
        ok = T.quote_ok(bid, ask)
        bad += int((k & ~ok).sum())
        k &= ok
        tn, bid, ask = tn[k], bid[k], ask[k]
        if tn.size > 1 and np.any(np.diff(tn) < 0):
            o = np.argsort(tn, kind="stable"); tn, bid, ask = tn[o], bid[o], ask[o]
        acc.add(tn, bid, ask)
    return bad


def pts_path(sym: str) -> str:
    return os.path.join(PTS, "%s.npz" % sym)


def build_points(sym: str, sources=None, lo=dt.date(2008, 1, 1), hi=dt.date(2026, 7, 16), seam=True, out=None) -> str:
    out = out or pts_path(sym)
    t0 = time.time()
    days, tags, q = targets(lo, hi)
    acc = Acc(q)
    bad = 0
    spans = []
    for path, a, b in (sources or SOURCES[sym]):
        if b <= lo.isoformat() or a >= hi.isoformat():
            continue
        r0 = acc.rows
        bad += read_ticks(path, max(a, lo.isoformat()), min(b, hi.isoformat()), acc)
        spans.append("%s [%s, %s) %d ticks" % (os.path.basename(path), a, b, acc.rows - r0))
    m, s = acc.points()
    extra = {}
    if seam and sym in SEAM and lo <= dt.date(2011, 1, 1):
        sd, stg, sq = targets(dt.date(2011, 1, 1), dt.date(2011, 8, 1))
        sacc = Acc(sq)
        read_ticks(SEAM[sym], "2011-01-01", "2011-08-01", sacc)
        sm, _ss = sacc.points()
        extra = dict(seam_day=sd, seam_tag=stg, seam_m=sm)
    dl = np.array(sorted(acc.day_last.items()), dtype=np.int64).reshape(-1, 2)
    rl = np.array([(c, v[0], v[1]) for c, v in sorted(acc.roll.items())], dtype=float).reshape(-1, 3)
    nf = np.array([(d_, mm, vv) for d_, dct in sorted(acc.nfp.items()) for mm, vv in sorted(dct.items())], dtype=float).reshape(-1, 3)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out[:-4] + ".tmp.npz"
    np.savez(tmp, day=days, tag=tags, q=q, m=m, s=s, day_last=dl, roll=rl, nfp=nf, spans=np.array(spans), bad=np.array([bad]),
             rows=np.array([acc.rows]), **extra)
    os.replace(tmp, out)
    return "%d ticks, %d of %d points, %d bad quotes, %.0f s" % (acc.rows, int(np.isfinite(m).sum()), m.size, bad, time.time() - t0)


class Pts:
    def __init__(self, path: str):
        z = np.load(path)
        self.z = z
        self.v = {}
        self.sp = {}
        for d_, tg, mm, ss in zip(z["day"].tolist(), z["tag"].tolist(), z["m"].tolist(), z["s"].tolist()):
            if np.isfinite(mm):
                self.v[(d_, tg)] = mm
                self.sp[(d_, tg)] = ss

    def get(self, d: dt.date, tag: str) -> float:
        return self.v.get((d.toordinal(), TAGS.index(tag)), np.nan)


# --- observations --------------------------------------------------------------------------------------------------

def tape_of(d: dt.date) -> str:
    return "robo" if d >= ROBO_FROM else "duka"


def day_triples(kind: str, lo: dt.date, hi: dt.date, cal: str = "bd") -> list:
    """(T, A, B) per observation: kind 'me' = last London business day, 'mm' = mid-month day, 'pl' = every business day of the month
    except the first 3 and the last 3. cal 'wd' (SENSITIVITY only, month-ends): the last WEEKDAY calendar of t643 and the reader."""
    out = []
    for y, m in months(lo, hi):
        if cal == "wd" and kind == "me":
            T = F.last_weekday(y, m)
            if lo <= T < hi:
                out.append((T, F.last_weekday(*prev_month(y, m)), F.prev_weekday(T)))
            continue
        A = last_bd(*prev_month(y, m))
        if kind == "me":
            Ts = [last_bd(y, m)]
        elif kind == "mm":
            Ts = [mid_month_day(y, m)]
        else:
            Ts = month_bds(y, m)[3:-3]
        for T in Ts:
            if lo <= T < hi:
                out.append((T, A, prev_bd(T)))
    return out


def build_obs(pts: dict, kind: str, spreads: dict, eq=None, cal: str = "bd", close: str = "U21") -> dict:
    cols = {k: [] for k in ("pair", "ord", "mon", "half", "m", "y", "yp", "m0", "x")}
    drops = {}
    trip = day_triples(kind, dt.date(2008, 1, 1), dt.date(2026, 7, 1), cal)
    sig_cache = {}
    for pi, sym in enumerate(PAIRS_ALL):
        p = pts.get(sym)
        if p is None:
            continue
        sg = USD_SIGN[sym]
        pip = F.pip_of(sym)
        for T, A, B in trip:
            h = half_of(T)
            if h is None or (h != "ROBO" and sym not in PAIRS_HIST):
                continue
            if tape_of(A) != tape_of(T):
                drops[(sym, h, "start close off the tape")] = drops.get((sym, h, "start close off the tape"), 0) + 1
                continue
            ca, cb = p.get(A, close), p.get(B, close)
            p8, p16 = p.get(T, "L08"), p.get(T, "L16")
            if not (np.isfinite(ca) and np.isfinite(cb)):
                drops[(sym, h, "no close")] = drops.get((sym, h, "no close"), 0) + 1
                continue
            if not (np.isfinite(p8) and np.isfinite(p16)):
                drops[(sym, h, "no window")] = drops.get((sym, h, "no window"), 0) + 1
                continue
            x = np.nan
            if eq is not None and T >= dt.date(2011, 10, 1):
                key = (sym, A, B)
                if key not in sig_cache:
                    sig_cache[key] = eq.signal(sym, A, B, T >= ROBO_FROM)
                x = sig_cache[key]
            cols["pair"].append(pi); cols["ord"].append(T.toordinal()); cols["mon"].append(T.year * 12 + T.month - 1)
            cols["half"].append(h)
            cols["m"].append(sg * (cb / ca - 1.0) * 1e4)
            cols["y"].append(sg * (p16 / p8 - 1.0) * 1e4)
            cols["yp"].append(sg * (p16 - p8) / pip)
            cols["m0"].append(p8)
            cols["x"].append(x)
    out = {k: np.array(v, dtype=float) for k, v in cols.items() if k != "half"}
    out["pair"] = out["pair"].astype(int); out["ord"] = out["ord"].astype(int); out["mon"] = out["mon"].astype(int)
    out["half"] = np.array(cols["half"], dtype=object)
    out["spread"] = np.array([spreads.get(PAIRS_ALL[i], np.nan) for i in out["pair"]], dtype=float)
    out["drops"] = drops
    return out


def reader_obs(pts: dict, eq) -> dict:
    """The reader's own definitions (logs/t643_reader/lib.py obs + two_reg): last WEEKDAY, own month move 20:00 London a -> b,
    2011-10..2022-05 minus 2014-12-01..2015-01-20 and 2022-05, window 08-16 and 00-16 both present, the equity signal x present."""
    cols = {k: [] for k in ("mon", "x", "f", "y", "pair")}
    for pi, sym in enumerate(PAIRS_HIST):
        p = pts.get(sym)
        if p is None:
            continue
        sg = USD_SIGN[sym]
        for y_, m_ in months(dt.date(2011, 10, 1), dt.date(2022, 6, 1)):
            T = F.last_weekday(y_, m_)
            if dt.date(2014, 12, 1) <= T < dt.date(2015, 1, 20) or dt.date(2022, 5, 1) <= T:
                continue
            a = F.last_weekday(*prev_month(y_, m_)); b = F.prev_weekday(T)
            x = eq.signal(sym, a, b, False)
            p0, p8, p16 = p.get(T, "L00"), p.get(T, "L08"), p.get(T, "L16")
            fa, fb = p.get(a, "L20"), p.get(b, "L20")
            if not (np.isfinite(x) and np.isfinite(p0) and np.isfinite(p8) and np.isfinite(p16) and np.isfinite(fa) and np.isfinite(fb)):
                continue
            cols["mon"].append(T.year * 12 + T.month - 1); cols["x"].append(x); cols["pair"].append(pi)
            cols["f"].append(sg * (fb / fa - 1) * 1e4); cols["y"].append(sg * (p16 / p8 - 1) * 1e4)
    return {k: np.array(v, dtype=float) for k, v in cols.items()}


# --- statistics ----------------------------------------------------------------------------------------------------

def sel(obs: dict, half=None, pair=None, mask=None) -> np.ndarray:
    k = np.ones(obs["m"].size, dtype=bool) if mask is None else mask.copy()
    if half is not None:
        k &= obs["half"] == half
    if pair is not None:
        k &= obs["pair"] == PAIRS_ALL.index(pair)
    return k


def row_stats(obs: dict, k: np.ndarray, B: int = BOOT, seed: int = SEED, pooled: bool = False, W=None) -> dict:
    """beta (bp per 1 pct of m), gross in bp, agreement sign(y) = sign(m); per pair also gross in pips and spreads, net, t_net."""
    m, y, yp, mon = obs["m"][k], obs["y"][k], obs["yp"][k], obs["mon"][k]
    xp = m / 100.0
    gb = np.sign(m) * y
    st = F.cluster_stats(xp, y, gb, mon, B=B, seed=seed, W=W)
    agr = ((np.sign(y) == np.sign(m)) & (m != 0) & (y != 0)).astype(float)
    sa = F.cluster_stats(xp, y, agr, mon, B=B, seed=seed, W=W)
    out = dict(n=st["n"], n_cl=st["n_cl"], beta=st["beta"], t_beta=st["t_beta"], g_bp=st["g"], t_g_bp=st["t_g"],
               agree=sa["g"], t_agree=(sa["g"] - 0.5) / sa["se_g"] if sa["se_g"] > 0 else float("nan"),
               sd_y=float(np.std(y)) if y.size else float("nan"), sd_m=float(np.std(m)) if m.size else float("nan"))
    spr = obs["spread"][k]
    if pooled:
        gs = np.sign(m) * yp / spr
        s2 = F.cluster_stats(xp, y, gs, mon, B=B, seed=seed, W=W)
        out.update(g_spr=s2["g"], t_g_spr=s2["t_g"], net_spr=s2["g"] - 1.0,
                   t_net=(s2["g"] - 1.0) / s2["se_g"] if s2["se_g"] > 0 else float("nan"))
    else:
        gp = np.sign(m) * yp
        s2 = F.cluster_stats(xp, yp, gp, mon, B=B, seed=seed, W=W)
        sp = float(spr[0]) if spr.size else float("nan")
        out.update(spread=sp, g_pip=s2["g"], t_g=s2["t_g"], beta_pip=s2["beta"], g_spr=s2["g"] / sp, net_spr=s2["g"] / sp - 1.0,
                   t_net=(s2["g"] - sp) / s2["se_g"] if s2["se_g"] > 0 else float("nan"))
    return out


def two_reg(x, f, y, mon, B: int = BOOT, seed: int = SEED) -> dict:
    """OLS of y on [1, x, f/100] with a vectorized month-block bootstrap (sufficient statistics per cluster)."""
    x, f, y, mon = (np.asarray(v, dtype=float) for v in (x, f, y, mon))
    ok = np.isfinite(x) & np.isfinite(f) & np.isfinite(y)
    x, f, y, mon = x[ok], f[ok], y[ok], mon[ok]
    X = np.c_[np.ones(x.size), x, f / 100.0]
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    u, inv = np.unique(mon, return_inverse=True)
    C = u.size
    S = np.zeros((C, 12))
    for i in range(3):
        for j in range(3):
            S[:, i * 3 + j] = np.bincount(inv, weights=X[:, i] * X[:, j], minlength=C)
        S[:, 9 + i] = np.bincount(inv, weights=X[:, i] * y, minlength=C)
    W = F.cluster_counts(C, B, np.random.default_rng(seed))
    Tt = W @ S
    XX = Tt[:, :9].reshape(B, 3, 3); Xy = Tt[:, 9:]
    bs = np.full((B, 3), np.nan)
    good = np.abs(np.linalg.det(XX)) > 1e-12
    bs[good] = np.linalg.solve(XX[good], Xy[good][..., None])[..., 0]
    sd = np.nanstd(bs, axis=0)
    return dict(n=int(x.size), n_cl=int(C), bx=float(b[1]), tx=float(b[1] / sd[1]), bf=float(b[2]), tf=float(b[2] / sd[2]),
                corr=float(np.corrcoef(x, f)[0, 1]) if x.size > 2 else float("nan"))


def placebo_masks(pl: dict, half: str, draws: int, seed: int) -> list:
    """`draws` masks of one random placebo DATE per month (the same date for all pairs) inside the half."""
    rng = np.random.default_rng(seed)
    idx = np.flatnonzero(pl["half"] == half)
    mons, ords = pl["mon"][idx], pl["ord"][idx]
    um, k_obs = np.unique(mons, return_inverse=True)
    pos = np.zeros(idx.size, dtype=np.int64); nd = np.zeros(um.size, dtype=np.int64)
    for k in range(um.size):
        s_ = np.flatnonzero(k_obs == k)
        ud, inv = np.unique(ords[s_], return_inverse=True)
        pos[s_] = inv; nd[k] = ud.size
    out = []
    for _ in range(draws):
        pick = (rng.random(um.size) * nd).astype(np.int64)
        mk = np.zeros(pl["m"].size, dtype=bool)
        mk[idx[pick[k_obs] == pos]] = True
        out.append(mk)
    return out


def placebo_rank(me_st: dict, pl: dict, masks: list, B: int = 300, seed: int = SEED) -> dict:
    bs, ts, gs = [], [], []
    for j, mk in enumerate(masks):
        m, y = pl["m"][mk], pl["y"][mk]
        st = F.cluster_stats(m / 100.0, y, np.sign(m) * y, pl["mon"][mk], B=B, seed=seed + j)
        bs.append(st["beta"]); ts.append(st["t_beta"]); gs.append(st["g"])
    bs, ts, gs = np.array(bs), np.array(ts), np.array(gs)
    return dict(draws=len(masks), p_beta=float(np.mean(bs >= me_st["beta"])), p_t_two=float(np.mean(np.abs(ts) >= abs(me_st["t_beta"]))),
                p_g=float(np.mean(gs >= me_st["g_bp"])), beta_q=[float(np.percentile(bs, q)) for q in (5, 50, 95)],
                t_sd=float(np.std(ts)), g_q=[float(np.percentile(gs, q)) for q in (5, 50, 95)])


def plant_power(pl: dict, masks: list, levels=PLANT_LEVELS, pair=None, B: int = PLANT_BOOT, seed: int = SEED) -> dict:
    """Detection on placebo draws: constant plant y + s x sign(m) (gross t >= 2) and slope plant y + s x m / sd(m) (beta t >= 2)."""
    out = {}
    for s in levels:
        dg, db = 0, 0
        for j, mk in enumerate(masks):
            if pair is not None:
                mk = mk & (pl["pair"] == PAIRS_ALL.index(pair))
            m, y, mon = pl["m"][mk], pl["y"][mk], pl["mon"][mk]
            if m.size < 5:
                continue
            yc = y + s * np.sign(m)
            st = F.cluster_stats(m / 100.0, yc, np.sign(m) * yc, mon, B=B, seed=seed + j)
            dg += st["t_g"] >= 2.0
            ys = y + s * m / np.std(m)
            st2 = F.cluster_stats(m / 100.0, ys, np.sign(m) * ys, mon, B=B, seed=seed + 1000 + j)
            db += st2["t_beta"] >= 2.0
        out[s] = dict(g=dg / max(len(masks), 1), beta=db / max(len(masks), 1))
    return out


def detect_level(pw: dict, key: str = "g", need: float = 0.8):
    for s in sorted(pw):
        if s > 0 and pw[s][key] >= need:
            return s
    return None


# --- clock checks on the tick tape ---------------------------------------------------------------------------------

def server_hour_of_ny(d: dt.date, ny_h: int, ny_min: int, rule: str) -> float:
    """Server hour (fractional, may exceed 24) of New York wall time on date d under a clock hypothesis: 'eet' (EET/EEST by the EU
    rule, the claim), 'utc' (stored = UTC), 'ny7' (New York + 7 all year)."""
    off_ny = -4 if F.us_dst(d) else -5
    utc_h = ny_h + ny_min / 60.0 - off_ny
    if rule == "ny7":
        return ny_h + ny_min / 60.0 + 7
    u = calendar.timegm((d.year, d.month, d.day, 0, 0, 0)) + int(utc_h * 3600)
    if rule == "utc":
        return utc_h
    return utc_h + (3 if F.eu_summer_utc(u) else 2)


def clock_checks(z, lo: dt.date, hi: dt.date) -> dict:
    """Weekly close (hour of the last Friday tick vs 17:00 New York), rollover (the server hour 20..01 with the widest mean spread on
    Tue-Thu nights vs 17:00 New York), NFP (minute of the largest 1-minute mid jump on first Fridays vs 08:30 New York); each counted on
    the weeks when the US and EU clocks AGREE and when they DISAGREE (only there 'eet' and 'ny7' differ)."""
    rules = ("eet", "utc", "ny7")
    res = {"close": {r: {"agree": [0, 0], "mismatch": [0, 0]} for r in rules},
           "roll": {r: {"agree": [0, 0], "mismatch": [0, 0]} for r in rules},
           "nfp": {r: {"agree": [0, 0], "mismatch": [0, 0]} for r in rules}}

    def kind(d):
        u = calendar.timegm((d.year, d.month, d.day, 12, 0, 0))
        return "agree" if F.us_dst(d) == F.eu_summer_utc(u) else "mismatch"

    dl = {int(a): int(b) for a, b in z["day_last"]}
    for k, last in dl.items():
        d = dt.date(1970, 1, 1) + dt.timedelta(days=k)
        if not (lo <= d < hi) or d.weekday() != 4 or (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 2):
            continue
        if k + 1 in dl:
            continue                                                              # Saturday has ticks: not a clean weekly close
        hr = ((last // NS) % 86400) / 3600.0
        if hr < 18:
            continue                                                              # an early holiday close
        kd = kind(d)
        for r in rules:
            pred = server_hour_of_ny(d, 17, 0, r)
            res["close"][r][kd][1] += 1
            res["close"][r][kd][0] += int(int(hr) == int(np.floor(pred - 1e-9)) % 24 or (pred >= 24 and int(hr) == 23 and pred - 24 < 1e-9))
    rl = z["roll"]
    nights = {}
    for code, sm, ct in rl:
        key, hr = int(code) // 24, int(code) % 24
        nights.setdefault(key, {})[hr] = sm / ct if ct > 0 else np.nan
    for key, hh in nights.items():
        d = dt.date(1970, 1, 1) + dt.timedelta(days=key)
        if not (lo <= d < hi) or d.weekday() not in (1, 2, 3) or len(hh) < 5:
            continue
        best = max(hh, key=lambda h_: hh[h_])
        kd = kind(d)
        for r in rules:
            pred = int(np.floor(server_hour_of_ny(d, 17, 0, r))) % 24
            res["roll"][r][kd][1] += 1
            res["roll"][r][kd][0] += int(best == pred)
    nf = z["nfp"]
    byday = {}
    for d_, mm, vv in nf:
        byday.setdefault(int(d_), []).append((int(mm), vv))
    for d_, lst in byday.items():
        d = dt.date.fromordinal(d_)
        if not (lo <= d < hi) or len(lst) < 100:
            continue
        lst.sort()
        mi = np.array([a for a, _ in lst]); mv = np.array([b for _, b in lst])
        jump = np.abs(np.diff(mv)); at = mi[1:]
        best = int(at[int(np.argmax(jump))])                                     # minutes after 11:00 server
        kd = kind(d)
        for r in rules:
            pred = int(round((server_hour_of_ny(d, 8, 30, r) - 11) * 60))
            res["nfp"][r][kd][1] += 1
            res["nfp"][r][kd][0] += int(abs(best - pred) <= 1)
    return res


def seam_check(z) -> dict:
    if "seam_m" not in z.files:
        return {}
    a = {(int(d), int(t)): v for d, t, v in zip(z["day"], z["tag"], z["m"])}
    diffs = []
    for d, t, v in zip(z["seam_day"], z["seam_tag"], z["seam_m"]):
        w = a.get((int(d), int(t)))
        if w is not None and np.isfinite(v) and np.isfinite(w):
            diffs.append(abs(v - w))
    diffs = np.array(diffs)
    return dict(n=int(diffs.size), same=float(np.mean(diffs < 1e-9)) if diffs.size else float("nan"),
                med=float(np.median(diffs)) if diffs.size else float("nan"), p99=float(np.percentile(diffs, 99)) if diffs.size else float("nan"))


# --- predictions -----------------------------------------------------------------------------------------------------

def score(res: dict) -> dict:
    out = {}
    ref = res["pooled"]["IS"]
    sign = 1.0 if ref["beta"] > 0 else -1.0
    o = res["pooled"]["OOS"]
    out["M1"] = dict(hit=bool(np.sign(o["beta"]) == sign and abs(o["t_beta"]) > 2 and np.sign(o["t_beta"]) == sign),
                     text="OOS pooled beta %+.3f bp per 1 pct, t %+.2f (n %d, %d months); 2011-2022 sign %s (beta %+.3f t %+.2f); hit needs the "
                          "same sign at t > 2" % (o["beta"], o["t_beta"], o["n"], o["n_cl"], "+" if sign > 0 else "-", ref["beta"], ref["t_beta"]))
    r = res["pooled"]["ROBO"]
    out["M2"] = dict(hit=bool(np.sign(r["beta"]) == sign and abs(r["t_beta"]) > 2 and np.sign(r["t_beta"]) == sign),
                     text="ROBO pooled beta %+.3f bp per 1 pct, t %+.2f (n %d, %d months); hit needs the same sign as 2011-2022 at t > 2" %
                          (r["beta"], r["t_beta"], r["n"], r["n_cl"]))
    payers, strict = [], []
    for h in ("OOS", "ROBO"):
        for s in PAIRS_ALL:
            st = res["pairs"].get(s, {}).get(h)
            if not st:
                continue
            if st["net_spr"] > 0 and st["t_g"] >= 2:
                payers.append("%s %s" % (s, h))
            if st["t_net"] >= 2:
                strict.append("%s %s" % (s, h))
    out["M3"] = dict(hit=not payers, text="pair-halves (OOS, ROBO) where the rule nets > 0 after one Robo spread at t_g >= 2: %s; at t of "
                                          "the NET >= 2: %s" % (", ".join(payers) or "none", ", ".join(strict) or "none"))
    rep = [s for s in PAIRS_ALL if all(res["pairs"].get(s, {}).get(h, {}).get("t_beta", 0) > 2 for h in ("OOS", "IS"))]
    lever = bool(payers) or (out["M1"]["hit"] and out["M2"]["hit"])
    out["M4"] = dict(hit=not lever, text="pairs with continuation t > 2 in both OOS and IS: %s; a lever would need the rule to pay or "
                                         "the sign to hold in both new halves (M1 and M2); %s" %
                                         (", ".join(rep) or "none", "something to stand on" if lever else "nothing to stand on"))
    return out


# --- the run ---------------------------------------------------------------------------------------------------------

def analyse(seed: int = SEED) -> dict:
    pts = {s: Pts(pts_path(s)) for s in PAIRS_ALL if os.path.exists(pts_path(s))}
    book, tape = F.book_spreads(None)
    eq = F.load_equity()
    me = build_obs(pts, "me", book, eq)
    mm = build_obs(pts, "mm", book, eq)
    pl = build_obs(pts, "pl", book, None)
    res = dict(book=book, tape=tape, pairs={}, pooled={}, lopo={}, mm_pairs={}, mm_pooled={}, rank={}, plant={}, plant_pairs={},
               two={}, sub={}, drops={"%s|%s|%s" % k: v for k, v in me["drops"].items()}, vol={})
    halves = [h for h, _a, _b in HALVES]
    for h in halves:
        W = None
        res["pooled"][h] = row_stats(me, sel(me, h), seed=seed, pooled=True)
        res["mm_pooled"][h] = row_stats(mm, sel(mm, h), seed=seed, pooled=True)
        res["lopo"][h] = {s: row_stats(me, sel(me, h) & (me["pair"] != PAIRS_ALL.index(s)), B=1000, seed=seed, pooled=True)
                          for s in PAIRS_ALL if sel(me, h, s).any()}
        for s in PAIRS_ALL:
            if sel(me, h, s).sum() >= 5:
                res["pairs"].setdefault(s, {})[h] = row_stats(me, sel(me, h, s), seed=seed)
                res["mm_pairs"].setdefault(s, {})[h] = row_stats(mm, sel(mm, h, s), seed=seed)
        masks = placebo_masks(pl, h, PLACEBO_DRAWS, seed + 1)
        res["rank"][h] = placebo_rank(res["pooled"][h], pl, masks, seed=seed + 3)
        res["vol"][h] = dict(me=float(np.std(me["y"][sel(me, h)])), pl=float(np.std(pl["y"][sel(pl, h)])),
                             me_m=float(np.std(me["m"][sel(me, h)])), pl_m=float(np.std(pl["m"][sel(pl, h)])))
        pm = masks[:PLANT_DRAWS]
        res["plant"][h] = plant_power(pl, pm, seed=seed + 7)
        res["plant_pairs"][h] = {s: plant_power(pl, pm[:100], levels=PAIR_PLANT_LEVELS, pair=s, B=200, seed=seed + 9)
                                 for s in PAIRS_ALL if sel(pl, h, s).any()}
        if h != "OOS":
            k = sel(me, h)
            res["two"][h] = two_reg(me["x"][k], me["m"][k], me["y"][k], me["mon"][k], seed=seed)
    for name, a, b in (("IS 2011-10..2016-12", "2011-10-01", "2017-01-01"), ("IS 2017-01..2022-04", "2017-01-01", "2022-05-01")):
        k = (me["ord"] >= dt.date.fromisoformat(a).toordinal()) & (me["ord"] < dt.date.fromisoformat(b).toordinal())
        res["sub"][name] = row_stats(me, k, seed=seed, pooled=True)
    ro = reader_obs(pts, eq)
    res["reader"] = two_reg(ro["x"], ro["f"], ro["y"], ro["mon"], seed=seed)
    res["reader_one"] = F.cluster_stats(ro["f"] / 100.0, ro["y"], np.sign(ro["f"]) * ro["y"], ro["mon"], seed=seed)
    res["sens"] = sensitivity(pts, book, eq, me, seed)
    res["clock"], res["seam"], res["spans"], res["rows"], res["bad"] = {}, {}, {}, {}, {}
    for s, p in pts.items():
        z = p.z
        res["clock"][s] = {h: clock_checks(z, dt.date.fromisoformat(a), dt.date.fromisoformat(b2)) for h, a, b2 in
                           (("OOS", "2008-01-01", "2011-10-01"), ("IS", "2011-10-01", "2022-06-01"), ("ROBO", "2022-06-01", "2026-07-16"))}
        res["seam"][s] = seam_check(z)
        res["spans"][s] = [str(v) for v in z["spans"]]
        res["rows"][s] = int(z["rows"][0]); res["bad"][s] = int(z["bad"][0])
    res["n"] = dict(me=int(me["m"].size), mm=int(mm["m"].size), pl=int(pl["m"].size))
    res["coverage"] = {s: {h: int(sel(me, h, s).sum()) for h in halves} for s in PAIRS_ALL}
    res["scores"] = score(res)
    return res


def sensitivity(pts: dict, book: dict, eq, me: dict, seed: int) -> dict:
    """Pooled single-regressor slope per half under variants that move toward the reader's setup (reference only)."""
    out = {}
    gap = lambda o: ~(((o["ord"] >= dt.date(2014, 12, 1).toordinal()) & (o["ord"] < dt.date(2015, 1, 20).toordinal())) |
                      ((o["ord"] >= dt.date(2022, 5, 1).toordinal()) & (o["ord"] < dt.date(2022, 6, 1).toordinal())))
    variants = (("definition (bd, U21, all)", "bd", "U21", False, False), ("bd, U21, gap", "bd", "U21", False, True),
                ("bd, U21, x, gap", "bd", "U21", True, True), ("wd, U21, all", "wd", "U21", False, False),
                ("bd, L20, all", "bd", "L20", False, False), ("wd, L20, all", "wd", "L20", False, False),
                ("wd, L20, gap", "wd", "L20", False, True), ("wd, L20, x, gap (reader's sample)", "wd", "L20", True, True))
    for name, cal, close, need_x, drop_gap in variants:
        o = me if (cal, close) == ("bd", "U21") else build_obs(pts, "me", book, eq, cal=cal, close=close)
        k = np.ones(o["m"].size, dtype=bool)
        if need_x:
            k &= np.isfinite(o["x"])
        if drop_gap:
            k &= gap(o)
        out[name] = {h: row_stats(o, sel(o, h, mask=k), B=1000, seed=seed, pooled=True) for h, _a, _b in HALVES
                     if not (need_x and h == "OOS")}
    return out


def fmt(v, f="%+.2f"):
    return "nan" if v is None or not np.isfinite(v) else f % v


def render(res: dict, stamp: str, dstamp: str) -> str:
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t647_month_end_continuation.py --report, %s (time by date); tapes = Dukascopy FX tick covering merges "
      "D:/Nevod_tick_cache_duka_hist 2008-01..2022-05 and Robo tapes D:/Nevod_tick_cache 2022-06..2026-07 (files in section 1); clock = "
      "broker server EET/EEST by the EU rule, measured per span in section 1; equity signal of the check = t643 load_equity; zero engine" % stamp)
    A("T-647 MONTH-END USD CONTINUATION, OUT OF SAMPLE (the T-643 reader's check 4c as a hypothesis)")
    A("The definition below was fixed and stamped %s (time by date) into logs/t647/definition.json, sha1 %s, BEFORE any out-of-sample" %
      (dstamp, def_sha()[:12]))
    A("number was computed; --report refuses to run if the text changed.")
    A("")
    L.extend(DEFINITION.rstrip("\n").split("\n"))
    A("")
    A("1. TAPES AND CLOCK (measured on every span, not assumed)")
    for s in PAIRS_ALL:
        if s not in res["spans"]:
            continue
        A("  %s: %d ticks read, %d non-positive quotes dropped; %s" % (s, res["rows"][s], res["bad"][s], "; ".join(res["spans"][s])))
    A("  Clock tests, hits / cases per hypothesis (eet = EET/EEST by the EU rule, the claim; utc = stored in UTC; ny7 = New York + 7).")
    A("  agree = weeks when the US and EU clocks agree (eet and ny7 coincide there), mismatch = weeks when they disagree (only these")
    A("  separate eet from ny7). close = hour of the last Friday tick vs 17:00 NY; roll = the server hour 20..01 with the widest mean")
    A("  spread on Tue-Thu nights vs 17:00 NY; nfp = minute of the largest 1-minute jump on first Fridays vs 08:30 NY (+-1 min).")
    for h in ("OOS", "IS", "ROBO"):
        for s in PAIRS_ALL:
            c = res["clock"].get(s, {}).get(h)
            if not c or not sum(c["close"]["eet"]["agree"][1:] + c["close"]["eet"]["mismatch"][1:]):
                continue
            A("    %-4s %-6s " % (h, s) + " | ".join("%s " % t + " ".join("%s %d/%d,%d/%d" % (r, c[t][r]["agree"][0], c[t][r]["agree"][1],
                                                                                        c[t][r]["mismatch"][0], c[t][r]["mismatch"][1])
                                                                          for r in ("eet", "utc", "ny7")) for t in ("close", "roll", "nfp")))
    tot = {t: {r: [0, 0, 0, 0] for r in ("eet", "utc", "ny7")} for t in ("close", "roll", "nfp")}
    for s in res["clock"]:
        c = res["clock"][s]["OOS"]
        for t in tot:
            for r in tot[t]:
                tot[t][r][0] += c[t][r]["agree"][0]; tot[t][r][1] += c[t][r]["agree"][1]
                tot[t][r][2] += c[t][r]["mismatch"][0]; tot[t][r][3] += c[t][r]["mismatch"][1]
    A("  OOS 2008-01..2011-09, all pairs: " + "; ".join("%s: " % t + ", ".join("%s agree %d/%d mismatch %d/%d" % ((r,) + tuple(v))
                                                                            for r, v in tot[t].items()) for t in tot))
    res["clock_oos_total"] = tot
    A("  Seam 2011-01..2011-07 where the OOS merge and the reader's merge overlap (points of both files at the same targets):")
    for s, v in res["seam"].items():
        if v:
            A("    %s: %d points, identical %.3f, median |diff| %.6f, p99 %.6f (price units)" % (s, v["n"], v["same"], v["med"], v["p99"]))
    A("  Book spreads (pips): " + "; ".join("%s %.2f" % (s, v) for s, v in res["book"].items()) +
      " (USDCHF = median hourly mean spread of its Robo tape, t643.book_spreads)")
    A("")
    A("2. COVERAGE: month-ends kept per pair and half; dropped and why")
    for s in PAIRS_ALL:
        A("  %-7s " % s + ", ".join("%s %d" % (h, n) for h, n in res["coverage"][s].items()))
    A("  dropped: " + ("; ".join("%s %d" % (k.replace("|", " "), v) for k, v in sorted(res["drops"].items())) or "none"))
    A("  observations: month-ends %d, mid-month days %d, placebo pair-days %d" % (res["n"]["me"], res["n"]["mm"], res["n"]["pl"]))
    A("")
    A("3. CHECK OF THE CODE: the reader's number with the reader's definitions (weekday calendar, own month move 20:00 London, x = t643")
    A("   equity signal, 2011-10..2022-05 minus 2014-12 and 2022-05, window 08-16)")
    r = res["reader"]
    A("  two regressors: n %d (reader 576), beta_x %+.3f t %+.2f (reader +2.785 t +3.80), beta_own-month %+.3f t %+.2f (reader +3.582 t +3.38)" %
      (r["n"], r["bx"], r["tx"], r["bf"], r["tf"]))
    o1 = res["reader_one"]
    A("  the own month move alone, same sample: beta %+.3f bp per 1 pct t %+.2f; corr(x, own month) %+.3f" % (o1["beta"], o1["t_beta"], r["corr"]))
    A("  (the t differ from the reader's by the bootstrap draws only: month blocks, B 2000 here, B 1000 there)")
    A("")
    A("4. THE KEY TABLE: half x pair, the last-day 08-16 London USD move on the month-to-date USD move m")
    A("   beta = bp per 1 pct of m (continuation > 0); agree = share sign(y) = sign(m); gross = the rule's mean sign(m) x y in bp and pips;")
    A("   net = gross_pip / spread - 1 (spreads of the Robo book); t_g = t of the gross, t_net = t of the net; n = months = trades")
    A("    %-4s %-7s %4s %8s %6s %6s %6s %8s %6s %8s %6s %7s %7s %6s %7s %7s" % ("half", "pair", "n", "beta", "t", "agree", "t_ag",
      "gross_bp", "t_g", "gross_pip", "spread", "gr_sp", "net_sp", "t_net", "sd_y", "sd_m"))
    for h in ("OOS", "IS", "ROBO"):
        for s in PAIRS_ALL:
            st = res["pairs"].get(s, {}).get(h)
            if not st:
                continue
            A("    %-4s %-7s %4d %8s %6s %6s %6s %8s %6s %8s %6.2f %7s %7s %6s %7.1f %7.1f" % (h, s, st["n"], fmt(st["beta"]), fmt(st["t_beta"]),
              fmt(st["agree"], "%.3f"), fmt(st["t_agree"]), fmt(st["g_bp"]), fmt(st["t_g"]), fmt(st["g_pip"]), st["spread"], fmt(st["g_spr"]),
              fmt(st["net_spr"]), fmt(st["t_net"]), st["sd_y"], st["sd_m"]))
        st = res["pooled"][h]
        A("    %-4s %-7s %4d %8s %6s %6s %6s %8s %6s %8s %6s %7s %7s %6s %7.1f %7.1f   (%d months; gross in spreads EURUSD-weighted)" % (
          h, "POOLED", st["n"], fmt(st["beta"]), fmt(st["t_beta"]), fmt(st["agree"], "%.3f"), fmt(st["t_agree"]), fmt(st["g_bp"]),
          fmt(st["t_g_bp"]), "", "", fmt(st["g_spr"]), fmt(st["net_spr"]), fmt(st["t_net"]), st["sd_y"], st["sd_m"], st["n_cl"]))
    A("  pooled without one pair (beta t): " )
    for h in ("OOS", "IS", "ROBO"):
        A("    %-4s " % h + "; ".join("-%s %s (%s)" % (s, fmt(v["beta"]), fmt(v["t_beta"])) for s, v in res["lopo"][h].items()))
    A("  in-sample by sub-period (reference, the reader's H1/H2): " + "; ".join("%s beta %s t %s n %d" % (k, fmt(v["beta"]), fmt(v["t_beta"]), v["n"])
                                                                              for k, v in res["sub"].items()))
    A("  two regressors with THIS definition (x = t643 equity signal, m = month-to-date to 21:00 UTC, business-day calendar):")
    for h, v in res["two"].items():
        A("    %-4s n %d beta_x %s t %s | beta_m %s t %s | corr(x, m) %s" % (h, v["n"], fmt(v["bx"]), fmt(v["tx"]), fmt(v["bf"]), fmt(v["tf"]),
                                                                          fmt(v["corr"], "%+.3f")))
    A("")
    A("  SENSITIVITY of the single-regressor slope (REFERENCE ONLY - the fixed definition above is the test; each row changes one or")
    A("  more ingredients toward the reader's setup: wd = last weekday calendar, L20 = closes at 20:00 London, x = only pair-months")
    A("  with the t643 equity signal (EURUSD from 2013-10), gap = minus 2014-12-01..2015-01-19 and 2022-05). beta bp per 1 pct (t, n):")
    for name, v in res["sens"].items():
        A("    %-34s " % name + "; ".join("%s %s (%s, %d)" % (h, fmt(st["beta"]), fmt(st["t_beta"]), st["n"]) for h, st in v.items()))
    A("")
    A("5. CONTROL (a) MID-MONTH DAY (the first London business day on or after the 15th, its own month-to-date m, the same window)")
    A("    %-4s %-7s %4s %8s %6s %8s %6s %7s %6s" % ("half", "pair", "n", "beta", "t", "gross_bp", "t_g", "net_sp", "t_net"))
    for h in ("OOS", "IS", "ROBO"):
        for s in PAIRS_ALL:
            st = res["mm_pairs"].get(s, {}).get(h)
            if not st:
                continue
            A("    %-4s %-7s %4d %8s %6s %8s %6s %7s %6s" % (h, s, st["n"], fmt(st["beta"]), fmt(st["t_beta"]), fmt(st["g_bp"]), fmt(st["t_g"]),
                                                          fmt(st["net_spr"]), fmt(st["t_net"])))
        st = res["mm_pooled"][h]
        A("    %-4s %-7s %4d %8s %6s %8s %6s" % (h, "POOLED", st["n"], fmt(st["beta"]), fmt(st["t_beta"]), fmt(st["g_bp"]), fmt(st["t_g_bp"])))
    A("  (a2) PLACEBO RANK: %d draws of one random business day per month (not the first 3 nor the last 3), each with its own m;" % PLACEBO_DRAWS)
    A("       p_beta = share of draws with pooled beta >= the month-end's (continuation direction); p_t = two-sided by the bootstrap t;")
    A("       p_g = share with the pooled gross (bp) >= the month-end's; sd of y and of m, month-end vs placebo")
    for h in ("OOS", "IS", "ROBO"):
        rk, v = res["rank"][h], res["vol"][h]
        A("    %-4s beta_me %s p_beta %.3f, placebo beta q5/q50/q95 %s, placebo t sd %.2f, p_t %.3f; gross_me %s bp p_g %.3f (q5/q50/q95 %s); "
          "sd y %.1f / %.1f bp (x%.2f), sd m %.0f / %.0f bp" % (h, fmt(res["pooled"][h]["beta"]), rk["p_beta"], "/".join("%+.2f" % q for q in rk["beta_q"]),
                                                             rk["t_sd"], rk["p_t_two"], fmt(res["pooled"][h]["g_bp"]), rk["p_g"],
                                                             "/".join("%+.2f" % q for q in rk["g_q"]), v["me"], v["pl"], v["me"] / v["pl"], v["me_m"], v["pl_m"]))
    A("")
    A("6. CONTROL (b) PLANTED on %d placebo draws: const = s bp added in the sign(m) direction, detection of the pooled gross t >= 2;" % PLANT_DRAWS)
    A("   slope = s bp per 1 sd of m, detection of the pooled beta t >= 2 (s = 0 is the false-alarm rate)")
    for h in ("OOS", "IS", "ROBO"):
        pw = res["plant"][h]
        A("    %-4s " % h + "  ".join("s=%g const %.2f slope %.2f" % (s, v["g"], v["beta"]) for s, v in sorted(pw.items())) +
          "  -> 80 pct: const %s bp, slope %s bp per sd" % (detect_level(pw, "g"), detect_level(pw, "beta")))
    A("  per pair, const plant, 100 draws, detection of the pair's gross t >= 2, s bp -> rate:")
    for h in ("OOS", "IS", "ROBO"):
        A("    %-4s " % h + "; ".join("%s " % s + " ".join("%g:%.2f" % (lv, v["g"]) for lv, v in sorted(pw.items())) +
                                     " (80pct at %s bp)" % detect_level(pw) for s, pw in res["plant_pairs"][h].items()))
    A("")
    A("7. PREDICTIONS (T-647 predict_1103, written 03.11 08:23 before any out-of-sample number)")
    for k in ("M1", "M2", "M3", "M4"):
        s = res["scores"][k]
        A("  %s %s: %s" % (k, "HIT" if s["hit"] else "MISS", s["text"]))
    A("")
    A("8. THE WORD (per pair first; the pooled line is a reference)")
    for h in ("OOS", "IS", "ROBO"):
        cont = [s for s in PAIRS_ALL if res["pairs"].get(s, {}).get(h, {}).get("t_beta", 0) >= 2]
        anti = [s for s in PAIRS_ALL if res["pairs"].get(s, {}).get(h, {}).get("t_beta", 0) <= -2]
        A("  %-4s pairs with continuation at t >= 2: %s; with the opposite sign at t <= -2: %s; pooled beta %s t %s" % (
          h, ", ".join(cont) or "none", ", ".join(anti) or "none", fmt(res["pooled"][h]["beta"]), fmt(res["pooled"][h]["t_beta"])))
    sv = res["sens"]
    A("  The reader's single-regressor number is a property of its SAMPLE, not of the calendar or the close hour: in-sample with the")
    A("  fixed definition %s (t %s); keeping only the pair-months that have the equity signal (EURUSD from 2013-10) %s (t %s); the" % (
      fmt(sv["definition (bd, U21, all)"]["IS"]["beta"]), fmt(sv["definition (bd, U21, all)"]["IS"]["t_beta"]),
      fmt(sv["bd, U21, x, gap"]["IS"]["beta"]), fmt(sv["bd, U21, x, gap"]["IS"]["t_beta"])))
    A("  weekday calendar and the 20:00 London close move it by less than 0.3. The reader's +3.58 is the CONDITIONAL slope (with the")
    A("  equity signal as the second regressor, corr %s): with this definition in-sample %s (t %s), on Robo %s (t %s); it cannot be" % (
      fmt(res["two"]["IS"]["corr"], "%+.2f"), fmt(res["two"]["IS"]["bf"]), fmt(res["two"]["IS"]["tf"]), fmt(res["two"]["ROBO"]["bf"]),
      fmt(res["two"]["ROBO"]["tf"])))
    A("  asked out of sample: no index bars before 2011-09 on disk.")
    A("")
    A("9. CAVEATS, each with its kind")
    pw = res["plant"]["OOS"]
    A("  * ГРАНИЦА КОРПУСА: about 44 month-ends out of sample and 46 on Robo; the planted control above is the size this sees (OOS const")
    A("    8 bp detected %.2f, 16 bp %.2f; slope 16 bp per sd %.2f) - a 'no' reads 'no effect of that size', not 'no effect'." % (
      pw[8.0]["g"], pw[16.0]["g"], pw[16.0]["beta"]))
    A("  * DEBT T-647: the conditional (two-regressor) form needs US500 / DE40 / JP225 hourly bars before 2011-09 (a Dukascopy index fetch,")
    A("    if the feed reaches back; market data: the operator's word or assistant's Dukascopy right). Until then only the fixed single-")
    A("    regressor form is tested out of sample.")
    A("  * DEBT T-647: the independent reader (accept 3) has not run; nothing here goes to FINDINGS before it.")
    A("  * ГРАНИЦА КОРПУСА: the cost is one median Robo spread per round trip (08:00 in, 16:00 out), no slippage; the 2008-2011")
    A("    Dukascopy spreads were wider than the Robo book, so the OOS nets are optimistic, which does not change a verdict of 'does not pay'.")
    return "\n".join(L) + "\n"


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
    stamp = now_stamp()
    with open(DEF_JSON, "w", encoding="utf-8") as f:
        json.dump(dict(stamp=stamp, sha1=def_sha(), text=DEFINITION), f, indent=1)
    head = ("ПРОИСХОЖДЕНИЕ: scripts/t647_month_end_continuation.py --fix-definition, %s (time by date); definition only, no number "
            "computed yet; sha1 %s\n\n" % (stamp, def_sha()[:12])) + DEFINITION + ("\n(results pending: --report replaces this file and "
                                                                                   "keeps the definition above verbatim)\n")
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
    txt = render(res, now_stamp(), d["stamp"])
    print(txt)
    if write:
        with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)

        def clean(o):
            if isinstance(o, dict):
                return {str(k): clean(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [clean(v) for v in o]
            if isinstance(o, (np.floating, float)):
                return None if not np.isfinite(o) else float(o)
            if isinstance(o, np.integer):
                return int(o)
            if isinstance(o, np.bool_):
                return bool(o)
            return o
        with open(RES_JSON, "w", encoding="utf-8") as f:
            json.dump(clean(res), f, indent=1)
        print("written", OUT_TXT, RES_JSON)
    return 0


def run_prepare(only=None) -> int:
    for s in PAIRS_ALL:
        if only and s not in only:
            continue
        if os.path.exists(pts_path(s)):
            print("%s: cached" % s, flush=True)
            continue
        print("%s: %s" % (s, build_points(s)), flush=True)
    return 0


def run_mini() -> int:
    """Judged mini-run on the NEW path (the 2008 merge): EURUSD 2008-01..2008-08 into a scratch file; prints the clock tests, the points
    found and the month-ends' m and y - numbers that exist only if the 2008 ticks were read through the new extraction."""
    out = os.path.join(WORK, "mini_EURUSD.npz")
    print(build_points("EURUSD", lo=dt.date(2008, 1, 1), hi=dt.date(2008, 8, 1), seam=False, out=out), flush=True)
    p = Pts(out)
    c = clock_checks(p.z, dt.date(2008, 1, 1), dt.date(2008, 8, 1))
    print("clock:", json.dumps(c))
    for T, A_, B_ in day_triples("me", dt.date(2008, 1, 1), dt.date(2008, 8, 1)):
        ca, cb, p8, p16 = p.get(A_, "U21"), p.get(B_, "U21"), p.get(T, "L08"), p.get(T, "L16")
        m = -(cb / ca - 1) * 1e4 if np.isfinite(ca) and np.isfinite(cb) else np.nan
        y = -(p16 / p8 - 1) * 1e4 if np.isfinite(p8) and np.isfinite(p16) else np.nan
        print("  T %s A %s B %s close A %s close B %s 08 %s 16 %s -> m %s bp, y %s bp" % (T, A_, B_, fmt(ca, "%.5f"), fmt(cb, "%.5f"), fmt(p8, "%.5f"),
                                                                                     fmt(p16, "%.5f"), fmt(m, "%+.1f"), fmt(y, "%+.1f")))
    return 0


# --- self-test -------------------------------------------------------------------------------------------------------

def self_test() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    # calendar
    check(dt.date(2013, 3, 29) in uk_holidays(2013) and dt.date(2009, 8, 31) in uk_holidays(2009) and dt.date(2010, 5, 31) in uk_holidays(2010)
          and dt.date(2011, 4, 29) in uk_holidays(2011) and dt.date(2020, 5, 8) in uk_holidays(2020) and dt.date(2020, 5, 4) not in uk_holidays(2020),
          "UK holidays: Good Friday 2013, summer 2009, spring 2010, royal wedding 2011, VE day 2020 (not 4 May)")
    check(dt.date(2010, 12, 27) in uk_holidays(2010) and dt.date(2010, 12, 28) in uk_holidays(2010) and dt.date(2016, 12, 27) in uk_holidays(2016),
          "Christmas substitutes 2010 (Sat/Sun) and 2016 (Boxing on Monday, Christmas substitute Tuesday)")
    check(last_bd(2009, 8) == dt.date(2009, 8, 28) and last_bd(2011, 4) == dt.date(2011, 4, 28) and last_bd(2010, 5) == dt.date(2010, 5, 28)
          and last_bd(2008, 2) == dt.date(2008, 2, 29), "last London business day skips the bank holiday month-ends")
    check(prev_bd(dt.date(2009, 9, 1)) == dt.date(2009, 8, 28) and mid_month_day(2008, 3) == dt.date(2008, 3, 17), "previous business day, mid-month day")
    check(len(month_bds(2008, 1)) == 22 and day_triples("me", dt.date(2008, 3, 1), dt.date(2008, 4, 1)) ==
          [(dt.date(2008, 3, 31), dt.date(2008, 2, 29), dt.date(2008, 3, 28))], "month-end triple March 2008 (Good Friday 21 March is not involved)")
    check(day_triples("me", dt.date(2009, 8, 1), dt.date(2009, 9, 1), "wd") == [(dt.date(2009, 8, 31), dt.date(2009, 7, 31), dt.date(2009, 8, 28))]
          and day_triples("me", dt.date(2009, 8, 1), dt.date(2009, 9, 1))[0][0] == dt.date(2009, 8, 28),
          "the weekday sensitivity calendar keeps the bank-holiday month-end 31.08.2009, the definition moves it to 28.08")
    pl = day_triples("pl", dt.date(2008, 1, 1), dt.date(2008, 2, 1))
    check(len(pl) == 16 and pl[0][0] == dt.date(2008, 1, 7) and pl[-1][0] == dt.date(2008, 1, 28), "placebo days skip 3 + 3 business days")
    check(half_of(dt.date(2011, 9, 30)) == "OOS" and half_of(dt.date(2011, 10, 31)) == "IS" and half_of(dt.date(2022, 5, 31)) is None
          and half_of(dt.date(2022, 6, 30)) == "ROBO" and half_of(dt.date(2026, 7, 31)) is None, "halves")
    # targets
    check(target_server(dt.date(2008, 7, 15), "U21") == calendar.timegm((2008, 7, 16, 0, 0, 0)) and
          target_server(dt.date(2008, 1, 15), "U21") == calendar.timegm((2008, 1, 15, 23, 0, 0)), "21:00 UTC = server 24:00 summer, 23:00 winter")
    check(target_server(dt.date(2008, 7, 15), "L08") == calendar.timegm((2008, 7, 15, 10, 0, 0)), "08:00 London = server 10:00")
    # extraction on a synthetic tick chunk
    d0 = dt.date(2009, 3, 10)
    days, tags, q = targets(d0, d0 + dt.timedelta(days=1))
    acc = Acc(q)
    t8 = target_server(d0, "L08") * NS
    tn = np.array([t8 - 3 * NS, t8 + 30 * NS, t8 + 61 * NS, target_server(d0, "L16") * NS - 100 * 60 * NS], dtype=np.int64)
    acc.add(tn, np.array([1.0, 1.1, 1.2, 1.3]), np.array([1.0, 1.1, 1.2, 1.3]) + 0.0002)
    m, s = acc.points()
    i8, i16 = TAGS.index("L08"), TAGS.index("L16")
    check(abs(m[i8] - 1.1001) < 1e-12 and abs(s[i8] - 0.0002) < 1e-12, "the point is the last tick strictly before target + 60 s")
    check(np.isnan(m[i16]), "a tick 100 minutes before the target is stale")
    acc2 = Acc(q)
    acc2.add(tn[:1], np.array([1.0]), np.array([1.0002]))
    acc2.add(tn[1:2], np.array([1.1]), np.array([1.1002]))
    check(abs(acc2.points()[0][i8] - 1.1001) < 1e-12, "a later chunk overrides an earlier tick")
    # observations on synthetic points: USD sign, regressor and window
    class P:
        def __init__(self, v):
            self.v = v

        def get(self, d, tag):
            return self.v.get((d, tag), np.nan)
    T, A_, B_ = dt.date(2009, 3, 31), dt.date(2009, 2, 27), dt.date(2009, 3, 30)
    pe = P({(A_, "U21"): 1.30, (B_, "U21"): 1.287, (T, "L08"): 1.2900, (T, "L16"): 1.2871})
    pj = P({(A_, "U21"): 100.0, (B_, "U21"): 101.0, (T, "L08"): 101.0, (T, "L16"): 101.5})
    ob = build_obs({"EURUSD": pe, "USDJPY": pj}, "me", {s: 0.1 for s in PAIRS_ALL})
    ie, ij = list(ob["pair"]).index(0), list(ob["pair"]).index(1)
    check(abs(ob["m"][ie] - 100.0) < 1e-6 and abs(ob["y"][ie] - 0.0029 / 1.29 * 1e4) < 1e-6 and abs(ob["yp"][ie] - 29.0) < 1e-6,
          "EURUSD down 1 pct over the month = USD up 100 bp; down 29 pips on T = USD up")
    check(abs(ob["m"][ij] - 100.0) < 1e-6 and abs(ob["yp"][ij] - 50.0) < 1e-6, "USDJPY up = USD up")
    check(ob["m"].size == 2 and ob["half"][0] == "OOS", "one month-end per pair in the half")
    # statistics: two_reg = lstsq and its bootstrap = a naive loop; row_stats net and t_net
    rng = np.random.default_rng(3)
    n = 90
    x = rng.normal(size=n); f = rng.normal(0, 100, size=n); y = 2.0 * x + 0.05 * f + rng.normal(size=n); mon = np.repeat(np.arange(30), 3)
    tr = two_reg(x, f, y, mon, B=300, seed=4)
    b = np.linalg.lstsq(np.c_[np.ones(n), x, f / 100], y, rcond=None)[0]
    check(abs(tr["bx"] - b[1]) < 1e-9 and abs(tr["bf"] - b[2]) < 1e-9, "two_reg slopes = lstsq")
    W = F.cluster_counts(30, 300, np.random.default_rng(4))
    nv = []
    for row in W:
        idx = np.concatenate([np.tile(np.flatnonzero(mon == c), int(k)) for c, k in enumerate(row)])
        nv.append(np.linalg.lstsq(np.c_[np.ones(idx.size), x[idx], f[idx] / 100], y[idx], rcond=None)[0][2])
    check(abs(np.std(nv) / abs(tr["bf"] / tr["tf"]) - 1) < 1e-6, "two_reg bootstrap = the naive resample")
    # synthetic world: a planted continuation at the month end is found; the mid-month day and placebo days show none
    pts = {}
    price = {s: 1.0 for s in PAIRS_HIST}
    v = {s: {} for s in PAIRS_HIST}
    d = dt.date(2008, 1, 1)
    mtd = {s: 0.0 for s in PAIRS_HIST}
    startc = {s: 1.0 for s in PAIRS_HIST}
    me_days = {last_bd(y_, m_) for y_, m_ in months(dt.date(2008, 1, 1), dt.date(2011, 10, 1))}
    while d < dt.date(2011, 10, 1):
        if d.weekday() < 5:
            for s in PAIRS_HIST:
                p = price[s]
                sg = USD_SIGN[s]
                v[s][(d, "L00")] = p
                p8 = p * (1 + rng.normal(0, 0.002))
                v[s][(d, "L08")] = p8
                usd_mtd = sg * (p8 / startc[s] - 1)
                drift = 0.0030 * np.sign(usd_mtd) * sg if d in me_days else 0.0           # 30 bp continuation on the last day
                p16 = p8 * (1 + rng.normal(0, 0.002) + drift)
                v[s][(d, "L16")] = p16
                p21 = p16 * (1 + rng.normal(0, 0.001))
                v[s][(d, "L20")] = p21
                v[s][(d, "U21")] = p21
                price[s] = p21 * (1 + rng.normal(0, 0.002))
                if d in me_days:
                    startc[s] = p21
        d += dt.timedelta(days=1)
    pts = {s: P(v[s]) for s in PAIRS_HIST}
    sp = {s: 0.1 for s in PAIRS_ALL}
    me = build_obs(pts, "me", sp)
    mmo = build_obs(pts, "mm", sp)
    plo = build_obs(pts, "pl", sp)
    st = row_stats(me, sel(me, "OOS"), B=400, pooled=True)
    check(st["n"] >= 5 * 40 and st["g_bp"] > 20 and st["t_g_bp"] > 5 and st["agree"] > 0.85,
          "the planted 30 bp continuation is found: n %d gross %.1f bp t %.1f agree %.2f" % (st["n"], st["g_bp"], st["t_g_bp"], st["agree"]))
    sm = row_stats(mmo, sel(mmo, "OOS"), B=400, pooled=True)
    check(abs(sm["t_g_bp"]) < 3 and abs(sm["g_bp"]) < 5, "the mid-month day shows none: gross %.2f t %.2f" % (sm["g_bp"], sm["t_g_bp"]))
    ps = row_stats(me, sel(me, "OOS", "EURUSD"), B=400)
    check(abs(ps["net_spr"] - (ps["g_pip"] / 0.1 - 1)) < 1e-9 and ps["t_g"] > 3, "pair row: net in spreads, gross found")
    masks = placebo_masks(plo, "OOS", 40, 1)
    check(all(len(set(plo["mon"][mk])) * 5 == mk.sum() for mk in masks), "a placebo draw holds one day per month for all 5 pairs")
    rk = placebo_rank(st, plo, masks[:30], B=100)
    check(rk["p_g"] < 0.05, "the planted month end is extreme against the placebo draws (p_g %.3f)" % rk["p_g"])
    pw = plant_power(plo, masks[:30], levels=(0.0, 30.0), B=150)
    check(pw[0.0]["g"] <= 0.15 and pw[30.0]["g"] >= 0.9, "plant: 0 bp rarely detected (%.2f), 30 bp always (%.2f)" % (pw[0.0]["g"], pw[30.0]["g"]))
    # clock hypotheses
    check(server_hour_of_ny(dt.date(2010, 7, 2), 17, 0, "eet") == 24 and server_hour_of_ny(dt.date(2010, 3, 19), 17, 0, "eet") == 23
          and server_hour_of_ny(dt.date(2010, 3, 19), 17, 0, "ny7") == 24 and server_hour_of_ny(dt.date(2010, 7, 2), 17, 0, "utc") == 21,
          "17:00 NY: eet 24 in agree weeks, 23 on 19.03.2010 (US summer, EU winter); ny7 always 24; utc 21 in summer")
    check(server_hour_of_ny(dt.date(2010, 11, 5), 8, 30, "eet") == 14.5 and server_hour_of_ny(dt.date(2010, 12, 3), 8, 30, "eet") == 15.5,
          "NFP 08:30 NY: server 14:30 on 05.11.2010 (mismatch), 15:30 in December")
    # a synthetic tape on the eet clock passes the weekly close in every week, a ny7 tape misses the mismatch weeks
    def tape(rule):
        acc_ = Acc(np.zeros(1, dtype=np.int64))
        d_ = dt.date(2010, 1, 4)
        while d_ < dt.date(2011, 1, 1):
            if d_.weekday() == 4:
                h_ = server_hour_of_ny(d_, 17, 0, rule)
                base = calendar.timegm((d_.year, d_.month, d_.day, 0, 0, 0))
                tt = np.array([base + int((h_ - 0.05) * 3600) - k * 60 for k in range(5, 0, -1)], dtype=np.int64) * NS
                acc_.add(tt, np.ones(5), np.ones(5) * 1.0001)
            d_ += dt.timedelta(days=1)
        z = dict(day_last=np.array(sorted(acc_.day_last.items()), dtype=np.int64), roll=np.zeros((0, 3)), nfp=np.zeros((0, 3)))
        return clock_checks(z, dt.date(2010, 1, 1), dt.date(2011, 1, 1))["close"]
    ce, cn = tape("eet"), tape("ny7")
    check(ce["eet"]["agree"][0] == ce["eet"]["agree"][1] > 30 and ce["eet"]["mismatch"][0] == ce["eet"]["mismatch"][1] > 0,
          "eet tape: weekly close hits every week %r" % (ce["eet"],))
    check(cn["eet"]["mismatch"][0] == 0 < cn["eet"]["mismatch"][1] and cn["ny7"]["mismatch"][0] == cn["ny7"]["mismatch"][1],
          "ny7 tape: the eet hypothesis misses exactly the mismatch weeks %r" % (cn,))
    # scoring stub
    def stub(bo, to, br, tr_, gnet, tg):
        pp = {s: {h: dict(net_spr=gnet, t_g=tg, t_net=tg - 1, t_beta=0.0) for h in ("OOS", "IS", "ROBO")} for s in PAIRS_ALL}
        return dict(pooled={"IS": dict(beta=3.0, t_beta=3.0), "OOS": dict(beta=bo, t_beta=to, n=200, n_cl=44),
                            "ROBO": dict(beta=br, t_beta=tr_, n=250, n_cl=48)}, pairs=pp)
    sc = score(stub(2.0, 2.5, 1.0, 2.1, -0.5, 0.5))
    check(sc["M1"]["hit"] and sc["M2"]["hit"] and sc["M3"]["hit"] and not sc["M4"]["hit"], "stub: M1 M2 M3 hit, M4 miss (both halves hold)")
    sc = score(stub(-2.0, -2.5, 1.0, 1.0, 0.5, 2.5))
    check(not sc["M1"]["hit"] and not sc["M2"]["hit"] and not sc["M3"]["hit"] and not sc["M4"]["hit"], "stub: the opposite sign misses M1, a payer misses M3 and M4")
    # the definition guard
    check(len(def_sha()) == 40 and "21:00 UTC" in DEFINITION and "08:00 to 16:00 LONDON" in DEFINITION, "the definition text carries the fixed terms")
    check(all(ord(c) < 128 for c in DEFINITION), "the definition is ASCII")

    if fails:
        for f_ in fails:
            print("FAIL:", f_)
        print("self-test: %d failures" % len(fails))
        return 1
    print("self-test OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fix-definition", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--only", nargs="*")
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
        return run_prepare(a.only)
    if a.report:
        return run_report(not a.no_write)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
