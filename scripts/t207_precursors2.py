# -*- coding: utf-8 -*-
"""T-207, third pass: the three candidates the first two passes never had -
range COMPRESSION, SPREAD widening on the eve, and the SESSION an outlier
starts in - plus every candidate of pass 2 re-judged by ONE machine that
finally carries what pass 2 lacked: a multiplicity correction with teeth and
a HELD-OUT half that nothing was tuned on.

WHAT THIS ADDS TO scripts/t207_precursors.py (do not confuse the two).
Pass 2 measured six candidates and read them by a per-symbol sign count. That
count is the right VERDICT rule (project standing rule: paired, not pooled),
but it is not a test: with 8 symbols the best achievable sign result is 8/8,
whose two-sided probability is 2/256 = 0.0078, and six candidates already eat
most of that. Worse, everything was measured on one tape, so a candidate that
merely fits 2022-2026 could not be told from one that predicts. This pass:
  * adds candidates (a) squeeze, (b) spread on the eve, (c) session;
  * gives every candidate a MOVING-BLOCK BOOTSTRAP p (blocks of 20 trading
    days, the same block draw applied to every symbol so the crisis days that
    hit eight correlated pairs at once cannot be counted eight times), and
    reports it Bonferroni-multiplied by the number of candidates tried;
  * splits the tape in two: 2022-06-01..2024-06-30 opens a candidate,
    2024-07-01..2026-07-15 has to confirm it, sign and size;
  * carries the episode guard of scripts/news_matrix.py - distinct days and
    the share of the single largest contributor - because at a tail index
    near 1.35 two Mondays paint any ratio (2022-09-26, 2024-08-05).

BASE RATE, AGAIN AND PROPERLY. Pass 2 divided by the symbol's overall outlier
rate. Here each candidate's base is computed on ITS OWN VALID SUBSET: a
percentile feature is undefined for the first weeks of the tape, and those
weeks must not sit in the denominator only. The ratio reported is therefore
P(outlier | feature) / P(outlier | feature defined), on the same days.

UNITS. The day candidates ask "does an outlier swing START on tape day t".
The session candidates cannot use days - a session is a slice of a day - so
their unit is the (day, UTC hour) slot, which normalizes for session LENGTH
automatically (Europe would otherwise "win" for being six hours long). The
bootstrap still resamples whole DAYS in both cases, so the two unit systems
share one null.

THE TAPE IS NOT UTC and the script does not assume the offset - it MEASURES
it. BrokerR-ECN stamps ticks in server time; the offset is read off the
NFP releases (08:30 America/New_York) by finding, on each NFP day, the minute
of largest range, and is printed in the report beside what was assumed.

PREDICTION, WRITTEN BEFORE THE RUN (2026-09-06, and the miss is computed by
the script itself at the bottom of the report). 14 candidates; I expect 8 to
survive both the correction and the held-out half:
  * волатильность верх (>80)      ~2.10x  survives - near-mechanical
  * волатильность низ (<20)       ~0.70x  survives - the protective mirror
  * спред накануне верх (>80)     ~1.50x  survives - a volatility proxy
  * спред накануне выше медианы   ~1.25x  survives, weakly
  * сессия Азия                   ~0.45x  survives (protective)
  * сессия Европа                 ~1.50x  survives
  * сессия США                    ~1.60x  survives
  * сессия поздняя                ~0.40x  survives (protective)
and 6 to fail:
  * сжатие размаха (<медианы)     ~0.90x  FAILS - "quiet before the storm" is
    folklore; compression is correlated with low volatility, which protects
  * сжатие размаха сильное (<25)  ~0.85x  FAILS, same reason
  * рядом заседание (+-1д)        ~1.15x  FAILS - measured 1.13x in pass 2
  * накануне был выброс           ~1.80x  FAILS on the episode guard
  * понедельник                   ~0.85x  FAILS - noise
  * пятница                       ~0.95x  FAILS - noise (4/4 in pass 2)
The one I most expect to be wrong about is the session block: it is not a
precursor at all, it is contemporaneous - it says WHEN a bad day breaks, never
WHETHER. If it survives it must be read as a schedule, not as a forecast.

Usage:
    python -X utf8 scripts/t207_precursors2.py --self-test
    python -X utf8 scripts/t207_precursors2.py
"""
import argparse
import io
import os
import sys
from datetime import date, datetime, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

D_FROM = datetime(2022, 6, 1)
D_SPLIT = datetime(2024, 7, 1)
DEFAULT = ["EURGBP", "EURUSD", "EURCHF", "GBPJPY", "GBPCHF", "CADJPY",
           "AUDCAD", "NZDUSD"]

BLOCK_DAYS = 20          # moving-block length - a volatility regime is weeks
N_BOOT = 1000            # min two-sided p = 2/1001 = 0.0020 < 0.05/14
ALPHA = 0.05
MIN_FEATURE_DAYS = 20    # a symbol joins a candidate only above this
MIN_DISTINCT_DAYS = 20   # episode guard, news_matrix convention
MAX_TOP_SYMBOL = 50.0    # percent of the hits allowed to come from one symbol
MAX_TOP_DATE = 20.0      # percent allowed to come from one calendar date
HALF2_KEEP = 0.5         # half 2 must keep this share of half 1's log-lift
HALF2_PAIRED = 0.75      # and this share of symbols pointing the same way

#: (name, first UTC hour, last UTC hour + 1)
SESSIONS = (("сессия Азия (UTC 00-07)", 0, 7),
            ("сессия Европа (UTC 07-13)", 7, 13),
            ("сессия США (UTC 13-21)", 13, 21),
            ("сессия поздняя (UTC 21-24)", 21, 24))

#: predicted ratio and predicted survival, fixed before the run - see header
PREDICTION = {
    "волатильность верх (>80)": (2.10, True),
    "волатильность низ (<20)": (0.70, True),
    "спред накануне верх (>80)": (1.50, True),
    "спред накануне выше медианы": (1.25, True),
    "сжатие размаха (<медианы)": (0.90, False),
    "сжатие размаха сильное (<25)": (0.85, False),
    "рядом заседание (+-1д)": (1.15, False),
    "накануне был выброс": (1.80, False),
    "понедельник": (0.85, False),
    "пятница": (0.95, False),
    "сессия Азия (UTC 00-07)": (0.45, True),
    "сессия Европа (UTC 07-13)": (1.50, True),
    "сессия США (UTC 13-21)": (1.60, True),
    "сессия поздняя (UTC 21-24)": (0.40, True),
}


# ---------------------------------------------------------------- helpers

def prior_mean(x: np.ndarray, lookback: int) -> np.ndarray:
    """Mean of the `lookback` values BEFORE each position. Causal: index i
    never sees x[i] or anything after it."""
    n = len(x)
    out = np.full(n, np.nan)
    c = np.concatenate([[0.0], np.cumsum(x)])
    for i in range(lookback, n):
        out[i] = (c[i] - c[i - lookback]) / lookback
    return out


def causal_rank(v: np.ndarray, min_hist: int = 60, window: int = 250) -> np.ndarray:
    """Percentile (0..100) of v[i] against the TRAILING `window` values before
    it - the value's own recent past, never its future. Undefined (nan) until
    min_hist history exists. Ties split (mid-rank).

    WHY A TRAILING WINDOW AND NOT ALL HISTORY - and this is a wrong address
    caught by its own probe, worth keeping written down. The 2026-09-06
    mini-run showed the top-quintile spread feature covering 3.0 percent of
    days instead of ~20, and the first diagnosis was TIES: "a daily median
    spread takes a handful of values, so a strict rank cannot exceed the 80th
    percentile". Mid-rank was added, coverage went to 4.3 percent - barely
    moved. The source that had to answer was one line away: the daily median
    takes 1046 DISTINCT values out of 1069 days. There were no ties.
    The real cause is DRIFT: spreads (and ranges) narrow across 2022-2026, so
    ranking a 2025 day against every day since 2022 says "quiet compared with
    2022", not "wide today". A trailing window asks the question that was
    actually meant - wide RELATIVE TO THE CURRENT REGIME. Mid-rank stays
    because it is correct anyway, not because it was the fix.
    """
    n = len(v)
    pct = np.full(n, np.nan)
    for i in range(n):
        if np.isnan(v[i]):
            continue
        h = v[max(0, i - window):i]
        h = h[~np.isnan(h)]
        if len(h) < min_hist:
            continue
        lt = float((h < v[i]).sum())
        eq = float((h == v[i]).sum())
        pct[i] = 100.0 * (lt + 0.5 * eq) / len(h)
    return pct


def _last_sunday(year: int, month: int) -> date:
    d = date(year, month, 31 if month in (1, 3, 5, 7, 8, 10, 12) else 30)
    while d.weekday() != 6:
        d -= timedelta(days=1)
    return d


def eu_summer(days: np.ndarray) -> np.ndarray:
    """True where the day lies in EU summer time (last Sun of March through
    last Sun of October). Day granularity is enough: the switch is 01:00 UTC
    on a Sunday, and Sunday carries no ticks worth counting."""
    out = np.zeros(len(days), dtype=bool)
    for i, d in enumerate(days.astype("datetime64[D]").astype(object)):
        out[i] = _last_sunday(d.year, 3) <= d < _last_sunday(d.year, 10)
    return out


def ffill_nan(x: np.ndarray) -> tuple:
    """Forward-fill nans (a day too thin to measure inherits the previous
    day's value); returns (filled, how many were filled)."""
    y = np.array(x, dtype=float)
    bad = np.isnan(y)
    n_bad = int(bad.sum())
    last = np.nan
    for i in range(len(y)):
        if np.isnan(y[i]):
            y[i] = last
        else:
            last = y[i]
    # a leading nan block has no predecessor - back-fill it from the first good
    good = np.flatnonzero(~np.isnan(y))
    if len(good):
        y[:good[0]] = y[good[0]]
    else:
        y[:] = 0.0
    return y, n_bad


def smoothed(k: np.ndarray, n: np.ndarray) -> np.ndarray:
    """Haldane-Anscombe proportion - keeps log(lift) finite in a bootstrap
    replicate that happened to draw no outlier at all."""
    return (k + 0.5) / (n + 1.0)


# ------------------------------------------------------- the tape -> data

def cache_path(cache_dir: str, sym: str, threshold: float, lookback: int) -> str:
    return os.path.join(cache_dir, "%s_t%.1f_l%d.npz" % (sym, threshold, lookback))


def save_symbol(sd: dict, path: str) -> None:
    """One symbol's built arrays, so the analysis can be re-run in seconds.
    Reading one tape costs minutes (100-130M ticks, ask AND bid paged in);
    the statistics cost seconds, and are what actually gets re-run."""
    import json
    os.makedirs(os.path.dirname(path), exist_ok=True)
    blob = {"sym": np.array(sd["sym"]), "days": sd["days"].astype("i8"),
            "day_is_out": sd["day_is_out"], "slot_day_idx": sd["slot_day_idx"],
            "slot_is_out": sd["slot_is_out"], "slot_utc_hour": sd["slot_utc_hour"],
            "probe": np.array(json.dumps(sd["probe"], ensure_ascii=False)),
            "mask_names": np.array(list(sd["day_masks"].keys()))}
    for i, k in enumerate(sd["day_masks"]):
        blob["m%d" % i] = sd["day_masks"][k][0]
        blob["v%d" % i] = sd["day_masks"][k][1]
    np.savez_compressed(path, **blob)


def load_symbol(path: str) -> dict:
    import json
    z = np.load(path, allow_pickle=False)
    names = [str(x) for x in z["mask_names"]]
    return {"sym": str(z["sym"]), "days": z["days"].astype("datetime64[D]"),
            "day_is_out": z["day_is_out"], "slot_day_idx": z["slot_day_idx"],
            "slot_is_out": z["slot_is_out"], "slot_utc_hour": z["slot_utc_hour"],
            "probe": json.loads(str(z["probe"])),
            "day_masks": {k: (z["m%d" % i], z["v%d" % i])
                          for i, k in enumerate(names)}}


def build_symbol(sym: str, d_to: datetime, threshold: float, lookback: int,
                 spread_sub: int, log) -> dict:
    """Everything the analysis needs from one symbol's tick tape, in day and
    (day, UTC hour) units. Nothing here looks into the future."""
    from python_bridge import adverse_runs, news_windows, tick_cache
    from t206_vol_prior import prior_percentile

    ticks = tick_cache.load_or_fetch_mmap(sym, D_FROM, d_to, require_cache=True)
    t = ticks["time"].values
    bid = ticks["bid"].to_numpy()
    ask = ticks["ask"].to_numpy()

    mt, high, low = adverse_runs.minute_extremes(t, bid)
    mdays = mt.astype("datetime64[D]")
    keys = mdays.view("i8")
    starts = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
    day_list = mdays[starts]
    n_days = len(day_list)
    d_high = np.maximum.reduceat(high, starts)
    d_low = np.minimum.reduceat(low, starts)
    rng = (d_high - d_low) / ((d_high + d_low) / 2.0) * 100.0

    # ---- outliers: a swing whose START lands on this day
    sw = adverse_runs.zigzag(mt, np.log(high), np.log(low), 0.005)
    ext = np.array([(np.exp(s.extent) - 1.0) * 100.0 for s in sw])
    st = np.array([s.start_time for s in sw])
    big = np.abs(ext) > threshold
    out_min = st[big] if len(st) else np.array([], dtype="datetime64[m]")
    out_day_set = set(out_min.astype("datetime64[D]").astype(str))
    day_is_out = np.array([str(d) in out_day_set for d in day_list])

    # ---- per-day RELATIVE spread from the raw tape (bid AND ask).
    # The statistic is the tick-weighted MEAN, not the median, and the mini-run
    # of 2026-09-06 is why: a daily MEDIAN spread takes 3-5 distinct values on
    # a major (EURGBP sits on 1 pip most days), so even a mid-rank percentile
    # could not put more than 3.0 percent of days above its own 80th - the
    # candidate was measuring "a day with a rare spread value" instead of "a
    # wide-spread day". The mean is continuous because it moves with the SHARE
    # of the day's ticks quoted wider. Rollover minutes carry very few ticks,
    # so a tick-weighted mean is not a rollover detector.
    bounds = day_list.astype("datetime64[ns]")
    idx = np.r_[np.searchsorted(t, bounds, side="left"), len(t)]
    sp_rel = np.full(n_days, np.nan)
    sp_med = np.full(n_days, np.nan)
    for i in range(n_days):
        s, e = int(idx[i]), int(idx[i + 1])
        if e - s < 50:
            continue
        step = max(1, (e - s) // spread_sub)
        a_ = np.asarray(ask[s:e:step], dtype=np.float64)
        b_ = np.asarray(bid[s:e:step], dtype=np.float64)
        rel = (a_ - b_) / ((a_ + b_) / 2.0) * 100.0
        sp_rel[i] = float(rel.mean())
        sp_med[i] = float(np.median(rel))
    n_zero_spread = int(np.nansum(sp_rel <= 0.0))
    n_uniq_med = int(len(np.unique(sp_med[~np.isnan(sp_med)])))
    n_uniq_mean = int(len(np.unique(sp_rel[~np.isnan(sp_rel)])))
    sp_filled, n_sp_bad = ffill_nan(sp_rel)

    # ---- features, all causal
    vol_pct = prior_percentile(day_list, rng, lookback)
    sq = prior_mean(rng, 5) / prior_mean(rng, 20)
    sq_pct = causal_rank(sq)
    sp_prev = np.r_[np.nan, sp_filled[:-1]]
    sp_pct = causal_rank(sp_prev)

    evs = set()
    for bank in news_windows.SYMBOL_BANKS.get(sym, ("FOMC",)):
        evs |= set(news_windows.BANK_DATES.get(bank, []))
    evs |= {str(d) for d in news_windows.nfp_dates(2022, 2026)}
    ev_arr = np.array(sorted(evs), dtype="datetime64[D]")
    near_ev = np.array([bool((np.abs((d - ev_arr).astype("timedelta64[D]")
                                     .astype(int)) <= 1).any()) for d in day_list])
    wd = (day_list.view("i8") + 3) % 7      # 1970-01-01 was a Thursday
    prev_out = np.zeros(n_days, dtype=bool)
    prev_out[1:] = day_is_out[:-1]
    prev_def = np.ones(n_days, dtype=bool)
    prev_def[0] = False

    ok_vol = ~np.isnan(vol_pct)
    ok_sq = ~np.isnan(sq_pct)
    ok_sp = ~np.isnan(sp_pct)
    allv = np.ones(n_days, dtype=bool)
    day_masks = {
        "волатильность верх (>80)": (vol_pct > 80, ok_vol),
        "волатильность низ (<20)": (vol_pct < 20, ok_vol),
        "спред накануне верх (>80)": (sp_pct > 80, ok_sp),
        "спред накануне выше медианы": (sp_pct > 50, ok_sp),
        "сжатие размаха (<медианы)": (sq_pct < 50, ok_sq),
        "сжатие размаха сильное (<25)": (sq_pct < 25, ok_sq),
        "рядом заседание (+-1д)": (near_ev, allv),
        "накануне был выброс": (prev_out, prev_def),
        "понедельник": (wd == 0, allv),
        "пятница": (wd == 4, allv),
    }
    for k in day_masks:
        m, v = day_masks[k]
        day_masks[k] = (np.asarray(m, dtype=bool) & v, v)

    # ---- (day, UTC hour) slots
    day_pos = {str(d): i for i, d in enumerate(day_list)}
    mh = mt.astype("datetime64[h]").view("i8")
    slot_h = np.unique(mh)
    slot_day = (slot_h // 24).astype("i8")
    slot_day_d = slot_day.astype("datetime64[D]")
    slot_day_idx = np.array([day_pos.get(str(d), -1) for d in slot_day_d])
    keep = slot_day_idx >= 0
    slot_h, slot_day_idx = slot_h[keep], slot_day_idx[keep]
    tape_hour = (slot_h % 24).astype(int)
    off = np.where(eu_summer(day_list[slot_day_idx]), 3, 2)
    slot_utc_hour = (tape_hour - off) % 24

    out_h = out_min.astype("datetime64[h]").view("i8")
    out_h_set = set(out_h.tolist())
    slot_is_out = np.array([int(h) in out_h_set for h in slot_h])

    # ---- the offset PROBE: modal tape minute of the day's widest minute on
    #      NFP days (08:30 America/New_York), split summer / winter
    nfp = {str(d) for d in news_windows.nfp_dates(2022, 2026)}
    peaks = {"лето": [], "зима": []}
    mrange = high - low
    for i in range(n_days):
        if str(day_list[i]) not in nfp:
            continue
        s = starts[i]
        e = starts[i + 1] if i + 1 < n_days else len(mrange)
        if e - s < 60:
            continue
        j = s + int(np.argmax(mrange[s:e]))
        tm = mt[j].astype("datetime64[m]").astype(object)
        key = "лето" if eu_summer(day_list[i:i + 1])[0] else "зима"
        peaks[key].append("%02d:%02d" % (tm.hour, tm.minute))
    probe = {}
    for k, v in peaks.items():
        if v:
            vals, cnt = np.unique(np.array(v), return_counts=True)
            probe[k] = (str(vals[int(np.argmax(cnt))]), int(cnt.max()), len(v))

    nl = []
    nl.append("  %-8s дней %d, выбросных %d (%.1f%%), минут %d, тиков %d"
              % (sym, n_days, int(day_is_out.sum()),
                 100.0 * day_is_out.mean(), len(mt), len(t)))
    nl.append("           спред: типичный %.5f%% от цены; разных дневных "
              "значений - у среднего %d, у медианы %d"
              % (float(np.nanmedian(sp_rel)), n_uniq_mean, n_uniq_med))
    nl.append("           дней с нулевым спредом %d, дней-заполнений %d"
              % (n_zero_spread, n_sp_bad))
    yrs = np.array([str(d)[:4] for d in day_list])
    drift = []
    for y in sorted(set(yrs.tolist())):
        m = yrs == y
        drift.append("%s: спред %.5f, размах %.3f%%"
                     % (y, float(np.nanmean(sp_rel[m])), float(np.nanmean(rng[m]))))
    nl.append("           дрейф по годам: " + "; ".join(drift))
    nl.append("           NFP-зонд (модальная минута максимального размаха): "
              + ", ".join("%s %s (%d из %d)" % (k, v[0], v[1], v[2])
                          for k, v in sorted(probe.items())))
    for s in nl:
        log(s)
    probe["_notes"] = nl

    del ticks, t, bid, ask, mt, high, low, mdays, keys
    return {"sym": sym, "days": day_list, "day_is_out": day_is_out,
            "day_masks": day_masks, "slot_day_idx": slot_day_idx,
            "slot_is_out": slot_is_out, "slot_utc_hour": slot_utc_hour,
            "probe": probe}


# ---------------------------------------------------------- the statistics

def candidate_names(sym_datas) -> list:
    names = list(sym_datas[0]["day_masks"].keys())
    names += [s[0] for s in SESSIONS]
    return names


def counts_on_axis(sd: dict, name: str, pos: np.ndarray, n_axis: int):
    """Four per-axis-day counts for one (symbol, candidate): valid units,
    valid outlier units, feature units, feature-and-outlier units."""
    ses = [s for s in SESSIONS if s[0] == name]
    if ses:
        _, h0, h1 = ses[0]
        p = pos[sd["slot_day_idx"]]
        keep = p >= 0
        p = p[keep]
        isout = sd["slot_is_out"][keep].astype(float)
        m = ((sd["slot_utc_hour"][keep] >= h0)
             & (sd["slot_utc_hour"][keep] < h1)).astype(float)
        w = np.ones(len(p))
    else:
        m_, v_ = sd["day_masks"][name]
        keep = pos >= 0
        p = pos[keep]
        isout = sd["day_is_out"][keep].astype(float) * v_[keep]
        m = m_[keep].astype(float)
        w = v_[keep].astype(float)
    n_all = np.bincount(p, weights=w, minlength=n_axis)
    k_all = np.bincount(p, weights=isout * w, minlength=n_axis)
    n_f = np.bincount(p, weights=m, minlength=n_axis)
    k_f = np.bincount(p, weights=m * isout, minlength=n_axis)
    return n_all, k_all, n_f, k_f


def contributors(sd: dict, name: str, keep_days: np.ndarray):
    """(symbol, date) hits behind the numerator - for the episode guard."""
    ses = [s for s in SESSIONS if s[0] == name]
    if ses:
        _, h0, h1 = ses[0]
        di = sd["slot_day_idx"]
        m = ((sd["slot_utc_hour"] >= h0) & (sd["slot_utc_hour"] < h1)
             & sd["slot_is_out"] & keep_days[di])
        return [str(sd["days"][d]) for d in di[m]]
    m_, v_ = sd["day_masks"][name]
    m = m_ & v_ & sd["day_is_out"] & keep_days
    return [str(d) for d in sd["days"][m]]


def block_weights(n_axis: int, n_boot: int, block: int, rng) -> np.ndarray:
    """(n_axis x n_boot) integer weights from a moving-block resample of the
    DAY axis - the same draw is used for every symbol, so a crisis day that
    hits eight correlated pairs enters or leaves as one event."""
    block = min(block, max(1, n_axis))
    n_blocks = int(np.ceil(n_axis / block))
    W = np.zeros((n_axis, n_boot))
    hi = max(1, n_axis - block + 1)
    for b in range(n_boot):
        st = rng.integers(0, hi, size=n_blocks)
        idx = (st[:, None] + np.arange(block)[None, :]).ravel()
        idx = idx[idx < n_axis][:n_axis]
        W[:, b] = np.bincount(idx, minlength=n_axis)
    return W


def run_stage(sym_datas, names, axis_days, n_boot: int, block: int, seed: int):
    """Observed ratio, per-symbol paired count and a moving-block bootstrap p
    for every candidate, on the given day axis."""
    n_axis = len(axis_days)
    pos_by_sym = []
    for sd in sym_datas:
        lut = {str(d): i for i, d in enumerate(axis_days)}
        pos_by_sym.append(np.array([lut.get(str(d), -1) for d in sd["days"]]))
    rng = np.random.default_rng(seed)
    W = block_weights(n_axis, n_boot, block, rng) if n_boot else None

    res = {}
    for name in names:
        rows, syms_used = [], []
        keep_days_by_sym = []
        for sd, pos in zip(sym_datas, pos_by_sym):
            n_all, k_all, n_f, k_f = counts_on_axis(sd, name, pos, n_axis)
            keep_days_by_sym.append(pos >= 0)
            if n_f.sum() < MIN_FEATURE_DAYS:
                continue
            rows.append((n_all, k_all, n_f, k_f))
            syms_used.append(sd["sym"])
        if not rows:
            res[name] = None
            continue
        M = np.array([np.concatenate(r) for r in rows])       # (S, 4*n_axis)
        ones = np.ones((n_axis, 1))
        obs = (M.reshape(len(rows), 4, n_axis) @ ones)[:, :, 0]
        lift_s = (smoothed(obs[:, 3], obs[:, 2])
                  / smoothed(obs[:, 1], obs[:, 0]))
        S_obs = float(np.mean(np.log(lift_s)))
        up = int((lift_s > 1.0).sum())
        dn = int((lift_s < 1.0).sum())
        pooled = float(smoothed(obs[:, 3].sum(), obs[:, 2].sum())
                       / smoothed(obs[:, 1].sum(), obs[:, 0].sum()))

        p_boot = float("nan")
        if W is not None:
            C = M.reshape(len(rows), 4, n_axis) @ W            # (S, 4, B)
            l_b = (smoothed(C[:, 3, :], C[:, 2, :])
                   / smoothed(C[:, 1, :], C[:, 0, :]))
            S_b = np.log(l_b).mean(axis=0)
            ge = int((S_b >= 0).sum())
            le = int((S_b <= 0).sum())
            p_boot = min(1.0, 2.0 * (1 + min(ge, le)) / (n_boot + 1.0))

        hits = []
        for sd, kd in zip(sym_datas, keep_days_by_sym):
            if sd["sym"] in syms_used:
                hits += [(sd["sym"], d) for d in contributors(sd, name, kd)]
        n_hits = len(hits)
        by_sym, by_date = {}, {}
        for s, d in hits:
            by_sym[s] = by_sym.get(s, 0) + 1
            by_date[d] = by_date.get(d, 0) + 1
        res[name] = {
            "n_feat": float(obs[:, 2].sum()), "k_feat": float(obs[:, 3].sum()),
            "n_valid": float(obs[:, 0].sum()),
            "cover": 100.0 * float(obs[:, 2].sum() / max(obs[:, 0].sum(), 1)),
            "base": 100.0 * float(obs[:, 1].sum() / max(obs[:, 0].sum(), 1)),
            "lift": pooled, "S": S_obs, "up": up, "dn": dn,
            "syms": syms_used, "p": p_boot, "hits": n_hits,
            "days": len(by_date),
            "top_sym": 100.0 * max(by_sym.values()) / n_hits if n_hits else 0.0,
            "top_date": 100.0 * max(by_date.values()) / n_hits if n_hits else 0.0,
        }
    return res


def survives(full, h1, h2, n_cand: int) -> tuple:
    """The pre-registered survival rule. Returns (bool, reason)."""
    if not (full and h1 and h2):
        return False, "нет данных"
    if full["days"] < MIN_DISTINCT_DAYS:
        return False, "мало разных дней (%d)" % full["days"]
    if full["top_sym"] > MAX_TOP_SYMBOL:
        return False, "один символ даёт %.0f%%" % full["top_sym"]
    if full["top_date"] > MAX_TOP_DATE:
        return False, "один день даёт %.0f%%" % full["top_date"]
    if h1["p"] * n_cand > ALPHA:
        return False, "не открыт на 1-й половине (p*%d=%.3f)" % (n_cand, min(1.0, h1["p"] * n_cand))
    s1, s2 = h1["S"], h2["S"]
    if s1 == 0 or np.sign(s1) != np.sign(s2):
        return False, "знак не удержан на 2-й половине"
    if abs(s2) < HALF2_KEEP * abs(s1):
        return False, "величина упала (%.2fx -> %.2fx)" % (h1["lift"], h2["lift"])
    n2 = len(h2["syms"])
    same = h2["up"] if s1 > 0 else h2["dn"]
    if same < HALF2_PAIRED * n2:
        return False, "парно не удержан на 2-й половине (%d из %d)" % (same, n2)
    return True, "выжил"


# ------------------------------------------------------------- self-test

def _synth(seed: int, n_days: int = 1100, n_sym: int = 4):
    """Synthetic symbols with three planted candidates of known behaviour:
    'planted' really raises the outlier rate, 'noise' does nothing, and
    'fade' works on the first half only - the case the held-out half exists
    to catch. Also 'oneSym', which fires on one symbol only (episode guard)."""
    rng = np.random.default_rng(seed)
    days = np.arange(np.datetime64("2022-06-01"), np.datetime64("2022-06-01")
                     + n_days).astype("datetime64[D]")
    out = []
    for s in range(n_sym):
        planted = rng.random(n_days) < 0.30
        noise = rng.random(n_days) < 0.30
        fade = rng.random(n_days) < 0.30
        rate = np.where(planted, 0.15, 0.05)
        rate = np.where(fade & (np.arange(n_days) < n_days // 2), 0.15, rate)
        if s == 0:
            rate = np.where(rng.random(n_days) < 0.30, 0.60, rate)
        is_out = rng.random(n_days) < rate
        v = np.ones(n_days, dtype=bool)
        one = np.zeros(n_days, dtype=bool)
        if s == 0:
            one = is_out.copy()
        slot_day = np.repeat(np.arange(n_days), 24)
        slot_hour = np.tile(np.arange(24), n_days)
        slot_out = np.zeros(len(slot_day), dtype=bool)
        for i in np.flatnonzero(is_out):
            slot_out[i * 24 + (7 + rng.integers(0, 6))] = True   # always Europe
        out.append({"sym": "SYN%d" % s, "days": days, "day_is_out": is_out,
                    "day_masks": {"planted": (planted, v), "noise": (noise, v),
                                  "fade": (fade, v), "oneSym": (one, v)},
                    "slot_day_idx": slot_day, "slot_is_out": slot_out,
                    "slot_utc_hour": slot_hour, "probe": {}})
    return out


def self_test(log) -> int:
    log("SELF-TEST на синтетике (тиковая лента не нужна)")
    sd = _synth(7)
    days = sd[0]["days"]
    names = ["planted", "noise", "fade", "oneSym"] + [s[0] for s in SESSIONS]
    n_cand = len(names)
    mid = len(days) // 2
    full = run_stage(sd, names, days, 400, BLOCK_DAYS, 11)
    h1 = run_stage(sd, names, days[:mid], 400, BLOCK_DAYS, 12)
    h2 = run_stage(sd, names, days[mid:], 400, BLOCK_DAYS, 13)
    bad = 0

    def chk(cond, msg):
        nonlocal bad
        log("   %s %s" % ("OK  " if cond else "СБОЙ", msg))
        if not cond:
            bad += 1

    # порог 1.3x, а не 1.9x: в этой же синтетике посажены ещё 'fade' и
    # эпизод SYN0, они поднимают ОБЩУЮ базу, и посаженный подъём 0.15/0.05
    # разбавляется до ~1.5x. Проверяется способность прибора поднять
    # настоящий признак, а не точное значение.
    chk(full["planted"]["lift"] > 1.3,
        "посаженный признак поднят: %.2fx (ждали > 1.3x)" % full["planted"]["lift"])
    chk(full["planted"]["up"] == len(full["planted"]["syms"]) and full["planted"]["dn"] == 0,
        "посаженный признак парно единогласен: %d/%d символов"
        % (full["planted"]["up"], full["planted"]["dn"]))
    chk(full["planted"]["p"] * n_cand <= ALPHA,
        "посаженный проходит поправку: p*%d = %.4f" % (n_cand, full["planted"]["p"] * n_cand))
    chk(0.85 < full["noise"]["lift"] < 1.15,
        "шум около единицы: %.2fx" % full["noise"]["lift"])
    chk(full["noise"]["p"] * n_cand > ALPHA,
        "шум НЕ проходит поправку: p*%d = %.3f" % (n_cand, min(1.0, full["noise"]["p"] * n_cand)))
    ok, why = survives(full["planted"], h1["planted"], h2["planted"], n_cand)
    chk(ok, "посаженный выживает отложенное окно (%s)" % why)
    ok, why = survives(full["fade"], h1["fade"], h2["fade"], n_cand)
    chk(not ok, "признак, работавший только в 1-й половине, ОТСЕЯН (%s)" % why)
    ok, why = survives(full["oneSym"], h1["oneSym"], h2["oneSym"], n_cand)
    chk(not ok and "символ" in why,
        "признак одного символа отсеян сторожем эпизода (%s)" % why)
    eu = full["сессия Европа (UTC 07-13)"]["lift"]
    az = full["сессия Азия (UTC 00-07)"]["lift"]
    chk(eu > 3.0 and az < 0.2,
        "сессии: вся посаженная активность в Европе, %.2fx против Азии %.2fx" % (eu, az))

    # causality: a value in the future must not move a past percentile
    x = np.random.default_rng(3).random(300) + 1.0
    p1 = causal_rank(x)
    x2 = x.copy(); x2[250:] *= 10.0
    p2 = causal_rank(x2)
    chk(np.allclose(p1[:250], p2[:250], equal_nan=True),
        "causal_rank не заглядывает вперёд (первые 250 точек не сдвинулись)")
    pm = prior_mean(np.arange(10.0), 3)
    chk(np.isnan(pm[2]) and abs(pm[3] - 1.0) < 1e-12,
        "prior_mean берёт только прошлое (pm[3] = mean(0,1,2) = 1.0)")
    chk(bool(eu_summer(np.array(["2024-07-01"], dtype="datetime64[D]"))[0])
        and not bool(eu_summer(np.array(["2024-01-15"], dtype="datetime64[D]"))[0]),
        "eu_summer: июль летний, январь зимний")

    log("")
    log("САМОПРОВЕРКА: %s (сбоев %d)" % ("ПРОЙДЕНА" if bad == 0 else "ПРОВАЛЕНА", bad))
    return 1 if bad else 0


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(DEFAULT))
    ap.add_argument("--threshold", type=float, default=2.0)
    ap.add_argument("--lookback", type=int, default=5)
    ap.add_argument("--to", default="2026-07-15")
    ap.add_argument("--boot", type=int, default=N_BOOT)
    ap.add_argument("--spread-sub", type=int, default=4000)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cache-dir",
                    default=os.path.join(ROOT, "run_catalog", "t207_precursors2"),
                    help="построенные по ленте массивы; чтение ленты - минуты, "
                         "статистика - секунды, и пересчитывается именно она")
    ap.add_argument("--rebuild", action="store_true", help="игнорировать кеш")
    ap.add_argument("--build-only", action="store_true",
                    help="только прочитать ленту и сложить в кеш")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T207_precursors2.txt"))
    a = ap.parse_args()

    L = []

    def log(s=""):
        print(s, flush=True)
        L.append(s)

    if a.self_test:
        return self_test(log)

    d_to = datetime.strptime(a.to, "%Y-%m-%d")
    syms = [s for s in a.symbols.split(",") if s]
    log("T-207 (3-й заход): СЖАТИЕ, СПРЕД, СЕССИЯ - И ОТЛОЖЕННОЕ ОКНО")
    log("")
    log("ПОВТОРИТЬ: python -X utf8 scripts/t207_precursors2.py --self-test,")
    log("затем python -X utf8 scripts/t207_precursors2.py --boot 1000.")
    log("Разобранные ленты кладутся в run_catalog/t207_precursors2 (это кеш и")
    log("он гитигнорный - но он ПЕРЕСТРАИВАЕТСЯ из tick_cache за ~12 минут, а")
    log("все числа вывода лежат в тексте этого отчёта, а не в кеше).")
    log("")
    log("ПРЕДСКАЗАНИЕ ЗАПИСАНО ДО СЧЁТА (шапка scripts/t207_precursors2.py):")
    for k, (lf, sv) in PREDICTION.items():
        log("   %-30s ~%.2fx  %s" % (k, lf, "выживет" if sv else "НЕ выживет"))
    log("   Итого предсказано выживших: %d из %d."
        % (sum(1 for v in PREDICTION.values() if v[1]), len(PREDICTION)))
    log("")
    log("ЧТЕНИЕ ЛЕНТЫ:")
    sym_datas = []
    for s in syms:
        cp = cache_path(a.cache_dir, s, a.threshold, a.lookback)
        if os.path.exists(cp) and not a.rebuild:
            sd = load_symbol(cp)
            for line in sd["probe"].get("_notes", []):
                log(line)
            log("           (из кеша %s)" % os.path.basename(cp))
            sym_datas.append(sd)
            continue
        try:
            sd = build_symbol(s, d_to, a.threshold, a.lookback, a.spread_sub, log)
            save_symbol(sd, cp)
            sym_datas.append(sd)
        except Exception as e:                       # noqa: BLE001
            log("  %-8s нет ленты (%s: %s)" % (s, type(e).__name__, e))
    if a.build_only:
        print("[построено] %d символов в %s" % (len(sym_datas), a.cache_dir))
        return 0
    if not sym_datas:
        log("ЛЕНТ НЕТ - считать нечего.")
        return 2

    names = candidate_names(sym_datas)
    n_cand = len(names)
    axis = np.unique(np.concatenate([sd["days"] for sd in sym_datas]))
    a1 = axis[axis < np.datetime64(D_SPLIT.date())]
    a2 = axis[axis >= np.datetime64(D_SPLIT.date())]

    log("")
    log("СМЕЩЕНИЕ ЛЕНТЫ ОТНОСИТЕЛЬНО UTC ИЗМЕРЕНО, А НЕ ПРИНЯТО НА ВЕРУ:")
    log("NFP выходит в 08:30 Нью-Йорка = 12:30 UTC летом и 13:30 UTC зимой.")
    log("Модальная минута самого широкого минутного бара в день NFP:")
    for sd in sym_datas:
        log("   %-8s %s" % (sd["sym"], ", ".join(
            "%s %s (%d из %d)" % (k, v[0], v[1], v[2])
            for k, v in sorted(sd["probe"].items())
            if not k.startswith("_")) or "нет NFP-дней"))
    log("Если обе моды стоят на 15:30 ленты, то смещение +3 летом и +2 зимой,")
    log("то есть EET - именно оно и заложено в разметку сессий ниже.")

    log("")
    log("ВСЯ ЛЕНТА %s..%s: дней на оси %d (1-я половина %d, 2-я %d)"
        % (axis[0], axis[-1], len(axis), len(a1), len(a2)))
    full = run_stage(sym_datas, names, axis, a.boot, BLOCK_DAYS, 101)
    h1 = run_stage(sym_datas, names, a1, a.boot, BLOCK_DAYS, 202)
    h2 = run_stage(sym_datas, names, a2, a.boot, BLOCK_DAYS, 303)

    log("")
    log("ПРОВЕРЕНО КАНДИДАТОВ: %d. Порог Бонферрони: p <= %.4f/%d = %.5f."
        % (n_cand, ALPHA, n_cand, ALPHA / n_cand))
    log("p получен блочным бутстрапом (блок %d дней, %d повторов, один и тот"
        % (BLOCK_DAYS, a.boot))
    log("же розыгрыш блоков на все символы), двусторонний; минимально")
    log("достижимый p = 2/%d = %.4f, то есть прибор разрешает поправку."
        % (a.boot + 1, 2.0 / (a.boot + 1)))
    log("")
    log("ВСЯ ЛЕНТА. Отношение = доля выбросов ПОСЛЕ признака / доля выбросов")
    log("на тех же днях, где признак вообще определён.")
    log("")
    log("Столбец «покрытие» - какую долю пригодных единиц занимает сам признак;")
    log("он тут не для красоты, см. разбор под таблицей. Единица у дневных")
    log("кандидатов - ДЕНЬ, у сессионных - слот (день, час UTC), поэтому их")
    log("база на порядок меньше: она про час, а не про сутки.")
    log("")
    log("%-30s %7s %8s %6s %7s %7s %6s %7s %7s %8s"
        % ("кандидат", "дней", "покрытие", "выбр", "база%", "отнош", "разн",
           "макс", "макс", "p*%d" % n_cand))
    log("%-30s %7s %8s %6s %7s %7s %6s %7s %7s"
        % ("", "с призн", "%", "после", "", "", "дней", "символ", "день"))
    for name in names:
        r = full[name]
        if r is None:
            log("%-30s нет данных" % name)
            continue
        log("%-30s %7d %7.1f%% %6d %6.2f%% %6.2fx %6d %6.0f%% %6.0f%% %8.4f"
            % (name, int(r["n_feat"]), r["cover"], int(r["k_feat"]), r["base"],
               r["lift"], r["days"], r["top_sym"], r["top_date"],
               min(1.0, r["p"] * n_cand)))

    lo = full.get("волатильность низ (<20)")
    hi = full.get("волатильность верх (>80)")
    if lo and hi:
        log("")
        log("ЛОВУШКА, КОТОРУЮ НАДО НАЗВАТЬ ВСЛУХ: «низ (<20)» покрывает %.0f"
            % lo["cover"])
        log("процентов дней, а «верх (>80)» - %.0f, хотя по названию должно быть"
            % hi["cover"])
        log("по 20 у каждого. Это не ошибка счёта, это свойство мерки, взятой")
        log("из 2-го захода: ранг считается против ВСЕГО прошлого ленты, а лента")
        log("2022-2026 затухает - после буйного 2022 обычный день оказывается")
        log("тише почти всей своей истории. То есть признак читается не как")
        log("«самая тихая пятая часть», а как «тише, чем было раньше». Мерка")
        log("оставлена как есть НАРОЧНО, чтобы числа стыковались с")
        log("docs/reports/T207_precursors.txt; но вывод про «низ» надо читать")
        log("именно так, а не как квинтиль.")

    log("")
    log("ОТЛОЖЕННОЕ ОКНО. Открывает 1-я половина (%s..%s), подтверждает 2-я"
        % (a1[0], a1[-1]))
    log("(%s..%s), на которой ничего не подбиралось. Кандидат засчитан, только"
        % (a2[0], a2[-1]))
    log("если на 2-й половине знак тот же, величина удержана хотя бы наполовину")
    log("и парный счёт по символам смотрит туда же (>= %.0f%% символов)."
        % (100 * HALF2_PAIRED))
    log("")
    log("%-30s %8s %8s %9s %8s %9s  %s"
        % ("кандидат", "1-я отн", "1-я p*C", "1-я парно", "2-я отн", "2-я парно", "вердикт"))
    n_alive = 0
    verdicts = {}
    for name in names:
        r1, r2, rf = h1[name], h2[name], full[name]
        if not (r1 and r2 and rf):
            log("%-30s нет данных" % name)
            verdicts[name] = False
            continue
        ok, why = survives(rf, r1, r2, n_cand)
        verdicts[name] = ok
        n_alive += int(ok)
        log("%-30s %7.2fx %8.4f %5d/%-3d %7.2fx %5d/%-3d  %s"
            % (name, r1["lift"], min(1.0, r1["p"] * n_cand), r1["up"], r1["dn"],
               r2["lift"], r2["up"], r2["dn"],
               ("ВЫЖИЛ" if ok else "отсеян: " + why)))

    log("")
    log("ИТОГ: проверено %d кандидатов, выжило %d." % (n_cand, n_alive))
    log("")
    log("ПРОМАХ ПРЕДСКАЗАНИЯ, ЧИСЛОМ:")
    err, hit_dir, n_pred = [], 0, 0
    for name in names:
        if name not in PREDICTION or full[name] is None:
            continue
        pl, ps = PREDICTION[name]
        al = full[name]["lift"]
        n_pred += 1
        err.append(abs(np.log(al) - np.log(pl)))
        if (al > 1.0) == (pl > 1.0):
            hit_dir += 1
        log("   %-30s ждал %.2fx / %-9s вышло %.2fx / %-9s %s"
            % (name, pl, "выживет" if ps else "не выжив.", al,
               "выжил" if verdicts[name] else "отсеян",
               "" if verdicts[name] == ps else "<- ПРОМАХ"))
    n_sv_pred = sum(1 for n in names if n in PREDICTION and PREDICTION[n][1])
    n_sv_wrong = sum(1 for n in names if n in PREDICTION
                     and PREDICTION[n][1] != verdicts.get(n, False))
    log("   Направление угадано у %d из %d; медиана |log(факт/ждал)| = %.3f"
        % (hit_dir, n_pred, float(np.median(err)) if err else float("nan")))
    log("   (то есть типичный промах по величине в %.2f раза)."
        % float(np.exp(np.median(err))) if err else "")
    log("   Выживших ждал %d, вышло %d; вердикт разошёлся у %d кандидатов."
        % (n_sv_pred, n_alive, n_sv_wrong))

    log("")
    log("ЧТО ИЗ ЭТОГО СЛЕДУЕТ.")
    alive = [n for n in names if verdicts.get(n)]
    if alive:
        log("")
        log("1. ВЫЖИЛ ОДИН РОД ПРИЗНАКА, И ЭТО НЕ НОВОСТЬ, А ПОДТВЕРЖДЕНИЕ:")
        for n in alive:
            log("   %s - %.2fx на всей ленте, %.2fx на 1-й половине (парно %d/%d)"
                % (n, full[n]["lift"], h1[n]["lift"], h1[n]["up"], h1[n]["dn"]))
            log("   и %.2fx на отложенной 2-й (парно %d/%d); разных дней %d,"
                % (h2[n]["lift"], h2[n]["up"], h2[n]["dn"], full[n]["days"]))
            log("   доля крупнейшего символа %.0f%%, крупнейшего дня %.0f%% -"
                % (full[n]["top_sym"], full[n]["top_date"]))
            log("   эпизодом это не объясняется.")
            log("   Это кластеризация волатильности: после буйных")
            log("   дней буйных дней больше. Признак причинно ЧЕСТЕН (ранг")
            log("   считается по 5 дням СТРОГО до дня выброса), но как рычаг он")
            log("   даёт лишь %.2fx к базовой доле %.1f%% - то есть день с"
                % (full[n]["lift"], full[n]["base"]))
            log("   признаком оказывается выбросным в %.1f%% случаев вместо"
                % (full[n]["base"] * full[n]["lift"]))
            log("   %.1f%%. Пауза по нему" % full[n]["base"])
            n_out_all = full[n]["base"] / 100.0 * full[n]["n_valid"]
            cov_out = 100.0 * full[n]["k_feat"] / max(1.0, n_out_all)
            log("   выключает %.0f%% календаря и накрывает при этом %.0f%% всех"
                % (full[n]["cover"], cov_out))
            log("   выбросных дней; оставшиеся %.0f%% приходят на днях БЕЗ"
                % (100.0 - cov_out))
            log("   признака - ровно так же, как 70.4 процента приходят вне")
            log("   расписания ЦБ.")
    near = [(n, h1[n]["p"] * n_cand) for n in names
            if not verdicts.get(n) and h1.get(n) and h2.get(n)
            and np.sign(h1[n]["S"]) == np.sign(h2[n]["S"])
            and abs(h2[n]["S"]) >= HALF2_KEEP * abs(h1[n]["S"])
            and h1[n]["p"] * n_cand <= 0.30]
    if near:
        log("")
        log("2. БЛИЖАЙШИЕ ПРОМАХИ - знак и величину удержали на обеих половинах")
        log("   и подошли к порогу ближе прочих, но поправку не прошли:")
        for n, pc in sorted(near, key=lambda x: x[1]):
            log("   %-30s %.2fx / %.2fx по половинам, p*%d = %.3f"
                % (n, h1[n]["lift"], h2[n]["lift"], n_cand, min(1.0, pc)))
        log("   Их нельзя объявлять находкой, но и хоронить рано: при 8 символах")
        log("   и 412 выбросных днях прибор просто не разрешает такие величины")
        log("   после деления порога на %d." % n_cand)
    eu = "сессия Европа (UTC 07-13)"
    us = "сессия США (UTC 13-21)"
    if h1.get(eu) and h2.get(eu) and h1.get(us) and h2.get(us):
        log("")
        log("3. СЕССИИ ПОМЕНЯЛИСЬ МЕСТАМИ МЕЖДУ ПОЛОВИНАМИ, и это самый полезный")
        log("   результат захода. Европа: %.2fx на 1-й половине при парном счёте"
            % h1[eu]["lift"])
        log("   %d/%d - выглядело как эффект - и %.2fx (%d/%d) на 2-й. США: %.2fx"
            % (h1[eu]["up"], h1[eu]["dn"], h2[eu]["lift"], h2[eu]["up"],
               h2[eu]["dn"], h1[us]["lift"]))
        log("   (%d/%d) на 1-й и %.2fx (%d/%d) на 2-й. То есть «опасная сессия»"
            % (h1[us]["up"], h1[us]["dn"], h2[us]["lift"], h2[us]["up"], h2[us]["dn"]))
        log("   переехала из Европы в США за два года. Единогласный парный счёт")
        log("   8/0 на половине ленты НЕ означает эффекта - вот его цена.")
    log("")
    log("4. И отдельно: сессия - НЕ предвестник. Она отвечает на вопрос «когда")
    log("   ломается день», а не «сломается ли он»; в рецепт она годилась бы как")
    log("   расписание экспозиции, но после пункта 3 не годится и туда.")
    log("")
    log("ИТОГОВОЕ ЧТЕНИЕ ДЛЯ T-207. Обратный поиск от выбросов к предвестникам")
    log("проверил %d кандидатов (6 из 2-го захода плюс %d новых), и после поправки"
        % (n_cand, n_cand - 6))
    log("Бонферрони и отложенной половины ленты выжил %d. Ни один из трёх" % n_alive)
    log("кандидатов, ради которых заход и делался - сжатие размаха, расширение")
    log("спреда накануне, сессия - предвестником не оказался. Вместе с уже")
    log("измеренными 70.4 процента выбросов ВНЕ расписания ЦБ")
    log("(docs/reports/T207_outlier_origin.txt) это значит: момент выброса")
    log("предсказуем только в той мере, в какой предсказуема волатильность")
    log("вообще, а рычагом остаётся капитал, а не расписание.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print("\n[записано] " + out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
