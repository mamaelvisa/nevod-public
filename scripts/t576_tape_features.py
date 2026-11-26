#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576 / E3 tape control (09.10.2026). ZERO engine runs: the hourly bars of the SAME dates from the two tapes - the Dukascopy overlap file and the Robo tape of 2022-06..2026-07 - are put through the
17 features of scripts/t576_regime_profile.py, and the ratio Dukascopy / Robo is printed per feature.

WHY. E3 found that the movement of the price in our era is calmer than in the old eras (raw daily range, hourly volatility, the tail of the move, jumps), but the old eras sit on the Dukascopy tape
and ours on the Robo tape, so its report names the mixture of tape and era as a limit. The tape is separable on the dates where both exist: if the two tapes give the same features there, the gap
between the eras is not a gap between the feeds. The comparison is done on the HOURS BOTH TAPES HAVE, with the units (median daily range, std of the hourly changes) of the Robo bars for both.

THE SHARE OF THE ERA GAP. The report prints, for the features that are positive scales, ln(Dukascopy / Robo) against the median log change of that feature from our era to the old ones (taken from the
E3 report, section 1): the part of the era gap that the feed difference could explain, when it works the same way on the old dates.

LEGS: AUDCAD, GBPCHF and USDJPY have the Dukascopy ticks of 2022-06..2026-07 (FINDINGS T-414.1, T-470.1); the hourly bars of the Dukascopy overlap are made from those ticks by scripts/duka_build_rates.py.

    python -X utf8 scripts/t576_tape_features.py --report [--no-write]
    python -X utf8 scripts/t576_tape_features.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import math
import os
import re
import statistics
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t576_regime_profile as ET                                                             # noqa: E402
import t576_underwater as UW                                                                 # noqa: E402

LEGS = ("AUDCAD", "GBPCHF", "USDJPY")
DUKA_OVERLAP = r"<DATA>\tick_cache_duka"
ROBO = ET.ROBO
WINDOW = ET.WIN["ours"]                                                                      # ("2022-06-01", "2026-07-15")
SLACK_DAYS = 10                              # a Dukascopy file whose window starts and ends within this many days of ours covers it
LEVEL = ("range_mean", "vol_h", "jump_yr", "exc120_q99", "exc480_q99", "exc480_q999", "span")   # the raw level features: the ones the era gap is about
DURATION = tuple(UW.NEW)                      # the six features of time under water (E3b): functions of the closes and of the unit
ALL = tuple(ET.FEATURES) + DURATION           # every feature the control prints
TOL = 0.05                                   # the registered tolerance: a tape moves a level feature by at most 5%
SRC_E3 = os.path.join(ROOT, "docs", "reports", "T576_regime_profile.txt")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_tape_features.txt")
_RE_GAP = re.compile(r"^\s+(\w+)\s+([+-]\d+\.\d+)\s+(\d+)\s+(\d+)\s+([+-]\d+\.\d+)\s+(\d+)\s+(\d+)\s*$")


# ---------------------------------------------------------------------------------------------------------------- selection and cut
def pick_duka(files: list, window=WINDOW, slack: int = SLACK_DAYS):
    """The Dukascopy hourly file that covers our window: the widest of [(d0, d1, path)] that starts at most `slack` days after the window starts and ends at most `slack` days before it ends; None otherwise."""
    a, b = dt.date.fromisoformat(window[0]), dt.date.fromisoformat(window[1])
    ok = [f for f in files if dt.date.fromisoformat(f[0]) <= a + dt.timedelta(days=slack) and dt.date.fromisoformat(f[1]) >= b - dt.timedelta(days=slack)]
    if not ok:
        return None
    return sorted(ok, key=lambda f: (dt.date.fromisoformat(f[1]) - dt.date.fromisoformat(f[0])).days)[-1]       # rank:ok - the widest file of the pair, a window length and not a metric


def pick_robo(files: list):
    """The widest Robo file (the same rule as load_pair of the E3 module)."""
    if not files:
        return None
    return sorted(files, key=lambda f: (dt.date.fromisoformat(f[1]) - dt.date.fromisoformat(f[0])).days)[-1]     # rank:ok - the widest file of the pair, a window length and not a metric


def keep(b, mask):
    return ET.Bars(b.h[mask], b.o[mask], b.hi[mask], b.lo[mask], b.c[mask])


def common_bars(bd, br):
    """The two series cut to the hours that both have: identical `h`, each side's own prices."""
    h = np.intersect1d(bd.h, br.h)
    return keep(bd, np.isin(bd.h, h)), keep(br, np.isin(br.h, h))


# ---------------------------------------------------------------------------------------------------------------- the comparison
def ratios(f_robo: dict, f_duka: dict) -> dict:
    """{feature: Dukascopy / Robo}; None where either side is undefined or the Robo value is zero."""
    out = {}
    for k in ALL:
        r, d = f_robo.get(k), f_duka.get(k)
        ok = r is not None and d is not None and not math.isnan(r) and not math.isnan(d) and r != 0
        out[k] = (d / r) if ok else None
    return out


def worst(rat: dict, keys=LEVEL):
    """(largest |ratio - 1|, its feature) over the defined ratios of `keys`; (None, None) when none is defined."""
    best = (None, None)
    for k in keys:
        v = rat.get(k)
        if v is None:
            continue
        dev = abs(v - 1.0)
        if best[0] is None or dev > best[0]:
            best = (dev, k)
    return best


def count_within(rat: dict, keys=LEVEL, tol: float = TOL):
    """(how many of the defined ratios of `keys` are within `tol` of 1, how many are defined)."""
    v = [rat[k] for k in keys if rat.get(k) is not None]
    return sum(1 for x in v if abs(x - 1.0) <= tol), len(v)


def compare(bd, br) -> dict:
    """Everything the tape control says about one leg: bars, the units, both feature sets, the ratios, the worst level feature and how many level features are within the tolerance."""
    cd, cr = common_bars(bd, br)
    if len(cd) == 0:
        return {"bars": 0}
    refs = ET.pooled_refs([cr])
    fr, fd = ET.features(cr, refs), ET.features(cd, refs)
    fr.update(UW.features_new(cr, refs))
    fd.update(UW.features_new(cd, refs))
    rat = ratios(fr, fd)
    dev, key = worst(rat)
    within, n_level = count_within(rat)
    dur_within, n_dur = count_within(rat, DURATION)
    return {"bars": len(cd), "robo_bars": len(br), "duka_bars": len(bd), "refs": refs, "robo": fr, "duka": fd, "ratios": rat, "worst": (dev, key), "within": within, "n_level": n_level,
            "dur_within": dur_within, "n_dur": n_dur, "dur_worst": worst(rat, DURATION)}


def era_gaps(text: str) -> dict:
    """{feature: (early, mid)}: the median log change from our era to the old ones, from section 1 of the E3 report (rows: name, early median, ours lower, of, mid median, ours lower, of)."""
    out = {}
    for ln in text.split("\n"):
        m = _RE_GAP.match(ln)
        if m:
            out[m.group(1)] = (float(m.group(2)), float(m.group(5)))
    return out


def gap_share(rat, gap):
    """ln(Dukascopy / Robo) / the era gap of a positive-scale feature; None for a missing ratio, a non-positive ratio or an era gap too small to share (below 0.05)."""
    if rat is None or rat <= 0 or gap is None or abs(gap) < 0.05:
        return None
    return math.log(rat) / gap


# ---------------------------------------------------------------------------------------------------------------- render
def _f(v, spec="%.3f", none="-"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return none
    return spec % (round(v, 9) + 0.0)


def render(legs: dict, skipped: list, gaps: dict, now: str) -> str:
    from provenance import stamp
    L = ["T-576 / E3: КОНТРОЛЬ ЛЕНТЫ ДЛЯ ПРИЗНАКОВ РЕЖИМА - ТЕ ЖЕ ДАТЫ, ДВЕ ЛЕНТЫ (scripts/t576_tape_features.py --report, %s)" % now,
         stamp(profile="нет (часовые бары Dukascopy и Робо за одни и те же часы, прогонов движка не было)", units={"ног": len(legs), "признаков": len(ALL)},
               window="%s..%s" % WINDOW, source="D:/Nevod_tick_cache_duka (часовые бары Dukascopy на окне ours), D:/Nevod_tick_cache (Робо), docs/reports/T576_regime_profile.txt"),
         "",
         "ВОПРОС: E3 нашёл, что в нашу эпоху сырое движение цены спокойнее (размах, часовая волатильность, хвост хода, скачки), но старые эпохи лежат на ленте Dukascopy, наша - на ленте Робо.",
         "Здесь те же 17 признаков (и шесть признаков времени под водой из E3b) считаются на ОДНИХ И ТЕХ ЖЕ датах и часах (2022-06..2026-07) по обеим лентам; единицы (медианный размах дня, стандартное отклонение часового изменения) берутся с баров Робо для обеих.",
         ""]
    L.append("1. ОТНОШЕНИЕ ПРИЗНАКОВ ДУКАСКОПИ / РОБО НА ОДНИХ ЧАСАХ (1.000 - ленты не различаются; допуск уровней %.0f%%)" % (100 * TOL))
    legs_s = sorted(legs)
    L.append("   признак           " + "".join("%12s" % s for s in legs_s))
    for k in ALL:
        L.append("   %-16s  " % k + "".join("%12s" % _f(legs[s]["ratios"][k]) for s in legs_s))
    L.append("   общих часов       " + "".join("%12d" % legs[s]["bars"] for s in legs_s))
    L.append("")
    L.append("2. УРОВНИ СЫРОГО ДВИЖЕНИЯ: самое большое отличие лент и число признаков в допуске (из %d)" % len(LEVEL))
    for s in legs_s:
        dev, key = legs[s]["worst"]
        L.append("   %-8s самое большое отличие %s у %s; в допуске %d из %d" % (s, _f(dev, "%.1f%%" if dev is None else "%s") if dev is None else "%.1f%%" % (100 * dev), key or "-", legs[s]["within"], legs[s]["n_level"]))
    L.append("")
    L.append("2б. ПРИЗНАКИ ВРЕМЕНИ ПОД ВОДОЙ (E3b, шесть штук): самое большое отличие лент и число признаков в допуске (из %d)" % len(DURATION))
    for s in legs_s:
        dev, key = legs[s]["dur_worst"]
        L.append("   %-8s самое большое отличие %s у %s; в допуске %d из %d" % (s, "-" if dev is None else "%.1f%%" % (100 * dev), key or "-", legs[s]["dur_within"], legs[s]["n_dur"]))
    L.append("")
    L.append("3. ДОЛЯ РАЗРЫВА ЭПОХ, КОТОРУЮ МОГЛА БЫ ОБЪЯСНИТЬ ЛЕНТА: ln(Dukascopy / Робо) / медианное изменение признака от ours к старой эпохе (E3, раздел 1; только положительные масштабы)")
    L.append("   признак          эпоха   разрыв эпох   " + "".join("%12s" % s for s in legs_s))
    for k in LEVEL:
        if k not in gaps:
            continue
        for ei, era in enumerate(ET.OLD):
            L.append("   %-16s %-6s %11s   " % (k, era, _f(gaps[k][ei])) + "".join("%12s" % _f(gap_share(legs[s]["ratios"].get(k), gaps[k][ei]), "%.2f") for s in legs_s))
    L.append("")
    if skipped:
        L.append("ПРОПУЩЕНЫ (нет часовых баров Dukascopy на окне ours или баров Робо): %s" % ", ".join(skipped))
        L.append("")
    L.append("ЧИТАТЬ ТАК. Отношение близко к 1.000 - лента поставщика не сдвигает признак, значит разрыв между эпохами не артефакт ленты (на этих ногах и этих датах). Доля в разделе 3 - во сколько раз разница лент мала")
    L.append("против разрыва эпох: она считается в предположении, что лента действует на старых датах так же, как на новых (это не измерено).")
    L.append("ГРАНИЦА КОРПУСА: ноги, у которых есть тики Dukascopy за 2022-2026, - три из девяти; одно окно 4.1 года; бары обеих лент строятся по bid (проверено сверкой с барами MT5, scripts/duka_build_rates.py --verify).")
    L.append("ДОЛГ T-576: шесть остальных ног (EURCAD, GBPCAD, GBPNZD, NZDCHF, NZDUSD, USDCAD) без часовых баров Dukascopy на окне ours; нужны тики за 2022-2026 (скачивание только по слову оператора).")
    return "\n".join(L) + "\n"


def hourly_from_ticks(t_ns, bid):
    """Hourly bars of the bid from sorted ticks: t_ns is the naive time in nanoseconds since the epoch (the cache writes it so; the hour is t // 3600e9), bid the prices. Open = first, close = last, high = max, low = min."""
    t_ns, bid = np.asarray(t_ns, dtype="int64"), np.asarray(bid, dtype="float64")
    if len(t_ns) == 0:
        return ET.Bars(np.zeros(0, dtype="int64"), np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0))
    hours = t_ns // 3_600_000_000_000
    starts = np.concatenate(([0], np.flatnonzero(np.diff(hours)) + 1))
    ends = np.concatenate((starts[1:], [len(hours)])) - 1
    return ET.Bars(hours[starts], bid[starts], np.maximum.reduceat(bid, starts), np.minimum.reduceat(bid, starts), bid[ends])


def merge_hourly(prev, cur):
    """Two consecutive pieces of bars: a hour that ends one piece and begins the next is ONE hour (open of the first, close of the second, extremes of both)."""
    if prev is None or len(prev) == 0:
        return cur
    if cur is None or len(cur) == 0:
        return prev
    if prev.h[-1] != cur.h[0]:
        return ET.Bars(np.concatenate((prev.h, cur.h)), np.concatenate((prev.o, cur.o)), np.concatenate((prev.hi, cur.hi)), np.concatenate((prev.lo, cur.lo)), np.concatenate((prev.c, cur.c)))
    hi, lo = max(prev.hi[-1], cur.hi[0]), min(prev.lo[-1], cur.lo[0])
    return ET.Bars(np.concatenate((prev.h, cur.h[1:])), np.concatenate((prev.o, cur.o[1:])), np.concatenate((prev.hi[:-1], [hi], cur.hi[1:])),
                   np.concatenate((prev.lo[:-1], [lo], cur.lo[1:])), np.concatenate((prev.c[:-1], [cur.c[0]], cur.c[1:])))


_RE_TICKS = re.compile(r"^(?P<sym>[A-Z]+)_(?P<d0>\d{4}-\d{2}-\d{2})_(?P<d1>\d{4}-\d{2}-\d{2})_[0-9a-f]+\.parquet$")
MONTH_DAYS = 31            # a tick slice of at most this many days is a month of the overlap cache (wider files are merged windows)
MIN_MONTHS = 40            # the window of 4.1 years has 50 months; fewer than this many slices is not a tape


def month_files(root: str, sym: str, window=WINDOW) -> list:
    """[(d0, d1, path)] of the tick slices (at most MONTH_DAYS days) of the pair that lie inside the window, in date order (names only)."""
    out = []
    if not os.path.isdir(root):
        return out
    with os.scandir(root) as it:
        for e in it:
            m = _RE_TICKS.match(e.name)
            if m and m.group("sym") == sym and window[0] <= m.group("d0") and m.group("d1") <= window[1] \
                    and (dt.date.fromisoformat(m.group("d1")) - dt.date.fromisoformat(m.group("d0"))).days <= MONTH_DAYS:
                out.append((m.group("d0"), m.group("d1"), e.path))
    return sorted(out)


def read_ticks_bars(path: str, batch: int = 2_000_000):
    """Hourly bars of one tick file, in batches (a hour that a batch cuts in two is joined)."""
    import pyarrow.parquet as pq
    acc = None
    for b in pq.ParquetFile(path).iter_batches(batch_size=batch, columns=["time", "bid"]):
        acc = merge_hourly(acc, hourly_from_ticks(b.column("time").to_numpy(zero_copy_only=False).astype("datetime64[ns]").astype("int64"), b.column("bid").to_numpy(zero_copy_only=False)))
    return acc


def duka_from_months(sym: str, root: str = DUKA_OVERLAP):
    """The Dukascopy hourly bars of the window made from the monthly tick slices of the overlap cache, or None when there are fewer than MIN_MONTHS of them."""
    files = month_files(root, sym)
    if len(files) < MIN_MONTHS:
        return None
    acc = None
    for _d0, _d1, p in files:
        acc = merge_hourly(acc, read_ticks_bars(p))
    return acc


def load_leg(sym: str, duka_root: str = DUKA_OVERLAP, robo_root: str = ROBO):
    """(Bars Dukascopy, Bars Robo) for the leg, or None when either is missing. The Dukascopy bars come from the hourly file of the window when there is one, else from the monthly tick slices."""
    r = pick_robo(ET.rate_files(robo_root, sym)) if os.path.isdir(robo_root) else None
    if r is None:
        return None
    d = pick_duka(ET.rate_files(duka_root, sym)) if os.path.isdir(duka_root) else None
    if d is not None:
        return ET.read_rates(d[2]), ET.read_rates(r[2])
    bd = duka_from_months(sym, duka_root)
    return None if bd is None else (bd, ET.read_rates(r[2]))


def run(write: bool = True, loader=None, e3_path: str | None = None, out_path: str | None = None, legs=LEGS):
    """(text, written). A leg without both series is skipped and named; no leg at all: no table, no file."""
    load = loader or load_leg
    res, skipped = {}, []
    for s in legs:
        pair = load(s)
        if pair is None:
            skipped.append(s)
            continue
        c = compare(pair[0], pair[1])
        if c["bars"] == 0:
            skipped.append(s)
            continue
        res[s] = c
    if not res:
        return "НЕТ ДАННЫХ: ни у одной ноги нет часовых баров обеих лент на одних часах (пропущены %s)\n" % ", ".join(skipped), False
    p = e3_path or SRC_E3
    gaps = {}
    if os.path.exists(p):
        with io.open(p, encoding="utf-8") as f:
            gaps = era_gaps(f.read())
    text = render(res, skipped, gaps, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, write


# ---------------------------------------------------------------------------------------------------------------- self-test
def _bars(n=24 * 40, seed=3, h0=0, spread=0.05, step=0.1, jumps=(300, 650)):
    rng = np.random.RandomState(seed)
    c = 100.0 + np.cumsum(rng.normal(0.0, step, n))
    for i in jumps:
        c[i:] += 1.0                                   # a jump of about ten sigmas, so that the jump feature is defined
    o = np.concatenate(([c[0]], c[:-1]))
    return ET.Bars(np.arange(h0, h0 + n), o, np.maximum(o, c) + spread, np.minimum(o, c) - spread, c)


def _from_closes(closes, spread=0.05):
    c = np.asarray(closes, dtype=float)
    o = np.concatenate(([c[0]], c[:-1]))
    return ET.Bars(np.arange(len(c)), o, np.maximum(o, c) + spread, np.minimum(o, c) - spread, c)


def _write_rates(path, b):
    import pandas as pd
    pd.DataFrame({"time": b.h.astype("int64") * 3600, "open": b.o, "high": b.hi, "low": b.lo, "close": b.c}).to_parquet(path)


_E3_GAP = """1. ПРИЗНАКИ ПО ЭПОХАМ, СВОДКА: медиана по парам изменения от ours к старой эпохе
   признак            early: медиана  ours ниже  из     mid: медиана  ours ниже  из
   range_mean               +0.229          8   9        +0.223          8   9
   range_cv                 -0.002          4   9        +0.095          8   9
   vol_h                    +0.249          8   9        +0.277          8   9
   jump_yr                  +0.849          8   9        +1.056          8   9
   vr24                     -0.025          3   9        -0.019          4   9

2. ПРИЗНАКИ ПО ПАРАМ (значения early / mid / ours)
   AUDCAD   1.22/1.09/0.97        0.02/0.04/0.06
"""


def self_test() -> int:
    import contextlib
    import tempfile
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    def close(a, b, tol=1e-9):
        return a is not None and abs(a - b) < tol

    # selection of the files
    duka = [("2022-06-01", "2026-07-15", "/d/full"), ("2022-06-03", "2022-08-10", "/d/short"), ("2022-06-09", "2026-07-15", "/d/late"), ("2022-05-01", "2026-07-20", "/d/wide")]
    check(pick_duka(duka) == ("2022-05-01", "2026-07-20", "/d/wide"), "pick_duka: the widest file that covers the window (a late start by 8 days is within the slack, the short file is not)")
    check(pick_duka([("2022-06-12", "2026-07-15", "/x")]) is None and pick_duka([("2022-06-11", "2026-07-15", "/x")]) is not None, "pick_duka: a start 11 days late is not covered, 10 days late is (equal slack)")
    check(pick_duka([("2022-06-01", "2026-07-04", "/x")]) is None and pick_duka([("2022-06-01", "2026-07-05", "/x")]) is not None, "pick_duka: an end 11 days early is not covered, 10 days early is")
    check(pick_duka([]) is None, "pick_duka: no files, no pick")
    check(pick_robo([("2022-05-15", "2023-01-01", "/a"), ("2022-05-15", "2026-07-15", "/b"), ("2022-06-01", "2024-01-01", "/c")]) == ("2022-05-15", "2026-07-15", "/b") and pick_robo([]) is None, "pick_robo: the widest file")
    # the common cut
    b1 = ET.Bars(np.array([0, 1, 2, 4, 5]), np.array([1.0, 2, 3, 4, 5]), np.array([2.0, 3, 4, 5, 6]), np.array([0.0, 1, 2, 3, 4]), np.array([1.5, 2.5, 3.5, 4.5, 5.5]))
    b2 = ET.Bars(np.array([1, 2, 3, 4, 6]), np.array([10.0, 20, 30, 40, 60]), np.array([11.0, 21, 31, 41, 61]), np.array([9.0, 19, 29, 39, 59]), np.array([10.5, 20.5, 30.5, 40.5, 60.5]))
    c1, c2 = common_bars(b1, b2)
    check(list(c1.h) == [1, 2, 4] and list(c2.h) == [1, 2, 4] and list(c1.o) == [2.0, 3.0, 4.0] and list(c2.o) == [10.0, 20.0, 40.0] and list(c1.c) == [2.5, 3.5, 4.5] and list(c2.hi) == [11.0, 21.0, 41.0],
          "common_bars: the hours both have, each side keeps its own prices")
    e1, e2 = common_bars(b1, ET.Bars(np.array([100]), np.array([1.0]), np.array([1.0]), np.array([1.0]), np.array([1.0])))
    check(len(e1) == 0 and len(e2) == 0, "common_bars: no common hour gives empty series")
    # ratios and worst
    fr = {k: 2.0 for k in ET.FEATURES}
    fd = {k: 2.2 for k in ET.FEATURES}
    fr["vr24"], fd["vr24"] = 0.0, 1.0
    fr["er120"], fd["er120"] = float("nan"), 1.0
    fr["span"], fd["span"] = 2.0, None
    fr["exc480_q99"], fd["exc480_q99"] = 2.0, float("nan")
    rt = ratios(fr, fd)
    check(close(rt["range_mean"], 1.1) and rt["vr24"] is None and rt["er120"] is None and rt["span"] is None and rt["exc480_q99"] is None, "ratios: Dukascopy / Robo, None for a zero Robo value, a nan on either side and a missing value")
    check(set(rt) == set(ALL) and len(ALL) == 23 and ALL[:17] == tuple(ET.FEATURES) and ALL[17:] == DURATION, "ratios: one entry per feature, the 17 of E3 and the six of time under water")
    fr2 = dict(fr, uw_8_2880=0.2, ep_8_2880=100.0)
    fd2 = dict(fd, uw_8_2880=0.3, ep_8_2880=50.0)
    rt2 = ratios(fr2, fd2)
    check(close(rt2["uw_8_2880"], 1.5) and close(rt2["ep_8_2880"], 0.5) and rt2["uw_4_480"] is None, "ratios: the duration features are divided like the others, a missing one is None")
    dev, key = worst({"range_mean": 1.02, "vol_h": 0.93, "jump_yr": 1.04, "span": None})
    check(close(dev, 0.07) and key == "vol_h", "worst: the largest |ratio - 1| over the level features, below one counts as well")
    check(worst({"range_mean": None}) == (None, None) and worst({}) == (None, None) and worst({"vr24": 3.0}) == (None, None), "worst: nothing defined, or only features outside the level set, gives (None, None)")
    check(worst({"range_mean": 1.0, "vol_h": 1.0}) == (0.0, "range_mean"), "worst: equal deviations keep the first")
    # compare on synthetic bars: same closes, wider highs and lows on the Dukascopy side
    br = _bars(spread=0.05)
    bd = ET.Bars(br.h.copy(), br.o.copy(), br.hi + 0.05, br.lo - 0.05, br.c.copy())
    cmp1 = compare(bd, br)
    check(cmp1["bars"] == len(br) and cmp1["robo_bars"] == len(br) and cmp1["duka_bars"] == len(bd), "compare: the bar counts")
    r1 = cmp1["ratios"]
    check(close(r1["vol_h"], 1.0) and close(r1["jump_yr"], 1.0) and close(r1["drift_abs_yr"], 1.0) and close(r1["vr24"], 1.0) and close(r1["er120"], 1.0), "compare: identical closes give identical close-based features (ratio 1)")
    check(r1["range_mean"] > 1.0 and r1["span"] > 1.0 and r1["exc480_q99"] > 1.0, "compare: wider highs and lows raise the range features")
    check(close(cmp1["refs"]["range"], ET.pooled_refs([br])["range"]) and close(cmp1["refs"]["sigma"], ET.pooled_refs([br])["sigma"]), "compare: the units are those of the Robo bars")
    check(cmp1["worst"][1] in LEVEL and cmp1["worst"][0] > 0.0 and cmp1["n_level"] == len(LEVEL) and 0 <= cmp1["within"] <= len(LEVEL), "compare: the worst level feature and the counts")
    cmp_same = compare(br, br)
    check(cmp_same["worst"][0] == 0.0 and cmp_same["within"] == len(LEVEL), "compare: a tape against itself is within the tolerance everywhere")
    # the duration features: identical closes (wider highs and lows) give ratio 1; a hang that lasts longer on one tape does not
    cl1 = np.concatenate((np.full(300, 100.0), np.full(200, 90.0), np.full(200, 100.0)))
    cl2 = np.concatenate((np.full(300, 100.0), np.full(250, 90.0), np.full(150, 100.0)))
    br_d = _from_closes(cl1)
    cmp_d1 = compare(_from_closes(cl1, spread=0.1), br_d)
    check(cmp_d1["n_dur"] == 6 and cmp_d1["dur_within"] == 6 and cmp_d1["dur_worst"] == (0.0, "uw_4_480") and all(close(cmp_d1["ratios"][k], 1.0) for k in DURATION),
          "compare: identical closes with wider highs and lows give ratio 1 for the six duration features, all of them within the tolerance (the first of equal deviations is named)")
    cmp_d2 = compare(_from_closes(cl2), br_d)
    check(cmp_d2["n_dur"] == 6 and cmp_d2["dur_within"] == 4 and close(cmp_d2["dur_worst"][0], 0.25) and cmp_d2["dur_worst"][1] == "ep_4_2880" and close(cmp_d2["ratios"]["ep_8_2880"], 1.25) and close(cmp_d2["ratios"]["uw_8_2880"], 1.0),
          "compare: a hang that lasts 250 hours on one tape and 200 on the other (the share of hours under water is the same, 400 of 676 on the two sides) moves the two episode features by 25%, the four shares not at all")
    check(cmp_d2["within"] <= len(LEVEL) and cmp_d1["n_level"] == len(LEVEL) or cmp_d1["n_level"] < len(LEVEL), "compare: the level count is its own (the duration features are not in it)")
    check(set(cmp_d1["robo"]) == set(ALL) and set(cmp_d1["duka"]) == set(ALL), "compare: both feature sets carry the 17 and the six features")
    big = ET.Bars(br.h.copy(), br.o.copy(), br.hi + 0.5, br.lo - 0.5, br.c.copy())
    check(compare(big, br)["within"] < len(LEVEL) and compare(big, br)["worst"][0] > TOL, "compare: a tape with much wider highs and lows is outside the tolerance")
    half = ET.Bars(br.h[: len(br) // 2], br.o[: len(br) // 2], br.hi[: len(br) // 2], br.lo[: len(br) // 2], br.c[: len(br) // 2])
    check(compare(half, br)["bars"] == len(br) // 2, "compare: only the common hours are used")
    check(compare(b1, ET.Bars(np.array([100]), np.array([1.0]), np.array([1.0]), np.array([1.0]), np.array([1.0]))) == {"bars": 0}, "compare: no common hour is {'bars': 0}")
    # tolerance edge (0.25 is exact in binary: 1.25 - 1 and 1 - 0.75 are exactly 0.25)
    check(count_within({"range_mean": 1.25, "vol_h": 0.75, "jump_yr": 1.2500001, "exc480_q99": 0.5, "span": None, "vr24": 9.0}, tol=0.25) == (2, 4), "count_within: a deviation of exactly the tolerance is within on either side, a hair above or a ratio of 0.5 is not; None and features outside the set are not counted")
    check(count_within({}, tol=0.25) == (0, 0) and count_within({"range_mean": 1.0}) == (1, 1) and TOL == 0.05, "count_within: nothing defined, the default set and tolerance")
    # the gaps of the era report
    g = era_gaps(_E3_GAP)
    check(g == {"range_mean": (0.229, 0.223), "range_cv": (-0.002, 0.095), "vol_h": (0.249, 0.277), "jump_yr": (0.849, 1.056), "vr24": (-0.025, -0.019)}, "era_gaps: early and mid medians of section 1, the rows of section 2 are not read")
    check(era_gaps("nothing") == {}, "era_gaps: no table, no gaps")
    check(close(gap_share(1.016, 0.229), math.log(1.016) / 0.229) and close(gap_share(0.98, 0.849), math.log(0.98) / 0.849) and gap_share(None, 0.2) is None and gap_share(1.1, None) is None, "gap_share: ln ratio over the era gap, negative for a lower ratio")
    check(gap_share(1.1, 0.04) is None and gap_share(1.1, -0.04) is None and gap_share(1.1, 0.05) is not None and gap_share(1.1, -0.05) is not None and gap_share(0.0, 0.5) is None and gap_share(-1.0, 0.5) is None, "gap_share: an era gap below 0.05 in either sign or a non-positive ratio has no share")
    # render
    cmp_half = compare(half, br)
    legs = {"CCCDDD": cmp_same, "EEEGGG": cmp_half, "AAABBB": cmp1}
    text = render(legs, ["EEEFFF"], g, "09.10.2026 12:00")
    head = text.split("\n")
    check(head[0].startswith("T-576 / E3") and any("ПРОИСХОЖДЕНИЕ:" in h for h in head[:8]) and "ног 3" in head[1] and "признаков 23" in head[1], "render: the title and the stamp (T-279) with the leg count and the feature count (17 + 6)")
    check(any(ln.split()[:3] == ["признак", "AAABBB", "CCCDDD"] and ln.split()[3] == "EEEGGG" for ln in head if ln.startswith("   признак ")), "render: the legs are in alphabetical order in the header")
    bars_row = [ln for ln in head if ln.startswith("   общих часов")]
    check(len(bars_row) == 1 and bars_row[0].split()[2:] == [str(len(br)), str(len(br)), str(len(half))], "render: the common hours of each leg (not the Robo bar counts)")
    check("доход/пол" not in text and not re.search(r"[\u2212\u00d7\u2248\u2264\u2265\u00b1]", text), "render: no table-lint words and no typographic math signs")
    for tag in ("1. ОТНОШЕНИЕ ПРИЗНАКОВ", "2. УРОВНИ СЫРОГО ДВИЖЕНИЯ", "3. ДОЛЯ РАЗРЫВА ЭПОХ", "ПРОПУЩЕНЫ", "ГРАНИЦА КОРПУСА", "ДОЛГ T-576"):
        check(tag in text, "render: the section '%s' is there" % tag)
    row = [ln for ln in head if ln.startswith("   range_mean ")]
    check(len(row) >= 1 and "1.000" in row[0].split() and any(abs(float(x) - cmp1["ratios"]["range_mean"]) < 1e-3 for x in row[0].split()[1:]), "render: the range_mean row has the ratio of AAABBB and 1.000 of CCCDDD")
    check("ПРОПУЩЕНЫ (нет часовых баров Dukascopy на окне ours или баров Робо): EEEFFF" in text, "render: the skipped leg is named")
    check("общих часов" in text and str(len(br)) in text, "render: the number of common hours")
    rows3 = [ln for ln in head if ln.startswith("   range_mean ") and ("early" in ln or "mid" in ln)]
    check(len(rows3) == 2 and "0.229" in rows3[0] and "0.223" in rows3[1] and " early " in rows3[0] and " mid " in rows3[1], "render: section 3 has an early row and a mid row with the gaps of the E3 report, in this order")
    line_a = [ln for ln in head if ln.startswith("   AAABBB ") and "самое большое отличие" in ln]
    check(len(line_a) == 2 and ("самое большое отличие %.1f%% у %s" % (100 * cmp1["worst"][0], cmp1["worst"][1])) in line_a[0] and ("в допуске %d из %d" % (cmp1["within"], cmp1["n_level"])) in line_a[0], "render: section 2 prints the worst deviation in percent, its feature and the count within the tolerance")
    dev_d, key_d = cmp1["dur_worst"]
    check(len(line_a) == 2 and ("самое большое отличие %s у %s" % ("-" if dev_d is None else "%.1f%%" % (100 * dev_d), key_d or "-")) in line_a[1] and ("в допуске %d из %d" % (cmp1["dur_within"], cmp1["n_dur"])) in line_a[1]
          and "2б. ПРИЗНАКИ ВРЕМЕНИ ПОД ВОДОЙ" in text, "render: section 2b prints the worst deviation of the duration features, its feature and the count within the tolerance, for each leg")
    check(any(ln.startswith("   uw_8_2880 ") for ln in head) and any(ln.startswith("   ep_4_2880 ") for ln in head) and sum(1 for ln in head if ln.startswith("   признак ")) == 2, "render: the table of the ratios has the rows of the duration features")
    t_d2 = render({"AAABBB": cmp_d2}, [], {}, "now")
    check(re.search(r"AAABBB\s+самое большое отличие 25\.0% у ep_4_2880; в допуске 4 из 6", t_d2.split("2б. ПРИЗНАКИ ВРЕМЕНИ ПОД ВОДОЙ")[1]) is not None, "render: a leg whose hang lasts longer on one tape: 25.0% at ep_4_2880, four of six features within the tolerance (section 2b)")
    check(not any(ln.startswith("   vr24 ") and "early" in ln for ln in head), "render: section 3 shows only the level features")
    t_nogaps = render(legs, [], {}, "now")
    check("ПРОПУЩЕНЫ" not in t_nogaps and "3. ДОЛЯ РАЗРЫВА ЭПОХ" in t_nogaps, "render: no skipped legs, no gaps: the sections stay, the skipped line is gone")
    # hourly bars from ticks
    H = 3_600_000_000_000
    ts = [0 * H + 5, 0 * H + 9, 0 * H + 20, 0 * H + 30, 1 * H + 7, 3 * H + 1, 3 * H + 2]
    bs = [1.0, 3.0, 0.5, 2.0, 5.0, 4.0, 6.0]
    hb = hourly_from_ticks(ts, bs)
    check(list(hb.h) == [0, 1, 3] and list(hb.o) == [1.0, 5.0, 4.0] and list(hb.hi) == [3.0, 5.0, 6.0] and list(hb.lo) == [0.5, 5.0, 4.0] and list(hb.c) == [2.0, 5.0, 6.0],
          "hourly_from_ticks: open first, high max, low min, close last of each hour; an hour without ticks is absent; a one-tick hour is flat")
    check(len(hourly_from_ticks([], [])) == 0 and list(hourly_from_ticks([H - 1], [2.0]).h) == [0] and list(hourly_from_ticks([H], [2.0]).h) == [1], "hourly_from_ticks: no ticks, no bars; the hour is the time // one hour (the last nanosecond of an hour belongs to it)")
    p1 = ET.Bars(np.array([4, 5]), np.array([9.0, 1.0]), np.array([9.5, 3.0]), np.array([8.5, 0.0]), np.array([9.2, 2.0]))
    c1_ = ET.Bars(np.array([5, 6]), np.array([2.0, 7.0]), np.array([4.0, 8.0]), np.array([1.0, 6.0]), np.array([3.0, 7.5]))
    mg = merge_hourly(p1, c1_)
    check(list(mg.h) == [4, 5, 6] and list(mg.o) == [9.0, 1.0, 7.0] and list(mg.hi) == [9.5, 4.0, 8.0] and list(mg.lo) == [8.5, 0.0, 6.0] and list(mg.c) == [9.2, 3.0, 7.5], "merge_hourly: the hour that ends one piece and begins the next is one hour: open of the first, close of the second, extremes of both")
    c2_ = ET.Bars(np.array([7]), np.array([1.0]), np.array([2.0]), np.array([0.5]), np.array([1.5]))
    mg2 = merge_hourly(p1, c2_)
    check(list(mg2.h) == [4, 5, 7] and list(mg2.o) == [9.0, 1.0, 1.0] and len(merge_hourly(p1, c1_)) == 3, "merge_hourly: pieces that do not share an hour are joined end to end")
    empty = hourly_from_ticks([], [])
    check(merge_hourly(None, p1) is p1 and merge_hourly(empty, p1) is p1 and merge_hourly(p1, None) is p1 and merge_hourly(p1, empty) is p1, "merge_hourly: nothing or an empty piece on either side returns the other")
    # tick files of the overlap cache
    import pandas as pd
    with tempfile.TemporaryDirectory() as d:
        for nm in ("AAABBB_2022-06-01_2022-07-01_ab12.parquet", "AAABBB_2022-07-01_2022-08-01_cd34.parquet", "AAABBB_2026-07-01_2026-07-15_0a90.parquet", "AAABBB_2022-06-01_2026-07-15_ef56.parquet",
                   "AAABBB_2022-05-01_2022-05-31_ab78.parquet", "AAABBB_2026-07-01_2026-07-16_ee00.parquet", "AAABBB_H1_2022-06-01_2026-07-15_ab12_rates.parquet", "CCCDDD_2022-06-01_2022-07-01_1a12.parquet",
                   "AAABBB_2022-06-01_2022-07-01_ab12.parquet.ask.npy"):
            _write(d, nm, "x")
        mf = month_files(d, "AAABBB")
        check([f[0] for f in mf] == ["2022-06-01", "2022-07-01", "2026-07-01"] and all(os.path.basename(f[2]).startswith("AAABBB_") for f in mf) and [f[1] for f in mf] == ["2022-07-01", "2022-08-01", "2026-07-15"],
              "month_files: the slices of a month or less inside the window, in date order; a merged window, a slice before or after the window, the rates file, another pair and the side files are left out")
        check(month_files(os.path.join(d, "nope"), "AAABBB") == [] and month_files(d, "ZZZZZZ") == [], "month_files: a missing directory or an unknown pair gives nothing")
        real_scandir = os.scandir

        class _Rev:
            """A scandir that hands the entries out in REVERSE order (a file system owes no order)."""

            def __init__(self, path):
                self.items = list(real_scandir(path))[::-1]

            def __enter__(self):
                return iter(self.items)

            def __exit__(self, *a):
                return False

        os.scandir = _Rev
        try:
            rev = month_files(d, "AAABBB")
        finally:
            os.scandir = real_scandir
        check([f[0] for f in rev] == ["2022-06-01", "2022-07-01", "2026-07-01"], "month_files: sorted by date whatever order the file system gives")
        check(month_files(d, "AAABBB", window=("2022-06-01", "2022-07-15"))[0][0] == "2022-06-01" and len(month_files(d, "AAABBB", window=("2022-06-01", "2022-07-15"))) == 1, "month_files: the window is the argument (a slice that ends after it is out)")
    # the same ticks through a parquet file in small batches against one go
    rng = np.random.RandomState(5)
    n_t = 4000
    tn = np.cumsum(rng.randint(1, 30_000_000_000, n_t, dtype="int64")) + 100 * H
    bd_t = 1.0 + np.cumsum(rng.normal(0.0, 0.0005, n_t))
    whole = hourly_from_ticks(tn, bd_t)
    with tempfile.TemporaryDirectory() as d:
        pth = os.path.join(d, "AAABBB_2022-06-01_2022-07-01_ab12.parquet")
        pd.DataFrame({"time": tn.astype("datetime64[ns]"), "bid": bd_t, "ask": bd_t + 0.0001}).to_parquet(pth)
        for bs_ in (700, 1, 100000):
            part = read_ticks_bars(pth, batch=bs_)
            check(list(part.h) == list(whole.h) and np.allclose(part.o, whole.o) and np.allclose(part.hi, whole.hi) and np.allclose(part.lo, whole.lo) and np.allclose(part.c, whole.c),
                  "read_ticks_bars: batches of %d ticks give the bars of one go (a hour cut by a batch is joined)" % bs_)
        check(len(whole) > 3 and len(set(whole.h.tolist())) == len(whole), "the synthetic ticks span several hours, one bar per hour")
        import pyarrow.parquet as pq
        real_pf, seen_bs = pq.ParquetFile, []

        class _PF(real_pf):
            def iter_batches(self, batch_size=None, *a, **k):
                seen_bs.append(batch_size)
                return super().iter_batches(batch_size=batch_size, *a, **k)

        pq.ParquetFile = _PF
        try:
            read_ticks_bars(pth, batch=700)
        finally:
            pq.ParquetFile = real_pf
        check(seen_bs == [700], "read_ticks_bars: the batch size is the one asked for")
        # the monthly fallback of load_leg, with the minimum of months lowered to 2
        real_min = MIN_MONTHS
        globals()["MIN_MONTHS"] = 2
        try:
            dd2, rr2 = os.path.join(d, "duka"), os.path.join(d, "robo")
            os.makedirs(dd2)
            os.makedirs(rr2)
            half_n = n_t // 2
            for k, (a_, b_) in enumerate((("2022-06-01", "2022-07-01"), ("2022-07-01", "2022-08-01"))):
                sl = slice(0, half_n) if k == 0 else slice(half_n, n_t)
                pd.DataFrame({"time": tn[sl].astype("datetime64[ns]"), "bid": bd_t[sl], "ask": bd_t[sl] + 0.0001}).to_parquet(os.path.join(dd2, "AAABBB_%s_%s_%s.parquet" % (a_, b_, "ab%d2" % k)))
            robo_b = _bars(n=24 * 10, h0=100)
            _write_rates(os.path.join(rr2, "AAABBB_H1_2022-05-15_2026-07-15_cd34_rates.parquet"), robo_b)
            dm = duka_from_months("AAABBB", dd2)
            check(dm is not None and list(dm.h) == list(whole.h) and np.allclose(dm.c, whole.c) and np.allclose(dm.hi, whole.hi), "duka_from_months: the monthly slices joined give the bars of the whole tick stream, an hour cut at a slice edge included")
            ld = load_leg("AAABBB", dd2, rr2)
            check(ld is not None and list(ld[0].h) == list(whole.h) and len(ld[1]) == len(robo_b), "load_leg: without a Dukascopy hourly file the bars come from the monthly slices")
            globals()["MIN_MONTHS"] = 3
            check(duka_from_months("AAABBB", dd2) is None and load_leg("AAABBB", dd2, rr2) is None, "duka_from_months: fewer slices than the minimum is not a tape")
            globals()["MIN_MONTHS"] = 2
            _write_rates(os.path.join(dd2, "AAABBB_H1_2022-06-01_2026-07-15_ef56_rates.parquet"), _bars(n=24 * 10, h0=100, seed=9))
            ld2 = load_leg("AAABBB", dd2, rr2)
            duka_b = _bars(n=24 * 10, h0=100, seed=9)
            check(ld2 is not None and len(ld2[0]) == 24 * 10 and list(ld2[0].h) != list(whole.h) and np.allclose(ld2[0].c, duka_b.c) and not np.allclose(ld2[0].c, robo_b.c) and np.allclose(ld2[1].c, robo_b.c),
                  "load_leg: a Dukascopy hourly file of the window is preferred to the monthly slices, and the Robo side is the Robo file")
            check(load_leg("AAABBB", dd2, os.path.join(d, "no_robo_dir")) is None, "load_leg: a missing Robo directory gives None")
            os.remove(os.path.join(rr2, "AAABBB_H1_2022-05-15_2026-07-15_cd34_rates.parquet"))
            check(load_leg("AAABBB", dd2, rr2) is None, "load_leg: no Robo file, no pair")
        finally:
            globals()["MIN_MONTHS"] = real_min
    check(MIN_MONTHS == 40 and MONTH_DAYS == 31, "the constants of the monthly fallback are the registered ones")
    check(LEVEL == ("range_mean", "vol_h", "jump_yr", "exc120_q99", "exc480_q99", "exc480_q999", "span"), "LEVEL: the seven raw level features")
    # files and run
    with tempfile.TemporaryDirectory() as d:
        dd, rr = os.path.join(d, "duka"), os.path.join(d, "robo")
        os.makedirs(dd)
        os.makedirs(rr)
        win0, win1 = ET.WIN["ours"]
        _write_rates(os.path.join(dd, "AAABBB_H1_%s_%s_%s_rates.parquet" % (win0, win1, "ab12")), bd)
        _write_rates(os.path.join(rr, "AAABBB_H1_2022-05-15_%s_%s_rates.parquet" % (win1, "cd34")), br)
        _write_rates(os.path.join(rr, "AAABBB_H1_2022-05-15_2022-07-23_ef56_rates.parquet"), half)
        _write_rates(os.path.join(rr, "CCCDDD_H1_2022-05-15_%s_%s_rates.parquet" % (win1, "cd34")), br)
        pair = load_leg("AAABBB", dd, rr)
        check(pair is not None and len(pair[0]) == len(bd) and len(pair[1]) == len(br), "load_leg: the Dukascopy file of the window and the WIDEST Robo file")
        check(load_leg("CCCDDD", dd, rr) is None and load_leg("ZZZZZZ", dd, rr) is None and load_leg("AAABBB", os.path.join(d, "none"), rr) is None, "load_leg: a leg without the Dukascopy file, an unknown leg or a missing directory give None")
        e3 = _write(d, "e3.txt", _E3_GAP)
        out = os.path.join(d, "out.txt")
        t1, w1 = run(write=True, loader=lambda s: load_leg(s, dd, rr), e3_path=e3, out_path=out, legs=("AAABBB", "CCCDDD"))
        check(w1 is True and io.open(out, encoding="utf-8").read() == t1 and "ПРОПУЩЕНЫ (нет часовых баров Dukascopy на окне ours или баров Робо): CCCDDD" in t1 and "AAABBB" in t1 and "0.229" in t1, "run(): the report is built and written, the leg without a tape is named, the gaps come from the given E3 report")
        out2 = os.path.join(d, "out2.txt")
        t2, w2 = run(write=False, loader=lambda s: load_leg(s, dd, rr), e3_path=e3, out_path=out2, legs=("AAABBB",))
        check(w2 is False and not os.path.exists(out2) and t2.startswith("T-576 / E3"), "run(write=False): the text and no file")
        t3, w3 = run(write=True, loader=lambda s: None, e3_path=e3, out_path=os.path.join(d, "no.txt"), legs=("AAABBB", "CCCDDD"))
        check(w3 is False and t3.startswith("НЕТ ДАННЫХ") and "AAABBB, CCCDDD" in t3 and not os.path.exists(os.path.join(d, "no.txt")), "run(): no leg at all builds nothing and names the legs")
        t4, w4 = run(write=False, loader=lambda s: (bd, ET.Bars(np.array([10 ** 9]), np.array([1.0]), np.array([1.0]), np.array([1.0]), np.array([1.0]))), e3_path=e3, legs=("AAABBB",))
        check(w4 is False and t4.startswith("НЕТ ДАННЫХ"), "run(): a leg whose tapes share no hour is skipped")
        t5, _w5 = run(write=False, loader=lambda s: load_leg(s, dd, rr), e3_path=os.path.join(d, "missing_e3.txt"), legs=("AAABBB",))
        check(t5.startswith("T-576 / E3") and "3. ДОЛЯ РАЗРЫВА ЭПОХ" in t5, "run(): without the E3 report the table still builds (no gap column)")
        # main with run() replaced
        calls = []
        real = globals()["run"]
        globals()["run"] = lambda **kw: (calls.append(kw) or ("TEXT\n", kw["write"]))
        try:
            outs = []
            for argv in (["--report", "--no-write"], ["--report"], []):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = main(argv)
                outs.append((rc, buf.getvalue()))
        finally:
            globals()["run"] = real
        check(calls == [{"write": False}, {"write": True}] and [o[0] for o in outs] == [0, 0, 0], "main(): --no-write gives write=False, --report write=True, no flag runs nothing")
        check("TEXT" in outs[0][1] and "[written]" not in outs[0][1] and "[written]" in outs[1][1] and "usage" in outs[2][1], "main(): the text, the 'written' line only when a file was written, the help without a flag")
    check(LEGS == ("AUDCAD", "GBPCHF", "USDJPY") and set(LEVEL) <= set(ET.FEATURES) and SLACK_DAYS == 10 and WINDOW == ("2022-06-01", "2026-07-15"), "the constants are the registered ones")
    for b in bad:
        print("FAIL:", b)
    print("t576_tape_features self-test: %s (%d checks)" % ("OK" if not bad else "FAILED %d" % len(bad), n[0]))
    return 1 if bad else 0


def _write(d, name, text):
    p = os.path.join(d, name)
    with io.open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, wrote = run(write=not a.no_write)
        print(text)
        if wrote:
            print("[written] %s" % OUT_TXT)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
