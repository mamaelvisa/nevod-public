# -*- coding: utf-8 -*-
"""T-510: REGIME MARKERS IN TIME - WHEN DO THEY FIRE, WHAT DO FALSE ALARMS COST, WHAT IS THE CEILING OF ANY REACTION TO THEM.

WHY. Operator 01.10: which markers say that the regime of the market has changed, and from which moment can one say it for sure? What the project had already measured (T-207, T-335.5,
T-366.5, T-396, T-409.1, T-426, T-470): the only precursor that survived both halves of the tape is volatility above its 80th percentile (2.24 times the outlier days, but 81% of the outlier
days come without the sign); calendar, spread, co-movement and pauses do not help; both worst episodes were known 45-99 hours ahead and arrived as a gap; the capital of 9 legs of 9 was set by a
cycle opened BEFORE the episode. NOT measured: how a marker behaves IN TIME on the long history, and what the best possible reaction to it is worth.

WHAT IT DOES (no engine runs; the hourly bars and the champions' hourly curves are on disk):
  1. DAILY SERIES from the hourly rates of each leg: the Dukascopy tape 2008-2022 (rates built from the same ticks as the T-508 runs) and our own tape 2022-2026 (separate series, each with its own
     warm-up: the percentile of a day is taken against the trailing 250 days of ITS tape).
  2. MARKERS, all CAUSAL (day i sees only days before i), one alarm rule for the ones that rank: rank against the trailing 250 days above the 80th percentile, so every marker carries about the same
     burden (~20% of the days) and the comparison between markers is a comparison at equal burden:
       vol    mean daily range of the 5 days before (the T-207 survivor);
       cusum  Page CUSUM (k=0.5) of the standardised log daily range, its alarm threshold set per leg to the same burden (the threshold is the only thing that sees the whole tape: it is a
              burden calibration, not an event fit);
       ticks  tick count of the eve against its trailing past (activity);
       spread relative spread of the eve (the Dukascopy tape only: our rates carry a different spread field);
       reach  the 30-day range up to the eve, LOW against the trailing past (compression of the monthly reach, the T-409.1 mechanism);
       breadth the share of the legs whose vol alarm is on (on at 50% and above).
  3. EVENTS: the hour that sets the piggy floor of each leg's champion in each era (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15), asked of the same
     machine that t470_gauntlet.where_set asks. Per marker: on or off on the event day, the age of the alarm in days, and for an off marker the days to its next alarm.
  4. CEILING OF A REACTION (T-429 style, no runs): the share of the drawdown increments (floating_min) and the share of the closed income that fall inside alarm hours, and the yearly income per
     max drawdown IF inside the alarm hours there were neither damage nor income. Paired by (leg, era) cell: won, lost, tied within 2%; income and drawdown halves apart; a trades column.
  5. PART A: does the monthly reach of the tape (the median 30-bar range in % of price, as T-409) explain the difference between the eras of the same leg in the champion's yearly income/floor?
  6. NAMED DATES (fixed before any number, from general knowledge): the state of every marker on those days, descriptive.

    python -X utf8 scripts/t510_regime_markers.py --self-test
    python -X utf8 scripts/t510_regime_markers.py --mini USDJPY
    python -X utf8 scripts/t510_regime_markers.py --report --write docs/reports/T510_regime_markers.txt
"""
# table:ok - the tables describe marker behaviour; the one verdict table (ceiling cells) is paired by (leg, era) cell and carries its won/lost/tied count, halves and trades
# netprofit:ok - no net profit is read: income here is the closed profit plus the terminal floating of the champion's own curves
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STORE = os.path.join(ROOT, "logs", "t510")
HIST = r"<DATA>\tick_cache_duka_hist"                 # Dukascopy hourly rates of the T-485 windows (and the monthly ticks)
LOCAL = os.path.join(ROOT, "tick_cache")                # our own tape: hourly rates of 2022-06-01..2026-07-15
OURS = ("2022-06-01", "2026-07-15")
LEGS = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD", "GBPCAD", "NZDCHF")
ERAS = ("early", "mid", "ours")
WINDOW = 250                    # trailing days a day is ranked against
MIN_HIST = 60                   # ranks need this many trailing values
ALARM_PCT = 80.0
BURDEN = 0.20
MIN_BARS = 8                    # a day with fewer hourly bars (a holiday stub) is not a day of the series
TIE = 0.02                      # a cell's yearly ratio within 2% of its base is a tie (as T-508)
MARKERS = ("vol", "cusum", "ticks", "spread", "reach", "breadth")
POINT = {"JPY": 0.001}          # price step of a point; every other pair 0.00001
SECONDS_DAY = 86400

#: dates named BEFORE any number was looked at, from general knowledge of the market (not from this data); descriptive only
NAMED = (("2008-09-15", "Lehman"), ("2008-10-24", "carry unwind low"), ("2011-03-17", "yen spike after Tohoku"), ("2011-08-04", "SNB cut, BoJ intervention"),
         ("2011-09-06", "SNB floor 1.20"), ("2011-10-31", "BoJ intervention"), ("2015-01-15", "SNB floor removed"), ("2015-08-24", "China devaluation, flash crash"),
         ("2016-06-24", "Brexit"), ("2016-10-07", "GBP flash crash"), ("2018-02-05", "volatility spike"), ("2020-03-09", "covid, oil"), ("2020-03-16", "covid"),
         ("2022-09-26", "mini-budget Monday"), ("2024-08-05", "yen carry unwind Monday"))


# ------------------------------------------------------------------ data layer: hourly rates -> daily series

H1_NAME = re.compile(r"^(?P<sym>[A-Z]{6})_H1_(?P<d0>\d{4}-\d{2}-\d{2})_(?P<d1>\d{4}-\d{2}-\d{2})_[0-9a-f]{16}_rates\.parquet$")


def h1_files(sym: str, tape: str, hist: str = HIST, local: str = LOCAL) -> list:
    """The hourly-rates files of a leg on a tape: 'duka' = the Dukascopy files of the history cache whose window lies inside 2008-01-01..2022-06-30 (the later Dukascopy windows are another
    experiment); 'ours' = the local file of exactly the window of our tape."""
    out = []
    root = hist if tape == "duka" else local
    for p in glob.glob(os.path.join(root, "%s_H1_*_rates.parquet" % sym)):
        m = H1_NAME.match(os.path.basename(p))
        if not m:
            continue
        d0, d1 = m.group("d0"), m.group("d1")
        if tape == "duka" and d0 >= "2008-01-01" and d1 <= "2022-06-30":
            out.append(p)
        elif tape == "ours" and (d0, d1) == OURS:
            out.append(p)
    return sorted(out)


def read_h1(paths: list) -> dict:
    """Hourly bars of several overlapping files merged by time: the bar with MORE ticks wins a duplicated hour (an edge bar of a window is partial)."""
    import pyarrow.parquet as pq
    cols = ("time", "open", "high", "low", "close", "tick_volume", "spread")
    parts = []
    for p in paths:
        t = pq.read_table(p, columns=list(cols))
        parts.append({c: np.asarray(t.column(c).to_numpy(zero_copy_only=False)) for c in cols})
    if not parts:
        return {}
    cat = {c: np.concatenate([p[c] for p in parts]) for c in cols}
    order = np.lexsort((cat["tick_volume"], cat["time"]))           # by time, then by ticks ascending: the LAST of a duplicated time has the most ticks
    cat = {c: v[order] for c, v in cat.items()}
    last = np.r_[cat["time"][1:] != cat["time"][:-1], True]
    return {c: v[last] for c, v in cat.items()}


def daily_of(bars: dict, min_bars: int = MIN_BARS) -> dict:
    """The daily series of hourly bars: day number (epoch // 86400), open, high, low, close, ticks, tick-weighted mean spread in points, hourly bars of the day. Days with fewer than
    min_bars hourly bars are dropped."""
    if not bars:
        return {}
    t = bars["time"].astype(np.int64)
    day = t // SECONDS_DAY
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(t)]
    nb = ends - starts
    tv = bars["tick_volume"].astype(np.float64)
    w_sp = np.add.reduceat(bars["spread"].astype(np.float64) * tv, starts)
    ticks = np.add.reduceat(tv, starts)
    d = {"day": day[starts], "open": bars["open"][starts], "close": bars["close"][ends - 1], "high": np.maximum.reduceat(bars["high"], starts),
         "low": np.minimum.reduceat(bars["low"], starts), "ticks": ticks, "spread": np.where(ticks > 0, w_sp / np.maximum(ticks, 1.0), np.nan), "nbars": nb}
    keep = nb >= min_bars
    return {k: v[keep] for k, v in d.items()}


_DAILY: dict = {}


def daily(sym: str, tape: str) -> dict:
    """Cached daily series of a leg on a tape ({} when it has no hourly rates)."""
    k = (sym, tape)
    if k not in _DAILY:
        _DAILY[k] = daily_of(read_h1(h1_files(sym, tape)))
    return _DAILY[k]


def range_pct(d: dict) -> np.ndarray:
    return (d["high"] - d["low"]) / ((d["high"] + d["low"]) / 2.0) * 100.0


def rel_spread(d: dict, sym: str) -> np.ndarray:
    """Relative spread of the day in % of the price (the bar spread is in points)."""
    pt = POINT["JPY"] if sym.endswith("JPY") or sym.startswith("JPY") else 0.00001
    return d["spread"] * pt / d["close"] * 100.0


# ------------------------------------------------------------------ markers: causal scores and alarms

def trailing_rank(v: np.ndarray, window: int = WINDOW, min_hist: int = MIN_HIST) -> np.ndarray:
    """Percentile (0..100, ties split) of v[i] against the TRAILING `window` values before it - the value's own recent past, never its future. nan until min_hist values exist."""
    n = len(v)
    out = np.full(n, np.nan)
    for i in range(n):
        x = v[i]
        if np.isnan(x):
            continue
        h = v[max(0, i - window):i]
        h = h[~np.isnan(h)]
        if len(h) < min_hist:
            continue
        out[i] = 100.0 * (float((h < x).sum()) + 0.5 * float((h == x).sum())) / len(h)
    return out


def prior_mean(x: np.ndarray, k: int) -> np.ndarray:
    """Mean of the k values BEFORE each position (index i never sees x[i])."""
    n = len(x)
    out = np.full(n, np.nan)
    c = np.concatenate([[0.0], np.cumsum(np.where(np.isnan(x), 0.0, x))])
    ok = np.concatenate([[0], np.cumsum(~np.isnan(x))])
    for i in range(k, n):
        if ok[i] - ok[i - k] == k:
            out[i] = (c[i] - c[i - k]) / k
    return out


def prior_range(high: np.ndarray, low: np.ndarray, k: int) -> np.ndarray:
    """Range of the k days BEFORE each position, in % of its midpoint."""
    n = len(high)
    out = np.full(n, np.nan)
    for i in range(k, n):
        h, l = float(np.max(high[i - k:i])), float(np.min(low[i - k:i]))
        out[i] = (h - l) / ((h + l) / 2.0) * 100.0
    return out


def cusum_state(rng: np.ndarray, k: float = 0.5, window: int = WINDOW, min_hist: int = MIN_HIST) -> np.ndarray:
    """Page CUSUM of the log daily range standardised by its trailing median and MAD (the window BEFORE the day). state[i] is the statistic after day i-1: causal."""
    x = np.log(np.maximum(rng, 1e-12))
    n = len(x)
    z = np.full(n, np.nan)
    for j in range(n):
        h = x[max(0, j - window):j]
        h = h[~np.isnan(h)]
        if len(h) < min_hist or np.isnan(x[j]):
            continue
        med = float(np.median(h))
        mad = 1.4826 * float(np.median(np.abs(h - med)))
        if mad > 0:
            z[j] = (x[j] - med) / mad
    state = np.full(n, np.nan)
    s, seen = 0.0, False
    for i in range(n):
        state[i] = s if seen else np.nan
        if not np.isnan(z[i]):
            s = max(0.0, s + z[i] - k)
            seen = True
    return state


def alarm_by_rank(rank: np.ndarray, pct: float = ALARM_PCT):
    """(on, defined): on where the rank is above pct."""
    defined = ~np.isnan(rank)
    return (np.where(defined, rank, 0.0) > pct) & defined, defined


def alarm_by_burden(score: np.ndarray, burden: float = BURDEN):
    """(on, defined): the alarm is on for the top `burden` share of the defined days of the WHOLE series by this score (average ranks, so a tied block is on or off together). A burden
    calibration, not an event fit: it is how every marker is brought to the burden of the vol marker on the same leg and tape."""
    import rank_signal as RS
    defined = ~np.isnan(score)
    on = np.zeros(len(score), dtype=bool)
    n = int(defined.sum())
    if n < MIN_HIST or burden <= 0:
        return on, defined
    r = np.asarray(RS._rank(list(score[defined])), dtype=float)
    on[np.flatnonzero(defined)] = r / (n - 1) > 1.0 - burden
    return on, defined


def leg_alarms(sym: str, d: dict, with_spread: bool) -> dict:
    """{marker: (on, defined)} of one leg on one tape (breadth is added across legs by breadth_alarm). The vol marker is the T-207 rule as it is (rank against the trailing 250 days above 80);
    its burden varies with the tape (a rank against a trailing window is not a constant share when the tape drifts: 14-22% measured on the mini-run), so EVERY OTHER marker is brought to the
    realised burden of vol on the same leg and tape - the comparison between markers is then a comparison at equal burden."""
    rng = range_pct(d)
    vol = alarm_by_rank(trailing_rank(prior_mean(rng, 5)))
    b1 = float(vol[0][vol[1]].mean()) if vol[1].any() else BURDEN
    out = {"vol": vol,
           "cusum": alarm_by_burden(cusum_state(rng), b1),
           "ticks": alarm_by_burden(trailing_rank(np.r_[np.nan, d["ticks"][:-1]]), b1),
           "reach": alarm_by_burden(trailing_rank(-prior_range(d["high"], d["low"], 30)), b1)}
    if with_spread:
        sp = rel_spread(d, sym)
        out["spread"] = alarm_by_burden(trailing_rank(np.r_[np.nan, sp[:-1]]), b1)
    return out


def breadth_alarm(per_leg: dict, min_legs: int = 4, share: float = 0.5) -> dict:
    """{leg: (on, defined)}: on a day when at least `share` of the legs that have a vol marker that day have it on; defined needs min_legs legs. per_leg: {leg: (days, on, defined)}."""
    days = sorted({int(x) for v in per_leg.values() for x in v[0]})
    idx = {x: i for i, x in enumerate(days)}
    n_on = np.zeros(len(days))
    n_def = np.zeros(len(days))
    for dd, on, de in per_leg.values():
        for j, x in enumerate(dd):
            if de[j]:
                n_def[idx[int(x)]] += 1
                n_on[idx[int(x)]] += 1 if on[j] else 0
    ok = n_def >= min_legs
    sh = np.where(ok, n_on / np.maximum(n_def, 1), 0.0)
    return {leg: (np.array([bool(ok[idx[int(x)]] and sh[idx[int(x)]] >= share) for x in dd]), np.array([bool(ok[idx[int(x)]]) for x in dd])) for leg, (dd, _o, _d) in per_leg.items()}


def alarm_age(on: np.ndarray, i: int) -> int:
    """Consecutive alarm days ending at (and including) day i; 0 when off."""
    k = 0
    while i - k >= 0 and on[i - k]:
        k += 1
    return k


def days_to_next(on: np.ndarray, i: int):
    """Days from index i to the next alarm day (None when there is none)."""
    j = i + 1
    while j < len(on):
        if on[j]:
            return j - i
        j += 1
    return None


# ------------------------------------------------------------------ cells: the champions' curves, the binding hour, the ceiling of a reaction

CELLS_CACHE = os.path.join(STORE, "cells.json")
CELLS_V = 2                                       # bump when the meaning of measure() changes; 2 = T-522 (closed hours carry the last live floating): entries without it are recomputed (dw-12 A-F2)


def era_windows() -> dict:
    import t508_floor_levers as T
    return {"early": T.COMMON_ERA["early"], "mid": T.COMMON_ERA["mid"], "ours": OURS}


def tape_of(era: str) -> str:
    return "ours" if era == "ours" else "duka"


def _read_json(path: str) -> dict:
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def _stamp(path: str):
    try:
        st = os.stat(path)
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


def binding_hour(leg: dict, floor: float):
    """The hour at which the piggy machine dies with BIND_SHARE of the floor - the event that sets it (the same question t470_gauntlet.where_set asks)."""
    import t268_mutual_aid as M
    import t470_gauntlet as G
    if not floor or floor == float("inf"):
        return None
    return M.withdrawal_machine({"X": leg}, capital=G.BIND_SHARE * floor, mode="tp").get("dead_at")


def side_curve(floating_min, floating_close, n: int) -> np.ndarray:
    """Floating of one side per hour, n hours. An hour with NO TICKS is None in the document (the market is closed: every weekend and holiday, 30% of the hours); it is NOT 'no basket' - a standing
    basket lives through the weekend. Such an hour carries the floating at the close of the last live hour; read as zero (the T-417/T-429 convention until 2026-10-01, T-513) the curve falls
    to zero at every weekend and every week open re-counts the whole standing drawdown as a fresh damage increment: 16-80% of the 'damage' and the 20-36% share of the hour of the week open
    (T-429: '37% of the floor') were that re-count. dw-11 M3 (02.10.2026): the carried value is the last live hour's floating_MIN, the statistic the live hours use; carrying the CLOSE
    (T-513 until dw-11) booked (close_fri - min_mon) as damage at every reopen, a step a live-to-live transition never books. floating_close is kept in the signature, no longer read."""
    out, hold = np.zeros(n), 0.0
    for i in range(n):
        v = floating_min[i] if i < len(floating_min) else None
        if v is not None:
            hold = float(v)                                     # dw-11 M3: one statistic (the MIN) on live and closed hours
            out[i] = float(v)
        else:
            out[i] = hold
    return out


def load_cells(sym: str, log=print) -> dict:
    """{era: cell} of the champion of a leg: the cut arrays (hour epochs, floating_min of both sides summed - the T-417/T-429 drawdown curve, with the closed-market hours carrying the standing
    floating, see side_curve -, closed cycles) and the machine's numbers (floor, income, trades, binding hour), the latter cached by the document's file state."""
    import t508_floor_levers as T
    docs = T.era_docs(sym, True)
    views = T._era_views(docs)
    cache = _read_json(CELLS_CACHE)
    out = {}
    for era, (d0, d1) in era_windows().items():
        doc = views.get(era)
        if doc is None or not doc.get("sides"):
            log("[T-510] %s %s: нет прогона с кривыми по сторонам" % (sym, era))
            continue
        sd = doc["sides"]
        e_long, e_short = list(sd["long"]["hour_epoch"] or []), list(sd["short"]["hour_epoch"] or [])
        if e_long and e_short and e_long != e_short:
            log("[T-510] %s %s: часы сторон не сходятся - пропуск" % (sym, era))
            continue
        ep = np.asarray(e_long or e_short, dtype=np.int64)
        a, b = T._ep(d0), T._ep(d1)

        def col(side):
            return side_curve(sd[side]["floating_min"] or [], sd[side].get("floating_close") or [], len(ep))
        fl = col("long") + col("short")
        keep = (ep >= a) & (ep < b)
        cyc = np.array([c for c in doc["leg"]["cycles"] if a <= c[0] < b], dtype=float).reshape(-1, 2)
        lg = T._leg(doc)
        leg = T._cut(lg, a, b)
        mg_all = np.array([h[2] for h in lg["hours"]], dtype=float)                 # margin of both sides at the hour's close: the open volume
        if len(mg_all) != len(ep):
            mg_all = np.zeros(len(ep))
        c_od, c_lv, c_pf, c_life = [], [], [], []
        for x in doc.get("cycles_raw") or []:
            if not x.get("open_time"):
                continue
            o = T._ep(x["open_time"])
            if not (a <= o < b):
                continue
            c_od.append(o // SECONDS_DAY)
            c_lv.append(int(x.get("levels") or 0))
            if x.get("closed") and x.get("profit") is not None and x.get("close_time"):
                c_pf.append(float(x["profit"]))
                c_life.append((T._ep(x["close_time"]) - o) / 86400.0)
            else:
                c_pf.append(float("nan"))
                c_life.append(float("nan"))
        key = "%s|%s|%d|%d" % (sym, era, a, b)
        st = _stamp(doc.get("_path", ""))
        hit = cache.get(key)
        if hit and hit.get("stamp") == st and st is not None and hit.get("v") == CELLS_V:
            m = hit["m"]
        else:
            ms = T.measure(leg)
            m = {"floor": ms["floor"], "income": ms["income"], "trades": ms["trades"], "bind": binding_hour(leg, ms["floor"])}
            cache[key] = {"stamp": st, "v": CELLS_V, "m": m}
            _write_json(CELLS_CACHE, cache)
        out[era] = {"sym": sym, "era": era, "a": a, "b": b, "years": (b - a) / T._YEAR, "ep": ep[keep], "fl": fl[keep], "mg": mg_all[keep], "cyc_t": cyc[:, 0].astype(np.int64), "cyc_p": cyc[:, 1],
                    "cyc_open_day": np.array(c_od, dtype=np.int64), "cyc_levels": np.array(c_lv, dtype=int), "cyc_profit": np.array(c_pf, dtype=float), "cyc_life": np.array(c_life, dtype=float),
                    "floor": m["floor"], "income": m["income"], "trades": m["trades"], "bind": m["bind"]}
    return out


def alarm_series(sym: str, tape: str) -> dict:
    """{marker: (days, on, defined)} of a leg on a tape (breadth is not here: it needs the other legs)."""
    d = daily(sym, tape)
    if not d:
        return {}
    al = leg_alarms(sym, d, with_spread=(tape == "duka"))
    return {k: (d["day"], v[0], v[1]) for k, v in al.items()}


def all_alarms(legs: tuple = LEGS) -> dict:
    """{(leg, tape): {marker: (days, on, defined)}} including breadth (per tape, across the legs)."""
    out = {}
    for tape in ("duka", "ours"):
        per = {}
        for sym in legs:
            s = alarm_series(sym, tape)
            if s:
                out[(sym, tape)] = s
                per[sym] = s["vol"]
        if per:
            for sym, (on, de) in breadth_alarm(per).items():
                out[(sym, tape)]["breadth"] = (per[sym][0], on, de)
    return out


def _on_hours(ep: np.ndarray, days: np.ndarray, on: np.ndarray) -> np.ndarray:
    """Alarm state of each hour epoch: the state of its day; an hour of a day with no marker value is off."""
    hd = ep // SECONDS_DAY
    idx = np.clip(np.searchsorted(days, hd), 0, len(days) - 1)
    return (days[idx] == hd) & on[idx]


def reaction(cell: dict, days, on, defined, tie: float = TIE, extra=None) -> dict:
    """The CEILING of a reaction to a marker on one (leg, era) cell, no runs. Damage is the positive increments of the drawdown max(-floating_min, 0) (T-429); the counterfactual path
    ignores every increment that falls inside an alarm hour (recoveries stay, the path is floored at zero) and the income of the cycles that closed inside alarm hours is lost. The base ratio
    and the counterfactual ratio are both yearly income / max drawdown (the floating curve, not the piggy capital, so both sides of the pair are the same metric).
    extra: an hourly boolean (the state of the book BEFORE the hour, e.g. heavy_mask) ANDed with the alarm - the protection applies only where both hold; days=None means no alarm at all
    (the book-state rule alone)."""
    ep, fl = cell["ep"], cell["fl"]
    if not len(ep):
        return {}
    on_h = _on_hours(ep, days, on & defined) if days is not None else np.ones(len(ep), dtype=bool)
    if extra is not None:
        on_h = on_h & extra
    dd = np.maximum(-fl, 0.0)
    inc = np.diff(dd, prepend=0.0)
    pos = np.where(inc > 0, inc, 0.0)
    path, mx = 0.0, 0.0
    for x, o in zip(inc.tolist(), on_h.tolist()):
        if o and x > 0:
            x = 0.0
        path = path + x
        if path < 0:
            path = 0.0
        if path > mx:
            mx = path
    if len(cell["cyc_t"]):
        on_c = _on_hours(cell["cyc_t"], days, on & defined) if days is not None else np.ones(len(cell["cyc_t"]), dtype=bool)
        if extra is not None:
            on_c = on_c & extra[np.clip(np.searchsorted(ep, cell["cyc_t"], side="right") - 1, 0, len(ep) - 1)]       # the book state of the hour the cycle closed in
    else:
        on_c = np.zeros(0, dtype=bool)
    closed = float(cell["cyc_p"].sum())
    inc_alarm = float(cell["cyc_p"][on_c].sum()) if len(on_c) else 0.0
    f0, f1, y = float(dd.max()), float(mx), cell["years"]
    i0, i1 = float(cell["income"]), float(cell["income"]) - inc_alarm
    r0 = (i0 / y) / f0 if f0 > 0 else None
    r1 = (i1 / y) / f1 if f1 > 0 else (float("inf") if i1 > 0 else None)
    verdict = None
    if r0 is not None and r1 is not None:
        tol = max(tie * abs(r0), 0.005)
        verdict = "win" if r1 - r0 > tol else "loss" if r0 - r1 > tol else "tie"
    tot = float(pos.sum())
    return {"hours_share": float(on_h.mean()), "dmg_share": (float(pos[on_h].sum()) / tot) if tot > 0 else None, "income_share": (inc_alarm / closed) if closed > 0 else None,
            "floor0": f0, "floor1": f1, "income0": i0, "income1": i1, "r0": r0, "r1": r1, "verdict": verdict, "trades": int(len(cell["cyc_p"])), "trades_kept": int((~on_c).sum()) if len(on_c) else 0}


def event_state(cell: dict, series: dict, marker: str) -> dict:
    """The marker on the day of the cell's binding hour: {state: on/off/undef, age, next, burden} - burden is the share of alarm days inside the cell's own window (the chance level)."""
    days, on, de = series[marker]
    if cell["bind"] is None:
        return {"state": "undef", "why": "нет часа гибели"}
    ev = int(cell["bind"]) // SECONDS_DAY
    i = int(np.searchsorted(days, ev, side="right")) - 1
    if i < 0 or ev - int(days[i]) > 3 or not de[i]:
        return {"state": "undef", "why": "нет значения маркера"}
    win = (days >= cell["a"] // SECONDS_DAY) & (days < cell["b"] // SECONDS_DAY) & de
    return {"state": "on" if on[i] else "off", "age": alarm_age(on, i), "next": None if on[i] else days_to_next(on, i), "burden": float(on[win].mean()) if win.any() else 0.0, "day": int(days[i])}


# ------------------------------------------------------------------ part A: does the monthly reach of the tape explain the eras of a leg?

REACH_BARS = 30                 # as T-409: 30 consecutive daily bars


def reach_median(high: np.ndarray, low: np.ndarray, bars: int = REACH_BARS):
    """Median over start days of the range of the next `bars` daily bars, in % of its midpoint (T-409 reach, price-level neutral)."""
    n = len(high)
    if n < bars * 3:
        return None
    v = []
    for i in range(0, n - bars):
        h, l = float(np.max(high[i:i + bars])), float(np.min(low[i:i + bars]))
        v.append((h - l) / ((h + l) / 2.0) * 100.0)
    return float(np.median(v))


def era_stats(sym: str, cells: dict) -> dict:
    """{era: {rng_med, reach_med, yearly, floor}}: the tape of the era (median daily range %, reach %) beside the champion's yearly income/floor in that era."""
    out = {}
    for era, c in cells.items():
        d = daily(sym, tape_of(era))
        if not d:
            continue
        m = (d["day"] >= c["a"] // SECONDS_DAY) & (d["day"] < c["b"] // SECONDS_DAY)
        if m.sum() < REACH_BARS * 3:
            continue
        rng = range_pct({k: v[m] for k, v in d.items()})
        floor = c["floor"]
        out[era] = {"rng_med": float(np.median(rng)), "reach_med": reach_median(d["high"][m], d["low"][m]), "days": int(m.sum()),
                    "yearly": (c["income"] / c["years"]) / floor if floor and floor != float("inf") and floor > 0 else None, "floor": floor}
    return out


def concordance(stats: dict, key: str = "reach_med", only=ERAS) -> dict:
    """Within each leg, every pair of its eras: does the tape statistic order the two eras the way the champion's yearly ratio does? Ties are left out. Also the rank correlation of the
    leg-centred values over all cells. only: the eras that take part (the champion's value on our tape is the winner of the campaign's own selection there, a comparator that saw the
    judging half, so the pair of out-of-sample Dukascopy eras is read apart)."""
    import rank_signal as RS
    agree = total = 0
    xs, ys = [], []
    for sym, per in stats.items():
        eras = [e for e in ERAS if e in only and e in per and per[e].get(key) is not None and per[e].get("yearly") is not None]
        for i in range(len(eras)):
            for j in range(i + 1, len(eras)):
                dx = per[eras[i]][key] - per[eras[j]][key]
                dy = per[eras[i]]["yearly"] - per[eras[j]]["yearly"]
                if dx == 0 or dy == 0:
                    continue
                total += 1
                agree += 1 if (dx > 0) == (dy > 0) else 0
        if len(eras) >= 2:
            mx = sum(per[e][key] for e in eras) / len(eras)
            my = sum(per[e]["yearly"] for e in eras) / len(eras)
            for e in eras:
                xs.append(per[e][key] - mx)
                ys.append(per[e]["yearly"] - my)
    return {"agree": agree, "total": total, "rho": RS.spearman(xs, ys) if len(xs) >= 6 else None, "cells": len(xs)}


# ------------------------------------------------------------------ the analysis over the legs

def analyse(legs: tuple = LEGS, log=print) -> dict:
    """Events, reaction ceilings and part A over the legs: {rows, react, stats, alarms}."""
    alarms = all_alarms(legs)
    rows, react, stats = [], [], {}
    for sym in legs:
        cells = load_cells(sym, log)
        for era, c in cells.items():
            ser = alarms.get((sym, tape_of(era)))
            if not ser:
                log("[T-510] %s %s: нет суточного ряда ленты" % (sym, era))
                continue
            row = {"sym": sym, "era": era, "bind": c["bind"], "floor": c["floor"], "income": c["income"], "years": c["years"], "trades": c["trades"], "m": {}}
            for mk, (days, on, de) in ser.items():
                row["m"][mk] = event_state(c, ser, mk)
                rx = reaction(c, days, on, de)
                if rx:
                    react.append(dict(rx, sym=sym, era=era, marker=mk))
            rows.append(row)
        stats[sym] = era_stats(sym, cells)
        del cells
        log("[T-510] %s: готово" % sym)
    return {"rows": rows, "react": react, "stats": stats, "alarms": alarms}


def _median(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def summarize_events(rows: list, marker: str, eras=ERAS, syms=None) -> dict:
    """Hits of a marker on the binding days: counted, the chance level (the sum of the cells' own burdens), the lift, the ages of the hits, the lag of the misses."""
    st = [r["m"][marker] for r in rows if marker in r["m"] and r["era"] in eras and (syms is None or r["sym"] in syms) and r["m"][marker]["state"] != "undef"]
    hits = [s for s in st if s["state"] == "on"]
    offs = [s for s in st if s["state"] == "off"]
    exp = sum(s["burden"] for s in st)
    ages = [s["age"] for s in hits]
    return {"n": len(st), "hits": len(hits), "rate": (len(hits) / len(st)) if st else None, "expected": exp, "lift": (len(hits) / exp) if exp > 0 else None,
            "median_age": _median(ages), "age10": sum(1 for a in ages if a >= 10), "off": len(offs), "lag_median": _median([s["next"] for s in offs if s["next"] is not None]),
            "never": sum(1 for s in offs if s["next"] is None)}


def summarize_reaction(react: list, marker: str, eras=ERAS) -> dict:
    rs = [r for r in react if r["marker"] == marker and r["era"] in eras and r.get("verdict")]
    inc_ch = [(r["income1"] - r["income0"]) / abs(r["income0"]) for r in rs if r["income0"]]
    fl_ch = [(r["floor1"] - r["floor0"]) / r["floor0"] for r in rs if r["floor0"]]
    ra_ch = [(r["r1"] / r["r0"] - 1.0) for r in rs if r["r0"] and r["r1"] is not None and r["r1"] != float("inf") and r["r0"] > 0]
    return {"n": len(rs), "win": sum(1 for r in rs if r["verdict"] == "win"), "loss": sum(1 for r in rs if r["verdict"] == "loss"), "tie": sum(1 for r in rs if r["verdict"] == "tie"),
            "hours": _median([r["hours_share"] for r in rs]), "dmg": _median([r["dmg_share"] for r in rs]), "income": _median([r["income_share"] for r in rs]),
            "d_income": _median(inc_ch), "d_floor": _median(fl_ch), "d_ratio": _median(ra_ch),
            "trades_kept": (sum(r["trades_kept"] for r in rs) / max(1, sum(r["trades"] for r in rs)))}


def ceiling_split(rows: list, react: list, marker: str) -> dict:
    """What the ceiling of a reaction BUYS and what it costs, split by whether the alarm was ON at the worst hour of the cell (a cell the alarm covered) or OFF (a cell it did not).
    Per group: the yearly income given up, the floor saved (max drawdown of the floating curve, base minus protected), the price in yearly income per unit of floor saved, and the price of
    the trivial alternative - scaling the lots down - which is the group's own yearly income per unit of floor. The sums run over separate (leg, era) cells, not over a portfolio."""
    ev = {(r["sym"], r["era"]): r for r in rows}
    cells = []
    for x in react:
        if x["marker"] != marker or not x.get("verdict"):
            continue
        r = ev.get((x["sym"], x["era"]))
        if not r or marker not in r["m"] or r["m"][marker]["state"] == "undef":
            continue
        cells.append(dict(x, years=r["years"], state=r["m"][marker]["state"], code=_code(r["m"][marker])))

    def agg(grp):
        inc_yr = sum(c["income0"] / c["years"] for c in grp)
        lost = sum((c["income0"] - c["income1"]) / c["years"] for c in grp)
        f0 = sum(c["floor0"] for c in grp)
        saved = sum(c["floor0"] - c["floor1"] for c in grp)
        return {"n": len(grp), "inc_year": inc_yr, "lost_year": lost, "floor0": f0, "saved": saved, "price": (lost / saved) if saved > 0 else None, "own_ratio": (inc_yr / f0) if f0 else None}
    return {"all": agg(cells), "on": agg([c for c in cells if c["state"] == "on"]), "off": agg([c for c in cells if c["state"] == "off"]), "cells": cells,
            "wins": [c for c in cells if c["verdict"] == "win"]}


def named_state(alarms: dict, sym: str, date: str, marker: str):
    """The marker of a leg on a named date (the tape by date: Dukascopy before 2022-06, ours after): 'ON17', 'off', '-' (no value that day)."""
    tape = "ours" if date >= OURS[0] else "duka"
    ser = alarms.get((sym, tape))
    if not ser or marker not in ser:
        return "-"
    days, on, de = ser[marker]
    ev = int(dt.datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()) // SECONDS_DAY
    i = int(np.searchsorted(days, ev, side="right")) - 1
    if i < 0 or ev - int(days[i]) > 3 or not de[i]:
        return "-"
    return ("ON%d" % alarm_age(on, i)) if on[i] else "off"


def _code(s: dict) -> str:
    if s["state"] == "undef":
        return "-"
    if s["state"] == "on":
        return "ON%d" % s["age"]
    return "off+%s" % (s["next"] if s["next"] is not None else "inf")


def _epoch_date(e) -> str:
    return dt.datetime.utcfromtimestamp(int(e)).strftime("%Y-%m-%d") if e is not None else "-"


def render(res: dict) -> str:
    rows, react, stats, alarms = res["rows"], res["react"], res["stats"], res["alarms"]
    L = ["T-510 МАРКЕРЫ СМЕНЫ РЕЖИМА НА ДЛИННОЙ ИСТОРИИ (без прогонов движка: часовые бары лент и почасовые кривые чемпионов T-508)",
         "ПРОИСХОЖДЕНИЕ: scripts/t510_regime_markers.py --report, %s; ленты: Dukascopy 2008-2022 (часовые бары прогонов якорей) и наша 2022-2026; эпохи early/mid/ours - общие окна T-508; чемпионы T215 robo, "
         "кривые floating_min по сторонам; пол и час гибели - машина копилки (t470_gauntlet.BIND_SHARE)." % time.strftime("%Y-%m-%d %H:%M"),
         "МАРКЕРЫ (все причинные: день i видит дни до i-1): vol - средний дневной размах 5 дней до, ранг против скользящих 250 дней выше 80 (правило T-207, как есть); cusum - CUSUM (k=0.5) стандартизованного "
         "логарифма дневного размаха; ticks - число тиков накануне; reach - 30-дневный размах до вчера, НИЗКИЙ против прошлого (сжатие досягаемости); spread - относительный спред накануне (только лента "
         "Dukascopy); breadth - доля ног с тревогой vol не меньше 50%%. Нагрузка каждого маркера кроме vol и breadth приведена к реальной нагрузке vol на той же ноге и ленте.", ""]
    # coverage
    L.append("ПОКРЫТИЕ СУТОЧНЫХ РЯДОВ (дни с не меньше %d часовыми барами):" % MIN_BARS)
    for (sym, tape), ser in sorted(alarms.items()):
        d = daily(sym, tape)
        days = d["day"]
        gaps = np.flatnonzero(np.diff(days) > 5)
        gl = "; ".join("%s+%dд" % (_epoch_date(int(days[g]) * SECONDS_DAY), int(days[g + 1] - days[g])) for g in gaps) or "нет"
        b = {k: float(v[1][v[2]].mean()) for k, v in ser.items() if k != "breadth" and v[2].any()}
        L.append("  %-7s %-4s дней %5d  %s..%s  дыры больше 5 дней: %s; нагрузка: %s" % (
            sym, tape, len(days), _epoch_date(int(days[0]) * SECONDS_DAY), _epoch_date(int(days[-1]) * SECONDS_DAY), gl, ", ".join("%s %.0f%%" % (k, 100 * v) for k, v in b.items())))
    L.append("")
    # events
    L.append("СОБЫТИЯ: час, задающий пол копилки чемпиона (нога x эпоха). ON<n> - тревога включена в день события, n дней подряд; off+<k> - выключена, следующая тревога через k дней; - нет значения.")
    L.append("  %-7s %-5s %-11s %9s %7s   %s" % ("нога", "эпоха", "день гибели", "пол", "год д/п", "  ".join("%-8s" % m for m in MARKERS)))
    for r in sorted(rows, key=lambda x: (x["sym"], ERAS.index(x["era"]))):
        yr = (r["income"] / r["years"]) / r["floor"] if r["floor"] and r["floor"] != float("inf") and r["floor"] > 0 else None
        L.append("  %-7s %-5s %-11s %9.0f %7s   %s" % (r["sym"], r["era"], _epoch_date(r["bind"]), r["floor"], "-" if yr is None else "%.2f" % yr,
                                                      "  ".join("%-8s" % (_code(r["m"][m]) if m in r["m"] else "-") for m in MARKERS)))
    days_set = {(r["bind"] // SECONDS_DAY) for r in rows if r["bind"] is not None}
    L.append("  событий нога-эпоха %d, разных дней гибели %d (события одного дня - один рыночный эпизод: ГРАНИЦА КОРПУСА, независимых наблюдений меньше, чем строк)" % (len(rows), len(days_set)))
    L.append("")
    L.append("СВОДКА ПО СОБЫТИЯМ (случайно ожидалось попаданий = сумма собственных нагрузок окон; подъём = попаданий / ожидалось):")
    L.append("  %-8s %6s %6s %8s %7s %6s %9s %6s %5s %10s" % ("маркер", "событ.", "ON", "доля", "ожид.", "подъём", "мед.возр.", "возр10", "off", "мед.лаг"))
    summ = {}
    for mk in MARKERS:
        s = summarize_events(rows, mk)
        summ[mk] = s
        if not s["n"]:
            continue
        L.append("  %-8s %6d %6d %7.0f%% %7.1f %6s %9s %6d %5d %10s" % (mk, s["n"], s["hits"], 100 * s["rate"], s["expected"], "-" if s["lift"] is None else "%.1f" % s["lift"],
                                                                   "-" if s["median_age"] is None else "%.0f" % s["median_age"], s["age10"], s["off"],
                                                                   "-" if s["lag_median"] is None else "%.0f дн." % s["lag_median"]))
    L.append("  по эпохам (vol): " + "; ".join("%s: ON %d из %d" % (e, summarize_events(rows, "vol", eras=(e,))["hits"], summarize_events(rows, "vol", eras=(e,))["n"]) for e in ERAS))
    L.append("")
    # reaction ceilings
    L.append("ПОТОЛОК РЕАКЦИИ (парно по ячейкам нога-эпоха; метрика - годовой доход на макс. просадку кривой floating_min; в тревожных часах ни ущерба, ни дохода; ничья в пределах %d%%):" % int(100 * TIE))
    L.append("  %-8s %5s %5s %5s %5s | %7s %7s %7s | %8s %8s %9s | %7s" % ("маркер", "ячеек", "выигр", "проигр", "ничья", "часов", "ущерба", "дохода", "d доход", "d просад", "d год.д/п", "сделок"))
    rsum = {}
    for mk in MARKERS:
        s = summarize_reaction(react, mk)
        rsum[mk] = s
        if not s["n"]:
            continue
        f = lambda x: "-" if x is None else "%.0f%%" % (100 * x)       # noqa: E731
        L.append("  %-8s %5d %5d %5d %5d | %7s %7s %7s | %8s %8s %9s | %7s" % (mk, s["n"], s["win"], s["loss"], s["tie"], f(s["hours"]), f(s["dmg"]), f(s["income"]), f(s["d_income"]), f(s["d_floor"]),
                                                                           f(s["d_ratio"]), f(s["trades_kept"])))
    L.append("  (часов, ущерба, дохода - медианы доли внутри тревожных часов; d - медианное изменение при полной защите внутри тревоги; сделок - доля сделок вне тревоги)")
    for mk in ("vol", "ticks"):
        parts = []
        for e in ERAS:
            s = summarize_reaction(react, mk, eras=(e,))
            if s["n"]:
                parts.append("%s: выигр %d, проигр %d, ничья %d, d год.д/п %s" % (e, s["win"], s["loss"], s["tie"], "-" if s["d_ratio"] is None else "%+.0f%%" % (100 * s["d_ratio"])))
        L.append("  %s по эпохам (обе стороны раскола ленты): %s" % (mk, "; ".join(parts)))
    L.append("")
    L.append("ЧТО ПОКУПАЕТ ПОТОЛОК И СКОЛЬКО СТОИТ (пол - макс. просадка кривой, снятая полной защитой внутри тревоги; цена - годового дохода за единицу снятого пола; для сравнения масштаб лота вниз стоит")
    L.append("средний годовой доход на пол группы; суммы по отдельным ячейкам нога-эпоха, не по портфелю - у портфеля пол ниже суммы):")
    for mk in ("vol", "ticks"):
        sp = ceiling_split(rows, react, mk)
        if not sp["all"]["n"]:
            continue
        for key, name in (("all", "все ячейки"), ("on", "тревога ВКЛЮЧЕНА в худший час"), ("off", "тревога ВЫКЛЮЧЕНА в худший час")):
            g = sp[key]
            if not g["n"]:
                continue
            L.append("  %-5s %-32s ячеек %2d: отдано %4.1f%% годового дохода (%6.0f в год), снято %4.1f%% пола (%6.0f), цена %s; масштаб лота вниз %s" % (
                mk, name, g["n"], 100 * g["lost_year"] / g["inc_year"] if g["inc_year"] else 0.0, g["lost_year"], 100 * g["saved"] / g["floor0"] if g["floor0"] else 0.0, g["saved"],
                "-" if g["price"] is None else "%.2f в год" % g["price"], "-" if g["own_ratio"] is None else "%.2f" % g["own_ratio"]))
        if mk == "vol":
            for tape_name, eras_t in (("Dukascopy (early, mid)", ("early", "mid")), ("наша лента (ours)", ("ours",))):
                grp = [c for c in sp["cells"] if c["era"] in eras_t]
                if not grp:
                    continue
                inc_y = sum(c["income0"] / c["years"] for c in grp)
                f0 = sum(c["floor0"] for c in grp)
                lost = sum((c["income0"] - c["income1"]) / c["years"] for c in grp)
                saved = sum(c["floor0"] - c["floor1"] for c in grp)
                L.append("  vol  по ленте %-24s ячеек %2d: масштаб лота вниз стоит %.2f годового дохода на единицу пола (средний годовой доход на пол), потолок защиты %s" % (
                    tape_name, len(grp), inc_y / f0 if f0 else 0.0, "-" if saved <= 0 else "%.2f" % (lost / saved)))
        L.append("  %-5s выигрывают по годовому доходу на просадку (%d): %s" % (mk, len(sp["wins"]), "; ".join("%s %s (тревога %s: пол %+.0f%%, доход %+.0f%%)" % (
            c["sym"], c["era"], c["code"], 100 * (c["floor1"] / c["floor0"] - 1), 100 * (c["income1"] - c["income0"]) / abs(c["income0"]) if c["income0"] else 0.0) for c in sp["wins"])))
    L.append("  по ячейкам vol (нога, эпоха, тревога в худший час, пол до -> после, доход до -> после, цена за единицу снятого пола в год):")
    for c in sorted(ceiling_split(rows, react, "vol")["cells"], key=lambda z: (z["sym"], ERAS.index(z["era"]))):
        saved = c["floor0"] - c["floor1"]
        L.append("    %-7s %-5s %-8s пол %7.0f -> %7.0f (%+4.0f%%)  доход %7.0f -> %7.0f (%+4.0f%%)  цена %s" % (
            c["sym"], c["era"], c["code"], c["floor0"], c["floor1"], 100 * (c["floor1"] / c["floor0"] - 1), c["income0"], c["income1"], 100 * (c["income1"] - c["income0"]) / abs(c["income0"]) if c["income0"] else 0.0,
            "-" if saved <= 1e-9 else "%.2f" % ((c["income0"] - c["income1"]) / c["years"] / saved)))
    L.append("")
    # part A
    L.append("ЧАСТЬ А: ЛЕНТА ЭПОХИ И ГОДОВОЙ ДОХОД/ПОЛ ЧЕМПИОНА (дневной размах и месячная досягаемость - медианы по дням окна, % цены):")
    L.append("  %-7s %-5s %8s %8s %9s %9s" % ("нога", "эпоха", "размах", "досяг.", "год д/п", "пол"))
    for sym in sorted(stats):
        for e in ERAS:
            v = stats[sym].get(e)
            if v:
                L.append("  %-7s %-5s %7.3f%% %7.2f%% %9s %9.0f" % (sym, e, v["rng_med"], v["reach_med"] or 0.0, "-" if v["yearly"] is None else "%.2f" % v["yearly"], v["floor"]))
    ca = concordance(stats, "reach_med")
    cb = concordance(stats, "rng_med")
    cd = concordance(stats, "reach_med", only=("early", "mid"))
    L.append("  согласие знака внутри ноги по парам эпох: досягаемость %d из %d, rho центрированных значений %s; дневной размах %d из %d, rho %s (две меры - множественность названа, первична досягаемость)" % (
        ca["agree"], ca["total"], "-" if ca["rho"] is None else "%+.2f" % ca["rho"], cb["agree"], cb["total"], "-" if cb["rho"] is None else "%+.2f" % cb["rho"]))
    L.append("  только две эпохи Dukascopy (early против mid, обе вне окна отбора чемпионов): досягаемость согласна у %d пар из %d; значение чемпиона на нашей ленте - победитель отбора кампании на ней "
             "(сторона, видевшая судью), поэтому знак с участием ours читать нельзя" % (cd["agree"], cd["total"]))
    L.append("")
    # named dates
    L.append("ИМЕНОВАННЫЕ ДАТЫ (названы до счёта из общих знаний; описательно): vol / cusum / ticks / spread / reach / breadth по ногам; ON<n> - тревога n дней подряд, off, - нет значения")
    legs_here = sorted({k[0] for k in alarms})
    for date, label in NAMED:
        parts = []
        for sym in legs_here:
            codes = [named_state(alarms, sym, date, mk) for mk in MARKERS]
            if all(c == "-" for c in codes):
                continue
            parts.append("%s %s" % (sym, "/".join(codes)))
        L.append("  %s %-30s %s" % (date, label, "; ".join(parts) if parts else "нет данных"))
    L.append("")
    L += judge(res, summ, rsum, ca)
    return "\n".join(L) + "\n"


def judge(res: dict, summ: dict, rsum: dict, ca: dict) -> list:
    """The predictions of T-510 (predict_1001, written before any number) against the numbers; a miss is named by its number."""
    alarms = res["alarms"]
    L = ["ПРЕДСКАЗАНИЯ T-510 (predict_1001, записаны до счёта) ПРОТИВ ЧИСЕЛ:"]
    v = summ.get("vol", {})
    if v.get("n"):
        ok1 = 0.30 <= v["rate"] <= 0.65
        L.append("  (п1) vol включён в день события у 30-65%% событий: %d из %d = %.0f%%, подъём %s - %s" % (v["hits"], v["n"], 100 * v["rate"], "-" if v["lift"] is None else "%.1f" % v["lift"],
                                                                                                 "СБЫЛОСЬ" if ok1 else "НЕ СБЫЛОСЬ"))
        share10 = (v["age10"] / v["hits"]) if v["hits"] else 0.0
        ok2 = v["median_age"] is not None and v["median_age"] <= 6 and share10 <= 0.40
        L.append("  (п2) медианный возраст попаданий не больше 6 дней и не больше 40%% с возрастом 10 и больше: медиана %s, с возрастом 10+ %d из %d (%.0f%%) - %s" % (
            "-" if v["median_age"] is None else "%.0f" % v["median_age"], v["age10"], v["hits"], 100 * share10, "СБЫЛОСЬ" if ok2 else "НЕ СБЫЛОСЬ"))
        L.append("  (п3) не меньше 4 событий с выключенным vol в день события: %d - %s" % (v["off"], "СБЫЛОСЬ" if v["off"] >= 4 else "НЕ СБЫЛОСЬ"))
        worse = []
        for mk in ("cusum", "ticks", "breadth", "reach", "spread"):
            s = summ.get(mk)
            if not s or not s["n"]:
                continue
            if mk == "spread":
                base = summarize_events(res["rows"], "vol", eras=("early", "mid"))
                diff = s["rate"] - base["rate"] if base["rate"] is not None else 0.0
            else:
                diff = s["rate"] - v["rate"]
            worse.append((mk, diff))
        ok4 = all(d <= 0.10 for _m, d in worse)
        L.append("  (п4) ни один маркер не превосходит попадание vol больше чем на 10 п.п.: %s - %s" % ("; ".join("%s %+.0f п.п." % (m, 100 * d) for m, d in worse), "СБЫЛОСЬ" if ok4 else "НЕ СБЫЛОСЬ"))
    r = rsum.get("vol", {})
    if r.get("n"):
        ok5 = r["win"] <= 13 and r["d_ratio"] is not None and abs(r["d_ratio"]) <= 0.15
        L.append("  (п5) потолок реакции по vol: выигрышей не больше 13 из %d и медианное изменение годового дохода на просадку в пределах +-15%%: выигрышей %d, проигрышей %d, ничьих %d, медианное изменение %s - %s" % (
            r["n"], r["win"], r["loss"], r["tie"], "-" if r["d_ratio"] is None else "%+.0f%%" % (100 * r["d_ratio"]), "СБЫЛОСЬ" if ok5 else "НЕ СБЫЛОСЬ"))
    if ca["total"]:
        ok6 = ca["agree"] <= 14 and (ca["rho"] is None or ca["rho"] < 0.4)
        L.append("  (п6) досягаемость согласуется по знаку не более чем в 14 парах эпох из 21 и rho ниже 0.4: %d из %d, rho %s - %s" % (
            ca["agree"], ca["total"], "-" if ca["rho"] is None else "%+.2f" % ca["rho"], "СБЫЛОСЬ" if ok6 else "НЕ СБЫЛОСЬ"))
    s08 = [named_state(alarms, s, "2008-10-24", "vol") for s in ("USDJPY", "GBPCHF", "GBPCAD", "NZDCHF")]
    ok7a = sum(1 for c in s08 if c.startswith("ON") and int(c[2:]) >= 10) >= 3
    s15 = [named_state(alarms, s, "2015-01-15", "vol") for s in ("GBPCHF", "NZDCHF")]
    ok7b = all(c == "off" for c in s15)
    L.append("  (п7) 2008-10-24 vol включён с возрастом 10+ не менее чем у 3 ног из 4 (USDJPY, GBPCHF, GBPCAD, NZDCHF): %s - %s; 2015-01-15 выключен у GBPCHF и NZDCHF: %s - %s" % (
        "/".join(s08), "СБЫЛОСЬ" if ok7a else "НЕ СБЫЛОСЬ", "/".join(s15), "СБЫЛОСЬ" if ok7b else "НЕ СБЫЛОСЬ"))
    return L


# ------------------------------------------------------------------ dependencies of the markers, two pre-set hybrids, the selective ceiling with the state of the book

DEP_NAMES = ("vol", "cusum", "ticks", "reach")          # the four every tape has; spread joins on the Dukascopy tape
HEAVY_V = (16.0, 64.0)                                  # open volume in units of the smallest open volume of the cell: two values, fixed before any number (predict_1001b)
DMG_Q = 0.95                                            # a damage day is in the top 5% of the cell's days by the day's positive drawdown increments
VOTE_NAMES = ("vol", "cusum", "ticks")                  # the three alarms of the vote hybrid H2 (spread is not on our tape, reach is the opposite sign, breadth is a cross-section)


def leg_scores(sym: str, d: dict, with_spread: bool) -> dict:
    """The causal trailing-rank scores (0..100) the alarms are made of: vol, cusum (the rank of the CUSUM state against its own trailing past), ticks, reach (higher = a more compressed
    monthly range), spread (Dukascopy only)."""
    rng = range_pct(d)
    out = {"vol": trailing_rank(prior_mean(rng, 5)), "cusum": trailing_rank(cusum_state(rng)), "ticks": trailing_rank(np.r_[np.nan, d["ticks"][:-1]]),
           "reach": trailing_rank(-prior_range(d["high"], d["low"], 30))}
    if with_spread:
        out["spread"] = trailing_rank(np.r_[np.nan, rel_spread(d, sym)[:-1]])
    return out


def corr_matrix(scores: dict, names) -> dict:
    """{(a, b): rank correlation} of two score series over the days both are defined (None under 100 days)."""
    import rank_signal as RS
    out = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if a not in scores or b not in scores:
                continue
            m = ~np.isnan(scores[a]) & ~np.isnan(scores[b])
            out[(a, b)] = RS.spearman(list(scores[a][m]), list(scores[b][m])) if int(m.sum()) >= 100 else None
    return out


def overlap(alarms: dict, names) -> dict:
    """{(a, b): (P(b on | a on), P(b on))} over the days both alarms are defined, every ordered pair. alarms: {name: (on, defined)}."""
    out = {}
    for a in names:
        for b in names:
            if a == b or a not in alarms or b not in alarms:
                continue
            oa, da = alarms[a]
            ob, db = alarms[b]
            m = da & db
            if int(m.sum()) < 100 or int(oa[m].sum()) < 10:
                continue
            out[(a, b)] = (float(ob[m & oa].sum()) / float(oa[m].sum()), float(ob[m].mean()))
    return out


def pca_share(scores: dict, names) -> dict:
    """Variance shares of the principal components of the standardised rank scores over the days all of them are defined, and the loadings of the first (sign: vol positive)."""
    ks = [k for k in names if k in scores]
    if len(ks) < 2:
        return {}
    m = np.ones(len(scores[ks[0]]), dtype=bool)
    for k in ks:
        m &= ~np.isnan(scores[k])
    if int(m.sum()) < 200:
        return {}
    x = np.column_stack([scores[k][m] for k in ks])
    x = (x - x.mean(axis=0)) / x.std(axis=0)
    w, v = np.linalg.eigh(np.corrcoef(x.T))
    order = np.argsort(w)[::-1]
    w, v = w[order], v[:, order]
    sign = 1.0 if ("vol" not in ks or v[ks.index("vol"), 0] >= 0) else -1.0
    return {"names": ks, "share": (w / w.sum()).tolist(), "pc1": dict(zip(ks, (v[:, 0] * sign).tolist()))}


def vote_alarm(alarms: dict, names=VOTE_NAMES, k: int = 2):
    """(on, defined, votes): at least k of the named alarms are on; defined where all of them are. alarms: {name: (on, defined)}."""
    de = np.ones(len(alarms[names[0]][0]), dtype=bool)
    n = np.zeros(len(de), dtype=int)
    for nm in names:
        de &= alarms[nm][1]
        n += alarms[nm][0].astype(int)
    return (n >= k) & de, de, n


def hybrid_rank(scores: dict, names=VOTE_NAMES) -> np.ndarray:
    """H1: the mean of the trailing ranks of the named markers (nan where one is undefined). Equal weights, nothing fitted."""
    return np.mean(np.column_stack([scores[k] for k in names]), axis=1)


def damage_days(cell: dict, q: float = DMG_Q):
    """(days, damage, flag): the days of the cell, each day's positive drawdown increments, and the flag of the top (1 - q) share of days (above zero)."""
    ep, fl = cell["ep"], cell["fl"]
    dd = np.maximum(-fl, 0.0)
    inc = np.diff(dd, prepend=0.0)
    pos = np.where(inc > 0, inc, 0.0)
    day = ep // SECONDS_DAY
    ud, st = np.unique(day, return_index=True)
    dmg = np.add.reduceat(pos, st)
    thr = float(np.quantile(dmg, q))
    return ud, dmg, (dmg >= thr) & (dmg > 0)


def auc_flag(score: np.ndarray, flag: np.ndarray):
    """Mann-Whitney AUC of a score for a flag (ties count half); None when a class has fewer than 5 days."""
    import rank_signal as RS
    m = ~np.isnan(score)
    s, y = score[m], flag[m]
    n1, n0 = int(y.sum()), int((~y).sum())
    if n1 < 5 or n0 < 5:
        return None
    r = np.asarray(RS._rank(list(s)), dtype=float)
    return float((r[y].sum() - n1 * (n1 - 1) / 2.0) / (n1 * n0))


def scores_on_days(days: np.ndarray, series_days: np.ndarray, score: np.ndarray) -> np.ndarray:
    """The score of the tape day for each given day (nan where the tape has no such day)."""
    idx = np.clip(np.searchsorted(series_days, days), 0, len(series_days) - 1)
    return np.where(series_days[idx] == days, score[idx], np.nan)


def book_at_day_start(cell: dict, days: np.ndarray) -> np.ndarray:
    """V of each given day: the open volume at the close of the PREVIOUS day, in units of the smallest open volume of the cell (nan for the first day and for a cell with no book)."""
    mg = cell["mg"]
    pos = mg[mg > 0]
    if not len(pos):
        return np.full(len(days), np.nan)
    day_h = cell["ep"] // SECONDS_DAY
    ud, st = np.unique(day_h, return_index=True)
    last = np.r_[st[1:], len(mg)] - 1
    v_day = mg[last] / float(pos.min())
    v_prev = np.r_[np.nan, v_day[:-1]]
    return scores_on_days(days, ud, v_prev)


DEEP_LEVELS = 6                 # a cycle that reached this depth or more is a deep one (the champions' ladders are 7-15 knees)
HANG_DAYS = 30.0                # a closed cycle that lived longer is a hang


def entry_split(cell: dict, days: np.ndarray, on: np.ndarray, defined: np.ndarray) -> dict:
    """The cycles OPENED on an alarm day against the others: how many, how many deep (reached DEEP_LEVELS knees), the closed income, how many hangs (life over HANG_DAYS). An entry rule
    (a smaller lot for cycles opened in an alarm) helps only where the deep cycles are over-represented among the alarm entries relative to the income they bring."""
    od = cell["cyc_open_day"]
    if not len(od):
        return {}
    idx = np.clip(np.searchsorted(days, od), 0, len(days) - 1)
    ina = (days[idx] == od) & on[idx] & defined[idx]
    deep = cell["cyc_levels"] >= DEEP_LEVELS
    pf = cell["cyc_profit"]
    closed = ~np.isnan(pf)
    hang = closed & (cell["cyc_life"] > HANG_DAYS)
    return {"n": int(len(od)), "n_alarm": int(ina.sum()), "deep": int(deep.sum()), "deep_alarm": int((deep & ina).sum()), "income": float(np.nansum(pf)), "income_alarm": float(np.nansum(pf[ina])),
            "hang": int(hang.sum()), "hang_alarm": int((hang & ina).sum()), "loss_deep": float(np.nansum(np.where(deep & closed & (pf < 0), pf, 0.0))),
            "loss_deep_alarm": float(np.nansum(np.where(deep & closed & (pf < 0) & ina, pf, 0.0)))}


def heavy_mask(mg: np.ndarray, vstar: float) -> np.ndarray:
    """Hours (the state BEFORE the hour) where the open volume is at least vstar times the smallest open volume of the cell - the margin of the smallest positive book is one unit."""
    out = np.zeros(len(mg), dtype=bool)
    pos = mg[mg > 0]
    if not len(pos) or len(mg) < 2:
        return out
    out[1:] = (mg[:-1] / float(pos.min())) >= vstar
    return out


def analyse_hybrid(legs: tuple = LEGS, log=print) -> dict:
    """Dependencies per leg and tape; per (leg, era) cell: the AUCs of the scores and of the hybrids for the damage days, the vote hybrid on the binding day, and the arms of the selective
    ceiling (A alarm only, B heavy book only, C alarm and heavy book) for the marker vol, ticks and the vote hybrid."""
    alarms = all_alarms(legs)
    dep, sc_all, raw_vol = {}, {}, {}
    for (sym, tape), ser in alarms.items():
        d = daily(sym, tape)
        sc = leg_scores(sym, d, with_spread=(tape == "duka"))
        sc_all[(sym, tape)] = (d["day"], sc)
        raw_vol[(sym, tape)] = prior_mean(range_pct(d), 5)
        names = [k for k in ("vol", "cusum", "ticks", "spread", "reach") if k in sc]
        al2 = {k: (ser[k][1], ser[k][2]) for k in names}
        on2, de2, n2 = vote_alarm(al2)
        dep[(sym, tape)] = {"corr": corr_matrix(sc, names), "overlap": overlap(al2, names), "pca": pca_share(sc, DEP_NAMES), "pca_sp": pca_share(sc, names) if "spread" in sc else {},
                            "votes": [int(((n2 == k) & de2).sum()) for k in range(4)], "h2_burden": float(on2[de2].mean()) if de2.any() else None}
    cells_res = []
    for sym in legs:
        cells = load_cells(sym, log)
        for era, c in cells.items():
            key = (sym, tape_of(era))
            if key not in alarms:
                continue
            ser = alarms[key]
            sday, sc = sc_all[key]
            ud, dmg, flag = damage_days(c)
            aucs = {k: auc_flag(scores_on_days(ud, sday, v), flag) for k, v in sc.items()}
            aucs["H1"] = auc_flag(scores_on_days(ud, sday, hybrid_rank(sc)), flag)
            on2, de2, n2 = vote_alarm({k: (ser[k][1], ser[k][2]) for k in VOTE_NAMES})
            aucs["H2v"] = auc_flag(scores_on_days(ud, sday, np.where(de2, n2.astype(float), np.nan)), flag)
            v_start = book_at_day_start(c, ud)
            aucs["V"] = auc_flag(v_start, flag)
            aucs["S"] = auc_flag(v_start * scores_on_days(ud, sday, raw_vol[key]), flag)
            cond = {}                                                    # added after the first run was read (not in predict_1001b): does the market alarm still inform once the book is heavy?
            for thr in HEAVY_V:
                mk_ = v_start >= thr
                if int((flag & mk_).sum()) >= 5 and int((~flag & mk_).sum()) >= 5:
                    sub = {k: auc_flag(np.where(mk_, scores_on_days(ud, sday, sc[k]), np.nan), flag) for k in ("vol", "ticks", "cusum")}
                    sub["H2v"] = auc_flag(np.where(mk_, scores_on_days(ud, sday, np.where(de2, n2.astype(float), np.nan)), np.nan), flag)
                    sub["days"], sub["pos"] = int(mk_.sum()), int((flag & mk_).sum())
                    cond[thr] = sub
            es = {"vol": event_state(c, ser, "vol"), "cusum": event_state(c, ser, "cusum"), "ticks": event_state(c, ser, "ticks"), "vote2": event_state(c, {"vote2": (sday, on2, de2)}, "vote2")}
            votes_at = None
            if c["bind"] is not None:
                i = int(np.searchsorted(sday, int(c["bind"]) // SECONDS_DAY, side="right")) - 1
                if i >= 0 and de2[i]:
                    votes_at = int(n2[i])
            marks = {"vol": ser["vol"], "ticks": ser["ticks"], "vote2": (sday, on2, de2)}
            entry = {mk: entry_split(c, dd_, on_, de_) for mk, (dd_, on_, de_) in marks.items()}
            heavy = {v: heavy_mask(c["mg"], v) for v in HEAVY_V}
            arms = {}
            for mk, (dd_, on_, de_) in marks.items():
                arms[(mk, "A", 0)] = reaction(c, dd_, on_, de_)
                for v in HEAVY_V:
                    arms[(mk, "C", v)] = reaction(c, dd_, on_, de_, extra=heavy[v])
            for v in HEAVY_V:
                arms[("book", "B", v)] = reaction(c, None, None, None, extra=heavy[v])
            cells_res.append({"sym": sym, "era": era, "years": c["years"], "aucs": aucs, "dmg_days": int(flag.sum()), "days": int(len(ud)), "events": es, "votes_at": votes_at, "arms": arms, "cond": cond, "entry": entry,
                              "heavy_share": {v: float(h.mean()) for v, h in heavy.items()}})
        del cells
        log("[T-510] гибрид %s: готово" % sym)
    return {"dep": dep, "cells": cells_res}


def _med(v: list):
    v = [x for x in v if x is not None]
    return _median(v) if v else None


def arm_sums(cells: list, arm: tuple) -> dict:
    """Totals over the cells for one arm: the yearly income given up, the floor saved, the price, the paired verdicts and the median change of the ratio."""
    rs = [(c["years"], c["arms"][arm]) for c in cells if arm in c["arms"] and c["arms"][arm].get("verdict")]
    lost = sum((r["income0"] - r["income1"]) / y for y, r in rs)
    saved = sum(r["floor0"] - r["floor1"] for y, r in rs)
    inc_year = sum(r["income0"] / y for y, r in rs)
    f0 = sum(r["floor0"] for y, r in rs)
    ra = [(r["r1"] / r["r0"] - 1.0) for y, r in rs if r["r0"] and r["r0"] > 0 and r["r1"] is not None and r["r1"] != float("inf")]
    return {"n": len(rs), "lost": lost, "saved": saved, "price": (lost / saved) if saved > 0 else None, "inc_year": inc_year, "floor0": f0, "own": (inc_year / f0) if f0 else None,
            "win": sum(1 for _y, r in rs if r["verdict"] == "win"), "loss": sum(1 for _y, r in rs if r["verdict"] == "loss"), "tie": sum(1 for _y, r in rs if r["verdict"] == "tie"),
            "d_ratio": _med(ra), "hours": _med([r["hours_share"] for _y, r in rs])}


def render_hybrid(res: dict) -> str:
    dep, cells = res["dep"], res["cells"]
    L = ["T-510 (ДОПОЛНЕНИЕ) СВЯЗИ МАРКЕРОВ, ГИБРИДЫ И ИЗБИРАТЕЛЬНЫЙ ПОТОЛОК С СОСТОЯНИЕМ КНИГИ (без прогонов движка; предсказание predict_1001b записано до счёта)",
         "ПРОИСХОЖДЕНИЕ: scripts/t510_regime_markers.py --hybrid, %s. Оценки - ранги против скользящих 250 дней (те же, из которых сделаны тревоги); cusum здесь - ранг состояния CUSUM против его прошлого, "
         "а не порог по нагрузке. Гибриды заданы ДО счёта и не подбирались: H1 - среднее рангов vol, cusum, ticks; H2 - не менее двух из трёх тревог vol, cusum, ticks. Тяжёлая книга - открытый объём "
         "(маржа обеих сторон на закрытие часа, ДО часа) не меньше V единиц наименьшего открытого объёма ячейки, V = %s." % (time.strftime("%Y-%m-%d %H:%M"), ", ".join("%.0f" % v for v in HEAVY_V)), ""]
    # 1. rank correlations and overlaps
    L.append("1. РАНГОВЫЕ СВЯЗИ ОЦЕНОК (медиана по ногам; в скобках от-до):")
    pairs = [("vol", "cusum"), ("vol", "ticks"), ("vol", "spread"), ("vol", "reach"), ("cusum", "ticks"), ("ticks", "spread"), ("ticks", "reach"), ("cusum", "reach")]
    med_corr = {}
    for tape in ("duka", "ours"):
        legs_t = [k for k in dep if k[1] == tape]
        parts = []
        for pr in pairs:
            v = [dep[k]["corr"].get(pr) for k in legs_t]
            v = [x for x in v if x is not None]
            if v:
                med_corr[(tape, pr)] = _median(v)
                parts.append("%s-%s %+.2f (%+.2f..%+.2f)" % (pr[0], pr[1], _median(v), min(v), max(v)))
        L.append("   %-4s: %s" % (tape, "; ".join(parts)))
    L.append("   (reach - сжатие досягаемости: высокий ранг значит НИЗКУЮ досягаемость, поэтому знак против vol отрицательный: размах сегодня и размах месяца растут вместе)")
    L.append("")
    L.append("2. ПЕРЕКРЫТИЕ ТРЕВОГ: P(второй включён | первый включён) против базовой частоты второго, подъём = отношение (медиана по ногам и лентам):")
    lifts = {}
    for a, b in (("vol", "cusum"), ("vol", "ticks"), ("vol", "spread"), ("vol", "reach"), ("ticks", "vol"), ("ticks", "cusum"), ("cusum", "vol"), ("reach", "vol")):
        v = [dep[k]["overlap"].get((a, b)) for k in dep]
        v = [x for x in v if x is not None]
        if v:
            lifts[(a, b)] = _median([x[0] / x[1] for x in v if x[1] > 0])
            L.append("   %-6s -> %-6s: P %.2f против базы %.2f, подъём %.1f (лент %d)" % (a, b, _median([x[0] for x in v]), _median([x[1] for x in v]), lifts[(a, b)], len(v)))
    L.append("")
    # 3. principal components
    L.append("3. ГЛАВНЫЕ КОМПОНЕНТЫ (стандартизованные ранги vol, cusum, ticks, reach; медиана по ногам):")
    pc_share = {}
    for tape in ("duka", "ours"):
        ps = [dep[k]["pca"] for k in dep if k[1] == tape and dep[k]["pca"]]
        if not ps:
            continue
        pc_share[tape] = _median([p["share"][0] for p in ps])
        load = {k: _median([p["pc1"][k] for p in ps]) for k in DEP_NAMES}
        L.append("   %-4s: первая компонента %.0f%% дисперсии, вторая %.0f%%; нагрузки первой: %s" % (tape, 100 * pc_share[tape], 100 * _median([p["share"][1] for p in ps]),
                                                                                                ", ".join("%s %+.2f" % (k, load[k]) for k in DEP_NAMES)))
    sp = [dep[k]["pca_sp"] for k in dep if k[1] == "duka" and dep[k]["pca_sp"]]
    if sp:
        L.append("   duka с spread: первая компонента %.0f%%, нагрузки: %s" % (100 * _median([p["share"][0] for p in sp]), ", ".join("%s %+.2f" % (k, _median([p["pc1"][k] for p in sp])) for k in sp[0]["names"])))
    L.append("")
    # 4. votes
    L.append("4. ГОЛОСОВАНИЕ vol, cusum, ticks (сколько из трёх тревог включено): все дни против дней гибели пола")
    tot = [sum(dep[k]["votes"][i] for k in dep) for i in range(4)]
    n_all = float(sum(tot)) or 1.0
    ev_votes = [c["votes_at"] for c in cells if c["votes_at"] is not None]
    L.append("   все дни (%d): 0 тревог %.0f%%, 1 - %.0f%%, 2 - %.0f%%, 3 - %.0f%%; нагрузка H2 (не менее двух) %.1f%% по лентам медианой" % (
        n_all, 100 * tot[0] / n_all, 100 * tot[1] / n_all, 100 * tot[2] / n_all, 100 * tot[3] / n_all, 100 * (_median([dep[k]["h2_burden"] for k in dep if dep[k]["h2_burden"] is not None]) or 0.0)))
    if ev_votes:
        L.append("   дни гибели (%d): 0 тревог %d, 1 - %d, 2 - %d, 3 - %d; медиана %.0f, не менее двух %d из %d" % (len(ev_votes), *(ev_votes.count(i) for i in range(4)), _median(ev_votes), sum(1 for v in ev_votes if v >= 2), len(ev_votes)))
    h2 = [c["events"]["vote2"] for c in cells if c["events"]["vote2"]["state"] != "undef"]
    h2_hits = sum(1 for s in h2 if s["state"] == "on")
    vol_ev = [c["events"]["vol"] for c in cells if c["events"]["vol"]["state"] != "undef"]
    vol_hits = sum(1 for s in vol_ev if s["state"] == "on")
    L.append("   H2 включён в день гибели у %d из %d (vol у %d из %d); ожидалось случайно %.1f против %.1f" % (h2_hits, len(h2), vol_hits, len(vol_ev), sum(s["burden"] for s in h2), sum(s["burden"] for s in vol_ev)))
    both = [(c["events"]["vol"], c["events"]["ticks"]) for c in cells if c["events"]["vol"]["state"] == "on" and c["events"]["ticks"]["state"] == "on"]
    tk_first = sum(1 for v, t in both if t["age"] >= v["age"])
    L.append("   порядок включения: события, где включены и vol, и ticks: %d; возраст тревоги ticks не меньше возраста vol у %d" % (len(both), tk_first))
    L.append("")
    # 5. AUC for damage days
    L.append("5. ИНФОРМАТИВНОСТЬ ДЛЯ ДНЕЙ УЩЕРБА (верхние %d%% дней ячейки по приросту просадки; AUC оценки на начало дня по ячейкам нога-эпоха):" % int(100 * (1 - DMG_Q)))
    L.append("   %-8s %6s %8s %8s %8s %12s" % ("оценка", "ячеек", "медиана", "q25", "q75", "доля >0.5"))
    keys = ["vol", "ticks", "cusum", "spread", "reach", "H1", "H2v", "V", "S"]
    auc_med = {}
    for k in keys:
        v = [c["aucs"].get(k) for c in cells if c["aucs"].get(k) is not None]
        if not v:
            continue
        sv = sorted(v)
        auc_med[k] = _median(v)
        L.append("   %-8s %6d %8.3f %8.3f %8.3f %11.0f%%" % (k, len(v), auc_med[k], sv[len(sv) // 4], sv[(3 * len(sv)) // 4], 100 * sum(1 for x in v if x > 0.5) / len(v)))
    both_h = [(c["aucs"]["H1"], max(c["aucs"][k] for k in VOTE_NAMES if c["aucs"].get(k) is not None)) for c in cells if c["aucs"].get("H1") is not None and all(c["aucs"].get(k) is not None for k in VOTE_NAMES)]
    h1_better = sum(1 for h, b in both_h if h > b)
    gain = _median([h - b for h, b in both_h])
    L.append("   H1 выше лучшего из трёх одиночных (vol, cusum, ticks) в %d ячейках из %d, медианная разница %+.3f" % (h1_better, len(both_h), gain if gain is not None else 0.0))
    L.append("   V - открытый объём на конец прошлого дня в единицах наименьшего открытого объёма ячейки (состояние книги); S = V x размах 5 дней до дня (физический смысл: ущерб за сутки ~ объём под рынком x размах рынка)")
    L.append("")
    # 6. selective ceiling
    L.append("6. ИЗБИРАТЕЛЬНЫЙ ПОТОЛОК: рука А - защита внутри тревоги; Б - только тяжёлая книга; В - тревога И тяжёлая книга (ни ущерба, ни дохода внутри защищаемых часов; суммы по ячейкам, цена - годового дохода за единицу снятого пола)")
    L.append("   %-6s %-3s %4s %5s %6s %6s %6s | %9s %8s %7s | %7s %6s %6s" % ("маркер", "рука", "V", "ячеек", "выигр", "проигр", "ничья", "отдано/год", "снято", "цена", "d год.д/п", "часов", "лот0"))
    summ = {}
    for mk in ("vol", "ticks", "vote2"):
        for arm in [(mk, "A", 0)] + [(mk, "C", v) for v in HEAVY_V]:
            s = arm_sums(cells, arm)
            summ[arm] = s
            L.append("   %-6s %-3s %4s %5d %6d %6d %6d | %9.0f %8.0f %7s | %7s %5s%% %6s" % (mk, arm[1], "-" if arm[2] == 0 else "%.0f" % arm[2], s["n"], s["win"], s["loss"], s["tie"], s["lost"], s["saved"],
                                                                                              "-" if s["price"] is None else "%.2f" % s["price"], "-" if s["d_ratio"] is None else "%+.0f%%" % (100 * s["d_ratio"]),
                                                                                              "-" if s["hours"] is None else "%.1f" % (100 * s["hours"]), "-" if s["own"] is None else "%.2f" % s["own"]))
    for v in HEAVY_V:
        arm = ("book", "B", v)
        s = arm_sums(cells, arm)
        summ[arm] = s
        L.append("   %-6s %-3s %4.0f %5d %6d %6d %6d | %9.0f %8.0f %7s | %7s %5s%% %6s" % ("книга", "Б", v, s["n"], s["win"], s["loss"], s["tie"], s["lost"], s["saved"], "-" if s["price"] is None else "%.2f" % s["price"],
                                                                                         "-" if s["d_ratio"] is None else "%+.0f%%" % (100 * s["d_ratio"]), "-" if s["hours"] is None else "%.1f" % (100 * s["hours"]),
                                                                                         "-" if s["own"] is None else "%.2f" % s["own"]))
    L.append("   (лот0 - цена масштаба лота вниз: средний годовой доход на пол группы; доля часов - медиана доли защищаемых часов; доля тяжёлой книги по ячейкам: %s)" % "; ".join(
        "V=%.0f: медиана %.1f%% часов" % (v, 100 * _median([c["heavy_share"][v] for c in cells])) for v in HEAVY_V))
    L.append("")
    L.append("7. УСЛОВНАЯ ИНФОРМАТИВНОСТЬ РЫНОЧНЫХ ТРЕВОГ ВНУТРИ ТЯЖЁЛОЙ КНИГИ (ДОБАВЛЕНО ПОСЛЕ ЧТЕНИЯ ПЕРВОГО ПРОГОНА, В ПРЕДСКАЗАНИЯХ ЕЁ НЕТ): AUC дней ущерба только по дням, где V не меньше порога; ячеек, где в подвыборке не меньше 5 дней ущерба и 5 прочих")
    for thr in HEAVY_V:
        cs_ = [c["cond"][thr] for c in cells if thr in c.get("cond", {})]
        if not cs_:
            continue
        parts = []
        for k in ("vol", "ticks", "cusum", "H2v"):
            v = [x[k] for x in cs_ if x.get(k) is not None]
            if v:
                parts.append("%s %.3f (доля >0.5: %.0f%%)" % (k, _median(v), 100 * sum(1 for y in v if y > 0.5) / len(v)))
        L.append("   V не меньше %.0f: ячеек %d, дней в подвыборке медианой %.0f, из них ущерба %.0f; AUC медианой: %s" % (thr, len(cs_), _median([x["days"] for x in cs_]), _median([x["pos"] for x in cs_]), "; ".join(parts)))
    L.append("")
    L.append("8. ВХОД В ТРЕВОГЕ (ДОБАВЛЕНО ПОСЛЕ ЧТЕНИЯ ПЕРВОГО ПРОГОНА, В ПРЕДСКАЗАНИЯХ ЕЁ НЕТ): циклы, ОТКРЫТЫЕ в день тревоги, против остальных; глубокий цикл - не меньше %d колен, висяк - закрытый цикл дольше %d дней; суммы по ячейкам" % (DEEP_LEVELS, int(HANG_DAYS)))
    L.append("   %-6s %9s %9s %9s %9s %9s | %s" % ("тревога", "циклов", "глуб.", "доход", "висяки", "убыток глуб.", "доля в тревоге: циклов / глубоких / дохода / висяков / убытка глубоких; подъём глубоких к доходу"))
    for mk in ("vol", "ticks", "vote2"):
        es_ = [c["entry"][mk] for c in cells if c.get("entry", {}).get(mk)]
        if not es_:
            continue
        sm = {k: sum(e[k] for e in es_) for k in es_[0]}
        sh = lambda a, b: (a / b) if b else 0.0                                                    # noqa: E731
        s_c, s_d, s_i, s_h, s_l = sh(sm["n_alarm"], sm["n"]), sh(sm["deep_alarm"], sm["deep"]), sh(sm["income_alarm"], sm["income"]), sh(sm["hang_alarm"], sm["hang"]), sh(sm["loss_deep_alarm"], sm["loss_deep"])
        L.append("   %-6s %9d %9d %9.0f %9d %12.0f | %4.0f%% / %4.0f%% / %4.0f%% / %4.0f%% / %4.0f%%; глубоких к доходу %s" % (
            mk, sm["n"], sm["deep"], sm["income"], sm["hang"], sm["loss_deep"], 100 * s_c, 100 * s_d, 100 * s_i, 100 * s_h, 100 * s_l, "-" if s_i <= 0 else "%.2f" % (s_d / s_i)))
    L.append("")
    L += judge_hybrid(res, med_corr, lifts, pc_share, ev_votes, both, tk_first, auc_med, h1_better, both_h, gain, summ, h2_hits, h2, vol_hits, vol_ev)
    return "\n".join(L) + "\n"


def judge_hybrid(res, med_corr, lifts, pc_share, ev_votes, both, tk_first, auc_med, h1_better, both_h, gain, summ, h2_hits, h2, vol_hits, vol_ev) -> list:
    """predict_1001b of T-510 against the numbers; a miss is named by its number."""
    L = ["ПРЕДСКАЗАНИЯ T-510 (predict_1001b, записаны до счёта) ПРОТИВ ЧИСЕЛ:"]
    g = lambda k: med_corr.get(("duka", k))        # noqa: E731
    ok1 = all(x is not None for x in (g(("vol", "cusum")), g(("vol", "ticks")), g(("vol", "spread")), g(("vol", "reach")))) and g(("vol", "cusum")) >= 0.75 and 0.40 <= g(("vol", "ticks")) <= 0.75 \
        and 0.15 <= g(("vol", "spread")) <= 0.55 and g(("vol", "reach")) <= -0.35
    L.append("  (q1) связи duka: vol-cusum %s (не меньше 0.75), vol-ticks %s (0.40-0.75), vol-spread %s (0.15-0.55), vol-reach %s (не больше -0.35) - %s" % (
        *("-" if g(k) is None else "%+.2f" % g(k) for k in (("vol", "cusum"), ("vol", "ticks"), ("vol", "spread"), ("vol", "reach"))), "СБЫЛОСЬ" if ok1 else "НЕ СБЫЛОСЬ"))
    dep = res["dep"]
    ps = [dep[k]["pca"] for k in dep if k[1] == "duka" and dep[k]["pca"]]
    if ps:
        sh = _median([p["share"][0] for p in ps])
        rl = _median([p["pc1"]["reach"] for p in ps])
        L.append("  (q2) первая компонента duka объясняет %.0f%% (не меньше 55%%), нагрузка reach %+.2f (знак противоположен vol) - %s" % (100 * sh, rl, "СБЫЛОСЬ" if sh >= 0.55 and rl < 0 else "НЕ СБЫЛОСЬ"))
    q3 = (lifts.get(("vol", "ticks")), lifts.get(("vol", "cusum")), lifts.get(("vol", "reach")))
    ok3 = all(x is not None for x in q3) and q3[0] >= 2.0 and q3[1] >= 3.0 and q3[2] <= 0.6
    L.append("  (q3) подъём перекрытия: ticks|vol %s (не меньше 2.0), cusum|vol %s (не меньше 3.0), reach|vol %s (не больше 0.6) - %s" % (
        *("-" if x is None else "%.1f" % x for x in q3), "СБЫЛОСЬ" if ok3 else "НЕ СБЫЛОСЬ"))
    L.append("  (q4) события с включёнными vol и ticks: %d, возраст ticks не меньше возраста vol у %d (нужно не меньше половины) - %s" % (len(both), tk_first, "СБЫЛОСЬ" if both and tk_first * 2 >= len(both) else "НЕ СБЫЛОСЬ"))
    ok5 = all(auc_med.get(k) is not None and 0.55 <= auc_med[k] <= 0.70 for k in ("vol", "ticks", "cusum")) and auc_med.get("reach", 1.0) < 0.5 and h1_better >= 12 and gain is not None and gain < 0.02
    L.append("  (q5) AUC дней ущерба: vol %s, ticks %s, cusum %s (каждый 0.55-0.70), reach %s (ниже 0.5), H1 лучше лучшего одиночного в %d из %d (не меньше 12), медианный выигрыш %s (меньше 0.02) - %s" % (
        *("-" if auc_med.get(k) is None else "%.3f" % auc_med[k] for k in ("vol", "ticks", "cusum", "reach")), h1_better, len(both_h), "-" if gain is None else "%+.3f" % gain, "СБЫЛОСЬ" if ok5 else "НЕ СБЫЛОСЬ"))
    cs = [c for c in res["cells"] if all(c["aucs"].get(k) is not None for k in ("vol", "V", "S"))]
    if cs:
        meds = {k: _median([c["aucs"][k] for c in cs]) for k in ("vol", "V", "S", "H1") if all(c["aucs"].get(k) is not None for c in cs)}
        gains = [c["aucs"]["S"] - max(c["aucs"]["vol"], c["aucs"]["V"]) for c in cs]
        ok9 = all(meds["S"] >= meds[k] for k in meds if k != "S") and _median(gains) >= 0.02 and sum(1 for x in gains if x > 0) >= 14
        L.append("  (q9) AUC дней ущерба: S %.3f не ниже vol %.3f, V %.3f, H1 %s; выигрыш S над лучшим из {vol, V} медианой %+.3f (не меньше +0.02), в %d ячейках из %d (не меньше 14) - %s" % (
            meds["S"], meds["vol"], meds["V"], "-" if "H1" not in meds else "%.3f" % meds["H1"], _median(gains), sum(1 for x in gains if x > 0), len(gains), "СБЫЛОСЬ" if ok9 else "НЕ СБЫЛОСЬ"))
        L.append("  (q10) V один против vol один: медианный AUC %.3f против %.3f - %s" % (meds["V"], meds["vol"], "СБЫЛОСЬ" if meds["V"] > meds["vol"] else "НЕ СБЫЛОСЬ"))
    a = summ.get(("vol", "A", 0))
    parts, ok6 = [], False
    for v in HEAVY_V:
        c = summ.get(("vol", "C", v))
        if not a or not c or a["saved"] <= 0 or a["lost"] <= 0 or c["price"] is None or a["price"] is None:
            continue
        keep, cost, pr = c["saved"] / a["saved"], c["lost"] / a["lost"], c["price"] / a["price"]
        good = keep >= 0.5 and cost <= 0.6 and pr <= 0.8 and c["win"] >= 7
        ok6 = ok6 or good
        parts.append("V=%.0f: сохранено пола %.0f%% от А, дохода отдано %.0f%% от А, цена %.2f против %.2f (%.0f%%), выигрышей %d" % (v, 100 * keep, 100 * cost, c["price"], a["price"], 100 * pr, c["win"]))
    L.append("  (q6) рука В при лучшем из V: не меньше половины пола руки А, доход не больше 60%% от А, цена не выше 80%% от А, выигрышей не меньше 7: %s - %s" % ("; ".join(parts) if parts else "нет данных", "СБЫЛОСЬ" if ok6 else "НЕ СБЫЛОСЬ"))
    parts7, ok7 = [], True
    for v in HEAVY_V:
        b, c = summ.get(("book", "B", v)), summ.get(("vol", "C", v))
        if not b or not c or b["price"] is None or c["price"] is None:
            ok7 = False
            continue
        rel = abs(c["price"] / b["price"] - 1.0)
        ok7 = ok7 and rel <= 0.25
        parts7.append("V=%.0f: Б %.2f, В %.2f (разница %.0f%%)" % (v, b["price"], c["price"], 100 * rel))
    L.append("  (q7) рука Б и рука В по цене различаются не больше чем на 25%%: %s - %s" % ("; ".join(parts7), "СБЫЛОСЬ" if ok7 and parts7 else "НЕ СБЫЛОСЬ"))
    if h2 and vol_ev:
        r2, r1 = h2_hits / len(h2), vol_hits / len(vol_ev)
        b2, b1 = sum(s["burden"] for s in h2) / len(h2), sum(s["burden"] for s in vol_ev) / len(vol_ev)
        L.append("  (q8) H2: попаданий %d из %d = %.0f%% против vol %.0f%% (в пределах +-10 п.п.), нагрузка H2 %.1f%% против vol %.1f%% (ниже) - %s" % (
            h2_hits, len(h2), 100 * r2, 100 * r1, 100 * b2, 100 * b1, "СБЫЛОСЬ" if abs(r2 - r1) <= 0.10 and b2 < b1 else "НЕ СБЫЛОСЬ"))
    return L


# ------------------------------------------------------------------ the mini-run (judged) and the self-test

def mini(sym: str, log=print) -> int:
    """The judged mini-run on one leg: (a) the daily series of the hourly bars equals the daily series of the raw ticks of a month, to the unit (high, low, tick count); (b) the scores are CAUSAL
    on the real series (a truncated series reproduces the days before the cut); (c) the burden of vol is 12-22% on both tapes and every other marker sits on vol's burden; (d) the days of the
    two worst episodes are covered. A mini-run that completes but proves none of these is the failure the rule exists for."""
    ok = True
    d = daily(sym, "duka")
    if not d:
        log("[T-510] %s: нет суточного ряда Dukascopy" % sym)
        return 4
    # (a) one month from the ticks of the WINDOW the rates were built from. Not the monthly files: found on the first mini-run (01.10) that a monthly file keeps the holes the
    # repair rounds later filled in the merged window (2012-03-06 17-20h: 0 ticks in the monthly file, 9094 in both merged windows and in the hourly bars), so a monthly file is stale
    # against the rates; the merged window with the latest write is the lineage of the bars.
    import pyarrow.parquet as pq
    win = re.compile(r"^%s_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}\.parquet$" % sym)
    cands = []
    for f in os.listdir(HIST):
        m = win.match(f)
        if m and m.group(1) <= "2012-03-01" and m.group(2) >= "2012-04-01" and m.group(2) > "2012-06-01":
            cands.append((os.path.getmtime(os.path.join(HIST, f)), f))
    if cands:
        path = os.path.join(HIST, sorted(cands)[-1][1])
        lo_ns = int(np.datetime64("2012-03-01").astype("datetime64[ns]").astype("int64"))
        hi_ns = int(np.datetime64("2012-04-01").astype("datetime64[ns]").astype("int64"))
        pf = pq.ParquetFile(path)
        tt, bb = [], []
        for g in range(pf.metadata.num_row_groups):
            st = pf.metadata.row_group(g).column(0).statistics
            if st is not None and st.max is not None and (int(np.datetime64(st.max).astype("datetime64[ns]").astype("int64")) < lo_ns or int(np.datetime64(st.min).astype("datetime64[ns]").astype("int64")) >= hi_ns):
                continue
            tb = pf.read_row_group(g, columns=["time", "bid"])
            tn = np.asarray(tb.column("time").to_numpy(zero_copy_only=False)).astype("datetime64[ns]").astype("int64")
            keep = (tn >= lo_ns) & (tn < hi_ns)
            tt.append(tn[keep])
            bb.append(np.asarray(tb.column("bid").to_numpy(zero_copy_only=False), dtype=float)[keep])
        ts = np.concatenate(tt) // 10 ** 9
        bid = np.concatenate(bb)
        log("[T-510] (а) окно-источник %s, тиков марта 2012: %d" % (os.path.basename(path), len(ts)))
        day = ts // SECONDS_DAY
        bad = n = 0
        for dd in np.unique(day):
            m = day == dd
            i = np.flatnonzero(d["day"] == dd)
            if not len(i) or m.sum() < 10:
                continue
            n += 1
            i = int(i[0])
            if not (float(bid[m].max()) == float(d["high"][i]) and float(bid[m].min()) == float(d["low"][i]) and int(m.sum()) == int(round(d["ticks"][i]))):
                bad += 1
                log("[T-510] (a) расхождение %s: тики high %.5f low %.5f n %d, часовые бары high %.5f low %.5f n %d" % (
                    _epoch_date(dd * SECONDS_DAY), bid[m].max(), bid[m].min(), int(m.sum()), d["high"][i], d["low"][i], int(round(d["ticks"][i]))))
        log("[T-510] (а) суточный ряд из часовых баров против тиков марта 2012: дней %d, расхождений %d" % (n, bad))
        ok = ok and n > 10 and bad == 0
    else:
        log("[T-510] (а) нет месячного файла тиков 2012-03 - сверка пропущена и НЕ засчитана")
        ok = False
    # (b) causality on the real series
    rng = range_pct(d)
    cut = int(len(rng) * 0.6)
    full = {"vol": trailing_rank(prior_mean(rng, 5)), "cusum": cusum_state(rng), "ticks": trailing_rank(np.r_[np.nan, d["ticks"][:-1]]),
            "reach": trailing_rank(-prior_range(d["high"], d["low"], 30))}
    part = {"vol": trailing_rank(prior_mean(rng[:cut], 5)), "cusum": cusum_state(rng[:cut]), "ticks": trailing_rank(np.r_[np.nan, d["ticks"][:cut - 1]]),
            "reach": trailing_rank(-prior_range(d["high"][:cut], d["low"][:cut], 30))}
    for k in full:
        same = bool(np.allclose(full[k][:cut], part[k], equal_nan=True))
        log("[T-510] (б) причинность %-6s: префикс до среза %s" % (k, "совпал" if same else "НЕ СОВПАЛ"))
        ok = ok and same
    # (c) burdens on both tapes
    for tape in ("duka", "ours"):
        dd = daily(sym, tape)
        if not dd:
            log("[T-510] (в) %s: нет ряда ленты %s" % (sym, tape))
            ok = False
            continue
        al = leg_alarms(sym, dd, with_spread=(tape == "duka"))
        b1 = float(al["vol"][0][al["vol"][1]].mean())
        row = {k: float(v[0][v[1]].mean()) for k, v in al.items()}
        log("[T-510] (в) нагрузка %s %s: %s" % (sym, tape, ", ".join("%s %.1f%%" % (k, 100 * x) for k, x in row.items())))
        ok = ok and 0.12 <= b1 <= 0.22 and all(abs(x - b1) <= 0.01 for k, x in row.items() if k != "vol")
    # (d) the two worst episodes are covered
    for date, tape in (("2024-08-05", "ours"), ("2022-09-26", "ours"), ("2008-10-24", "duka")):
        ser = alarm_series(sym, tape)
        codes = {mk: named_state({(sym, tape): ser}, sym, date, mk) for mk in ser}
        log("[T-510] (г) %s %s: %s" % (sym, date, " ".join("%s %s" % (k, v) for k, v in codes.items())))
        ok = ok and codes.get("vol", "-") != "-"
    log("[T-510] мини-прогон %s: %s" % (sym, "ПРИНЯТ" if ok else "НЕ ПРИНЯТ - дальше не идти"))
    return 0 if ok else 4


def _synth_bars(n_days: int, seed: int, jump_at: int = -1, jump_len: int = 30, jump_x: float = 3.0, stub_day: int = 5) -> dict:
    """Hourly bars of a random walk, 24 per day, tick volume 100 +- noise; from day `jump_at` for `jump_len` days the hourly volatility is multiplied by `jump_x`. Day `stub_day` has 3 bars only."""
    rng = np.random.default_rng(seed)
    t, o, h, l, c, v, s = [], [], [], [], [], [], []
    px = 100.0
    for d in range(n_days):
        k = jump_x if jump_at >= 0 and jump_at <= d < jump_at + jump_len else 1.0
        for hr in range(24):
            if d == stub_day and hr >= 3:
                break
            step = rng.standard_normal() * 0.02 * k
            op, cl = px, px + step
            hi, lo = max(op, cl) + abs(rng.standard_normal()) * 0.01 * k, min(op, cl) - abs(rng.standard_normal()) * 0.01 * k
            t.append(d * SECONDS_DAY + hr * 3600)
            o.append(op); h.append(hi); l.append(lo); c.append(cl)
            v.append(100 + int(rng.integers(0, 20))); s.append(10)
            px = cl
    return {"time": np.array(t, dtype=np.int64), "open": np.array(o), "high": np.array(h), "low": np.array(l), "close": np.array(c), "tick_volume": np.array(v, dtype=np.uint64),
            "spread": np.array(s, dtype=np.int32)}


def self_test() -> int:
    import tempfile
    import pyarrow as pa
    import pyarrow.parquet as pq
    # 1. the daily series: a stub day (3 bars) is not a day; OHLC and ticks of a full day are the bars'
    bars = _synth_bars(6, 1)
    dly = daily_of(bars)
    assert len(dly["day"]) == 5 and 5 not in set(dly["day"].tolist()), dly["day"]
    m0 = bars["time"] // SECONDS_DAY == 0
    assert dly["high"][0] == bars["high"][m0].max() and dly["low"][0] == bars["low"][m0].min() and dly["open"][0] == bars["open"][m0][0] and dly["close"][0] == bars["close"][m0][-1]
    assert dly["ticks"][0] == float(bars["tick_volume"][m0].sum()) and dly["nbars"][0] == 24
    # 2. rank and CAUSALITY: a truncated series reproduces the prefix; a rank of a new maximum is ~100, of a repeated value 50
    big = daily_of(_synth_bars(900, 2, jump_at=600, jump_len=30, jump_x=3.0))
    rng = range_pct(big)
    full_vol = trailing_rank(prior_mean(rng, 5))
    assert np.allclose(full_vol[:700], trailing_rank(prior_mean(rng[:700], 5)), equal_nan=True)
    assert np.allclose(cusum_state(rng)[:700], cusum_state(rng[:700]), equal_nan=True)
    assert abs(trailing_rank(np.array([1.0] * 100 + [1.0]))[-1] - 50.0) < 1e-9 and trailing_rank(np.array([1.0] * 100 + [9.0]))[-1] > 99.0
    assert np.isnan(full_vol[:MIN_HIST]).all()
    # 3. a volatility jump x3 on day 600 for 30 days: vol is ON within 6 days and stays on for most of the 30; quiet years sit at the chance level
    on, de = alarm_by_rank(full_vol)
    j0 = int(np.flatnonzero(big["day"] >= 600)[0])
    first_on = int(np.flatnonzero(on[j0:j0 + 30])[0])
    assert first_on <= 6 and on[j0 + 8:j0 + 28].mean() > 0.8, (first_on, on[j0:j0 + 30])
    assert 0.05 < on[de][:j0].mean() < 0.30, on[de][:j0].mean()
    # 4. the burden calibration brings any score to the burden asked
    sc = np.random.default_rng(3).standard_normal(1000)
    on_b, de_b = alarm_by_burden(sc, 0.15)
    assert abs(on_b[de_b].mean() - 0.15) < 0.01
    al = leg_alarms("TST", big, with_spread=True)
    b1 = al["vol"][0][al["vol"][1]].mean()
    assert all(abs(al[k][0][al[k][1]].mean() - b1) < 0.015 for k in ("cusum", "ticks", "reach", "spread")), {k: al[k][0][al[k][1]].mean() for k in al}
    # 5. alarm age, lag, event state
    onv = np.array([0, 0, 1, 1, 1, 0, 0, 1], dtype=bool)
    assert alarm_age(onv, 4) == 3 and alarm_age(onv, 5) == 0 and days_to_next(onv, 5) == 2 and days_to_next(onv, 7) is None
    days = np.arange(1000, 1008)
    cell = {"bind": 1005 * SECONDS_DAY + 3600, "a": 1000 * SECONDS_DAY, "b": 1008 * SECONDS_DAY}
    es = event_state(cell, {"vol": (days, onv, np.ones(8, dtype=bool))}, "vol")
    assert es["state"] == "off" and es["next"] == 2 and abs(es["burden"] - 4 / 8) < 1e-9, es
    es2 = event_state(dict(cell, bind=1003 * SECONDS_DAY), {"vol": (days, onv, np.ones(8, dtype=bool))}, "vol")
    assert es2["state"] == "on" and es2["age"] == 2, es2
    assert event_state(dict(cell, bind=None), {"vol": (days, onv, np.ones(8, dtype=bool))}, "vol")["state"] == "undef"
    # 6. the ceiling of a reaction: damage inside an alarm and income outside -> a win; damage outside and income inside -> a loss
    ep = np.arange(0, 10 * 24, dtype=np.int64) * 3600
    fl = np.zeros(len(ep))
    fl[100:111] = -100.0                                                        # a drawdown of 100 at hour 100 (day 4)
    dys = np.arange(0, 10)
    alarm_day4 = np.zeros(10, dtype=bool)
    alarm_day4[4] = True
    cell = {"ep": ep, "fl": fl, "cyc_t": np.array([20 * 3600, 30 * 3600, 150 * 3600], dtype=np.int64), "cyc_p": np.array([30.0, 30.0, 40.0]), "income": 100.0, "years": 1.0}
    rx = reaction(cell, dys, alarm_day4, np.ones(10, dtype=bool))
    assert rx["floor0"] == 100.0 and rx["floor1"] == 0.0 and rx["income1"] == 100.0 and rx["verdict"] == "win" and abs(rx["dmg_share"] - 1.0) < 1e-9 and rx["income_share"] == 0.0, rx
    alarm_day0 = np.zeros(10, dtype=bool)
    alarm_day0[0] = True
    rx2 = reaction(cell, dys, alarm_day0, np.ones(10, dtype=bool))
    assert rx2["floor1"] == 100.0 and abs(rx2["income1"] - 70.0) < 1e-9 and rx2["verdict"] == "loss" and rx2["trades_kept"] == 2 and abs(rx2["income_share"] - 0.3) < 1e-9, rx2      # the cycle of hour 20 is on day 0
    rx3 = reaction(cell, dys, np.zeros(10, dtype=bool), np.ones(10, dtype=bool))
    assert rx3["verdict"] == "tie" and rx3["r0"] == rx3["r1"], rx3
    # 7. breadth: on when at least half of the legs that have a value are on, and only with four legs
    per = {"A": (np.arange(4), np.array([1, 1, 0, 0], dtype=bool), np.ones(4, dtype=bool)), "B": (np.arange(4), np.array([1, 0, 0, 0], dtype=bool), np.ones(4, dtype=bool)),
           "C": (np.arange(4), np.array([0, 0, 0, 0], dtype=bool), np.ones(4, dtype=bool)), "D": (np.arange(4), np.array([1, 1, 0, 0], dtype=bool), np.ones(4, dtype=bool))}
    br = breadth_alarm(per)
    assert br["A"][0].tolist() == [True, True, False, False] and br["A"][1].all()
    assert not breadth_alarm({k: v for k, v in per.items() if k != "D"})["A"][1].any()
    # 8. part A: the reach of a constant 10% range bar series, concordance and its rho on a leg whose eras order the same way
    hi, lo = np.full(100, 105.0), np.full(100, 95.0)
    assert abs(reach_median(hi, lo) - 10.0) < 1e-9 and reach_median(hi[:50], lo[:50]) is None
    st = {s: {"early": {"reach_med": 1.0, "yearly": 0.1}, "mid": {"reach_med": 2.0, "yearly": 0.3}, "ours": {"reach_med": 3.0, "yearly": 0.9}} for s in ("A", "B", "C")}
    ca = concordance(st)
    assert ca["agree"] == 9 and ca["total"] == 9 and ca["rho"] > 0.99, ca
    st["B"]["ours"]["yearly"] = -1.0
    assert concordance(st)["agree"] == 7
    assert concordance(st, only=("early", "mid"))["agree"] == 3 and concordance(st, only=("early", "mid"))["total"] == 3          # the two out-of-sample eras read apart
    # 9. the named state of a date and the file filter of the hourly rates
    ser = {("A", "duka"): {"vol": (np.arange(15000, 15010), np.array([0, 0, 1, 1, 1, 0, 0, 0, 0, 0], dtype=bool), np.ones(10, dtype=bool))}}
    d0 = dt.datetime.utcfromtimestamp(15004 * SECONDS_DAY).strftime("%Y-%m-%d")
    assert named_state(ser, "A", d0, "vol") == "ON3" and named_state(ser, "A", "2001-01-01", "vol") == "-"
    root = tempfile.mkdtemp(prefix="t510_")
    for nm in ("EURCAD_H1_2010-05-03_2014-12-23_52965de9d68f1385_rates.parquet", "EURCAD_H1_2022-05-15_2026-07-15_1c9b760c282770b5_rates.parquet", "EURCAD_H1_2007-01-01_2008-02-01_1c9b760c282770b5_rates.parquet",
               "EURCAD_H1_2022-06-01_2026-07-15_4917aebf3a91878d_rates.parquet", "USDJPY_H1_2010-05-03_2014-12-23_52965de9d68f1385_rates.parquet"):
        io.open(os.path.join(root, nm), "w").close()
    assert [tuple(os.path.basename(p).split("_")[2:4]) for p in h1_files("EURCAD", "duka", hist=root, local=root)] == [("2010-05-03", "2014-12-23")]       # 2007 and the 2022 Dukascopy windows are not the old era
    assert [tuple(os.path.basename(p).split("_")[2:4]) for p in h1_files("EURCAD", "ours", hist=root, local=root)] == [("2022-06-01", "2026-07-15")]
    # 10. overlapping files: the bar with MORE ticks wins a duplicated hour
    def mk(path, rows):
        tb = pa.table({"time": pa.array([r[0] for r in rows], pa.int64()), "open": [1.0] * len(rows), "high": [r[2] for r in rows], "low": [1.0] * len(rows), "close": [1.0] * len(rows),
                       "tick_volume": pa.array([r[1] for r in rows], pa.uint64()), "spread": pa.array([5] * len(rows), pa.int32())})
        pq.write_table(tb, path)
    pa_, pb_ = os.path.join(root, "a.parquet"), os.path.join(root, "b.parquet")
    mk(pa_, [(0, 10, 1.5), (3600, 50, 2.5)])
    mk(pb_, [(3600, 20, 9.0), (7200, 30, 3.5)])
    mg = read_h1([pa_, pb_])
    assert mg["time"].tolist() == [0, 3600, 7200] and mg["high"].tolist() == [1.5, 2.5, 3.5], mg
    # 10b. what the ceiling buys: two cells, one with the alarm ON at the worst hour (floor 100 -> 50, income 40/yr -> 30/yr) and one OFF (no floor saved, income 20/yr -> 15/yr)
    rows_c = [{"sym": "A", "era": "early", "years": 2.0, "m": {"vol": {"state": "on", "age": 3}}}, {"sym": "B", "era": "mid", "years": 4.0, "m": {"vol": {"state": "off", "next": 5}}}]
    react_c = [{"sym": "A", "era": "early", "marker": "vol", "verdict": "win", "income0": 80.0, "income1": 60.0, "floor0": 100.0, "floor1": 50.0},
               {"sym": "B", "era": "mid", "marker": "vol", "verdict": "loss", "income0": 80.0, "income1": 60.0, "floor0": 200.0, "floor1": 200.0}]
    sp = ceiling_split(rows_c, react_c, "vol")
    assert sp["on"]["n"] == 1 and abs(sp["on"]["lost_year"] - 10.0) < 1e-9 and abs(sp["on"]["saved"] - 50.0) < 1e-9 and abs(sp["on"]["price"] - 0.2) < 1e-9 and abs(sp["on"]["own_ratio"] - 0.4) < 1e-9, sp["on"]
    assert sp["off"]["price"] is None and abs(sp["off"]["lost_year"] - 5.0) < 1e-9 and abs(sp["all"]["price"] - 0.3) < 1e-9 and len(sp["wins"]) == 1, sp
    # 10c. dependencies and hybrids: rank correlations, overlaps, components, votes, the mean-of-ranks hybrid, damage days, AUC, the state of the book
    ra = np.arange(300, dtype=float) % 100
    sc_t = {"vol": ra, "cusum": ra.copy(), "ticks": (ra * 7.0) % 100, "reach": 100.0 - ra}
    cm = corr_matrix(sc_t, ("vol", "cusum", "ticks", "reach"))
    assert abs(cm[("vol", "cusum")] - 1.0) < 1e-9 and abs(cm[("vol", "reach")] + 1.0) < 1e-9 and abs(cm[("vol", "ticks")]) < 0.5, cm
    ov = overlap({"A": (ra > 80, np.ones(300, dtype=bool)), "B": (ra > 80, np.ones(300, dtype=bool)), "C": (ra < 20, np.ones(300, dtype=bool))}, ("A", "B", "C"))
    assert ov[("A", "B")][0] == 1.0 and ov[("A", "C")][0] == 0.0 and abs(ov[("A", "B")][1] - 19 / 100 * 1.0) < 0.02, ov
    pc = pca_share(sc_t, ("vol", "cusum", "reach"))
    assert pc["share"][0] > 0.99 and pc["pc1"]["vol"] > 0 and pc["pc1"]["reach"] < 0, pc                    # one common factor, reach with the opposite sign
    on3 = {"vol": (ra > 50, np.ones(300, dtype=bool)), "cusum": (ra > 70, np.ones(300, dtype=bool)), "ticks": (ra > 90, np.ones(300, dtype=bool))}
    von, vde, vn = vote_alarm(on3)
    assert int(vn[95]) == 3 and int(vn[75]) == 2 and int(vn[55]) == 1 and int(vn[10]) == 0 and von[75] and not von[55], (vn[95], vn[75], vn[55], vn[10])
    h1 = hybrid_rank({"vol": np.array([10.0, np.nan, 30.0]), "cusum": np.array([20.0, 50.0, 60.0]), "ticks": np.array([30.0, 40.0, 90.0])})
    assert abs(h1[0] - 20.0) < 1e-9 and np.isnan(h1[1]) and abs(h1[2] - 60.0) < 1e-9
    cell_d = {"ep": np.arange(0, 20 * 24, dtype=np.int64) * 3600, "fl": np.zeros(20 * 24)}
    cell_d["fl"][5 * 24 + 3:5 * 24 + 6] = -50.0                                                             # damage on day 5
    cell_d["fl"][12 * 24 + 1:12 * 24 + 4] = -80.0                                                           # a bigger one on day 12
    ud, dmg, fg = damage_days(cell_d, q=0.95)
    assert ud.tolist() == list(range(20)) and abs(dmg[5] - 50.0) < 1e-9 and abs(dmg[12] - 80.0) < 1e-9 and fg.tolist() == [d == 12 for d in range(20)], (dmg, fg)      # the top 5% of 20 days: only day 12
    flag_t = np.array([1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], dtype=bool)
    assert abs(auc_flag(np.array([9, 8, 7, 9, 8, 7, 1, 2, 3, 1, 2, 3, 1, 2, 3, 1], dtype=float), flag_t) - 1.0) < 1e-9
    assert abs(auc_flag(np.full(16, 3.0), flag_t) - 0.5) < 1e-9 and auc_flag(np.arange(4.0), np.array([1, 0, 0, 0], dtype=bool)) is None
    sod = scores_on_days(np.array([5, 7, 9]), np.array([5, 6, 9]), np.array([1.0, 2.0, 3.0]))
    assert sod[0] == 1.0 and np.isnan(sod[1]) and sod[2] == 3.0
    hv = heavy_mask(np.array([0.0, 2.0, 2.0, 40.0, 130.0, 3.0]), 16.0)
    assert hv.tolist() == [False, False, False, False, True, True], hv                                      # unit = 2.0; the state BEFORE the hour: 40/2 = 20 >= 16 holds at hour 4
    ep3 = np.arange(0, 3 * 24, dtype=np.int64) * 3600
    mg3 = np.zeros(3 * 24)
    mg3[1] = 2.0
    mg3[23] = 4.0                                                                                           # day 0 closes with an open volume of 4 (the smallest positive volume is 2: one unit)
    mg3[47] = 8.0
    mg3[71] = 16.0
    v3 = book_at_day_start({"ep": ep3, "mg": mg3}, np.array([0, 1, 2, 3]))
    assert np.isnan(v3[0]) and abs(v3[1] - 2.0) < 1e-9 and abs(v3[2] - 4.0) < 1e-9 and np.isnan(v3[3]), v3     # day d sees the close of day d-1; a day outside the cell has no value
    assert np.isnan(book_at_day_start({"ep": ep3, "mg": np.zeros(72)}, np.array([1, 2]))).all()
    cell_e = {"cyc_open_day": np.array([10, 11, 12, 13]), "cyc_levels": np.array([2, 7, 8, 3]), "cyc_profit": np.array([5.0, -20.0, np.nan, 3.0]), "cyc_life": np.array([1.0, 40.0, np.nan, 2.0])}
    day_e = np.arange(8, 16)
    on_e = np.zeros(8, dtype=bool)
    on_e[3:5] = True                                                                                        # alarm on days 11 and 12
    es_t = entry_split(cell_e, day_e, on_e, np.ones(8, dtype=bool))
    assert es_t["n"] == 4 and es_t["n_alarm"] == 2 and es_t["deep"] == 2 and es_t["deep_alarm"] == 2 and abs(es_t["income"] + 12.0) < 1e-9 and abs(es_t["income_alarm"] + 20.0) < 1e-9, es_t
    assert es_t["hang"] == 1 and es_t["hang_alarm"] == 1 and abs(es_t["loss_deep"] + 20.0) < 1e-9 and abs(es_t["loss_deep_alarm"] + 20.0) < 1e-9, es_t
    assert entry_split({"cyc_open_day": np.array([], dtype=np.int64)}, day_e, on_e, np.ones(8, dtype=bool)) == {}
    cell_h = {"ep": ep, "fl": fl, "cyc_t": np.array([20 * 3600, 30 * 3600, 150 * 3600], dtype=np.int64), "cyc_p": np.array([30.0, 30.0, 40.0]), "income": 100.0, "years": 1.0}
    heavy_no = np.zeros(len(ep), dtype=bool)
    heavy_yes = np.zeros(len(ep), dtype=bool)
    heavy_yes[96:120] = True                                                                                # day 4 holds the damage at hour 100
    rx_no = reaction(cell_h, dys, alarm_day4, np.ones(10, dtype=bool), extra=heavy_no)
    rx_yes = reaction(cell_h, dys, alarm_day4, np.ones(10, dtype=bool), extra=heavy_yes)
    rx_book = reaction(cell_h, None, None, None, extra=heavy_yes)
    assert rx_no["floor1"] == 100.0 and rx_no["verdict"] == "tie" and rx_yes["floor1"] == 0.0 and rx_yes["verdict"] == "win" and rx_book["floor1"] == 0.0, (rx_no, rx_yes, rx_book)
    # 10b. closed-market hours (None) carry the standing floating of the last live hour (its MIN, dw-11 M3), they are not zero: the week open must not re-count the standing drawdown as damage (T-513)
    fmin_t = [0.0, -5.0, -8.0, None, None, None, -9.0, 0.0]
    fcls_t = [0.0, -4.0, -6.0, None, None, None, -9.0, 0.0]
    sc = side_curve(fmin_t, fcls_t, 8)
    assert sc.tolist() == [0.0, -5.0, -8.0, -8.0, -8.0, -8.0, -9.0, 0.0], sc
    cell_w = {"ep": np.arange(8, dtype=np.int64) * 3600, "fl": sc}
    _ud_w, dmg_w, _fg_w = damage_days(cell_w, q=0.95)
    assert abs(float(dmg_w.sum()) - 9.0) < 1e-9, dmg_w                                                     # 0 -> 5 -> 8 (8), then -8 carried, then -9 (1 from the standing min); the close carry gave 11
    zero_read = np.array([0.0, -5.0, -8.0, 0.0, 0.0, 0.0, -9.0, 0.0])                                         # the old reading: the same weekend as zeros re-counts the whole level
    assert abs(float(np.maximum(np.diff(np.maximum(-zero_read, 0.0), prepend=0.0), 0.0).sum()) - 17.0) < 1e-9
    # 11. the judge reads the numbers it is given (a table of one marker with no events must not raise)
    res = {"rows": [], "react": [], "stats": {}, "alarms": {}}
    assert judge(res, {}, {}, {"agree": 0, "total": 0, "rho": None, "cells": 0})[0].startswith("ПРЕДСКАЗАНИЯ T-510")
    print("t510_regime_markers self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", metavar="LEG")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--hybrid", action="store_true", help="dependencies of the markers, the two pre-set hybrids, the selective ceiling with the state of the book")
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--write", metavar="PATH")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        return mini(a.mini)
    if a.hybrid:
        legs = tuple(x for x in a.legs.split(",") if x)
        txt = render_hybrid(analyse_hybrid(legs))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt)
        return 0
    if a.report:
        legs = tuple(x for x in a.legs.split(",") if x)
        txt = render(analyse(legs))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
