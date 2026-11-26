# -*- coding: utf-8 -*-
"""T-587b: is there a DRIFT BY THE HOUR OF THE DAY? Ten pairs, hourly bars, UTC, three eras (11.10.2026).

WHY. The project studied the hour of the day only as the depth and the fatality of grid cycles (T-192, T-380), never as a
drift of the price and never as an income by the hour of entry; no entry window of the day was ever switched on (zero
cards of 169 033 in docs/reports/T427_knob_census.txt). If the market paid for being long or short in one hour of the
day by more than the spread, a grid could be told to trade then. This screen asks the plain question on prices that lie on
the disk: does the mean return of one UTC hour of the day differ from zero by more than noise, and does the same cell
(pair, hour) repeat in another era?

THE MEASURE (registered in docs/tasks.yaml T-587 before any count; nothing is tuned). THE DATA are the MID prices of the
minute grids that scripts/t584_step_scale_audit.py builds from the ticks (Dukascopy monthly files for the early and mid
eras, the Robo tape for ours). The first version of this screen read the hourly BID bars of the rates files and found
a huge 'drift' at the 21-22 UTC rollover hours in all eras: the spread widens there and a bid bar moves with it, which
is not a price drift anybody can earn - so the hourly return is now the change of the MID between two full-hour starts of
the stored clock inside one session (a session ends at a gap of more than 90 minutes; an hour that would leave the session
is dropped). The stored clock of BOTH tapes is the broker server clock (Eastern European, +2 in winter, +3 in summer, the
European rule, scripts/fetch_dukascopy_ticks.py:101; measured here again: the volatility of the stored hours peaks at
15-17 on both tapes) and is converted to UTC. For each of the 24 UTC hours: the mean return in pips, its standard error
clustered by week (Monday-aligned UTC weeks), t = mean / se, the mean spread of that hour in pips and the drift in SPREADS
(mean / mean spread). Eras are those of T-584: early 2010-05-20..2014-12-01 (the monthly tick files begin in 2010-05, so
the registered '2008-2014' is not available on ticks), mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15. Pairs: the
ten with Dukascopy history AND our own tape: AUDCAD EURCAD EURUSD GBPCAD GBPCHF GBPNZD NZDCHF NZDUSD USDCAD USDJPY (the
eleventh pair of the registration has no Dukascopy history).

THE REGISTERED READING (predict_1011q (b)): no cell (pair, hour) holds at |t| >= 3.5 in BOTH the early and our era with
the same sign; the mean |drift| of a cell is below 0.2 spread. ADDED BEFORE THE COUNT (not tuned afterwards): the block
null by weeks, the Holm step-down over the 240 cells of an era, and the correlation of the drift vector between eras.

THE BLOCK NULL. The hour labels of every week are shifted by one random cyclic offset 0..23 (the SAME offset for all
ten pairs of that week, so the cross-pair structure and the volatility clustering of the week stay), and the 24 t of
every pair are recomputed; the maximum |t| over all pairs and hours of an era, over B shifts, gives the family-wise p of
the observed maximum. The era-to-era correlation of the 240 drifts (in spreads) is read against the same kind of null:
the 23 non-trivial cyclic shifts of the hour axis of one era.

FOUND BY THE INDEPENDENT READER (docs/reports/T587_reader_recount.txt, 11.10 night; the report prints them): the standard errors are clustered by Monday-aligned UTC weeks with no small-sample factor; the hourly cache
records the version of the grid builder (grid_builder_sha1) and the report says whether it is the current one; the registered cut of 0.2 spread for the mean |drift| lies below the noise floor of the screen;
the replication rule needs BOTH eras, so its joint power is the product of the two powers; every cell of an era sees the same synthetic tapes (t is scale-free), so the false-alarm column is one number per era.

THE CONTROL (accept 2). A synthetic pair with the hourly sd and the spread of a REAL cell and its number of weeks, a
planted drift in ONE hour of 0.3, 0.6, 1.0, 1.5 spread, 20 draws each: the share of draws in which that hour reaches
|t| >= 3.5 with the right sign. A drift of 0.3 spread is seen only where the sd of an hourly return is small against
the spread (the standard error of a mean over ~1000 days is sd / 32); where it is not seen the answer of the screen is
'not distinguishable', not 'no' (the killing condition of the registration).

    python -X utf8 scripts/t587_hour_drift.py --prepare            # 30 cells from the ticks (about 15 minutes, resumable, logs/t587_hours)
    python -X utf8 scripts/t587_hour_drift.py --report [--no-write]
    python -X utf8 scripts/t587_hour_drift.py --self-test
"""
# table:ok - the rows are statistics of hours of the day, there is no baseline arm to pair with; the count of days and the spread stand in every row
# rank:ok - the top cells are listed for the reader only; nothing is selected by them: the registered reading and the family-wise null are computed over ALL cells
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import io
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T587_hour_drift.txt")
PAIRS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
ERAS = ("early", "mid", "ours")
CACHE = os.path.join(ROOT, "logs", "t587_hours")
T_CUT = 3.5                                       # the registered |t|
SPREAD_CUT = 0.2                                  # the registered mean |drift| in spreads
BOOT = 1000                                       # block-null shifts per era
CONTROL_LEVELS = (0.3, 0.6, 1.0, 1.5)             # planted drift, spreads
CONTROL_DRAWS = 20
FRESH_DRAWS = 600                                 # fresh null tapes per era for the false-alarm rate
FRESH_SEED = 9587
HOURS = 24


def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


# --- time: server clock of the bars -> UTC, weeks, eras -------------------------------------------------------

def last_sunday(y: int, m: int) -> dt.date:
    d = dt.date(y, m, calendar.monthrange(y, m)[1])
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def summer_window_server(y: int) -> tuple[int, int]:
    """Server-clock epochs [start, end) of the summer time of year y. The change is at 01:00 UTC on the last Sunday of March
    (the server clock jumps from 02:59 to 04:00, so the first summer hour is 04:00 = 01:00 UTC + 3 h) and back at 01:00 UTC on
    the last Sunday of October (the server clock leaves summer at 04:00 and repeats 03:00-03:59: that hour is read as winter)."""
    s = calendar.timegm((y, 3, last_sunday(y, 3).day, 1, 0, 0)) + 3 * 3600
    e = calendar.timegm((y, 10, last_sunday(y, 10).day, 1, 0, 0)) + 3 * 3600
    return s, e


def server_to_utc(t_server: np.ndarray) -> np.ndarray:
    """UTC epoch seconds of server-clock epoch seconds (EET +2, EEST +3 by the European rule)."""
    t = np.asarray(t_server, dtype=np.int64)
    off = np.full(t.shape, 2, dtype=np.int64)
    if t.size:
        for y in range(time.gmtime(int(t.min())).tm_year - 1, time.gmtime(int(t.max())).tm_year + 2):
            s, e = summer_window_server(y)
            off[(t >= s) & (t < e)] = 3
    return t - off * 3600


def hour_of(utc: np.ndarray) -> np.ndarray:
    return ((np.asarray(utc, dtype=np.int64) // 3600) % HOURS).astype(np.int64)


def week_of(utc: np.ndarray) -> np.ndarray:
    """Monday-aligned week number (1970-01-01 was a Thursday)."""
    return (np.asarray(utc, dtype=np.int64) // 86400 + 3) // 7


# --- the statistics --------------------------------------------------------------------------------------------

def hour_stats(h: np.ndarray, w: np.ndarray, r: np.ndarray, s: np.ndarray, n_weeks: int) -> dict:
    """Per hour of the day: count, mean return, standard error clustered by week, t, mean spread. `w` are week ids 0..n_weeks-1."""
    key = w * HOURS + h
    S = np.bincount(key, weights=r, minlength=n_weeks * HOURS).reshape(n_weeks, HOURS)
    N = np.bincount(key, minlength=n_weeks * HOURS).reshape(n_weeks, HOURS).astype(float)
    n = N.sum(axis=0)
    mean = np.where(n > 0, S.sum(axis=0) / np.maximum(n, 1.0), 0.0)
    resid = S - N * mean
    se = np.where(n > 0, np.sqrt((resid ** 2).sum(axis=0)) / np.maximum(n, 1.0), 0.0)
    t = np.where(se > 0, mean / np.where(se > 0, se, 1.0), 0.0)
    sp = np.bincount(h, weights=s, minlength=HOURS) / np.maximum(np.bincount(h, minlength=HOURS), 1)
    return dict(n=n, mean=mean, se=se, t=t, spread=sp)


def normal_p(t: float) -> float:
    return math.erfc(abs(t) / math.sqrt(2.0))


def holm_adjust(p: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the order of the input."""
    m = len(p)
    order = sorted(range(m), key=lambda i: p[i])
    out = [0.0] * m
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * p[i]))
        out[i] = run
    return out


def shifted_max_t(cells: list, n_weeks: int, rng) -> float:
    """One block-null replicate: a common cyclic offset per week for all pairs; the maximum |t| over pairs and hours."""
    sh = rng.integers(0, HOURS, size=n_weeks)
    best = 0.0
    for h, w, r, s in cells:
        t = hour_stats((h + sh[w]) % HOURS, w, r, s, n_weeks)["t"]
        best = max(best, float(np.abs(t).max()))
    return best


def null_p_of_max(observed: float, cells: list, n_weeks: int, reps: int, seed: int) -> tuple[float, float]:
    """(family-wise p of the observed maximum |t|, the 95th percentile of the null maxima)."""
    rng = np.random.default_rng(seed)
    mx = np.array([shifted_max_t(cells, n_weeks, rng) for _ in range(reps)])
    return (1.0 + float((mx >= observed).sum())) / (reps + 1.0), float(np.percentile(mx, 95))


def corr(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / den) if den > 0 else 0.0


def era_corr(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Correlation of two (pairs, 24) drift arrays and its p against the 23 non-trivial cyclic shifts of the hour axis of x."""
    r0 = corr(x.ravel(), y.ravel())
    null = [corr(np.roll(x, k, axis=1).ravel(), y.ravel()) for k in range(1, HOURS)]
    return r0, (1.0 + sum(1 for v in null if abs(v) >= abs(r0))) / (len(null) + 1.0)


def replicated(res: dict, a: str = "early", b: str = "ours", cut: float = T_CUT) -> list:
    """The cells (pair, UTC hour, t in era a, t in era b) that hold at |t| >= cut in BOTH eras with the same sign (the registered rule: early and ours at T_CUT)."""
    out = []
    for sym in PAIRS:
        te, to = res["stats"][a][sym]["t"], res["stats"][b][sym]["t"]
        for hr in range(HOURS):
            if abs(te[hr]) >= cut and abs(to[hr]) >= cut and te[hr] * to[hr] > 0:
                out.append((sym, hr, float(te[hr]), float(to[hr])))
    return out


def chance_cells(cut: float, n_eras: int, cells: int = 240) -> float:
    """The number of cells expected by chance with |t| >= cut and the SAME sign in all n_eras independent eras (normal tails): cells * 2 * (P(Z >= cut))^n_eras."""
    return cells * 2.0 * (0.5 * math.erfc(cut / math.sqrt(2.0))) ** n_eras


def same_sign_all_eras(res: dict, cut: float = 2.0) -> list:
    """Cells (pair, UTC hour, t early, t mid, t ours) with |t| >= cut and one sign in all three eras - a DESCRIPTION after the count, outside the registration."""
    out = []
    for sym in PAIRS:
        ts = [res["stats"][e][sym]["t"] for e in ERAS]
        for hr in range(HOURS):
            v = [float(x[hr]) for x in ts]
            if all(abs(x) >= cut for x in v) and (all(x > 0 for x in v) or all(x < 0 for x in v)):
                out.append((sym, hr) + tuple(v))
    return out


def noise_floor_spreads(res: dict) -> float:
    """The mean |drift| of a cell in spreads that pure noise alone would give: E|N(0, se)| = se * sqrt(2 / pi), in spreads of the hour, averaged over all cells (the registered cut of 0.2 spread lies below it)."""
    vals = [math.sqrt(2.0 / math.pi) * res["stats"][e][s_]["se"] / np.maximum(res["stats"][e][s_]["spread"], 1e-9) for e in ERAS for s_ in PAIRS]
    return float(np.mean(vals))


def joint_power(ctrl: dict) -> dict:
    """The power of the registered two-era rule (|t| >= T_CUT in BOTH the early and our era, one sign): the product of the powers of the early and our cell of one pair at the same planted drift
    (independent eras). {pairs: pairs with both rows, counts: per level the pairs with a joint power of at least 0.9, never: pairs that never reach it}."""
    by = {}
    for row in ctrl["rows"]:
        by.setdefault(row["pair"], {})[row["era"]] = row["power"]
    pairs = sorted(p for p, v in by.items() if "early" in v and "ours" in v)
    joint = {p: [a * b for a, b in zip(by[p]["early"], by[p]["ours"])] for p in pairs}
    counts = [sum(1 for p in pairs if joint[p][i] >= 0.9) for i in range(len(CONTROL_LEVELS))]
    return dict(pairs=len(pairs), counts=counts, never=[p for p in pairs if joint[p][-1] < 0.9], joint=joint)


def grid_builder_sha1() -> str:
    """A short hash of the source of the functions that build the minute grid from the ticks (scripts/t584_step_scale_audit.py): the cache of hourly arrays says which version made it."""
    import hashlib
    import inspect
    import t584_step_scale_audit as T
    parts = []
    for name in ("minute_reduce", "merge_minutes", "to_grid", "quote_ok", "read_minutes", "build_grid", "era_files"):
        f = getattr(T, name, None)
        try:
            parts.append(inspect.getsource(f))
        except (OSError, TypeError):
            parts.append("%s=%r" % (name, f))                                  # no source (a stand-in in a test): the name and the repr
    return hashlib.sha1("".join(parts).encode("utf-8")).hexdigest()[:12]


def cache_versions() -> list:
    """The versions of the grid builder that made the cached cells ('нет' for a cell without the field)."""
    out = set()
    for sym in PAIRS:
        for e in ERAS:
            with np.load(cell_path(sym, e)) as z:
                out.add(str(z["v"][0]) if "v" in z.files else "нет")
    return sorted(out)


def rollover_share(res: dict, e: str) -> tuple[int, int, int]:
    """(cells with |t| >= T_CUT in era e, those at 21-23 UTC, those whose drift is also at least one spread) - a DESCRIPTION written after
    the count, not a rule: the rollover hours are where the spread blows up and a mid can move without any earnable drift."""
    n = roll = big = 0
    for sym in PAIRS:
        st = res["stats"][e][sym]
        for hr in range(HOURS):
            if abs(float(st["t"][hr])) >= T_CUT:
                n += 1
                roll += 1 if hr in (21, 22, 23) else 0
                big += 1 if abs(float(st["mean"][hr])) >= float(st["spread"][hr]) else 0
    return n, roll, big


def min_detectable_spreads(se: np.ndarray, spread: np.ndarray) -> float:
    """Median over hours of the drift (in spreads of that hour) that reaches |t| = T_CUT."""
    ok = (se > 0) & (spread > 0)
    return float(np.median(T_CUT * se[ok] / spread[ok])) if ok.any() else float("nan")


# --- the planted-drift control ---------------------------------------------------------------------------------

def synth_weeks(rng, n_weeks: int, sd: float, spread: float, plant_hour: int | None, plant: float):
    """Hourly bars of n_weeks Monday-Friday weeks (24 bars a day, 120 a week) as arrays (hour, week, return, spread); the return
    of the planted hour has the mean `plant` pips on top of N(0, sd)."""
    n = n_weeks * 120
    h = np.tile(np.arange(HOURS), n_weeks * 5)
    w = np.repeat(np.arange(n_weeks), 120)
    r = rng.normal(0.0, sd, n)
    if plant_hour is not None:
        r = r + np.where(h == plant_hour, plant, 0.0)
    return h, w, r, np.full(n, spread)


def control_power(sd: float, spread: float, n_weeks: int, level: float, draws: int = CONTROL_DRAWS, hour: int = 14, seed: int = 587) -> float:
    """Share of draws in which the planted hour reaches t >= T_CUT with the right sign."""
    hit = 0
    for d in range(draws):
        rng = np.random.default_rng(seed + d)
        h, w, r, s = synth_weeks(rng, n_weeks, sd, spread, hour, level * spread)
        if hour_stats(h, w, r, s, n_weeks)["t"][hour] >= T_CUT:
            hit += 1
    return hit / draws


def null_rate(sd: float, spread: float, n_weeks: int, draws: int = CONTROL_DRAWS, seed: int = 1587) -> float:
    """Share of null draws in which ANY of the 24 hours reaches |t| >= T_CUT."""
    hit = 0
    for d in range(draws):
        h, w, r, s = synth_weeks(np.random.default_rng(seed + d), n_weeks, sd, spread, None, 0.0)
        if np.abs(hour_stats(h, w, r, s, n_weeks)["t"]).max() >= T_CUT:
            hit += 1
    return hit / draws


# --- reading: hourly MID returns from the minute grids of T-584 ------------------------------------------------------

def hourly_from_grid(grid: dict, pip: float):
    """Hourly MID returns of a minute grid: for every full hour of the stored (server) clock whose next hour also starts inside
    the same session, the change of the mid between the two hour starts in pips and the mean spread of the hour in pips.
    Returns (server-clock epoch seconds of the hour start, return, spread)."""
    mid, spr, ep, bounds = grid["mid"], grid["spr"], grid["epoch"], grid["bounds"]
    ts, rs, ss = [], [], []
    for s0, s1 in bounds:
        e = ep[s0:s1]
        first = np.flatnonzero(e % 60 == 0)
        first = first[first + 60 < s1 - s0]
        if first.size == 0:
            continue
        csum = np.concatenate(([0.0], np.cumsum(spr[s0:s1])))
        ts.append(e[first] * 60)
        rs.append((mid[s0 + first + 60] - mid[s0 + first]) / pip)
        ss.append((csum[first + 60] - csum[first]) / 60.0 / pip)
    if not ts:
        return np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0)
    return np.concatenate(ts).astype(np.int64), np.concatenate(rs), np.concatenate(ss)


def cell_path(sym: str, era: str) -> str:
    return os.path.join(CACHE, "%s_%s.npz" % (sym, era))


def prepare_cell(sym: str, era: str, force: bool = False):
    """The hourly arrays of one (pair, era) cell: from the cache, or built from the ticks (the heavy part) and cached."""
    path = cell_path(sym, era)
    if os.path.exists(path) and not force:
        z = np.load(path)
        return z["t"], z["r"], z["s"]
    import t584_step_scale_audit as T
    t, r, s = hourly_from_grid(T.build_grid(sym, era), pip_of(sym))
    os.makedirs(CACHE, exist_ok=True)
    tmp = path[:-4] + ".tmp.npz"
    np.savez(tmp, t=t, r=r, s=s, v=np.array([grid_builder_sha1()]))
    os.replace(tmp, path)
    return t, r, s


def load_cells() -> dict:
    """{pair: {era: (stored-clock seconds, return, spread)}} from the cache; a missing cell is an error (run --prepare)."""
    out = {}
    for sym in PAIRS:
        out[sym] = {}
        for e in ERAS:
            p = cell_path(sym, e)
            if not os.path.exists(p):
                raise FileNotFoundError("cell %s %s is not prepared: run --prepare" % (sym, e))
            z = np.load(p)
            out[sym][e] = (z["t"], z["r"], z["s"])
    return out


def era_cells(per_pair: dict) -> tuple[dict, dict]:
    """{era: [(pair, hour array, week id array, return, spread)]} with week ids compressed per era, and {era: number of weeks}."""
    raw = {e: [] for e in ERAS}
    for sym, eras in per_pair.items():
        for e in ERAS:
            t_server, ret, spr = eras[e]
            utc = server_to_utc(t_server)
            raw[e].append((sym, hour_of(utc), week_of(utc), ret, spr))
    cells, nweeks = {}, {}
    for e in ERAS:
        allw = np.unique(np.concatenate([c[2] for c in raw[e]]))
        nweeks[e] = int(allw.size)
        cells[e] = [(sym, h, np.searchsorted(allw, w), r, s) for sym, h, w, r, s in raw[e]]
    return cells, nweeks


# --- the report ----------------------------------------------------------------------------------------------------

def analyse(per_pair: dict, boot: int = BOOT, seed: int = 5871) -> dict:
    cells, nweeks = era_cells(per_pair)
    res: dict = {"nweeks": nweeks, "stats": {}, "era": {}, "boot": boot}
    for e in ERAS:
        res["stats"][e] = {}
        for sym, h, w, r, s in cells[e]:
            res["stats"][e][sym] = hour_stats(h, w, r, s, nweeks[e])
        syms = [sym for sym, *_ in cells[e]]
        t_all = np.array([res["stats"][e][sy]["t"] for sy in syms])
        obs = float(np.abs(t_all).max())
        pm, q95 = null_p_of_max(obs, [(h, w, r, s) for _sy, h, w, r, s in cells[e]], nweeks[e], boot, seed + ERAS.index(e))
        flat_p = [normal_p(float(v)) for v in t_all.ravel()]
        adj = holm_adjust(flat_p)
        res["era"][e] = dict(syms=syms, max_t=obs, p_max=pm, null95=q95, holm_hits=sum(1 for a in adj if a < 0.05), cells=len(flat_p))
    return res


def drift_spreads(res: dict, e: str, pairs) -> np.ndarray:
    return np.array([res["stats"][e][p]["mean"] / np.maximum(res["stats"][e][p]["spread"], 1e-9) for p in pairs])


def render(res: dict, ctrl: dict) -> str:
    L = []
    w = L.append
    w("T-587b: ДРЕЙФ ЦЕНЫ ПО ЧАСУ СУТОК (scripts/t587_hour_drift.py, %s)" % time.strftime("%Y-%m-%d %H:%M"))
    w("ПРОИСХОЖДЕНИЕ: профиль нет (минутные середины цены из тиков Dukascopy 2010-05-20..2022-05-01 и ленты Робо 2022-06-01..2026-07-15, часовой ход = изменение середины между началами двух полных часов внутри сессии; прогонов движка не было); пар %d, часов суток 24, эпох 3; часы ленты серверные (EET +2 зимой, +3 летом) переведены в UTC" % len(PAIRS))
    w("")
    w("ПРАВИЛО ДО СЧЁТА (docs/tasks.yaml T-587, predict_1011q (б)): ни одна клетка (пара, час) не держится при |t| не меньше %.1f одновременно в ранней и в нашей эпохах с тем же знаком; средний модуль дрейфа клетки меньше %.1f спреда. ДОБАВЛЕНО ДО СЧЁТА: блочный нуль по неделям (метка часа каждой недели сдвигается на общее случайное число часов для всех пар), поправка Холма на клетки эпохи, корреляция дрейфов между эпохами." % (T_CUT, SPREAD_CUT))
    w("ОТКЛОНЕНИЯ ОТ ЗАПИСИ (accept 1 T-587): пар %d вместо 11 (у одиннадцатой нет истории Dukascopy), ранняя эпоха начинается 2010-05-20, а не 2008 (месячные файлы тиков Dukascopy с 2010-05): недель %d вместо около 365, стандартные ошибки ранней эпохи примерно на четверть шире записанных; если одиннадцатая пара - золото, самый известный рынок внутридневной структуры вне экрана. Часы всех трёх лент серверные (EET/EEST, правило ЕС): проверено по объёму, ролловеру и закрытию недели (читатель, T587_reader_recount.txt)." % (len(PAIRS), res["nweeks"]["early"]))
    if res.get("cache_versions") is not None:
        cv, now_v = res["cache_versions"], res.get("builder_now")
        w("ПОСТРОИТЕЛЬ МИНУТНЫХ СЕТОК: кэш часов построен версией %s; сейчас %s - %s" % (", ".join(cv), now_v or "не вычислена", "СОВПАДАЕТ" if (now_v and cv == [now_v]) else "РАСХОДИТСЯ (пересчитать --prepare --force)"))
    w("")
    w("1. ЭПОХИ: ЧИСЛО НЕДЕЛЬ, НАИБОЛЬШИЙ |t| ПО ВСЕМ КЛЕТКАМ (пары x 24 часа), СЕМЕЙНОЕ p ЭТОГО МАКСИМУМА ПО БЛОЧНОМУ НУЛЮ, КЛЕТКИ С ПОПРАВКОЙ ХОЛМА ниже 0.05")
    w("   %-6s %7s %9s %12s %14s %10s" % ("эпоха", "недель", "макс |t|", "p максимума", "95% нуля, |t|", "Холм <0.05"))
    for e in ERAS:
        q = res["era"][e]
        w("   %-6s %7d %9.2f %12s %14.2f %6d из %d" % (e, res["nweeks"][e], q["max_t"], ("<%.3f" % (1.0 / (res.get("boot", BOOT) + 1))) if q["p_max"] <= 1.0 / (res.get("boot", BOOT) + 1) + 1e-12 else "%.3f" % q["p_max"], q["null95"], q["holm_hits"], q["cells"]))
    w("")
    w("2. ПО ПАРАМ: средний |дрейф| часа в спредах, клетки с |t| не меньше %.1f, наименьший различимый дрейф (медиана часов, %.1f стандартных ошибок) в спредах" % (T_CUT, T_CUT))
    w("   %-7s " % "пара" + " ".join("%-26s" % ("%s: |дрейф| / клеток / различимый" % e) for e in ERAS))
    for sym in PAIRS:
        cols = []
        for e in ERAS:
            st = res["stats"][e][sym]
            dr = np.abs(st["mean"]) / np.maximum(st["spread"], 1e-9)
            cols.append("%-26s" % ("%.3f / %2d / %.2f" % (float(dr.mean()), int((np.abs(st["t"]) >= T_CUT).sum()), min_detectable_spreads(st["se"], st["spread"]))))
        w("   %-7s " % sym + " ".join(cols))
    w("")
    w("3. ПОВТОР В ДРУГОЙ ЭПОХЕ (клетки с |t| не меньше %.1f в ранней и нашей, один знак) и КОРРЕЛЯЦИЯ ДРЕЙФОВ (в спредах, 240 клеток) между эпохами" % T_CUT)
    rep = replicated(res)
    w("   клеток, держащихся в ранней и нашей эпохах: %d %s" % (len(rep), ", ".join("%s %02d UTC (t %+.1f / %+.1f)" % x for x in rep)))
    for a, b in (("early", "ours"), ("mid", "ours"), ("early", "mid")):
        r0, p0 = era_corr(drift_spreads(res, a, PAIRS), drift_spreads(res, b, PAIRS))
        w("   корреляция дрейфов %-5s - %-5s: %+.3f (p по сдвигам оси часов %.3f)" % (a, b, r0, p0))
    mean_abs = float(np.mean([np.abs(res["stats"][e][s_]["mean"]) / np.maximum(res["stats"][e][s_]["spread"], 1e-9) for e in ERAS for s_ in PAIRS]))
    w("   средний модуль дрейфа клетки по всем 720 клеткам: %.3f спреда; чистый шум один дал бы %.3f (стандартные ошибки часов в спредах), поэтому записанная граница %.1f спреда лежит НИЖЕ шума и пункт 'меньше %.1f' ничего не говорит о дрейфе" % (mean_abs, noise_floor_spreads(res), SPREAD_CUT, SPREAD_CUT))
    w("")
    w("   ОПИСАНИЕ ПОСЛЕ СЧЁТА (не правило, ничего по нему не выбирается): клетки с |t| не меньше %.1f по эпохам - всего / из них в часы ролловера 21-23 UTC (там спред раздувается и середина двигается без заработка) / из них с дрейфом не меньше одного спреда:" % T_CUT)
    for e in ERAS:
        n_, r_, b_ = rollover_share(res, e)
        w("      %-5s %2d / %2d / %2d" % (e, n_, r_, b_))
    em35, em25 = replicated(res, "early", "mid", T_CUT), replicated(res, "early", "mid", 2.5)
    w("   ОПИСАНИЕ ПОСЛЕ СЧЁТА, ПОВТОР ВНУТРИ ОДНОГО ПОСТАВЩИКА (early - mid, обе Dukascopy): клеток с |t| не меньше %.1f и одним знаком %d%s (случайно ожидается %.3f); с |t| не меньше 2.5 и одним знаком %d (случайно %.3f). Повтор early - ours (Dukascopy и лента Робо): %d. Не повторяется именно переход к ленте Робо." % (
        T_CUT, len(em35), (" (" + ", ".join("%s %02d UTC (t %+.2f / %+.2f)" % x for x in em35) + ")") if em35 else "", chance_cells(T_CUT, 2), len(em25), chance_cells(2.5, 2), len(rep)))
    ss = same_sign_all_eras(res, 2.0)
    w("   клеток с одним знаком и |t| не меньше 2 во всех трёх эпохах: %d%s (случайно ожидается %.3f); это описание вне регистрации, размеры 0.5-1.2 пункта лежат ниже любого круга издержек, эдж не следует" % (
        len(ss), (" (" + ", ".join("%s %02d UTC (t %+.2f / %+.2f / %+.2f)" % x for x in ss) + ")") if ss else "", chance_cells(2.0, 3)))
    w("")
    w("4. НАИБОЛЬШИЕ КЛЕТКИ ПО |t| В КАЖДОЙ ЭПОХЕ (для читателя; ничего по ним не выбирается) - пара, час UTC, t, дрейф в пунктах и в спредах")
    for e in ERAS:
        rows = []
        for sym in PAIRS:
            st = res["stats"][e][sym]
            for hr in range(HOURS):
                rows.append((abs(float(st["t"][hr])), sym, hr, float(st["t"][hr]), float(st["mean"][hr]), float(st["mean"][hr] / max(st["spread"][hr], 1e-9))))
        rows.sort(reverse=True)
        w("   %-5s " % e + "; ".join("%s %02d: t %+.2f, %+.2f п, %+.2f спр" % (r_[1], r_[2], r_[3], r_[4], r_[5]) for r_ in rows[:4]))
    w("")
    w("5. КОНТРОЛЬ ЧУВСТВИТЕЛЬНОСТИ (синтетика: недели с шумом того же разброса и спреда, что у настоящей клетки, и заложенный дрейф в ОДИН час; доля из %d лент, где этот час даёт t не меньше %.1f с верным знаком)" % (CONTROL_DRAWS, T_CUT))
    w("   %-7s %-5s %6s %8s %7s " % ("пара", "эпоха", "недель", "sd часа", "спред") + " ".join("%7s" % ("%.1f спр." % lv) for lv in CONTROL_LEVELS) + "   ложных")
    for row in ctrl["rows"]:
        w("   %-7s %-5s %6d %8.2f %7.2f " % (row["pair"], row["era"], row["weeks"], row["sd"], row["spread"]) + " ".join("%7.2f" % v for v in row["power"]) + "   %.2f" % row["null"])
    pw = [row["power"][0] for row in ctrl["rows"]]
    w("   на заложенном 0.3 спреда: клеток с мощностью не ниже 0.9 - %d из %d; медиана мощности %.2f" % (sum(1 for v in pw if v >= 0.9), len(pw), float(np.median(pw))))
    w("   клеток с мощностью не ниже 0.9 по уровням заложенного дрейфа: " + "; ".join("%.1f спр. - %d из %d" % (lv, sum(1 for row in ctrl["rows"] if row["power"][i] >= 0.9), len(ctrl["rows"])) for i, lv in enumerate(CONTROL_LEVELS)))
    jp_ = joint_power(ctrl)
    w("   СОВМЕСТНАЯ МОЩНОСТЬ ПРАВИЛА ДВУХ ЭПОХ (|t| не меньше %.1f в ранней И в нашей эпохах с одним знаком = произведение мощностей одной пары в двух эпохах при том же заложенном дрейфе в спредах): пар с обеими эпохами в контроле %d; пар с совместной мощностью не ниже 0.9: %s; не достигают её и на %.1f спреда: %s" % (
        T_CUT, jp_["pairs"], "; ".join("%.1f спр. - %d" % (lv, jp_["counts"][i]) for i, lv in enumerate(CONTROL_LEVELS)), CONTROL_LEVELS[-1], ", ".join(jp_["never"]) or "никто"))
    w("   поэтому 'ни одна клетка не держится' ожидаемо при любом истинном дрейфе ниже примерно одного спреда и для дешёвых пар при любом проверенном размере: правило двух эпох не подтверждаемо там, а не опровергает дрейф")
    if ctrl.get("fresh_null"):
        w("   ложные тревоги синтетики (любой из 24 часов при |t| не меньше %.1f): колонка 'ложных' выше - один и тот же набор из %d лент на всех клетках эпохи (t не зависит от масштаба), то есть одно число на эпоху; на %d свежих лентах: %s" % (
            T_CUT, CONTROL_DRAWS, FRESH_DRAWS, ", ".join("%s %.3f" % (e, v) for e, v in ctrl["fresh_null"].items())))
    w("")
    w("6. ПРОВЕРКА ПРЕДСКАЗАНИЯ predict_1011q (б) и (в) (записано ДО счёта)")
    q_rep = len(rep) == 0
    w("   (б) ни одна клетка не держится в ранней и нашей эпохах: %s (держатся %d); средний модуль дрейфа меньше %.1f спреда: %s (%.3f)" % ("СБЫЛОСЬ" if q_rep else "МИМО", len(rep), SPREAD_CUT, "СБЫЛОСЬ" if mean_abs < SPREAD_CUT else "МИМО", mean_abs))
    w("   (в) заложенный часовой дрейф 0.3 спреда виден (мощность не ниже 0.9) в %d клетках из %d: %s; убивающее условие (контроль не виден): %s" % (
        sum(1 for v in pw if v >= 0.9), len(pw), "СБЫЛОСЬ" if float(np.median(pw)) >= 0.9 else "МИМО",
        ("СРАБОТАЛО: на заложенном уровне 0.3 спреда не виден %s; не видно по уровням 0.3 / 0.6 / 1.0 / 1.5 спреда: %s клеток из %d; везде, где не видно, итог 'не различимо', а не 'нет'" % (
            ("ВО ВСЕХ клетках (%d из %d), а не только у дешёвых пар" % (len(pw), len(pw))) if sum(1 for v in pw if v < 0.9) == len(pw) else "в %d клетках из %d" % (sum(1 for v in pw if v < 0.9), len(pw)),
            " / ".join(str(sum(1 for row in ctrl["rows"] if row["power"][i] < 0.9)) for i in range(len(CONTROL_LEVELS))), len(pw))) if min(pw) < 0.9 else "не сработало"))
    return "\n".join(L) + "\n"


def run_control(res: dict, pairs=PAIRS, eras=ERAS) -> dict:
    rows = []
    for e in eras:
        for sym in pairs:
            st = res["stats"][e][sym]
            wk = res["nweeks"][e]
            sd = float(np.sqrt(np.mean(st["se"] ** 2 * st["n"])))          # the hourly sd implied by the clustered se (se ~ sd / sqrt(n))
            sp = float(np.mean(st["spread"]))
            rows.append(dict(pair=sym, era=e, weeks=wk, sd=sd, spread=sp, power=[control_power(sd, sp, wk, lv) for lv in CONTROL_LEVELS], null=null_rate(sd, sp, wk)))
    # t is scale-free, so every cell of an era sees the SAME 20 tapes (the rows above are one experiment per era, not thirty): the false-alarm rate is read once per era on fresh tapes
    fresh = {e: null_rate(1.0, 1.0, res["nweeks"][e], draws=FRESH_DRAWS, seed=FRESH_SEED) for e in eras}
    return dict(rows=rows, fresh_null=fresh)


# --- the self-test -------------------------------------------------------------------------------------------------

def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # server time to UTC: winter +2, summer +3, against the measured rule of the fetcher
    import fetch_dukascopy_ticks as F
    for stamp in ((2020, 1, 15, 12), (2020, 7, 15, 12), (2023, 3, 25, 12), (2023, 3, 27, 12), (2023, 10, 28, 12), (2023, 10, 30, 12), (2012, 6, 1, 0), (2009, 12, 31, 23)):
        srv = calendar.timegm(stamp + (0, 0))
        got = int(server_to_utc(np.array([srv]))[0])
        off = (srv - got) // 3600
        probe = dt.datetime.utcfromtimestamp(got)
        check(off == F.broker_offset_hours(probe), "offset at server %r: %d vs fetcher %d" % (stamp, off, F.broker_offset_hours(probe)))
    check(last_sunday(2023, 3) == dt.date(2023, 3, 26) and last_sunday(2023, 10) == dt.date(2023, 10, 29) and last_sunday(2024, 3) == dt.date(2024, 3, 31), "last Sundays")
    s23, e23 = summer_window_server(2023)
    check(s23 == calendar.timegm((2023, 3, 26, 4, 0, 0)) and e23 == calendar.timegm((2023, 10, 29, 4, 0, 0)), "summer window of 2023 in server clock")
    check(int(server_to_utc(np.array([s23]))[0]) == calendar.timegm((2023, 3, 26, 1, 0, 0)) and int(server_to_utc(np.array([s23 - 7200]))[0]) == calendar.timegm((2023, 3, 26, 0, 0, 0)), "the summer change: 04:00 server = 01:00 UTC, 02:00 server (winter) = 00:00 UTC")
    check(int(server_to_utc(np.array([e23 - 3600]))[0]) == calendar.timegm((2023, 10, 29, 0, 0, 0)) and int(server_to_utc(np.array([e23]))[0]) == calendar.timegm((2023, 10, 29, 2, 0, 0)), "the winter change: 03:00 server of the last summer hour = 00:00 UTC, 04:00 server after it is read as winter = 02:00 UTC")
    check(hour_of(np.array([0, 3599, 3600, 86399, 86400])).tolist() == [0, 0, 1, 23, 0], "hour of the day")
    check(week_of(np.array([calendar.timegm((1970, 1, 5, 0, 0, 0)), calendar.timegm((1970, 1, 5, 0, 0, 0)) - 1, calendar.timegm((1970, 1, 11, 23, 59, 59)), calendar.timegm((1970, 1, 12, 0, 0, 0))])).tolist() == [1, 0, 1, 2], "Monday-aligned week: a Monday starts a week, the Sunday before it ends the previous one")
    # the description after the count: cells at |t| >= 3.5, at the rollover hours, and big enough to cover a spread
    st_r = {"mean": np.zeros(24), "t": np.zeros(24), "spread": np.ones(24), "se": np.ones(24), "n": np.ones(24)}
    st_r["t"][[3, 22, 23]] = [4.0, -5.0, 3.4]
    st_r["mean"][[3, 22, 23]] = [0.5, -1.5, 9.0]
    res_r = {"stats": {"early": {s_: st_r for s_ in PAIRS}, "mid": {}, "ours": {}}}
    check(rollover_share(res_r, "early") == (2 * len(PAIRS), len(PAIRS), len(PAIRS)), "cells: hour 3 (4.0), hour 22 (-5.0) count, hour 23 (3.4) does not; the rollover one is hour 22; only the drift of -1.5 covers a spread of 1: %r" % (rollover_share(res_r, "early"),))
    # hourly mid returns of a hand-made grid: a ramp of 1 pip a minute, spreads 0, 1, 0, 1, ...; one session from minute 90 to 339 (01:30 - 05:39 of the stored clock)
    ep0 = np.arange(90, 340, dtype=np.int64)
    g_h = dict(mid=ep0.astype(float), spr=np.arange(250) % 2 * 1.0, epoch=ep0, bounds=np.array([(0, 250)], dtype=np.int64))
    t_h, r_h, s_h = hourly_from_grid(g_h, 1.0)
    check(t_h.tolist() == [120 * 60, 180 * 60, 240 * 60] and np.allclose(r_h, 60.0) and np.allclose(s_h, [0.5] * 3), "hours of a session: only hours whose NEXT start is inside it, return = 60 pips on a ramp, mean spread %r" % (s_h,))
    check(abs(hourly_from_grid(dict(g_h, mid=ep0 * 0.0001), 0.0001)[1][0] - 60.0) < 1e-9, "returns are in pips")
    g_two = dict(mid=np.concatenate([ep0.astype(float), 10000.0 + np.arange(250)]), spr=np.zeros(500), epoch=np.concatenate([ep0, ep0 + 2000]), bounds=np.array([(0, 250), (250, 500)], dtype=np.int64))
    t2_, r2_, _s2 = hourly_from_grid(g_two, 1.0)
    check(t2_.tolist() == [120 * 60, 180 * 60, 240 * 60, 2100 * 60, 2160 * 60, 2220 * 60], "two sessions are read separately, an hour never spans the gap: %r" % (t2_.tolist(),))
    check(np.allclose(r2_, 60.0), "no return spans the gap between sessions")
    check(hourly_from_grid(dict(mid=np.arange(30.0), spr=np.zeros(30), epoch=np.arange(30, dtype=np.int64) + 5, bounds=np.array([(0, 30)], dtype=np.int64)), 1.0)[0].size == 0, "a session shorter than an hour gives no hour")
    # hour_stats by hand: two weeks, hours 0 and 1; week 0 hour 0 returns 1, 3; week 1 hour 0 returns 2; hour 1 returns -1 and 1 and 0
    h = np.array([0, 0, 1, 0, 1, 1])
    wk = np.array([0, 0, 0, 1, 1, 1])
    r = np.array([1.0, 3.0, -1.0, 2.0, 1.0, 0.0])
    s = np.array([2.0, 2.0, 4.0, 2.0, 4.0, 4.0])
    st = hour_stats(h, wk, r, s, 2)
    check(st["n"][:2].tolist() == [3.0, 3.0] and abs(st["mean"][0] - 2.0) < 1e-12 and abs(st["mean"][1] - 0.0) < 1e-12 and abs(st["spread"][0] - 2.0) < 1e-12 and abs(st["spread"][1] - 4.0) < 1e-12, "hour means by hand: %r" % (st,))
    # cluster se of hour 0: week sums 4 (n 2) and 2 (n 1), mean 2, residuals 4 - 2*2 = 0 and 2 - 1*2 = 0 -> se 0 -> t 0 (a degenerate cluster)
    check(st["se"][0] == 0.0 and st["t"][0] == 0.0, "degenerate clusters give se 0 and t 0")
    r2 = np.array([1.0, 3.0, -1.0, 5.0, 1.0, 0.0])
    st2 = hour_stats(h, wk, r2, s, 2)
    # hour 0: sums week0 = 4 (n 2), week1 = 5 (n 1); mean = 3; residuals 4-6 = -2 and 5-3 = 2; se = sqrt(8)/3
    check(abs(st2["mean"][0] - 3.0) < 1e-12 and abs(st2["se"][0] - math.sqrt(8.0) / 3.0) < 1e-12 and abs(st2["t"][0] - 3.0 / (math.sqrt(8.0) / 3.0)) < 1e-12, "cluster se by hand: %r" % (st2["se"],))
    check(abs(normal_p(0.0) - 1.0) < 1e-12 and abs(normal_p(1.959963984540054) - 0.05) < 1e-9 and normal_p(-2.0) == normal_p(2.0), "normal p")
    check([round(v, 6) for v in holm_adjust([0.01, 0.04, 0.03, 0.2])] == [0.04, 0.09, 0.09, 0.2], "Holm step-down by hand: %r" % (holm_adjust([0.01, 0.04, 0.03, 0.2]),))
    check(holm_adjust([0.5, 0.0001])[1] == 0.0002 and holm_adjust([0.5, 0.0001])[0] == 0.5 and holm_adjust([0.4, 0.4, 0.4]) == [1.0, 1.0, 1.0], "Holm keeps the order and caps at one")
    # correlation and the cyclic null
    a = np.tile(np.arange(24.0), (2, 1))
    check(abs(corr(a.ravel(), a.ravel()) - 1.0) < 1e-12 and corr(np.zeros(5), np.arange(5.0)) == 0.0, "corr")
    r0, p0 = era_corr(a, a)
    check(abs(r0 - 1.0) < 1e-12 and abs(p0 - 1.0 / 24.0) < 1e-12, "a perfect hour pattern repeated: p is 1/24 against 23 shifts: %r %r" % (r0, p0))
    rng = np.random.default_rng(3)
    r1, p1 = era_corr(rng.normal(size=(5, 24)), rng.normal(size=(5, 24)))
    check(abs(r1) < 0.3 and p1 > 0.05, "two independent noise arrays: r %.2f p %.2f" % (r1, p1))
    check(abs(min_detectable_spreads(np.array([0.1, 0.2, 0.3]), np.array([1.0, 1.0, 1.0])) - 0.7) < 1e-12 and math.isnan(min_detectable_spreads(np.zeros(3), np.ones(3))), "minimum detectable drift: median of 3.5 se / spread")
    # the block null: pure noise gives a small maximum, a planted hour gives a big one
    rng = np.random.default_rng(11)
    cells_n = [synth_weeks(rng, 100, 10.0, 2.0, None, 0.0) for _ in range(3)]
    obs_n = max(float(np.abs(hour_stats(h_, w_, r_, s_, 100)["t"]).max()) for h_, w_, r_, s_ in cells_n)
    p_n, q95 = null_p_of_max(obs_n, cells_n, 100, 120, 5)
    check(p_n > 0.05 and 2.0 < q95 < 5.0, "pure noise: the family-wise p is not small (%.3f), the null 95%% of the maximum is %.2f" % (p_n, q95))
    cells_p = [synth_weeks(np.random.default_rng(20 + i), 100, 10.0, 2.0, 14, 8.0) for i in range(3)]
    obs_p = max(float(np.abs(hour_stats(h_, w_, r_, s_, 100)["t"]).max()) for h_, w_, r_, s_ in cells_p)
    p_p, _q = null_p_of_max(obs_p, cells_p, 100, 120, 5)
    check(obs_p > 7.0 and p_p < 0.02, "a planted drift of 0.8 sd in one hour is found: max t %.1f p %.3f" % (obs_p, p_p))
    check(shifted_max_t(cells_n, 100, np.random.default_rng(1)) == shifted_max_t(cells_n, 100, np.random.default_rng(1)), "a replicate is deterministic for a seed")
    # the planted-drift control: expected t = level * spread / (sd / sqrt(n)); with sd 10, spread 2, 100 weeks (500 days) the se is 0.447
    check(control_power(10.0, 2.0, 200, 1.5) == 1.0 and control_power(10.0, 2.0, 200, 0.3) <= 0.1, "a drift of 1.5 spread is always seen (expected t about 7), a drift of 0.3 spread almost never (t about 1.4)")
    check(control_power(1.0, 2.0, 200, 0.3) == 1.0, "where the sd is small against the spread even 0.3 spread is seen")
    check(null_rate(10.0, 2.0, 200) <= 0.1, "null: |t| >= 3.5 in some hour is rare")
    # synthetic weeks: shape
    hh, ww, rr, ss = synth_weeks(np.random.default_rng(1), 3, 5.0, 1.0, 7, 2.0)
    check(hh.size == 360 and ww.max() == 2 and set(np.unique(hh).tolist()) == set(range(24)) and abs(rr[hh == 7].mean() - 2.0) < 1.0 and abs(rr[hh == 8].mean()) < 1.5, "synthetic weeks")
    # era_cells and analyse on two tiny synthetic pairs given as hourly arrays of the stored (server) clock, winter offset only
    def mk_hours(year, n_weeks, rng_):
        t0 = calendar.timegm((year, 1, {2013: 7, 2018: 1, 2023: 2}[year], 0, 0, 0)) + 2 * 3600       # a Monday 00:00 UTC in server-clock seconds (winter)
        ts = np.array([t0 + wk_ * 7 * 86400 + d_ * 86400 + hr_ * 3600 for wk_ in range(n_weeks) for d_ in range(5) for hr_ in range(24)], dtype=np.int64)
        return ts, rng_.normal(0, 5, ts.size), np.full(ts.size, 2.0)
    rng = np.random.default_rng(2)
    pp = {sym: {"early": mk_hours(2013, 10, rng), "mid": mk_hours(2018, 10, rng), "ours": mk_hours(2023, 10, rng)} for sym in PAIRS}
    cells, nw = era_cells(pp)
    check(set(cells) == set(ERAS) and nw["early"] == 10 and nw["mid"] == 10 and nw["ours"] == 10 and all(len(cells[e]) == len(PAIRS) for e in ERAS), "eras from hourly arrays: %r" % (nw,))
    check(all(c[1].max() < 24 and c[1].min() >= 0 and c[2].max() < nw["early"] for c in cells["early"]) and cells["early"][0][1][:3].tolist() == [0, 1, 2], "hours in UTC (the first stored hour 02:00 of a winter Monday is 00 UTC) and compressed week ids")
    # the render on a synthetic result
    res = analyse(pp, boot=30, seed=1)
    ctrl = dict(rows=[dict(pair="EURUSD", era="ours", weeks=200, sd=8.0, spread=1.0, power=[0.89, 0.5, 0.95, 1.0], null=0.0), dict(pair="GBPNZD", era="early", weeks=237, sd=28.0, spread=6.9, power=[0.9, 0.95, 1.0, 1.0], null=0.05),
                      dict(pair="USDJPY", era="mid", weeks=380, sd=11.5, spread=0.4, power=[1.0, 1.0, 1.0, 1.0], null=0.0)])
    txt = render(res, ctrl)
    check("клеток с мощностью не ниже 0.9 - 2 из 3; медиана мощности 0.90" in txt and "0.3 спр. - 2 из 3; 0.6 спр. - 2 из 3; 1.0 спр. - 3 из 3; 1.5 спр. - 3 из 3" in txt and "в 2 клетках из 3: СБЫЛОСЬ" in txt, "the control lines count the boundary 0.9 as visible and report each level: %r" % ([ln for ln in txt.split(chr(10)) if "мощност" in ln],))
    check("ПРОИСХОЖДЕНИЕ:" in txt.split("\n")[1] and "1. ЭПОХИ" in txt and "5. КОНТРОЛЬ" in txt and "6. ПРОВЕРКА ПРЕДСКАЗАНИЯ" in txt and "EURUSD" in txt, "the report renders its sections")
    # the cache: a prepared cell is read back without the ticks
    import tempfile
    with tempfile.TemporaryDirectory() as tmp5:
        old_cache = CACHE
        globals()["CACHE"] = tmp5
        try:
            np.savez(cell_path("EURUSD", "ours"), t=np.array([1, 2], dtype=np.int64), r=np.array([0.5, -0.5]), s=np.array([1.0, 1.0]))
            t_c, r_c, s_c = prepare_cell("EURUSD", "ours")
            check(t_c.tolist() == [1, 2] and r_c.tolist() == [0.5, -0.5], "a cached cell is read back")
            try:
                load_cells()
                check(False, "an unprepared cell must be refused")
            except FileNotFoundError:
                pass
        finally:
            globals()["CACHE"] = old_cache
    # ---- second round after the strict mutants (11.10 evening) ----
    check(pip_of("USDJPY") == 0.01 and pip_of("EURUSD") == 0.0001 and pip_of("GBPJPY") == 0.01, "pip sizes")
    # hours without any observation have zero count, mean, se, t and spread (not NaN, not one)
    h5 = np.array([0, 0, 1, 1, 2, 2])
    st5 = hour_stats(h5, np.array([0, 1, 0, 1, 0, 1]), np.array([1.0, 3.0, 5.0, 7.0, 2.0, 4.0]), np.array([1.0, 1.0, 2.0, 2.0, 3.0, 3.0]), 2)
    check(st5["n"][3:].sum() == 0 and not st5["mean"][3:].any() and not st5["se"][3:].any() and not st5["t"][3:].any() and not st5["spread"][3:].any(), "empty hours")
    check(np.allclose(st5["mean"][:3], [2.0, 6.0, 3.0]) and np.allclose(st5["spread"][:3], [1.0, 2.0, 3.0]) and np.allclose(st5["n"][:3], [2.0, 2.0, 2.0]), "means, spreads and counts of the occupied hours")
    # hour 0: week sums 1 and 3 (n 1 each), mean 2, residuals -1 and +1, se = sqrt(2) / 2
    check(abs(st5["se"][0] - math.sqrt(2.0) / 2.0) < 1e-12 and abs(st5["t"][0] - 2.0 / (math.sqrt(2.0) / 2.0)) < 1e-12, "cluster se with two weeks of one observation: %r" % (st5["se"][:3],))
    # the correlation of a small-scale series is still a correlation
    check(abs(corr(np.array([1.0, 2.0, 3.0]) * 0.01, np.array([3.0, 2.0, 1.0]) * 0.01) + 1.0) < 1e-12, "corr of tiny arrays")
    # the block-null p is (1 + the number of null maxima at or above the observed) / (reps + 1), and the second value is the 95th percentile of the maxima
    rng_c = np.random.default_rng(11)
    cells_c = [synth_weeks(rng_c, 100, 10.0, 2.0, None, 0.0) for _ in range(3)]
    p_hi, q_hi = null_p_of_max(1e9, cells_c, 100, 40, 5)
    p_lo, q_lo = null_p_of_max(0.0, cells_c, 100, 40, 5)
    mx_c = np.array([shifted_max_t(cells_c, 100, rg_) for rg_ in [np.random.default_rng(5)] for _ in range(40)])
    check(abs(p_hi - 1.0 / 41.0) < 1e-12 and p_lo == 1.0 and abs(q_hi - float(np.percentile(mx_c, 95))) < 1e-12 and q_hi == q_lo, "null p and the 95th percentile of the null maxima")
    p_mid, _q = null_p_of_max(3.0, cells_c, 100, 40, 5)
    check(abs(p_mid - (1.0 + float((mx_c >= 3.0).sum())) / 41.0) < 1e-12 and 0.0 < p_mid < 1.0, "null p between the extremes: %r" % (p_mid,))
    # the cyclic-shift null of the era correlation: p = (1 + the number of the 23 shifts that correlate at least as well) / 24
    rng_e = np.random.default_rng(9)
    x_ = rng_e.normal(size=(3, 24))
    y_ = np.roll(x_, 5, axis=1) + 0.3 * rng_e.normal(size=(3, 24))
    r_, p_ = era_corr(x_, y_)
    nulls_ = [abs(corr(np.roll(x_, k, axis=1).ravel(), y_.ravel())) for k in range(1, 24)]
    check(abs(r_ - corr(x_.ravel(), y_.ravel())) < 1e-12 and abs(p_ - (1.0 + sum(1 for v in nulls_ if v >= abs(r_))) / 24.0) < 1e-12 and p_ > 0.04, "era correlation and its shift null: %r %r" % (r_, p_))
    r2_, p2_ = era_corr(x_, x_ + 0.01 * rng_e.normal(size=(3, 24)))
    check(r2_ > 0.99 and abs(p2_ - 1.0 / 24.0) < 1e-12, "a noisy copy correlates fully and no cyclic shift of the hour axis does as well: %r %r" % (r2_, p2_))
    # the minimum detectable drift: the median over the hours with a positive se and a positive spread
    check(abs(min_detectable_spreads(np.array([0.1, 0.2, 0.0, 0.3]), np.array([1.0, 1.0, 1.0, 0.0])) - 3.5 * 0.15) < 1e-12 and abs(min_detectable_spreads(np.array([0.2]), np.array([0.5])) - 3.5 * 0.4) < 1e-12, "minimum detectable drift ignores hours without se or spread and divides by the spread")
    # the planted-drift control: pinned draws (deterministic seeds) and the sign of the planted drift
    check(control_power(10.0, 2.0, 200, 0.6) == 0.5 and control_power(15.0, 2.0, 100, 1.0) == 0.25 and null_rate(10.0, 2.0, 100) == 0.05, "pinned control draws: %r %r %r" % (control_power(10.0, 2.0, 200, 0.6), control_power(15.0, 2.0, 100, 1.0), null_rate(10.0, 2.0, 100)))
    h_p, w_p, r_p, s_p = synth_weeks(np.random.default_rng(3), 400, 5.0, 2.0, 9, 1.5)
    check(abs(r_p[h_p == 9].mean() - 1.5) < 0.4 and abs(r_p[h_p == 10].mean()) < 0.4 and abs(r_p[h_p == 9].std() - 5.0) < 0.4, "the planted hour has the planted mean and the unchanged sd")
    check(control_power(10.0, 2.0, 200, 1.5, hour=3) == 1.0 and control_power(10.0, 2.0, 200, -1.5) == 0.0, "the hour of the planted drift is a parameter; a drift of the wrong sign is never counted")
    # the rendered report of the synthetic fixture is pinned (a change of any statistic, label or format shows here); the stamp on the first line is not part of it
    import hashlib
    body_ = "\n".join(render(res, ctrl).split("\n")[1:])
    check(hashlib.sha256(body_.encode("utf-8")).hexdigest() == "cfbd32eb9a9619435752db179610f085f0e7a7e3dda715278c91157714eb0f59", "the rendered report of the synthetic fixture changed: %s" % hashlib.sha256(body_.encode("utf-8")).hexdigest())
    # ---- third round after the strict mutants (11.10 22:30) ----
    # the cells that hold in both eras: both at least 3.5 (inclusive), the same sign; one cell of each kind
    def tt(vals):
        a_ = np.zeros(24)
        for hr_, v_ in vals.items():
            a_[hr_] = v_
        return {"t": a_}
    res_rp = {"stats": {"early": {s_: tt({}) for s_ in PAIRS}, "ours": {s_: tt({}) for s_ in PAIRS}}}
    res_rp["stats"]["early"]["AUDCAD"] = tt({1: 3.5, 2: 3.4, 3: -3.5, 4: 4.0, 5: 3.5})
    res_rp["stats"]["ours"]["AUDCAD"] = tt({1: 3.5, 2: 5.0, 3: 3.5, 4: -4.0, 5: 3.49})
    res_rp["stats"]["early"]["USDJPY"] = tt({22: -6.0})
    res_rp["stats"]["ours"]["USDJPY"] = tt({22: -3.6})
    check(replicated(res_rp) == [("AUDCAD", 1, 3.5, 3.5), ("USDJPY", 22, -6.0, -3.6)], "replicated cells: exactly 3.5 counts, 3.4 and 3.49 do not, opposite signs do not: %r" % (replicated(res_rp),))
    # the description after the count: hour 21 at exactly 3.5 and a drift of exactly one spread count
    st_r2 = {"mean": np.zeros(24), "t": np.zeros(24), "spread": np.ones(24), "se": np.ones(24), "n": np.ones(24)}
    st_r2["t"][[3, 21, 22, 23]] = [4.0, 3.5, -5.0, 3.4]
    st_r2["mean"][[3, 21, 22, 23]] = [0.5, 1.0, -1.5, 9.0]
    check(rollover_share({"stats": {"mid": {s_: st_r2 for s_ in PAIRS}}}, "mid") == (3 * len(PAIRS), 2 * len(PAIRS), 2 * len(PAIRS)), "cells at |t| >= 3.5 (3.5 counts), at the rollover hours 21-23, with a drift of at least one spread (one exactly)")
    # an hour with a single observation keeps its mean and its spread
    st_1 = hour_stats(np.array([0, 0, 1]), np.array([0, 1, 0]), np.array([1.0, 3.0, 5.0]), np.array([1.0, 1.0, 4.0]), 2)
    check(st_1["n"][1] == 1.0 and st_1["mean"][1] == 5.0 and st_1["spread"][1] == 4.0 and st_1["spread"][0] == 1.0, "an hour with one observation: mean 5, spread 4")
    # the hourly returns of a session with exactly one qualifying hour, and the three empty arrays
    ep1 = np.arange(90, 240, dtype=np.int64)
    one_h = hourly_from_grid(dict(mid=ep1.astype(float), spr=np.zeros(150), epoch=ep1, bounds=np.array([(0, 150)], dtype=np.int64)), 1.0)
    check(one_h[0].tolist() == [120 * 60] and np.allclose(one_h[1], [60.0]), "a session with exactly one full hour gives it: %r" % (one_h[0].tolist(),))
    none_h = hourly_from_grid(dict(mid=np.arange(30.0), spr=np.zeros(30), epoch=np.arange(30, dtype=np.int64) + 5, bounds=np.array([(0, 30)], dtype=np.int64)), 1.0)
    check(all(a_.size == 0 for a_ in none_h) and none_h[0].dtype == np.int64, "no hour: three empty arrays")
    # the cache: all thirty cells read back, one missing cell refused
    import tempfile
    with tempfile.TemporaryDirectory() as tmp6:
        old_cache2 = CACHE
        globals()["CACHE"] = tmp6
        try:
            for sy_ in PAIRS:
                for er_ in ERAS:
                    np.savez(cell_path(sy_, er_), t=np.array([3600], dtype=np.int64), r=np.array([0.25]), s=np.array([1.0]))
            got_c = load_cells()
            check(sorted(got_c) == sorted(PAIRS) and all(sorted(v_) == sorted(ERAS) for v_ in got_c.values()) and got_c["USDJPY"]["ours"][1].tolist() == [0.25], "all thirty cells are read back")
            os.remove(cell_path("GBPNZD", "mid"))
            try:
                load_cells()
                check(False, "a missing cell must be refused")
            except FileNotFoundError as ex_:
                check("GBPNZD" in str(ex_) and "mid" in str(ex_), "the refusal names the missing cell: %s" % ex_)
        finally:
            globals()["CACHE"] = old_cache2
    # the registered settings and the seeds of the control (values pinned where the default seed makes a difference)
    import inspect
    dfl = lambda fn: {k_: v_.default for k_, v_ in inspect.signature(fn).parameters.items() if v_.default is not inspect.Parameter.empty}
    check(dfl(analyse) == dict(boot=BOOT, seed=5871) and BOOT == 1000 and T_CUT == 3.5 and SPREAD_CUT == 0.2 and CONTROL_LEVELS == (0.3, 0.6, 1.0, 1.5) and CONTROL_DRAWS == 20, "registered settings")
    check(control_power(10.0, 2.0, 200, 0.45) == 0.3 and null_rate(10.0, 2.0, 5) == 0.65 and null_rate(10.0, 2.0, 12) == 0.15, "default seeds of the control: %r %r %r" % (control_power(10.0, 2.0, 200, 0.45), null_rate(10.0, 2.0, 5), null_rate(10.0, 2.0, 12)))
    # run_control: the hourly sd implied by the clustered se is se * sqrt(n), the spread is the mean over the hours
    res_c = {"stats": {"ours": {"EURUSD": {"se": np.full(24, 0.1), "n": np.full(24, 100.0), "spread": np.full(24, 2.0)}}}, "nweeks": {"ours": 20}}
    rc_ = run_control(res_c, pairs=("EURUSD",), eras=("ours",))
    check(len(rc_["rows"]) == 1 and rc_["rows"][0]["pair"] == "EURUSD" and rc_["rows"][0]["era"] == "ours" and rc_["rows"][0]["weeks"] == 20 and abs(rc_["rows"][0]["sd"] - 1.0) < 1e-12 and abs(rc_["rows"][0]["spread"] - 2.0) < 1e-12 and len(rc_["rows"][0]["power"]) == len(CONTROL_LEVELS), "run_control row: %r" % (rc_["rows"][0],))
    check(rc_["rows"][0]["power"] == [control_power(1.0, 2.0, 20, lv) for lv in CONTROL_LEVELS] and rc_["rows"][0]["null"] == null_rate(1.0, 2.0, 20), "run_control uses the registered levels and the control of the implied sd")
    # ---- fourth round after the strict mutants (11.10 22:50) ----
    # Monday-aligned weeks are whole numbers (a true division would give fractions): Sunday before, Monday, Wednesday, Sunday after, Monday, a week later
    wk_t = week_of(np.array([3, 4, 5, 10, 11, 17], dtype=np.int64) * 86400 + 5000)
    check(wk_t.tolist() == [0, 1, 1, 1, 2, 2] and wk_t.dtype == np.int64, "week_of is an integer, Monday-aligned: %r" % (wk_t.tolist(),))
    # an hour with a single observation has no standard error, so t = 0 (not its mean)
    check(st_1["se"][1] == 0.0 and st_1["t"][1] == 0.0, "a single observation gives se = 0 and t = 0")
    # a null replicate with no variation has the maximum zero (the running maximum does not start at one)
    h0_, w0_ = np.tile(np.arange(HOURS), 15), np.repeat(np.arange(3), 120)
    check(shifted_max_t([(h0_, w0_, np.zeros(360), np.ones(360))], 3, np.random.default_rng(1)) == 0.0, "no variation, no t: the maximum is zero")
    # a null maximum equal to the observed one counts against it (the p is 'at least as large')
    obs_t = float(mx_c[7])
    p_t, _q_t = null_p_of_max(obs_t, cells_c, 100, 40, 5)
    check(abs(p_t - (1.0 + float((mx_c >= obs_t).sum())) / 41.0) < 1e-12 and (mx_c >= obs_t).sum() > (mx_c > obs_t).sum(), "a tied null maximum counts: %r" % (p_t,))
    # the same for the shifted copies of the era correlation: a period of 12 hours makes the shift by 12 the identity, an exact tie
    a12_ = np.random.default_rng(3).normal(size=(3, 12))
    xt_ = np.tile(a12_, (1, 2))
    yt_ = np.random.default_rng(4).normal(size=(3, 24))
    r_t, p_tt = era_corr(xt_, yt_)
    nl_ = [abs(corr(np.roll(xt_, k, axis=1).ravel(), yt_.ravel())) for k in range(1, 24)]
    check(any(v == abs(r_t) for v in nl_) and abs(p_tt - (1.0 + sum(1 for v in nl_ if v >= abs(r_t))) / 24.0) < 1e-12 and p_tt > 1.0 / 24.0 + 1e-12, "a shifted copy that correlates exactly as well counts: %r" % (p_tt,))
    # hours of a session: one that ends on the last minute of the session counts; return and mean spread are in pips
    ep61 = np.arange(120, 181, dtype=np.int64)
    g61 = dict(mid=ep61.astype(float) * 2.0, spr=np.arange(61) * 0.5, epoch=ep61, bounds=np.array([(0, 61)], dtype=np.int64))
    t61, r61, s61 = hourly_from_grid(g61, 0.5)
    check(t61.tolist() == [120 * 60] and np.allclose(r61, [240.0]) and np.allclose(s61, [29.5]), "an hour that ends on the last minute of the session counts, in pips (pip 0.5): %r %r %r" % (t61.tolist(), r61, s61))
    ep60 = np.arange(120, 180, dtype=np.int64)
    check(hourly_from_grid(dict(mid=ep60.astype(float), spr=np.zeros(60), epoch=ep60, bounds=np.array([(0, 60)], dtype=np.int64)), 1.0)[0].size == 0, "an hour needs the next hour start inside the session")
    # drift in spreads: the mean over the spread, no division by zero
    ds_ = drift_spreads({"stats": {"early": {"A": {"mean": np.array([2.0, 4.0]), "spread": np.array([2.0, 0.5])}, "B": {"mean": np.array([-3.0, 0.0]), "spread": np.array([1.5, 0.0])}}}}, "early", ("A", "B"))
    check(np.allclose(ds_, [[1.0, 8.0], [-2.0, 0.0]]), "drift in spreads is the mean divided by the spread: %r" % (ds_,))
    # the cell cache: built once, read from the file, rebuilt on force; the directory may exist; no temporary file is left (a fake builder stands in for the tape)
    import sys
    import types
    calls_pc = []
    fake_t = types.ModuleType("t584_step_scale_audit")
    fake_t.build_grid = lambda sym_, era_: (calls_pc.append((sym_, era_)), g61)[1]
    old_mod = sys.modules.get("t584_step_scale_audit")
    sys.modules["t584_step_scale_audit"] = fake_t
    try:
        with tempfile.TemporaryDirectory() as tmp7:
            old_cache3 = CACHE
            try:
                globals()["CACHE"] = os.path.join(tmp7, "sub")
                want_ = hourly_from_grid(g61, pip_of("USDJPY"))
                a1_ = prepare_cell("USDJPY", "ours")
                check(calls_pc == [("USDJPY", "ours")] and sorted(os.listdir(CACHE)) == ["USDJPY_ours.npz"] and all(np.array_equal(x_, y_) for x_, y_ in zip(a1_, want_)), "the first call builds the cell and caches it without a temporary file: %r %r" % (calls_pc, os.listdir(CACHE)))
                a2_ = prepare_cell("USDJPY", "ours")
                check(len(calls_pc) == 1 and all(np.array_equal(x_, y_) for x_, y_ in zip(a2_, want_)), "the second call reads the cache: %r" % (calls_pc,))
                prepare_cell("USDJPY", "ours", force=True)
                check(len(calls_pc) == 2, "force rebuilds the cell")
                globals()["CACHE"] = tmp7
                prepare_cell("EURUSD", "early")
                check(os.path.exists(os.path.join(tmp7, "EURUSD_early.npz")), "an existing cache directory is fine")
            finally:
                globals()["CACHE"] = old_cache3
    finally:
        if old_mod is None:
            sys.modules.pop("t584_step_scale_audit", None)
        else:
            sys.modules["t584_step_scale_audit"] = old_mod
    # the boundary of the visibility of the control: a power of exactly 0.9 is visible, so the killing condition does not fire
    ctrl9 = dict(rows=[dict(pair="EURUSD", era="ours", weeks=200, sd=8.0, spread=1.0, power=[0.9, 1.0, 1.0, 1.0], null=0.0)])
    txt9 = render(res, ctrl9)
    check("убивающее условие (контроль не виден): не сработало" in txt9 and "в 1 клетках из 1: СБЫЛОСЬ" in txt9, "a power of exactly 0.9 is visible: %r" % ([ln for ln in txt9.split(chr(10)) if "(в)" in ln],))
    # ---- the independent reader (11.10 night): replication between eras, chance expectations, noise floor, joint power, the version of the grid builder ----
    def era_res(tmap):
        z_ = {s_: {"t": np.zeros(HOURS), "mean": np.zeros(HOURS), "se": np.zeros(HOURS), "spread": np.ones(HOURS)} for s_ in PAIRS}
        out_ = {e_: {s_: {k_: v_.copy() for k_, v_ in z_[s_].items()} for s_ in PAIRS} for e_ in ERAS}
        for (e_, s_, h_), v_ in tmap.items():
            out_[e_][s_]["t"][h_] = v_
        return {"stats": out_}
    rr = era_res({("early", "AUDCAD", 22): -4.75, ("mid", "AUDCAD", 22): -3.90, ("ours", "AUDCAD", 22): 1.0, ("early", "EURUSD", 2): 4.30, ("mid", "EURUSD", 2): 2.72, ("ours", "EURUSD", 2): 2.13,
                 ("early", "USDJPY", 5): 3.0, ("mid", "USDJPY", 5): 3.0, ("ours", "USDJPY", 5): -3.0})
    check(replicated(rr, "early", "mid") == [("AUDCAD", 22, -4.75, -3.90)] and replicated(rr, "early", "mid", 2.5) == [("AUDCAD", 22, -4.75, -3.90), ("EURUSD", 2, 4.30, 2.72), ("USDJPY", 5, 3.0, 3.0)] and replicated(rr) == [] and replicated(rr, "early", "ours", 2.0) == [("EURUSD", 2, 4.30, 2.13)], "replication between any two eras at any cut: %r" % (replicated(rr, "early", "mid", 2.5),))
    check(same_sign_all_eras(rr, 2.0) == [("EURUSD", 2, 4.30, 2.72, 2.13)] and same_sign_all_eras(rr, 2.13) == [("EURUSD", 2, 4.30, 2.72, 2.13)] and same_sign_all_eras(rr, 2.14) == [], "same sign and |t| at the cut in all three eras: the cut is inclusive")
    check(same_sign_all_eras(era_res({("early", "AUDCAD", 1): 2.0, ("mid", "AUDCAD", 1): 2.0, ("ours", "AUDCAD", 1): 2.0}), 2.0) == [("AUDCAD", 1, 2.0, 2.0, 2.0)] and same_sign_all_eras(era_res({("early", "AUDCAD", 1): 2.0, ("mid", "AUDCAD", 1): 2.0, ("ours", "AUDCAD", 1): -2.0}), 2.0) == [] and same_sign_all_eras(era_res({("early", "AUDCAD", 1): 2.0, ("mid", "AUDCAD", 1): 1.99, ("ours", "AUDCAD", 1): 2.0}), 2.0) == [], "the cut is inclusive; one sign")
    check(abs(chance_cells(2.0, 3) - 240 * 2 * (0.0227501319) ** 3) < 1e-6 and abs(chance_cells(3.5, 2) - 240 * 2 * (0.000232629) ** 2) < 1e-9 and abs(chance_cells(2.0, 3) - 0.0057) < 0.0003 and abs(chance_cells(2.5, 2) - 0.0185) < 0.001 and chance_cells(2.0, 3, cells=480) == 2 * chance_cells(2.0, 3), "chance expectations by hand: the reader's 0.006 and 0.02")
    nf = {"stats": {e_: {s_: {"se": np.full(HOURS, 2.0), "spread": np.full(HOURS, 4.0)} for s_ in PAIRS} for e_ in ERAS}}
    check(abs(noise_floor_spreads(nf) - math.sqrt(2.0 / math.pi) * 0.5) < 1e-12 and noise_floor_spreads({"stats": {e_: {s_: {"se": np.full(HOURS, 1.0), "spread": np.zeros(HOURS)} for s_ in PAIRS} for e_ in ERAS}}) > 1e8, "noise floor: E|N(0, se)| in spreads, a zero spread is guarded")
    jc = dict(rows=[dict(pair="A", era="early", power=[0.95, 0.96, 1.0, 1.0]), dict(pair="A", era="ours", power=[0.2, 0.95, 1.0, 1.0]), dict(pair="A", era="mid", power=[1.0, 1.0, 1.0, 1.0]),
                    dict(pair="B", era="early", power=[0.1, 0.5, 0.9, 0.95]), dict(pair="B", era="ours", power=[0.1, 0.5, 0.95, 1.0]), dict(pair="C", era="early", power=[1.0, 1.0, 1.0, 1.0])])
    jj = joint_power(jc)
    check(jj["pairs"] == 2 and jj["counts"] == [0, 1, 1, 2] and jj["never"] == [] and abs(jj["joint"]["B"][2] - 0.855) < 1e-12 and abs(jj["joint"]["A"][1] - 0.912) < 1e-12, "joint power of the two-era rule by hand: %r" % (jj,))
    jn = joint_power(dict(rows=[dict(pair="B", era="early", power=[0.1, 0.5, 0.9, 0.9]), dict(pair="B", era="ours", power=[0.1, 0.5, 0.95, 0.99])]))
    check(jn["never"] == ["B"] and jn["counts"] == [0, 0, 0, 0], "a pair that never reaches 0.9 jointly")
    # the version of the grid builder: a hash of the source, recorded in the cache, compared in the report
    fake_t2 = types.ModuleType("t584_step_scale_audit")
    sys.modules["t584_step_scale_audit"] = fake_t2
    try:
        sha_none = grid_builder_sha1()                                                              # a module with none of the functions: names and reprs, no crash
        fake_t2.quote_ok = len                                                                       # a builtin has no source: its repr goes in
        sha_a = grid_builder_sha1()
        fake_t2.quote_ok = abs
        sha_b = grid_builder_sha1()
        check(len(sha_none) == 12 and len({sha_none, sha_a, sha_b}) == 3 and grid_builder_sha1() == sha_b, "the version hash follows the builder functions: %r" % ((sha_none, sha_a, sha_b),))
    finally:
        if old_mod is None:
            sys.modules.pop("t584_step_scale_audit", None)
        else:
            sys.modules["t584_step_scale_audit"] = old_mod
    if os.path.exists(os.path.join(ROOT, "scripts", "t584_step_scale_audit.py")):
        sha_real = grid_builder_sha1()
        check(len(sha_real) == 12 and sha_real == grid_builder_sha1(), "the version hash of the real builder is stable")
    with tempfile.TemporaryDirectory() as tmp9:
        old_cache4 = CACHE
        globals()["CACHE"] = tmp9
        try:
            for sy_ in PAIRS:
                for er_ in ERAS:
                    kw_ = dict(t=np.array([3600], dtype=np.int64), r=np.array([0.25]), s=np.array([1.0]))
                    if (sy_, er_) != ("USDJPY", "mid"):
                        kw_["v"] = np.array(["abc123def456"])
                    np.savez(cell_path(sy_, er_), **kw_)
            check(cache_versions() == ["abc123def456", "нет"], "the cache says which version built it ('нет' for a cell without the field): %r" % (cache_versions(),))
        finally:
            globals()["CACHE"] = old_cache4
    # the report: the deviations, the builder line, <0.001, the noise floor, the replication lines, the joint power, the fresh false alarms, the kill condition as a problem of every cell
    res_b = dict(res, boot=1000, cache_versions=["abc123def456"], builder_now="abc123def456")
    ctrl_b = dict(ctrl, fresh_null={"early": 0.012, "mid": 0.01, "ours": 0.015})
    txb = render(res_b, ctrl_b)
    check("ОТКЛОНЕНИЯ ОТ ЗАПИСИ (accept 1 T-587): пар 10 вместо 11" in txb and "ПОСТРОИТЕЛЬ МИНУТНЫХ СЕТОК: кэш часов построен версией abc123def456; сейчас abc123def456 - СОВПАДАЕТ" in txb, "the deviations and the builder line")
    check("РАСХОДИТСЯ (пересчитать --prepare --force)" in render(dict(res_b, builder_now="zzz"), ctrl_b) and "расходится" not in txb.lower() and "не вычислена" in render(dict(res_b, builder_now=None), ctrl_b), "the builder line says when the versions differ")
    check("ОПИСАНИЕ ПОСЛЕ СЧЁТА, ПОВТОР ВНУТРИ ОДНОГО ПОСТАВЩИКА (early - mid, обе Dukascopy)" in txb and "Не повторяется именно переход к ленте Робо." in txb and "клеток с одним знаком и |t| не меньше 2 во всех трёх эпохах:" in txb, "the replication lines")
    check("записанная граница 0.2 спреда лежит НИЖЕ шума" in txb and "ложные тревоги синтетики" in txb and "early 0.012, mid 0.010, ours 0.015" in txb and "СОВМЕСТНАЯ МОЩНОСТЬ ПРАВИЛА ДВУХ ЭПОХ" in txb, "the noise floor, the false alarms per era, the joint power")
    check("не виден в 1 клетках из 3" in txb and "ВО ВСЕХ клетках" not in txb and "ВО ВСЕХ клетках (3 из 3), а не только у дешёвых пар" in render(res, dict(ctrl, rows=[dict(r_, power=[0.1] + r_["power"][1:]) for r_ in ctrl["rows"]])), "the kill condition says where the control is blind: %r" % ([ln for ln in txb.split(chr(10)) if ln.strip().startswith("(в)")],))
    res_c = dict(res_b, era={e_: dict(res["era"][e_], p_max=1.0 / 1001.0) for e_ in ERAS}, boot=1000)
    res_d = dict(res_b, era={e_: dict(res["era"][e_], p_max=0.05) for e_ in ERAS}, boot=1000)
    check("<0.001" in render(res_c, ctrl_b).split("2. ПО ПАРАМ")[0] and "<0.001" not in render(res_d, ctrl_b).split("2. ПО ПАРАМ")[0] and "0.050" in render(res_d, ctrl_b).split("2. ПО ПАРАМ")[0], "p of the maximum at the floor 1 / (B + 1) prints as <0.001")
    if bad:
        for b in bad:
            print("СБОЙ САМОПРОВЕРКИ:", b)
        return 1
    print("самопроверка t587_hour_drift: ok")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-587b: drift by the hour of the day")
    ap.add_argument("--prepare", action="store_true", help="build the hourly arrays of the 30 cells from the ticks (resumable)")
    ap.add_argument("--force", action="store_true", help="with --prepare: rebuild the cells that are already cached")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.prepare:
        for sym in PAIRS:
            for e in ERAS:
                t0 = time.time()
                had = os.path.exists(cell_path(sym, e)) and not a.force
                t_, r_, s_ = prepare_cell(sym, e, force=a.force)
                print("%s %s: %s, часов %d, %.0f с" % (sym, e, "есть" if had else "построено", t_.size, time.time() - t0), flush=True)
        return 0
    if a.report:
        res = analyse(load_cells())
        res["cache_versions"] = cache_versions()
        res["builder_now"] = grid_builder_sha1()
        ctrl = run_control(res)
        txt = render(res, ctrl)
        sys.stdout.write(txt)
        if not a.no_write:
            with io.open(OUT_TXT, "w", encoding="utf-8", newline="") as f:
                f.write(txt)
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
