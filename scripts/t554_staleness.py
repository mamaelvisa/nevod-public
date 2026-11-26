# -*- coding: utf-8 -*-
"""T-554: LEADING SIGNS THAT A SET HAS GONE STALE - the probe of T-190 widened to the 100 fresh configs of every T-547 pair and to every period that exists, from documents already on the disk (no engine run).

QUESTION (operator, 05.10): is there a sign in a quarter of a set's life - orders open less often, the grid shakes more, or it goes quiet and opens two levels at most - that the NEXT quarter pays for?

THE RULE WAS WRITTEN BEFORE THE COUNT (docs/tasks.yaml T-554: accept 1-4 and predict_1005b, 05.10 20:1x).  Seven signs of a quarter, from the cycles and the hourly curves of one config run:
  A cycles opened a week;  B share of cycles with 3 or more levels;  C ceiling of levels reached;  D mean life of the cycles closed in the quarter;
  E share of the cycles active in the quarter that are still OPEN at its end;  F shake: share of hours whose range is above three medians of the pair's hourly range;
  G calm: share of days whose range is below half the pair's median daily range.   (F and G are the market's, the same for every config of a pair.)
Two outcomes of the NEXT quarter, independent: the quarter LOSES (income = cycles closed in it + the change of the floating result across it, below zero) and its FLOOR is DEEP (the lowest hourly floating
sum of the quarter is below the median of that config's quarters).  The threshold of a sign is the MEDIAN of the config's own quarters (never fitted); a quarter equal to the median is left out of the count.
Per pair and per half of the years (the first half against the second and the other way round) the table gives the difference in percentage points of the bad outcome after an above-median quarter against a
below-median one, paired inside the config.  A sign is FOUND only if, in BOTH halves, the sign of the difference agrees on at least 5 pairs, the pooled difference is at least 10 points and the shuffle control
(the outcomes of a config permuted among its own transitions, 1000 times) puts the pooled difference below 5%.  Otherwise 'no sign' and the result is published as a negative.

    python -X utf8 scripts/t554_staleness.py --shape [--pairs USDCAD]     # the mini-run: what is read and how many quarters and transitions come out, NO statistics
    python -X utf8 scripts/t554_staleness.py --audit [--pairs USDCAD]     # the mini-run on ALL documents of the pairs: counts of runs, transitions and known signs, NO statistics
    python -X utf8 scripts/t554_staleness.py --run [--pairs A,B] [--partial]    # the count; writes docs/reports/T554_staleness.txt and .json
    python -X utf8 scripts/t554_staleness.py --self-test

DATA: the cycle lists and hourly floating curves of logs/t485_hist/pool (eras early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01, the 'f_' configs) and of run_catalog/T528_FRESH (our tape, 2022-06-01..2026-07-15).
A (pair, era) joins only when ALL its configs are there (--partial lets an unfinished era in, for a look).  The hourly bars of a pair come from the H1 rates file the T-555 reader uses.
Reading is one thread at a lower priority: the disk belongs to the running campaign.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import io
import json
import math
import os
import pickle
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

POOL_DIR = os.path.join(ROOT, "logs", "t485_hist", "pool")
FRESH_DIR = os.path.join(ROOT, "run_catalog", "T528_FRESH")
CACHE_DIR = os.path.join(ROOT, "logs", "t554")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T554_staleness.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T554_staleness.json")
PAIRS = ("USDCAD", "GBPCHF", "EURCAD", "NZDUSD", "EURUSD", "AUDCAD", "GBPNZD")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
FEATURES = (("A", "cycles opened a week"), ("B", "share of cycles with 3+ levels"), ("C", "ceiling of levels"), ("D", "mean life of closed cycles, h"),
            ("E", "share of active cycles still open at the end"), ("F", "shake: hours above 3 median ranges"), ("G", "calm: days below half the median range"))
OUTCOMES = (("income", "the next quarter LOSES"), ("floor", "the next quarter's floor is DEEP"))
DEEP = 3                        # a deep cycle holds at least this many levels
MIN_GROUP = 20                  # transitions in each group of a half for a pair to count in the sign vote
SIGN_PAIRS = 5                  # the sign must agree on this many pairs in BOTH halves
PP_MIN = 10.0                   # and the pooled difference must be at least this many percentage points in both halves
P_MAX = 0.05                    # and the shuffle control below this
SHUFFLES = 1000
SEED = 1004


# ----------------------------------------------------------------------------------------------------------------
# time: calendar quarters on the server-labelled clock
# ----------------------------------------------------------------------------------------------------------------

def quarter_index(epoch_s) -> np.ndarray:
    """Calendar quarter of epoch seconds as a consecutive integer: quarters since 1970 Q1 (2010 Q3 -> 160 + 2)."""
    mi = np.asarray(epoch_s, dtype="int64").astype("datetime64[s]").astype("datetime64[M]").astype("int64")
    return mi // 3


def quarter_start_s(qi: int) -> int:
    """First second of a quarter (epoch seconds)."""
    return int(np.datetime64(int(qi) * 3, "M").astype("datetime64[s]").astype("int64"))


def quarter_label(qi: int) -> str:
    return "%dQ%d" % (1970 + qi // 4, qi % 4 + 1)


def complete_quarters(window_start_s: float, window_end_s: float) -> list:
    """The quarters that lie wholly inside [window_start, window_end]; a quarter that starts before the window or ends after it is left out."""
    first = int(quarter_index([window_start_s])[0])
    last = int(quarter_index([window_end_s])[0])
    return [q for q in range(first, last + 1) if quarter_start_s(q) >= window_start_s and quarter_start_s(q + 1) <= window_end_s]


def iso_to_s(strings) -> np.ndarray:
    """ISO times (any fraction up to nanoseconds, None for a cycle that never closed) -> epoch seconds as floats, NaN for None."""
    out = np.full(len(strings), np.nan)
    ok = [i for i, s in enumerate(strings) if s]
    if ok:
        a = np.array([strings[i][:29] for i in ok], dtype="datetime64[ns]")
        out[ok] = a.astype("datetime64[s]").astype("int64").astype(float)
    return out


# ----------------------------------------------------------------------------------------------------------------
# documents: the cycles and the hourly floating curve of one config run
# ----------------------------------------------------------------------------------------------------------------

def _nan_array(x) -> np.ndarray:
    return np.array([np.nan if v is None else v for v in x], dtype=float)


def _add_nan(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a + b where a missing side counts as zero, but NaN where BOTH are missing: a closed hour (no ticks) is not a zero floating result."""
    both = np.isnan(a) & np.isnan(b)
    s = np.nan_to_num(a) + np.nan_to_num(b)
    s[both] = np.nan
    return s


def parse_doc(doc: dict, era: str, arm: str) -> dict:
    """A run document of either layout -> {'era', 'arm', 'window': (start_s, end_s), cycle arrays, hourly arrays}.
    The pool layout (`cycles_raw`, `sides`) and the study card of the farm (`payload.cycles`, `payload.hourly_curves`) differ only in where they keep the same rows."""
    pay = doc.get("payload") if isinstance(doc.get("payload"), dict) else doc
    cycles = pay.get("cycles_raw") if pay.get("cycles_raw") is not None else pay.get("cycles")
    curves = pay.get("sides") if pay.get("sides") is not None else pay.get("hourly_curves")
    if cycles is None or curves is None:
        raise ValueError("neither cycles nor hourly curves in the document")
    if pay.get("window"):
        w0, w1 = pay["window"][0], pay["window"][1]
    else:
        w0, w1 = pay["date_from"], pay["date_to"]
    lo, sh = curves["long"], curves["short"]
    h = np.asarray(lo["hour_epoch"], dtype="int64")
    return {"era": era, "arm": arm, "window": (float(iso_to_s([str(w0)[:10] + "T00:00:00"])[0]), float(iso_to_s([str(w1)[:10] + "T00:00:00"])[0])),
            "open_s": iso_to_s([c["open_time"] for c in cycles]), "close_s": iso_to_s([c.get("close_time") if c.get("closed") else None for c in cycles]),
            "levels": np.array([int(c["levels"]) for c in cycles], dtype=int), "profit": np.array([float(c.get("profit") or 0.0) for c in cycles], dtype=float),
            "h": h, "fl_close": _add_nan(_nan_array(lo["floating_close"]), _nan_array(sh["floating_close"])),
            "fl_min": _add_nan(_nan_array(lo["floating_min"]), _nan_array(sh["floating_min"]))}


def read_doc(path: str, era: str, arm: str) -> dict:
    with (gzip.open if path.endswith(".gz") else io.open)(path, "rt", encoding="utf-8") as f:
        return parse_doc(json.load(f), era, arm)


# ----------------------------------------------------------------------------------------------------------------
# the quarter table of one config run
# ----------------------------------------------------------------------------------------------------------------

def _ffill(a: np.ndarray) -> np.ndarray:
    """The last known value carried over the closed hours; 0.0 before the first one."""
    idx = np.where(~np.isnan(a), np.arange(len(a)), -1)
    np.maximum.accumulate(idx, out=idx)
    out = np.where(idx >= 0, a[np.maximum(idx, 0)], 0.0)
    return out


def quarter_rows(d: dict, market: dict | None = None) -> dict:
    """{quarter index: {'A'..'G', 'income', 'floor', 'trades'}} for the complete quarters of the document (see the module doc for the definitions).
    `market` = {quarter index: (F, G)} of the pair, or None (F and G are NaN)."""
    o, c, lev, pr = d["open_s"], d["close_s"], d["levels"], d["profit"]
    h, flc, flm = d["h"], _ffill(d["fl_close"]), d["fl_min"]
    out = {}
    for q in complete_quarters(*d["window"]):
        qs, qe = quarter_start_s(q), quarter_start_s(q + 1)
        opened = (o >= qs) & (o < qe)
        closed = (c >= qs) & (c < qe)
        open_end = (o < qe) & (np.isnan(c) | (c >= qe))
        open_start = (o < qs) & (np.isnan(c) | (c >= qs))
        active = opened.sum() + open_start.sum()
        n_open = int(opened.sum())
        weeks = (qe - qs) / 604800.0
        i0 = int(np.searchsorted(h, qs, side="left"))
        i1 = int(np.searchsorted(h, qe, side="left"))
        fl_start = float(flc[i0 - 1]) if i0 > 0 else 0.0
        fl_end = float(flc[i1 - 1]) if i1 > 0 else 0.0
        mins = flm[i0:i1]
        life = (c[closed] - o[closed]) / 3600.0
        row = {"A": n_open / weeks, "B": float(np.mean(lev[opened] >= DEEP)) if n_open else float("nan"), "C": float(lev[opened].max()) if n_open else float("nan"),
               "D": float(np.mean(life)) if closed.any() else float("nan"), "E": float(open_end.sum() / active) if active else float("nan"),
               "F": float("nan"), "G": float("nan"), "income": float(pr[closed].sum() + (fl_end - fl_start)),
               "floor": float(np.nanmin(mins)) if len(mins) and not np.all(np.isnan(mins)) else float("nan"), "trades": n_open}
        if market is not None and q in market:
            row["F"], row["G"] = market[q]
        out[q] = row
    return out


def market_quarters(bars, quarters) -> dict:
    """{quarter: (F, G)} of one pair from its H1 bars: F = share of hourly bars whose range exceeds 3 medians of the pair's whole history, G = share of full days with a range below half the median daily range."""
    import t555_live_regime as T5
    thr_h = 3.0 * float(np.median(bars.hi - bars.lo))
    q_price, _qr = T5.quiet_thresholds(bars)
    out = {}
    for q in quarters:
        b = bars.cut(quarter_start_s(q) // 3600, quarter_start_s(q + 1) // 3600)
        if len(b) == 0:
            out[q] = (float("nan"), float("nan"))
            continue
        dr, _d0 = T5.day_ranges(b, T5.FULL_DAY_BARS)
        out[q] = (float(np.mean((b.hi - b.lo) > thr_h)), float(np.mean(dr < q_price)) if len(dr) else float("nan"))
    return out


# ----------------------------------------------------------------------------------------------------------------
# transitions and the paired count
# ----------------------------------------------------------------------------------------------------------------

FEATURE_KEYS = tuple(k for k, _ in FEATURES)
OUTCOME_KEYS = tuple(k for k, _ in OUTCOMES)


def transitions(rows: dict, lag: int = 1) -> dict:
    """The transitions Q -> Q+lag of one config run (lag 1 is the rule's; lags 0 and 2 are the context of the report, never the verdict): {'q': [...], 'side': {feature: +1 above the config's own median / -1 below / 0 tie or unknown}, 'bad': {outcome: 0/1}, 'trades': [...]}.
    The median of a sign is taken over the config's own quarters; 'deep floor' means below the median floor of the config."""
    qs = sorted(rows)
    med = {k: float(np.nanmedian([rows[q][k] for q in qs])) if qs and not all(np.isnan(rows[q][k]) for q in qs) else float("nan") for k in FEATURE_KEYS}
    med_floor = float(np.nanmedian([rows[q]["floor"] for q in qs])) if qs and not all(np.isnan(rows[q]["floor"]) for q in qs) else float("nan")
    pairs = [(q, q + lag) for q in qs if q + lag in rows]
    side = {k: np.array([0 if (math.isnan(rows[q][k]) or math.isnan(med[k]) or rows[q][k] == med[k]) else (1 if rows[q][k] > med[k] else -1) for q, _ in pairs], dtype=int) for k in FEATURE_KEYS}
    loss = np.array([1 if rows[n]["income"] < 0 else 0 for _, n in pairs], dtype=int)
    deep = np.array([1 if (not math.isnan(rows[n]["floor"]) and not math.isnan(med_floor) and rows[n]["floor"] < med_floor) else 0 for _, n in pairs], dtype=int)
    known = np.array([0 if (math.isnan(rows[n]["floor"]) or math.isnan(med_floor)) else 1 for _, n in pairs], dtype=int)
    return {"q": [q for q, _ in pairs], "side": side, "bad": {"income": loss, "floor": deep}, "floor_known": known, "trades": np.array([rows[n]["trades"] for _, n in pairs], dtype=int)}


def half_cut(years) -> int:
    """The last calendar year of the FIRST half: the median year of the pair's transitions (the first half is the years up to and including it)."""
    ys = sorted(int(y) for y in years)
    return ys[(len(ys) - 1) // 2] if ys else 0


def count_groups(trans: list, feature: str, outcome: str, mask=None) -> tuple:
    """(n_above, bad_above, n_below, bad_below) over the transitions of a list of config runs; `mask(qs)` picks the transitions (e.g. one half of the years)."""
    na = ba = nb = bb = 0
    for t in trans:
        side, bad = t["side"][feature], t["bad"][outcome]
        ok = np.ones(len(side), dtype=bool) if mask is None else mask(np.array(t["q"]))
        if outcome == "floor":
            ok = ok & (t["floor_known"] == 1)
        a, b = ok & (side == 1), ok & (side == -1)
        na, ba, nb, bb = na + int(a.sum()), ba + int(bad[a].sum()), nb + int(b.sum()), bb + int(bad[b].sum())
    return na, ba, nb, bb


def delta_pp(counts: tuple) -> float:
    """Percentage points: the bad share after an above-median quarter minus after a below-median one; NaN when a group is empty."""
    na, ba, nb, bb = counts
    if na == 0 or nb == 0:
        return float("nan")
    return 100.0 * (ba / na - bb / nb)


def shuffle_p(trans: list, feature: str, outcome: str, shuffles: int = SHUFFLES, seed: int = SEED) -> float:
    """Two-sided p of the pooled difference under the control of the rule (the QUARTERS are shuffled, 1000 times): the Q -> Q+1 link is broken by ONE random permutation of the transitions, applied to the
    outcomes of EVERY config run of a group (a pair and an era: they share the window and the quarters).  The configs of a group live through the same market, so they must keep their dependence on each other,
    and each keeps its own base rate; the sign of a quarter stays where it is, only the outcome moves.  Shuffling the outcomes inside each config on its own would treat 100 configs of one market as 100 witnesses."""
    obs = delta_pp(count_groups(trans, feature, outcome))
    if math.isnan(obs):
        return float("nan")
    rng = np.random.default_rng(seed)
    groups = {}
    for t in trans:
        groups.setdefault((t.get("group"), len(t["q"])), []).append(t)
    n_hi, n_lo, bad_hi, bad_lo = (np.zeros(shuffles) for _ in range(4))
    for (_g, n), ts in groups.items():
        if n < 2:
            continue
        perm = np.argsort(rng.random((shuffles, n)), axis=1)             # one permutation per shuffle, shared by every config of the group
        for t in ts:
            side, bad = t["side"][feature], t["bad"][outcome]
            known = np.ones(n, dtype=int) if outcome == "income" else t["floor_known"]
            hi, lo = (side == 1).astype(int), (side == -1).astype(int)
            pb, pk = bad[perm], known[perm]                              # the outcome and whether it is known travel together
            n_hi += (pk * hi).sum(axis=1)
            n_lo += (pk * lo).sum(axis=1)
            bad_hi += (pb * pk * hi).sum(axis=1)
            bad_lo += (pb * pk * lo).sum(axis=1)
    ok = (n_hi > 0) & (n_lo > 0)
    if not ok.any():
        return float("nan")
    sim = np.full(shuffles, np.nan)
    sim[ok] = 100.0 * (bad_hi[ok] / n_hi[ok] - bad_lo[ok] / n_lo[ok])
    return float(np.mean(np.abs(np.nan_to_num(sim, nan=0.0)) >= abs(obs) - 1e-9)) if abs(obs) > 1e-9 else 1.0


def analyse(by_pair: dict, shuffles: int = SHUFFLES, seed: int = SEED) -> dict:
    """The whole count.  `by_pair` = {pair: [transitions of a config run, ...]}.  -> {(feature, outcome): {...}} with per-pair differences in both halves, the pooled ones, the sign votes, the shuffle p and the verdict."""
    cuts = {p: half_cut([1970 + q // 4 for t in ts for q in t["q"]]) for p, ts in by_pair.items()}
    res = {}
    for f in FEATURE_KEYS:
        for o in OUTCOME_KEYS:
            row = {"pairs": {}, "n_trans": 0, "trades": 0}
            for p, ts in by_pair.items():
                first = lambda qs, c=cuts[p]: (1970 + qs // 4) <= c
                second = lambda qs, c=cuts[p]: (1970 + qs // 4) > c
                cf, cs, call = count_groups(ts, f, o, first), count_groups(ts, f, o, second), count_groups(ts, f, o)
                row["pairs"][p] = {"first": cf, "second": cs, "all": call, "d_first": delta_pp(cf), "d_second": delta_pp(cs), "d_all": delta_pp(call),
                                   "eligible": min(cf[0], cf[2], cs[0], cs[2]) >= MIN_GROUP}
                row["n_trans"] += call[0] + call[2]
                row["trades"] += int(sum(int(t["trades"].sum()) for t in ts))
            row["pooled_first"] = delta_pp(tuple(sum(row["pairs"][p]["first"][i] for p in row["pairs"] if row["pairs"][p]["eligible"]) for i in range(4)))
            row["pooled_second"] = delta_pp(tuple(sum(row["pairs"][p]["second"][i] for p in row["pairs"] if row["pairs"][p]["eligible"]) for i in range(4)))
            row["pooled_all"] = delta_pp(tuple(sum(row["pairs"][p]["all"][i] for p in row["pairs"]) for i in range(4)))
            row["p_shuffle"] = shuffle_p([t for ts in by_pair.values() for t in ts], f, o, shuffles, seed)
            row.update(vote(row))
            res[(f, o)] = row
    return res


def vote(row: dict) -> dict:
    """The decision rule fixed before the count: FOUND only when, in BOTH halves, one sign agrees on >= SIGN_PAIRS eligible pairs, the pooled difference of that sign is >= PP_MIN in both halves and the shuffle p is < P_MAX."""
    el = [p for p, v in row["pairs"].items() if v["eligible"]]
    out = {"eligible": len(el), "verdict": "not enough pairs", "sign": 0}
    if len(el) < SIGN_PAIRS:
        return out
    pos = {h: sum(1 for p in el if row["pairs"][p]["d_" + h] > 0) for h in ("first", "second")}
    neg = {h: sum(1 for p in el if row["pairs"][p]["d_" + h] < 0) for h in ("first", "second")}
    out["pos"], out["neg"] = pos, neg
    for s, cnt in ((1, pos), (-1, neg)):
        if cnt["first"] >= SIGN_PAIRS and cnt["second"] >= SIGN_PAIRS:
            big = s * row["pooled_first"] >= PP_MIN and s * row["pooled_second"] >= PP_MIN
            sig = (not math.isnan(row["p_shuffle"])) and row["p_shuffle"] < P_MAX
            out["sign"] = s
            out["verdict"] = "FOUND" if (big and sig) else "no sign (%s)" % ", ".join(x for x, ok in (("the difference is under %g points in a half" % PP_MIN, not big), ("the shuffle control is not under %g" % P_MAX, not sig)) if ok)
            return out
    out["verdict"] = "no sign (the sign does not agree on %d pairs in both halves)" % SIGN_PAIRS
    return out


# ----------------------------------------------------------------------------------------------------------------
# the data: which documents, which bars
# ----------------------------------------------------------------------------------------------------------------

def pool_paths(pair: str, era: str, pool_dir: str = POOL_DIR) -> list:
    a, b = ERAS[era]
    return sorted(glob.glob(os.path.join(pool_dir, "%s_f_*_%s_%s.json.gz" % (pair, a, b))))


def fresh_paths(pair: str, fresh_dir: str = FRESH_DIR) -> list:
    return sorted(p for p in glob.glob(os.path.join(fresh_dir, pair, "f_*.json*")))


def era_paths(pair: str, era: str, pool_dir: str = POOL_DIR, fresh_dir: str = FRESH_DIR) -> list:
    return fresh_paths(pair, fresh_dir) if era == "ours" else pool_paths(pair, era, pool_dir)


def usable_eras(pair: str, partial: bool = False, pool_dir: str = POOL_DIR, fresh_dir: str = FRESH_DIR, need: int | None = None) -> dict:
    """{era: paths} of the eras that are COMPLETE (as many configs as the pair's early era has); with `partial` every era that has any."""
    got = {e: era_paths(pair, e, pool_dir, fresh_dir) for e in ERAS}
    full = need if need is not None else len(got["early"])
    return {e: ps for e, ps in got.items() if ps and (partial or len(ps) >= full)}


def _doc_key(paths: list, bars_name: str) -> list:
    out = [bars_name or ""]
    for p in paths:
        st = os.stat(p)
        out.append((os.path.basename(p), st.st_size, st.st_mtime_ns))
    return out


def load_rows(pair: str, eras: dict, bars=None, bars_name: str = "", log=print, cache_dir: str | None = CACHE_DIR) -> list:
    """The quarter tables of every config run of a pair over the given eras ({era: paths}): [{'group': (pair, era), 'rows': {quarter: row}}, ...].  A table set of (pair, era) is CACHED in `cache_dir`
    (logs/t554, a pickle) under a key made of the bars file and the name, size and time of every document: an unchanged era is not read again."""
    market = None
    if bars is not None:
        qs = sorted({q for era in eras for q in complete_quarters(float(iso_to_s([ERAS[era][0] + "T00:00:00"])[0]), float(iso_to_s([ERAS[era][1] + "T00:00:00"])[0]))})
        market = market_quarters(bars, qs)
    out = []
    for era, paths in eras.items():
        t0 = time.time()
        key = _doc_key(paths, bars_name)
        cache = None if cache_dir is None else os.path.join(cache_dir, "rows_%s_%s.pkl" % (pair, era))
        hit = None
        if cache is not None and os.path.exists(cache):
            try:
                with open(cache, "rb") as f:
                    got = pickle.load(f)
                if got.get("key") == key:
                    hit = got["rows"]
            except (OSError, pickle.PickleError, EOFError, ValueError, KeyError, AttributeError):
                hit = None
        from_cache = hit is not None
        if hit is None:
            hit = [quarter_rows(read_doc(p, era, os.path.basename(p)), market) for p in paths]
            if cache is not None:
                os.makedirs(cache_dir, exist_ok=True)
                tmp = "%s.%d.tmp" % (cache, os.getpid())
                with open(tmp, "wb") as f:
                    pickle.dump({"key": key, "rows": hit}, f, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, cache)
        log("  %s %s: %d documents (%.0f s)%s" % (pair, era, len(paths), time.time() - t0, " [from the cache]" if from_cache else ""))
        out += [{"group": (pair, era), "rows": r} for r in hit]
    return out


def transitions_of(rows_list: list, lag: int = 1) -> list:
    """The transitions (see `transitions`) of every config run of a `load_rows` list, each carrying its group."""
    out = []
    for r in rows_list:
        t = transitions(r["rows"], lag)
        t["group"] = r["group"]
        out.append(t)
    return out


def diagnostics(rows_by_pair: dict, res: dict, shuffles: int = SHUFFLES, seed: int = SEED) -> dict:
    """CONTEXT for the cells that matter (the FOUND ones and the loss of the next quarter after A, D and E) - never part of the decision rule.  Per cell: the pooled difference at lag 0 (the same quarter: the
    sign's own link to the outcome), lag 1 (the rule's) and lag 2, and the lag-1 difference per era.  A sign that keeps its sign at lags 0, 1 and 2 and in every era reads as the persistence of a regime (a quiet
    quarter is followed by a quiet one) or of a trend, not as a lead.  (A circular-shift control was tried and dropped: with independent shifts per pair and era it calls a pure trend significant.)"""
    cells = [k for k, r in res.items() if r["verdict"] == "FOUND"] + [(f, "income") for f in ("A", "D", "E")]
    all_rows = [r for rl in rows_by_pair.values() for r in rl]
    by_lag = {lag: transitions_of(all_rows, lag) for lag in (0, 1, 2)}
    out = {}
    for f, o in cells:
        lag_d = {lag: delta_pp(count_groups(by_lag[lag], f, o)) for lag in (0, 1, 2)}
        eras = sorted({t["group"][1] for t in by_lag[1]})
        era_d = {e: delta_pp(count_groups([t for t in by_lag[1] if t["group"][1] == e], f, o)) for e in eras}
        out[(f, o)] = {"lag": lag_d, "era": era_d}
    return out


def audit_counts(trans: list) -> dict:
    """What a list of config-run transitions holds, with NO statistics of signs against outcomes: runs, transitions, per era the same, and the share of transitions whose sign is known (side not 0) and whose floor is known."""
    out = {"runs": len(trans), "transitions": int(sum(len(t["q"]) for t in trans)), "by_group": {}, "sign_known": {}, "floor_known": 0.0}
    for t in trans:
        g = out["by_group"].setdefault(str(t.get("group")), {"runs": 0, "transitions": 0})
        g["runs"] += 1
        g["transitions"] += len(t["q"])
    n = max(out["transitions"], 1)
    for k in FEATURE_KEYS:
        out["sign_known"][k] = float(sum(int((t["side"][k] != 0).sum()) for t in trans)) / n
    out["floor_known"] = float(sum(int(t["floor_known"].sum()) for t in trans)) / n
    return out


def audit(pairs: tuple, partial: bool, log=print) -> None:
    """The mini-run on real documents: every document of the pair is read and turned into transitions; the report is COUNTS only (documents, transitions, how many signs are known) - no sign is set against an outcome."""
    import t555_live_regime as T5
    lower_priority()
    for p in pairs:
        eras = usable_eras(p, partial)
        log("%s: eras %s" % (p, ", ".join("%s %d" % (e, len(v)) for e, v in sorted(eras.items())) or "none"))
        if not eras:
            continue
        bars, name = T5.read_history(p)
        t0 = time.time()
        ts = transitions_of(load_rows(p, eras, bars, name, lambda m: None, None))
        a = audit_counts(ts)
        log("  %d config runs, %d transitions, read in %.0f s" % (a["runs"], a["transitions"], time.time() - t0))
        for g, v in sorted(a["by_group"].items()):
            log("    %-22s runs %4d  transitions %6d" % (g, v["runs"], v["transitions"]))
        log("    share of transitions with the sign known: %s; with the floor known: %.2f" % (", ".join("%s %.2f" % (k, v) for k, v in a["sign_known"].items()), a["floor_known"]))


def lower_priority() -> None:
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except (ImportError, AttributeError, OSError, ValueError):
        pass


# ----------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------

def _f(x, spec="%+.1f") -> str:
    return "  n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else spec % x


def render(res: dict, meta: dict, diag: dict | None = None) -> str:
    from provenance import stamp
    prov = stamp(profile="no engine run: the cycle lists and hourly curves of the runs already on the disk (T-547 pool, T528_FRESH); A0 of those runs", units={"pairs": len(meta["pairs"]), "config runs": meta["runs"]},
                 window="calendar quarters of the eras %s" % ", ".join(meta["eras"]), source="logs/t485_hist/pool, run_catalog/T528_FRESH, the H1 rates file of each pair")
    L = ["T-554: LEADING SIGNS OF A STALE SET - the quarter's signs against the NEXT quarter's loss and floor", prov,
         "made %s by scripts/t554_staleness.py --run (read-only; the rule, the thresholds and the prediction were written into docs/tasks.yaml T-554 BEFORE the count)" % meta["stamp"], ""]
    add = L.append
    add("QUESTION. Is there a sign in a quarter of a set's life - orders open less often, the grid shakes, it goes quiet and opens two levels at most - that the next quarter pays for?")
    add("METHOD (paired inside the config run): a sign is split at the MEDIAN of the config's own quarters (a quarter equal to it is left out); the table gives d = the share of BAD next quarters after an above-median quarter minus")
    add("after a below-median one, in percentage points. BAD = the next quarter LOSES (income = cycles closed in it plus the change of the floating result), or its FLOOR is DEEP (lowest hourly floating sum below the config's median).")
    add("Per pair the years are split in two halves; the sign must agree in BOTH. The CONTROL shuffles the QUARTERS (1000 times, one permutation for every config of a pair and era: they share the market), shuffle p = the share of shuffles")
    add("whose pooled difference is as large as the observed one. Pairs counted: %s; eras: %s; config runs: %d." % (", ".join(meta["pairs"]), ", ".join(meta["eras"]), meta["runs"]))
    add("")
    for o, title in OUTCOMES:
        add("%s. OUTCOME: %s" % ("1" if o == "income" else "2", title))
        add("  %-3s %-44s %s  %7s %7s %7s %7s %6s  %s" % ("", "sign of the quarter", " ".join("%-13s" % p for p in meta["pairs"]), "pool 1st", "pool 2nd", "pool all", "shuffle", "trades", "verdict"))
        add("  %-3s %-44s %s  %7s %7s %7s %7s %6s  %s" % ("", "", " ".join("%-13s" % "d 1st / 2nd" for _ in meta["pairs"]), "", "", "", "p", "", ""))
        for f, name in FEATURES:
            r = res[(f, o)]
            cells = []
            for p in meta["pairs"]:
                v = r["pairs"].get(p)
                cells.append("%-13s" % ("-" if v is None else "%s/%s%s" % (_f(v["d_first"], "%+.0f").strip(), _f(v["d_second"], "%+.0f").strip(), "" if v["eligible"] else "*")))
            add("  %-3s %-44s %s  %7s %7s %7s %7s %6d  %s" % (f, name, " ".join(cells), _f(r["pooled_first"]), _f(r["pooled_second"]), _f(r["pooled_all"]), _f(r["p_shuffle"], "%.3f"), r["trades"], r["verdict"]))
        add("  (* = fewer than %d transitions in a group of a half: the pair does not vote; the pool counts only pairs that vote; trades = cycles opened in the quarters counted)" % MIN_GROUP)
        add("")
    add("3. THE PREDICTION (docs/tasks.yaml T-554 predict_1005b), by the numbers")
    for ln in judge_predictions(res):
        add(ln)
    add("")
    if diag:
        add("4. CONTEXT FOR THE CELLS THAT MATTER (the FOUND ones, and the loss after A, D and E) - NOT part of the decision rule")
        add("   d at lag 0 = the sign against the SAME quarter's outcome, lag 1 = the rule's, lag 2 = two quarters on; per era = lag 1 inside one era.  A sign that keeps its sign at lags 0, 1 and 2 and in every era reads as the")
        add("   persistence of a REGIME (a quiet quarter is followed by a quiet one) or of a trend, not as a lead; the quarter shuffle cannot tell a lead from a trend, so this table is how the reader tells.")
        add("   %-18s %8s %8s %8s   %s" % ("cell", "lag 0", "lag 1", "lag 2", "lag 1 per era"))
        for (f, o), v in sorted(diag.items()):
            add("   %-18s %8s %8s %8s   %s" % ("%s -> %s" % (f, "loss" if o == "income" else "deep floor"), _f(v["lag"][0]), _f(v["lag"][1]), _f(v["lag"][2]),
                                              ", ".join("%s %s" % (e, _f(x)) for e, x in sorted(v["era"].items()))))
        add("")
    add("%s. LIMITS OF THE CORPUS" % ("5" if diag else "4"))
    add("   * The configs of a pair are random draws of ONE search space on ONE tape: transitions of different configs in the same quarter are the SAME market; the independent observations are the quarters of a pair, %s." % meta["quarters_text"])
    add("   * Loss quarters are few per config; one pair alone proves nothing, the verdict is the sign vote over pairs in both halves and the shuffle control (which keeps each config's base rate and its quarters).")
    add("   * F and G are the market's: they split the pair's quarters at the median of the pair, every config of the pair carries the same split; they exist only for the quarters that have H1 bars (our tape 2022-2026: the cache holds")
    add("     no hourly bars of the old eras, which are Dukascopy ticks), so their votes rest on %s quarters of the tape a pair at most. DEBT T-554: the hourly ranges of the old eras from the ticks, after the campaign (the disk)." % meta.get("fg_quarters", "16"))
    return "\n".join(L).rstrip("\n") + "\n"


def clean(x):
    """NaN is written as null in the json."""
    return None if isinstance(x, float) and math.isnan(x) else x


def judge_predictions(res: dict) -> list:
    """predict_1005b (a)-(d) by numbers.  (a) E repeats the sign of the T-190 probe (loss after an unclosed quarter) on >= 5 pairs, with +8..+15 points; (b) G and a low A repeat it on 4-5 pairs, up to +10 points, with a shuffle
    control above 5% almost everywhere; (c) F gives the reverse sign or none; (d) the decision rule is met by no sign at all."""
    L = []
    e = res[("E", "income")]
    pos_e = sum(1 for v in e["pairs"].values() if v["eligible"] and v["d_all"] > 0)
    L.append("(a) E (still-open share) -> the next quarter loses: pooled %s points, a positive sign on %d of %d voting pairs, shuffle p %s -> %s" % (
        _f(e["pooled_all"]), pos_e, e["eligible"], _f(e["p_shuffle"], "%.3f"), "HIT" if (pos_e >= 5 and 8.0 <= e["pooled_all"] <= 15.0) else "MISS"))
    g, a = res[("G", "income")], res[("A", "income")]
    pos_g = sum(1 for v in g["pairs"].values() if v["eligible"] and v["d_all"] > 0)
    neg_a = sum(1 for v in a["pairs"].values() if v["eligible"] and v["d_all"] < 0)
    L.append("(b) G (calm) -> loss: pooled %s points, positive on %d of %d pairs; A (low frequency) -> loss: pooled %s points, negative on %d of %d pairs; shuffle p G %s, A %s -> %s" % (
        _f(g["pooled_all"]), pos_g, g["eligible"], _f(a["pooled_all"]), neg_a, a["eligible"], _f(g["p_shuffle"], "%.3f"), _f(a["p_shuffle"], "%.3f"),
        "HIT" if (pos_g in (4, 5) and neg_a in (4, 5) and g["pooled_all"] <= 10.0 and a["pooled_all"] >= -10.0 and (g["p_shuffle"] > 0.05 or a["p_shuffle"] > 0.05)) else "MISS"))
    fr = res[("F", "income")]
    L.append("(c) F (shake) -> loss: pooled %s points (reverse sign or about zero expected), p %s -> %s" % (_f(fr["pooled_all"]), _f(fr["p_shuffle"], "%.3f"), "HIT" if (fr["pooled_all"] <= 3.0) else "MISS"))
    found = [(f, o) for (f, o), r in res.items() if r["verdict"] == "FOUND"]
    L.append("(d) the decision rule is met by %s -> %s" % ("no sign" if not found else ", ".join("%s/%s" % x for x in found), "HIT (none)" if not found else "MISS (at least one)"))
    L.append("(e) CORPUS LIMIT stated in section 4.")
    return L


def machine_summary(res: dict, meta: dict, diag: dict | None = None) -> dict:
    return {"meta": meta, "rule": {"MIN_GROUP": MIN_GROUP, "SIGN_PAIRS": SIGN_PAIRS, "PP_MIN": PP_MIN, "P_MAX": P_MAX, "SHUFFLES": SHUFFLES, "SEED": SEED},
            "context": {"%s/%s" % k: {"lag": {str(l): clean(x) for l, x in v["lag"].items()}, "era": {e: clean(x) for e, x in v["era"].items()}} for k, v in (diag or {}).items()},
            "cells": {"%s/%s" % k: {"verdict": r["verdict"], "pooled_first": clean(r["pooled_first"]), "pooled_second": clean(r["pooled_second"]), "pooled_all": clean(r["pooled_all"]), "p_shuffle": clean(r["p_shuffle"]),
                                    "eligible": r["eligible"], "trades": r["trades"], "pairs": {p: {kk: (clean(vv) if not isinstance(vv, tuple) else list(vv)) for kk, vv in v.items()} for p, v in r["pairs"].items()}}
                      for k, r in res.items()}}


def count_all(rows_by_pair: dict, shuffles: int = SHUFFLES) -> tuple:
    """The count over loaded quarter tables ({pair: [{'group', 'rows'}, ...]}): (the rule's result at lag 1, the context of the cells that matter)."""
    res = analyse({p: transitions_of(rl) for p, rl in rows_by_pair.items()}, shuffles)
    return res, diagnostics(rows_by_pair, res, shuffles)


def default_loader(pair: str, partial: bool, log=print, pool_dir: str = POOL_DIR, fresh_dir: str = FRESH_DIR, history=None, cache_dir: str | None = CACHE_DIR):
    """(the quarter tables of a pair over its usable eras, the eras used) from the documents on the disk, or None when the pair has no usable era.  `history(pair)` -> (H1 bars, file name) is injectable."""
    if history is None:
        import t555_live_regime as T5
        history = T5.read_history
    eras = usable_eras(pair, partial, pool_dir, fresh_dir)
    if not eras:
        return None
    bars, name = history(pair)
    return load_rows(pair, eras, bars, name, log, cache_dir), sorted(eras)


def build_meta(rows_by_pair: dict, used: dict, partial: bool, stamp: str | None = None) -> dict:
    """What the report says about its own inputs: the pairs, the eras, the number of config runs and the quarters with a transition per pair."""
    qtext = ["%s %d" % (p, len({q for t in transitions_of(rl) for q in t["q"]})) for p, rl in rows_by_pair.items()]
    return {"pairs": list(rows_by_pair), "eras": sorted({e for v in used.values() for e in v}), "eras_by_pair": used, "runs": sum(len(rl) for rl in rows_by_pair.values()),
            "stamp": stamp or dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "partial": partial, "quarters_text": "(quarters with a transition: %s)" % ", ".join(qtext)}


def run(pairs: tuple, partial: bool, log=print, loader=None) -> tuple:
    """The count over the pairs: (the rule's result, the context, the meta of the report).  `loader(pair, partial, log)` -> (tables, eras) or None is injectable (the default reads the disk)."""
    lower_priority()
    loader = loader or default_loader
    rows_by_pair, used = {}, {}
    for p in pairs:
        got = loader(p, partial, log)
        if got is None:
            log("%s: no usable era, skipped" % p)
            continue
        rows_by_pair[p], used[p] = got
    res, diag = count_all(rows_by_pair)
    return res, diag, build_meta(rows_by_pair, used, partial)


def shape(pairs: tuple, partial: bool, log=print) -> None:
    """The mini-run: what would be read and what comes out of the first documents - counts and shapes, NO statistics of signs and outcomes."""
    import t555_live_regime as T5
    lower_priority()
    for p in pairs:
        eras = usable_eras(p, partial)
        log("%s: eras %s (documents %s)" % (p, ", ".join(sorted(eras)) or "none", ", ".join("%s %d" % (e, len(v)) for e, v in sorted(eras.items()))))
        if not eras:
            continue
        bars, name = T5.read_history(p)
        era, paths = sorted(eras.items())[0]
        d = read_doc(paths[0], era, os.path.basename(paths[0]))
        qs = complete_quarters(*d["window"])
        market = market_quarters(bars, qs)
        rows = quarter_rows(d, market)
        t = transitions(rows)
        log("  first document %s (%s): %d cycles, %d hours, %d complete quarters (%s .. %s), %d transitions; bars %s: %d" % (
            os.path.basename(paths[0]), era, len(d["open_s"]), len(d["h"]), len(qs), quarter_label(qs[0]), quarter_label(qs[-1]), len(t["q"]), name, len(bars)))
        log("  signs known in the first quarter: %s" % ", ".join("%s %s" % (k, "yes" if not math.isnan(rows[qs[0]][k]) else "NaN") for k in FEATURE_KEYS))


# ----------------------------------------------------------------------------------------------------------------
# self-test
# ----------------------------------------------------------------------------------------------------------------

def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)
    # time
    e = lambda s: float(np.datetime64(s, "s").astype("int64"))
    check(int(quarter_index([e("2010-07-01T00:00:00")])[0]) == 40 * 4 + 2 and int(quarter_index([e("2010-06-30T23:59:59")])[0]) == 40 * 4 + 1, "quarter_index: 2010-07-01 opens Q3, the second before is Q2")
    check(quarter_start_s(40 * 4 + 2) == int(e("2010-07-01T00:00:00")) and quarter_label(40 * 4 + 2) == "2010Q3", "quarter_start_s / quarter_label: 2010 Q3")
    check(complete_quarters(e("2010-05-20T00:00:00"), e("2011-01-10T00:00:00")) == [40 * 4 + 2, 40 * 4 + 3], "complete_quarters: 2010 Q3 and Q4 are whole inside 2010-05-20 .. 2011-01-10, Q2 and 2011 Q1 are not")
    check(complete_quarters(e("2010-07-01T00:00:00"), e("2010-12-31T23:59:59")) == [40 * 4 + 2], "complete_quarters: a quarter that ends after the window end is out")
    check(complete_quarters(e("2010-07-01T00:00:00"), e("2011-01-01T00:00:00")) == [40 * 4 + 2, 40 * 4 + 3], "complete_quarters: a window that ends exactly at the quarter boundary keeps the quarter")
    s = iso_to_s(["2010-07-01T00:00:05.123456789", None, "2010-07-01T00:00:06"])
    check(s[0] == e("2010-07-01T00:00:05") and np.isnan(s[1]) and s[2] == e("2010-07-01T00:00:06"), "iso_to_s: nanoseconds are cut, None is NaN")
    # a hand-made document: two quarters, 2010 Q3 and Q4
    q3, q4 = e("2010-07-01T00:00:00"), e("2010-10-01T00:00:00")
    d = {"era": "t", "arm": "x", "window": (q3, e("2011-01-01T00:00:00")),
         "open_s": np.array([q3 - 7200, q3 + 3600, q3 + 7200, q3 + 20 * 86400, q4 + 3600, q4 + 7200]),
         "close_s": np.array([q3 + 3600, q3 + 3600 + 36000, np.nan, q3 + 20 * 86400 + 72000, q4 + 3600 + 7200, np.nan]),
         "levels": np.array([2, 3, 4, 1, 1, 2]), "profit": np.array([-4.0, 10.0, 0.0, 5.0, 8.0, 0.0])}
    hrs = np.arange(int(q3) // 3600, int(e("2011-01-01T00:00:00")) // 3600)
    fl = np.full(len(hrs), 0.0)
    fl[(hrs * 3600 >= q3) & (hrs * 3600 < q4)] = -50.0
    fl[hrs * 3600 >= q4] = -20.0
    fm = fl - 10.0
    fm[hrs * 3600 == q3 + 5 * 86400] = -300.0
    fl[10] = np.nan
    d.update({"h": hrs * 3600, "fl_close": fl, "fl_min": fm})
    rows = quarter_rows(d)
    r3, r4 = rows[40 * 4 + 2], rows[40 * 4 + 3]
    weeks3 = 92 / 7.0
    check(abs(r3["A"] - 3 / weeks3) < 1e-9 and r3["trades"] == 3, "quarter_rows A: three cycles opened in Q3 over %.3f weeks: %r" % (weeks3, r3["A"]))
    check(abs(r3["B"] - 2 / 3.0) < 1e-9 and r3["C"] == 4.0, "quarter_rows B and C: levels 3 and 4 of the three opened (>= 3), ceiling 4: %r %r" % (r3["B"], r3["C"]))
    check(abs(r3["D"] - np.mean([3.0, 10.0, 20.0])) < 1e-9, "quarter_rows D: life of the cycles closed in Q3 (3 h: it opened 2 h before the quarter, 10 h, 20 h): %r" % r3["D"])
    # E: active = 3 opened + 1 open at the start (the first, opened before Q3 and closed at q3+3600 so it IS open at the start) = 4; still open at the end of Q3 = the third only
    check(abs(r3["E"] - 1 / 4.0) < 1e-9, "quarter_rows E: one of four active cycles is still open at the end: %r" % r3["E"])
    check(abs(r3["income"] - ((-4.0 + 10.0 + 5.0) + (-50.0 - 0.0))) < 1e-9, "quarter_rows income: realized 11 plus the change of the floating result -50 (start 0 -> end -50): %r" % r3["income"])
    check(r3["floor"] == -300.0, "quarter_rows floor: the lowest hourly minimum of the quarter: %r" % r3["floor"])
    check(r4["trades"] == 2 and abs(r4["E"] - 2 / 3.0) < 1e-9 and abs(r4["income"] - (8.0 + (-20.0 - (-50.0)))) < 1e-9, "quarter_rows Q4: two opened, two of three active (one carried over, two opened) still open, income 8 plus 30: %r" % r4)
    check(np.isnan(r4["F"]) and np.isnan(r4["G"]), "quarter_rows: without market bars F and G are NaN")
    # the EDGES of a quarter (Q3 2010 alone): a cycle opened exactly at the start counts, one opened exactly at the end does not; one closed exactly at the start counts as closed in the quarter and as open at its start,
    # one closed exactly at the end is not closed in it and is still open at its end
    qa, qb = int(q3), int(q4)
    de = {"era": "t", "arm": "x", "window": (q3, q4), "open_s": np.array([qa - 10, qa + 100, qb, qa], dtype=float), "close_s": np.array([qa, qb, qb + 50, qa + 200], dtype=float),
          "levels": np.array([5, 2, 7, 3]), "profit": np.array([10.0, 1000.0, 5000.0, 20.0]), "h": np.array([qa, qa + 3600]), "fl_close": np.array([0.0, 0.0]), "fl_min": np.array([-1.0, -2.0])}
    re_ = quarter_rows(de, {40 * 4 + 2: (0.25, 0.5)})[40 * 4 + 2]
    check(re_["trades"] == 2 and re_["C"] == 3.0 and abs(re_["B"] - 0.5) < 1e-9, "quarter_rows edges: opened at the start (levels 3) and inside (levels 2) count, opened exactly at the end (levels 7) does not: %r" % re_)
    check(abs(re_["income"] - 30.0) < 1e-9, "quarter_rows edges: closed exactly at the start (10) and inside (20) count, closed exactly at the end (1000) does not: %r" % re_["income"])
    check(abs(re_["E"] - 1 / 3.0) < 1e-9, "quarter_rows edges: active = 2 opened + 1 open at the start, one still open at the end (it closes exactly at the end): %r" % re_["E"])
    check(re_["F"] == 0.25 and re_["G"] == 0.5 and re_["floor"] == -2.0, "quarter_rows: the market's F and G of the quarter are attached, the floor is the lowest hourly minimum")
    check(_ffill(np.array([np.nan, 1.0, np.nan, np.nan, 2.0])).tolist() == [0.0, 1.0, 1.0, 1.0, 2.0], "_ffill: a closed hour keeps the last known value, zero before the first")
    a_, b_ = np.array([1.0, np.nan, np.nan]), np.array([np.nan, 2.0, np.nan])
    check(_add_nan(a_, b_)[:2].tolist() == [1.0, 2.0] and np.isnan(_add_nan(a_, b_)[2]), "_add_nan: one missing side counts as zero, both missing stay missing")
    # transitions: the median of the config's own quarters, ties left out
    rows_t = {q: {"A": v, "B": 0.5, "C": 2.0, "D": 3.0, "E": 0.2, "F": float("nan"), "G": float("nan"), "income": inc, "floor": fl_, "trades": 5}
              for q, v, inc, fl_ in ((10, 1.0, 5.0, -10.0), (11, 3.0, -2.0, -40.0), (12, 2.0, 0.0, -20.0), (13, 4.0, -1.0, -50.0), (14, 0.5, 3.0, -5.0))}
    t = transitions(rows_t)
    check(t["q"] == [10, 11, 12, 13] and t["side"]["A"].tolist() == [-1, 1, 0, 1], "transitions: A median 2.0 over five quarters; below, above, tie (left out), above: %r" % t["side"]["A"].tolist())
    check(t["bad"]["income"].tolist() == [1, 0, 1, 0] and t["bad"]["floor"].tolist() == [1, 0, 1, 0], "transitions: the next quarter's loss (an income of exactly zero is not one) and deep floor (median floor -20: -40 and -50 are deep): %r %r" % (t["bad"]["income"].tolist(), t["bad"]["floor"].tolist()))
    check(t["side"]["F"].tolist() == [0, 0, 0, 0] and t["side"]["B"].tolist() == [0, 0, 0, 0], "transitions: an unknown sign (NaN) and a constant sign (all ties) are left out")
    # counting and the pooled difference
    mk = lambda side, bad, qs, group=None: {"q": qs, "side": {k: np.array(side) for k in FEATURE_KEYS}, "bad": {"income": np.array(bad), "floor": np.array(bad)}, "floor_known": np.ones(len(bad), dtype=int), "trades": np.ones(len(bad), dtype=int), "group": group}
    tt = [mk([1, 1, -1, -1, 0], [1, 0, 0, 0, 1], [1, 2, 3, 4, 5])]
    check(count_groups(tt, "A", "income") == (2, 1, 2, 0), "count_groups: two above (one bad), two below (none bad), the tie is left out: %r" % (count_groups(tt, "A", "income"),))
    check(delta_pp((2, 1, 2, 0)) == 50.0 and math.isnan(delta_pp((0, 0, 2, 1))), "delta_pp: 50% bad above against 0% below is +50 points, an empty group is NaN")
    half = lambda qs: np.asarray(qs) <= 2
    check(count_groups(tt, "A", "income", half) == (2, 1, 0, 0), "count_groups: the mask picks the first half")
    tt2 = [mk([1, -1], [1, 1], [1, 2])]
    tt2[0]["floor_known"] = np.array([1, 0])
    check(count_groups(tt2, "A", "floor") == (1, 1, 0, 0) and count_groups(tt2, "A", "income") == (1, 1, 1, 1), "count_groups: a transition whose floor is unknown does not count for the floor outcome")
    check(half_cut([2010, 2011, 2012, 2013]) == 2011 and half_cut([2010, 2011, 2012]) == 2011 and half_cut([2010, 2010, 2010]) == 2010 and half_cut([]) == 0, "half_cut: the median year ends the first half")
    # the shuffle control: a planted signal is rare under shuffling, noise is not
    rng = np.random.default_rng(7)

    def synth(strength, n_cfg=60, n_tr=20):
        out = []
        for i in range(n_cfg):
            side = rng.choice([-1, 1], n_tr)
            p = 0.3 + strength * (side == 1)
            bad = (rng.random(n_tr) < p).astype(int)
            out.append(mk(side, bad, list(range(i % 3 * 100, i % 3 * 100 + n_tr)), ("P", i % 3)))
        return out
    sig, noise = synth(0.35), synth(0.0)
    check(shuffle_p(sig, "A", "income", 300) < 0.01 and shuffle_p(noise, "A", "income", 300) > 0.05, "shuffle_p: a planted +35 point signal is below 1%%, noise is above 5%%: %r %r" % (shuffle_p(sig, "A", "income", 300), shuffle_p(noise, "A", "income", 300)))
    check(shuffle_p(sig, "A", "income", 200, seed=3) == shuffle_p(sig, "A", "income", 200, seed=3) and math.isnan(shuffle_p([mk([1, 1], [1, 0], [1, 2])], "A", "income", 50)), "shuffle_p: the seed fixes it, a one-sided sample is NaN")
    # ONE market, many configs: every config sees the SAME good and bad quarters, the sign of a quarter is the same too - 100 configs are one witness.  The quarter shuffle must say 'not significant'
    # for a coincidence of one market (the control of the rule), while a per-config shuffle would call it significant.
    market_bad = (np.random.default_rng(11).random(20) < 0.4).astype(int)
    market_side = np.random.default_rng(12).choice([-1, 1], 20)
    one_market = [mk(market_side.copy(), market_bad.copy(), list(range(20)), ("P", "e")) for _ in range(80)]
    obs_m = delta_pp(count_groups(one_market, "A", "income"))
    check(abs(obs_m) > 5.0 and shuffle_p(one_market, "A", "income", 400) > 0.05, "shuffle_p: 80 configs of ONE market agree by coincidence (difference %.1f points) but are one witness: %r" % (obs_m, shuffle_p(one_market, "A", "income", 400)))
    # a tied group: the outcome of a quarter moves together in every config of the group, and a floor that is unknown moves with it
    tg = [mk([1, 1, -1, -1], [1, 1, 0, 0], [1, 2, 3, 4], ("P", "e")) for _ in range(3)]
    for t_ in tg:
        t_["floor_known"] = np.array([1, 1, 1, 0])
    check(shuffle_p(tg, "A", "floor", 100) >= 0.0 and math.isnan(shuffle_p([mk([1, 1], [1, 0], [1, 2], ("P", "e"))], "A", "income", 20)), "shuffle_p: a floor that is unknown is carried with its outcome; a sample with no below-median group is NaN")
    # exact small cases: two transitions, either kept or swapped: |difference| is always 100 -> p = 1 (two-sided); a difference of exactly zero -> p = 1
    check(shuffle_p([mk([1, -1], [1, 0], [1, 2], ("P", "e"))], "A", "income", 400) == 1.0, "shuffle_p: two transitions, the difference is 100 or -100 whatever the order, the two-sided p is 1")
    check(shuffle_p([mk([1, -1], [1, 1], [1, 2], ("P", "e"))], "A", "income", 50) == 1.0, "shuffle_p: an observed difference of exactly zero has p = 1")
    # two groups with the same signs and the same outcomes: independent permutations (one per group) make the pooled difference steadier than one shared permutation would
    u = np.random.default_rng(5).integers(0, 2, 30)
    sg = np.random.default_rng(6).choice([-1, 1], 30)
    two = [mk(sg.copy(), u.copy(), list(range(30)), ("P", "e1")) for _ in range(5)] + [mk(sg.copy(), u.copy(), list(range(30)), ("P", "e2")) for _ in range(5)]
    one = [mk(sg.copy(), u.copy(), list(range(30)), ("P", "e1")) for _ in range(10)]
    check(delta_pp(count_groups(two, "A", "income")) == delta_pp(count_groups(one, "A", "income")) and shuffle_p(two, "A", "income", 3000) < shuffle_p(one, "A", "income", 3000) - 0.01,
          "shuffle_p: two groups are shuffled independently (p %r), one group of the same size as one witness (p %r)" % (shuffle_p(two, "A", "income", 3000), shuffle_p(one, "A", "income", 3000)))
    # eligibility of a pair: both halves need MIN_GROUP transitions in each group
    def one_pair(n_cfg, n_tr, qstart):
        ts = []
        for i in range(n_cfg):
            side = np.array([1, -1] * (n_tr // 2))
            ts.append(mk(side, np.zeros(n_tr, dtype=int), list(range(qstart, qstart + n_tr)), ("PX", "e")))
        return {"PX": ts}
    only_first = analyse(one_pair(40, 4, 2000 * 4), shuffles=20)[("A", "income")]["pairs"]["PX"]
    check(only_first["eligible"] is False, "analyse: a pair whose transitions all fall in ONE year has an empty second half and does not vote")
    few = analyse(one_pair(1, 24, 2000 * 4), shuffles=20)[("A", "income")]["pairs"]["PX"]
    check(few["eligible"] is False and few["first"][0] + few["first"][2] > 0 and few["second"][0] + few["second"][2] > 0, "analyse: a pair with fewer than MIN_GROUP transitions in a group of a half does not vote")
    many = analyse(one_pair(30, 24, 2000 * 4), shuffles=20)[("A", "income")]["pairs"]["PX"]
    check(many["eligible"] is True, "analyse: 30 configs x 24 quarters give every group of both halves at least MIN_GROUP transitions")
    # the whole count and the decision rule: 7 pairs, the same planted sign in both halves -> FOUND; no sign -> not
    def pairs_of(strength):
        out = {}
        for k in range(7):
            ts = []
            for i in range(30):
                side = rng.choice([-1, 1], 24)
                bad = (rng.random(24) < 0.3 + strength * (side == 1)).astype(int)
                ts.append(mk(side, bad, list(range(2000 * 4, 2000 * 4 + 24)), ("P%d" % k, "e")))
            out["P%d" % k] = ts
        return out
    # years: quarter indexes 8000..8023 are 1970 + 2000 .. : 24 quarters = 6 years, the halves split at the median year
    res_sig = analyse(pairs_of(0.35), shuffles=200)
    res_noise = analyse(pairs_of(0.0), shuffles=200)
    check(res_sig[("A", "income")]["verdict"] == "FOUND" and res_sig[("A", "income")]["sign"] == 1 and res_sig[("A", "income")]["eligible"] == 7, "analyse: a planted sign on all pairs in both halves is FOUND: %r" % res_sig[("A", "income")]["verdict"])
    check(res_noise[("A", "income")]["verdict"].startswith("no sign") and res_noise[("A", "floor")]["verdict"].startswith("no sign"), "analyse: no signal, no sign: %r" % res_noise[("A", "income")]["verdict"])
    row_few = {"pairs": {"P%d" % i: {"eligible": i < 4, "d_first": 20.0, "d_second": 20.0} for i in range(7)}, "pooled_first": 20.0, "pooled_second": 20.0, "p_shuffle": 0.001}
    check(vote(row_few)["verdict"] == "not enough pairs" and vote(row_few)["eligible"] == 4, "vote: fewer than 5 voting pairs cannot find a sign")
    row_mix = {"pairs": {"P%d" % i: {"eligible": True, "d_first": 20.0 if i < 5 else -20.0, "d_second": 20.0 if i < 3 else -20.0} for i in range(7)}, "pooled_first": 20.0, "pooled_second": 20.0, "p_shuffle": 0.001}
    check(vote(row_mix)["verdict"].startswith("no sign (the sign does not agree on 5 pairs in both halves)"), "vote: 5 positive in one half but 3 in the other is no sign: %r" % vote(row_mix)["verdict"])
    row_small = {"pairs": {"P%d" % i: {"eligible": True, "d_first": 6.0, "d_second": 6.0} for i in range(7)}, "pooled_first": 6.0, "pooled_second": 12.0, "p_shuffle": 0.001}
    check("under 10 points" in vote(row_small)["verdict"] and vote(row_small)["verdict"].startswith("no sign"), "vote: an agreeing sign under 10 points in a half is not found: %r" % vote(row_small)["verdict"])
    row_ns = dict(row_small, pooled_first=12.0, p_shuffle=0.2)
    check("shuffle control" in vote(row_ns)["verdict"] and vote(dict(row_ns, p_shuffle=0.01))["verdict"] == "FOUND", "vote: a big agreeing sign with a shuffle p of 0.2 is not found, with 0.01 it is")
    row_neg = {"pairs": {"P%d" % i: {"eligible": True, "d_first": -15.0, "d_second": -15.0} for i in range(7)}, "pooled_first": -15.0, "pooled_second": -15.0, "p_shuffle": 0.001}
    check(vote(row_neg)["verdict"] == "FOUND" and vote(row_neg)["sign"] == -1, "vote: a negative sign is found the same way")
    # the data paths and the documents
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pool, fresh = os.path.join(td, "pool"), os.path.join(td, "fresh")
        os.makedirs(pool)
        os.makedirs(os.path.join(fresh, "P1"))
        for nm in ("P1_f_aaaa_2010-05-20_2014-12-01.json.gz", "P1_f_bbbb_2010-05-20_2014-12-01.json.gz", "P1_c_cccc_2010-05-20_2014-12-01.json.gz", "P1_f_aaaa_2015-01-20_2022-05-01.json.gz", "P1_noop_2010-05-20_2014-12-01.json.gz"):
            open(os.path.join(pool, nm), "wb").close()
        for nm in ("f_1.json", "champion.json", "f_2.json"):
            open(os.path.join(fresh, "P1", nm), "wb").close()
        check([os.path.basename(x) for x in pool_paths("P1", "early", pool)] == ["P1_f_aaaa_2010-05-20_2014-12-01.json.gz", "P1_f_bbbb_2010-05-20_2014-12-01.json.gz"], "pool_paths: the fresh 'f_' configs of the era, not the pool 'c_' ones, not the no-op")
        check([os.path.basename(x) for x in fresh_paths("P1", fresh)] == ["f_1.json", "f_2.json"], "fresh_paths: the 'f_' cards of the pair, not the champion")
        check(sorted(usable_eras("P1", False, pool, fresh)) == ["early", "ours"], "usable_eras: the mid era has 1 of 2 configs and is left out, ours has 2 of 2: %r" % sorted(usable_eras("P1", False, pool, fresh)))
        check(sorted(usable_eras("P1", True, pool, fresh)) == ["early", "mid", "ours"], "usable_eras: --partial lets the unfinished era in")
        check(usable_eras("P9", False, pool, fresh) == {}, "usable_eras: a pair with no documents has no era")
        # both layouts of a document
        base_cycles = [{"direction": 1, "levels": 2, "open_time": "2010-07-02T00:00:00.123000000", "close_time": "2010-07-02T10:00:00.5", "closed": True, "profit": 3.5},
                       {"direction": -1, "levels": 3, "open_time": "2010-07-03T00:00:00", "close_time": None, "closed": False, "profit": -1.0},
                       {"direction": 1, "levels": 1, "open_time": "2010-07-04T00:00:00", "close_time": "2010-07-04T05:00:00", "closed": False, "profit": None}]
        curve = {"hour_epoch": [1277942400, 1277946000], "floating_min": [None, -2.0], "floating_close": [None, -1.0], "margin_close": [0, 0]}
        pool_doc = {"window": ["2010-07-01", "2010-12-31"], "cycles_raw": base_cycles, "sides": {"long": curve, "short": curve}}
        card_doc = {"payload": {"date_from": "2010-07-01T00:00:00", "date_to": "2010-12-31T00:00:00", "cycles": base_cycles, "hourly_curves": {"long": curve, "short": curve}}}
        a, b = parse_doc(pool_doc, "early", "p"), parse_doc(card_doc, "ours", "c")
        check(a["levels"].tolist() == [2, 3, 1] and np.isnan(a["close_s"][1]) and a["close_s"][0] - a["open_s"][0] == 36000 and np.isnan(a["fl_close"][0]) and a["fl_close"][1] == -2.0, "parse_doc (pool layout): cycles, the open cycle has no close, a closed hour is NaN, both sides summed")
        check(np.isnan(a["close_s"][2]) and a["profit"].tolist() == [3.5, -1.0, 0.0], "parse_doc: a cycle whose `closed` flag is false has no close time even if a time is written; the profits come through")
        check(b["levels"].tolist() == a["levels"].tolist() and b["window"] == a["window"] and np.array_equal(b["h"], a["h"]), "parse_doc: the study card of the farm reads as the pool document")
        try:
            parse_doc({"window": ["2010-07-01", "2010-12-31"]}, "early", "p")
            raised = False
        except ValueError:
            raised = True
        check(raised, "parse_doc: a document with no cycles or no curves is refused")
        p_json = os.path.join(td, "doc.json.gz")
        with gzip.open(p_json, "wt", encoding="utf-8") as f_:
            json.dump(pool_doc, f_)
        check(read_doc(p_json, "early", "x")["levels"].tolist() == [2, 3, 1], "read_doc: a gzip document")
    # market features from synthetic H1 bars
    class _B:
        def __init__(self, h, hi, lo):
            self.h, self.hi, self.lo = h, hi, lo
            self.o = lo
            self.c = hi

        def __len__(self):
            return len(self.h)

        def cut(self, a, b):
            i0, i1 = int(np.searchsorted(self.h, a, side="left")), int(np.searchsorted(self.h, b, side="left"))
            return _B(self.h[i0:i1], self.hi[i0:i1], self.lo[i0:i1])
    h0 = int(q3) // 3600
    hh = np.arange(h0, h0 + 24 * 183)                                # Q3 and Q4 of 2010
    rngb = np.random.default_rng(1)
    rg = np.full(len(hh), 1.0)
    shaky = (hh >= (int(q3) // 3600 + 24 * 92)) & (hh < (int(q3) // 3600 + 24 * 92 + 24 * 10))      # ten days of Q4 with a range of 5
    rg[shaky] = 5.0
    rg[(hh - h0) % 24 == 5] = 2.0                                                                   # one hour of every day with a range of 2: above ONE median, not above three
    rg[shaky & ((hh - h0) % 24 == 5)] = 5.0
    bars = _B(hh, 100.0 + rg, np.full(len(hh), 100.0))
    mq = market_quarters(bars, [40 * 4 + 2, 40 * 4 + 3])
    check(mq[40 * 4 + 2][0] == 0.0 and abs(mq[40 * 4 + 3][0] - 240 / (24 * 91.0)) < 0.02, "market_quarters F: no hour above 3 medians in Q3, ten shaky days of Q4: %r" % (mq,))
    check(mq[40 * 4 + 2][1] == 0.0, "market_quarters G: the median day range is the typical one, no day is below half of it: %r" % (mq[40 * 4 + 2],))
    check(np.isnan(market_quarters(bars, [40 * 4 + 6])[40 * 4 + 6][0]), "market_quarters: a quarter with no bars is NaN")
    # LAGS: the same quarter (0), the rule's next quarter (1) and two on (2).  An alternating series: a high sign at odd quarters, a loss at even ones -> the difference is -100, +100, -100 at the three lags
    def alt_rows(loss_at_even=True, n=14, q0=100):
        out = {}
        for q in range(q0, q0 + n):
            even = q % 2 == 0
            out[q] = {"A": 2.0 if q % 2 == 1 else 1.0, "B": float("nan"), "C": float("nan"), "D": float("nan"), "E": float("nan"), "F": float("nan"), "G": float("nan"),
                      "income": (-1.0 if even == loss_at_even else 1.0), "floor": -5.0, "trades": 1}
        return out
    rl_early = [{"group": ("P", "early"), "rows": alt_rows(True)} for _ in range(3)]
    for lag, want in ((0, -100.0), (1, 100.0), (2, -100.0)):
        tl = transitions_of(rl_early, lag)
        check(delta_pp(count_groups(tl, "A", "income")) == want and tl[0]["group"] == ("P", "early"), "transitions lag %d: the difference of the alternating series is %+.0f points: %r" % (lag, want, delta_pp(count_groups(tl, "A", "income"))))
    check(len(transitions(alt_rows(), 0)["q"]) == 14 and len(transitions(alt_rows(), 1)["q"]) == 13 and len(transitions(alt_rows(), 2)["q"]) == 12 and len(transitions(alt_rows())["q"]) == 13, "transitions: 14 quarters give 14, 13 and 12 transitions at lags 0, 1, 2; the default lag is 1")
    verd = {(f, o): {"verdict": "no sign (x)"} for f in FEATURE_KEYS for o in OUTCOME_KEYS}
    verd[("A", "floor")]["verdict"] = "FOUND"
    dg = diagnostics({"P": rl_early}, verd, shuffles=100)
    check(sorted(dg) == [("A", "floor"), ("A", "income"), ("D", "income"), ("E", "income")], "diagnostics: the FOUND cell and the loss after A, D and E: %r" % sorted(dg))
    check(dg[("A", "income")]["lag"] == {0: -100.0, 1: 100.0, 2: -100.0} and dg[("A", "income")]["era"] == {"early": 100.0} and "p_shift" not in dg[("A", "income")], "diagnostics: the lag profile -100/+100/-100 and the era split: %r" % (dg[("A", "income")],))
    check(math.isnan(dg[("D", "income")]["lag"][1]), "diagnostics: a sign that is unknown everywhere has no difference")
    rl_two = rl_early + [{"group": ("P", "ours"), "rows": alt_rows(False)} for _ in range(3)]
    dg2 = diagnostics({"P": rl_two}, verd, shuffles=100)
    check(dg2[("A", "income")]["era"] == {"early": 100.0, "ours": -100.0}, "diagnostics: two eras with the opposite pattern are told apart: %r" % (dg2[("A", "income")]["era"],))
    # the quarter shuffle cannot tell a LEAD from a TREND (a sign that steps up half way and a loss that steps down look significant): that is why the report carries the lag and era table beside it
    rng_t = np.random.default_rng(3)
    trend = [mk(np.where(np.arange(24) < 12, -1, 1), (rng_t.random(24) < np.where(np.arange(24) < 12, 0.8, 0.2)).astype(int), list(range(24)), ("P", "e")) for _ in range(40)]
    check(delta_pp(count_groups(trend, "A", "income")) < -40.0 and shuffle_p(trend, "A", "income", 400) < 0.01, "shuffle_p: a pure trend is significant under the quarter shuffle (the reason for the lag table)")
    # load_rows: the cache is used while the documents stay as they were, and is rebuilt when one changes
    import tempfile
    with tempfile.TemporaryDirectory() as td_c:
        cyc = [{"direction": 1, "levels": 2, "open_time": "2010-07-02T00:00:00", "close_time": "2010-07-02T10:00:00", "closed": True, "profit": 3.0}]
        crv = {"hour_epoch": [1277942400, 1277946000], "floating_min": [-1.0, -2.0], "floating_close": [0.0, -1.0], "margin_close": [0, 0]}
        paths = []
        for nm in ("a", "b"):
            pth = os.path.join(td_c, "P_f_%s_2010-05-20_2014-12-01.json.gz" % nm)
            with gzip.open(pth, "wt", encoding="utf-8") as f_:
                json.dump({"window": ["2010-07-01", "2011-01-01"], "cycles_raw": cyc, "sides": {"long": crv, "short": crv}}, f_)
            paths.append(pth)
        reads, g_ = [], globals()
        real_read = g_["read_doc"]
        g_["read_doc"] = lambda *a, **k: (reads.append(a[0]) or real_read(*a, **k))
        try:
            logs_c = []
            r1 = load_rows("P", {"early": paths}, None, "bars1", logs_c.append, os.path.join(td_c, "cache"))
            n1 = len(reads)
            r2 = load_rows("P", {"early": paths}, None, "bars1", logs_c.append, os.path.join(td_c, "cache"))
            n2 = len(reads)
            with gzip.open(paths[0], "wt", encoding="utf-8") as f_:
                json.dump({"window": ["2010-07-01", "2011-01-01"], "cycles_raw": cyc * 2, "sides": {"long": crv, "short": crv}}, f_)
            r3 = load_rows("P", {"early": paths}, None, "bars1", logs_c.append, os.path.join(td_c, "cache"))
            n3 = len(reads)
            r4 = load_rows("P", {"early": paths}, None, "bars2", logs_c.append, os.path.join(td_c, "cache"))
            n4 = len(reads)
            r5 = load_rows("P", {"early": paths}, None, "bars2", logs_c.append, None)
            n5 = len(reads)
        finally:
            g_["read_doc"] = real_read
        check(n1 == 2 and n2 == 2 and n3 == 4 and n4 == 6 and n5 == 8, "load_rows: read, cached, a changed document re-read, another bars file re-read, no cache dir always reads: %r" % [n1, n2, n3, n4, n5])
        same = lambda a, b: json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)          # NaN != NaN, so tables are compared as text
        check(len(r1) == 2 and r1[0]["group"] == ("P", "early") and sorted(r1[0]["rows"]) == [40 * 4 + 2, 40 * 4 + 3] and r1[0]["rows"][40 * 4 + 2]["trades"] == 1 and same(r2, r1), "load_rows: one entry per document with the group and the two complete quarters; the cache gives the same tables")
        check(r3[0]["rows"][40 * 4 + 2]["trades"] == 2 and same(r3[1], r1[1]), "load_rows: the changed document has its new table, the other is unchanged")
        check(any("[from the cache]" in x for x in logs_c) and any("[from the cache]" not in x for x in logs_c), "load_rows: the log says when a set came from the cache")
        check(sorted(os.listdir(os.path.join(td_c, "cache"))) == ["rows_P_early.pkl"], "load_rows: one pickle per pair and era, no temporary file is left")
    check(clean(float("nan")) is None and clean(1.5) == 1.5 and clean(3) == 3, "clean: NaN is None, numbers stay")
    res_all, diag_all = count_all({"P": rl_early}, shuffles=50)
    check(res_all[("A", "income")]["pairs"]["P"]["d_all"] == 100.0 and sorted(diag_all) == [("A", "income"), ("D", "income"), ("E", "income")], "count_all: the rule counts at lag 1 (+100 for the alternating series), the context lists the loss after A, D, E: %r %r" % (res_all[("A", "income")]["pairs"]["P"]["d_all"], sorted(diag_all)))
    # the number of shuffles reaches the control: a p of 50 shuffles is a multiple of 1/50 (a noisy sample gives a p in the middle)
    rgn = np.random.default_rng(21)
    rows_noise = [{"group": ("P", "early"), "rows": {q: {"A": float(rgn.random()), "B": float("nan"), "C": float("nan"), "D": float("nan"), "E": float("nan"), "F": float("nan"), "G": float("nan"),
                                                        "income": float(rgn.normal()), "floor": float(rgn.normal()), "trades": 1} for q in range(100, 114)}} for _ in range(20)]
    p_noise = count_all({"P": rows_noise}, shuffles=50)[0][("A", "income")]["p_shuffle"]
    check(0.0 < p_noise < 1.0 and abs(p_noise * 50 - round(p_noise * 50)) < 1e-9, "count_all: the shuffles argument reaches the control (p %r is a multiple of 1/50)" % p_noise)
    # run and build_meta with an injected loader (the default reads the disk)
    bm = build_meta({"P": rl_early, "Q": rl_early[:1]}, {"Q": ["ours", "early"], "P": ["early"]}, True, "stamp")
    check(bm["pairs"] == ["P", "Q"] and bm["eras"] == ["early", "ours"] and bm["runs"] == 4 and bm["partial"] is True and bm["stamp"] == "stamp" and bm["quarters_text"] == "(quarters with a transition: P 13, Q 13)"
          and bm["eras_by_pair"] == {"P": ["early"], "Q": ["ours", "early"]}, "build_meta: the pairs (in the order of the tables), the eras, the runs and the quarters of each pair: %r" % (bm,))
    seen_l = []

    def fake_loader(pair, partial, log):
        seen_l.append((pair, partial))
        return None if pair == "ZZ" else (rl_early, ["early"])
    logs_r = []
    res_r, diag_r, meta_r = run(("P", "ZZ", "Q"), True, logs_r.append, fake_loader)
    check(seen_l == [("P", True), ("ZZ", True), ("Q", True)] and meta_r["pairs"] == ["P", "Q"] and meta_r["partial"] is True and meta_r["runs"] == 6 and any("ZZ: no usable era, skipped" in x for x in logs_r) and res_r[("A", "income")]["pairs"]["P"]["d_all"] == 100.0 and sorted(diag_r) == [("A", "income"), ("D", "income"), ("E", "income")],
          "run: every pair is asked, a pair with no usable era is skipped and said so, the count and the meta come from the loaded tables: %r %r" % (seen_l, meta_r["pairs"]))
    # the default loader on a tiny disk: the pool eras and our tape's cards, the history reader injected
    with tempfile.TemporaryDirectory() as td_l:
        pool_l, fresh_l = os.path.join(td_l, "pool"), os.path.join(td_l, "fresh")
        os.makedirs(pool_l)
        os.makedirs(os.path.join(fresh_l, "P"))
        for nm in ("a", "b"):
            with gzip.open(os.path.join(pool_l, "P_f_%s_2010-05-20_2014-12-01.json.gz" % nm), "wt", encoding="utf-8") as f_:
                json.dump({"window": ["2010-07-01", "2011-01-01"], "cycles_raw": cyc, "sides": {"long": crv, "short": crv}}, f_)
            with io.open(os.path.join(fresh_l, "P", "f_%s.json" % nm), "w", encoding="utf-8") as f_:
                json.dump({"payload": {"date_from": "2022-07-01T00:00:00", "date_to": "2023-01-01T00:00:00", "cycles": cyc, "hourly_curves": {"long": crv, "short": crv}}}, f_)
        asked_h = []
        got_l = default_loader("P", False, lambda m: None, pool_l, fresh_l, lambda p: (asked_h.append(p) or (None, "bars")), None)
        check(got_l is not None and got_l[1] == ["early", "ours"] and len(got_l[0]) == 4 and sorted({r["group"] for r in got_l[0]}) == [("P", "early"), ("P", "ours")] and asked_h == ["P"],
              "default_loader: the usable eras of the pair, one table per document, the history asked once for the pair: %r" % (None if got_l is None else got_l[1],))
        check(default_loader("ZZ", False, lambda m: None, pool_l, fresh_l, lambda p: (None, "bars"), None) is None, "default_loader: a pair with no usable era is None")
    # the cache key: a document that changes ONLY in size (its time put back) or ONLY in time (same size) is read again
    with tempfile.TemporaryDirectory() as td_k:
        def put_doc(path, n_cycles, pad=""):
            with io.open(path, "w", encoding="utf-8") as f_:
                json.dump({"window": ["2010-07-01", "2011-01-01"], "cycles_raw": cyc * n_cycles, "sides": {"long": crv, "short": crv}, "pad": pad}, f_)
        pk = os.path.join(td_k, "P_f_k_2010-05-20_2014-12-01.json")
        put_doc(pk, 1, "x")
        reads_k, g2 = [], globals()
        real_read2 = g2["read_doc"]
        g2["read_doc"] = lambda *a, **k: (reads_k.append(a[0]) or real_read2(*a, **k))
        try:
            load_rows("P", {"early": [pk]}, None, "b", lambda m: None, os.path.join(td_k, "cache"))
            m0 = os.stat(pk).st_mtime_ns
            put_doc(pk, 1, "y")                                              # same size, another time
            os.utime(pk, ns=(m0 + 5 * 10 ** 9, m0 + 5 * 10 ** 9))
            load_rows("P", {"early": [pk]}, None, "b", lambda m: None, os.path.join(td_k, "cache"))
            n_time = len(reads_k)
            put_doc(pk, 1, "yyyyyyyy")                                       # another size, the time put back
            os.utime(pk, ns=(m0 + 5 * 10 ** 9, m0 + 5 * 10 ** 9))
            load_rows("P", {"early": [pk]}, None, "b", lambda m: None, os.path.join(td_k, "cache"))
            n_size = len(reads_k)
        finally:
            g2["read_doc"] = real_read2
        check(n_time == 2 and n_size == 3, "load_rows: a document that changed only in time, or only in size, is read again: %r" % [n_time, n_size])
    # the audit counts
    ta = [mk([1, -1, 0], [1, 0, 1], [1, 2, 3], ("P", "early")), mk([1, 1, -1], [0, 0, 1], [1, 2, 3], ("P", "early")), mk([-1], [1], [1], ("P", "ours"))]
    ta[1]["floor_known"] = np.array([1, 0, 1])
    au = audit_counts(ta)
    check(au["runs"] == 3 and au["transitions"] == 7 and au["by_group"] == {"('P', 'early')": {"runs": 2, "transitions": 6}, "('P', 'ours')": {"runs": 1, "transitions": 1}}, "audit_counts: runs and transitions in all and per group: %r" % (au,))
    check(abs(au["sign_known"]["A"] - 6 / 7.0) < 1e-9 and abs(au["floor_known"] - 6 / 7.0) < 1e-9, "audit_counts: the share of transitions with a known sign (one tie) and a known floor (one unknown): %r %r" % (au["sign_known"]["A"], au["floor_known"]))
    check(audit_counts([])["transitions"] == 0 and audit_counts([])["sign_known"]["A"] == 0.0, "audit_counts: an empty list is nothing, not a crash")
    # the report
    meta = {"pairs": list(res_sig and ["P0", "P1", "P2", "P3", "P4", "P5", "P6"]), "eras": ["early"], "runs": 210, "stamp": "06.10.2026 00:00", "quarters_text": "(quarters with a transition: P0 23)"}
    diag_fake = {("A", "income"): {"lag": {0: -100.0, 1: 100.0, 2: float("nan")}, "era": {"early": 100.0, "ours": -100.0}}}
    txt_d = render(res_sig, meta, diag_fake)
    import re as _re
    check(_re.search(r"A -> loss\s+-100\.0\s+\+100\.0\s+n/a\s+early \+100\.0, ours -100\.0", txt_d) is not None, "render: the columns of the context table are lag 0, lag 1, lag 2 (NaN as n/a), then the eras")
    check("4. CONTEXT FOR THE CELLS THAT MATTER" in txt_d and "5. LIMITS OF THE CORPUS" in txt_d and "A -> loss" in txt_d and "early +100.0, ours -100.0" in txt_d and "persistence of a REGIME" in txt_d,
          "render: the context section with the lags and the eras, the limits renumbered")
    check("4. LIMITS OF THE CORPUS" in render(res_sig, meta) and "CONTEXT" not in render(res_sig, meta), "render: without a context the limits stay section 4")
    ms_d = machine_summary(res_sig, meta, diag_fake)
    check(ms_d["context"]["A/income"]["lag"] == {"0": -100.0, "1": 100.0, "2": None} and ms_d["context"]["A/income"]["era"] == {"early": 100.0, "ours": -100.0} and "NaN" not in json.dumps(ms_d), "machine_summary: the context is in the json, a NaN lag is null")
    txt = render(res_sig, meta)
    check("(a) E (still-open share) -> the next quarter loses" in txt and "FOUND" in txt and "4. LIMITS OF THE CORPUS" in txt and "1. OUTCOME: the next quarter LOSES" in txt and "2. OUTCOME: the next quarter's floor is DEEP" in txt, "render: the outcomes, the verdicts, the prediction and the limits")
    check("корзин" not in txt.lower() and not any(g in txt for g in [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]) and txt.endswith("\n"), "render: ASCII math, no 'basket'")
    ms = machine_summary(res_sig, meta)
    json.dumps(ms)
    check(ms["cells"]["A/income"]["verdict"] == "FOUND" and ms["rule"]["SEED"] == 1004 and "NaN" not in json.dumps(ms), "machine_summary: json-able, NaN written as null")
    res_nan = dict(res_sig)
    res_nan[("A", "income")] = dict(res_sig[("A", "income")], pooled_first=float("nan"))
    ms_nan = machine_summary(res_nan, meta)
    check(ms_nan["cells"]["A/income"]["pooled_first"] is None and "NaN" not in json.dumps(ms_nan), "machine_summary: a NaN cell is null in the json")
    check("  A   cycles opened a week" in txt and "  E   share of active cycles still open at the end" in txt, "render: every row starts with its sign's letter")
    # the judging of the prediction by numbers
    js = judge_predictions(res_noise)
    check(len(js) == 5 and js[3].startswith("(d) the decision rule is met by no sign") and "HIT (none)" in js[3], "judge_predictions: no sign found, item (d) hits")
    js2 = judge_predictions(res_sig)
    check("MISS (at least one)" in js2[3], "judge_predictions: a found sign, item (d) misses")

    def fake(e_pool, e_pos, g_pool, g_pos, a_pool, a_neg, f_pool, g_p=0.2, a_p=0.2):
        mkrow = lambda pool, pos, neg, p: {"pairs": {"P%d" % i: {"eligible": True, "d_all": (5.0 if i < pos else (-5.0 if i < pos + neg else 0.0))} for i in range(7)}, "eligible": 7, "pooled_all": pool, "p_shuffle": p, "verdict": "no sign (x)"}
        return {("E", "income"): mkrow(e_pool, e_pos, 0, 0.1), ("G", "income"): mkrow(g_pool, g_pos, 0, g_p), ("A", "income"): mkrow(a_pool, 0, a_neg, a_p), ("F", "income"): mkrow(f_pool, 0, 0, 0.5)}
    ok = judge_predictions(fake(10.0, 5, 6.0, 4, -6.0, 4, 1.0))
    check(ok[0].endswith("HIT") and ok[1].endswith("HIT") and ok[2].endswith("HIT"), "judge_predictions: E +10 on 5 pairs, G +6 on 4 pairs, A -6 on 4 pairs with p above 5 percent, F +1 -> (a), (b), (c) hit: %r" % ok[:3])
    check(judge_predictions(fake(20.0, 5, 6.0, 4, -6.0, 4, 1.0))[0].endswith("MISS") and judge_predictions(fake(5.0, 5, 6.0, 4, -6.0, 4, 1.0))[0].endswith("MISS"), "judge_predictions (a): outside the +8..+15 band on either side is a miss")
    check(judge_predictions(fake(10.0, 4, 6.0, 4, -6.0, 4, 1.0))[0].endswith("MISS"), "judge_predictions (a): a positive sign on only 4 pairs is a miss")
    check(judge_predictions(fake(10.0, 5, 6.0, 3, -6.0, 4, 1.0))[1].endswith("MISS") and judge_predictions(fake(10.0, 5, 12.0, 4, -6.0, 4, 1.0))[1].endswith("MISS")
          and judge_predictions(fake(10.0, 5, 6.0, 4, -12.0, 4, 1.0))[1].endswith("MISS") and judge_predictions(fake(10.0, 5, 6.0, 4, -6.0, 4, 1.0, g_p=0.01, a_p=0.01))[1].endswith("MISS"), "judge_predictions (b): too few pairs, too big a difference, or a shuffle control below 5% everywhere is a miss")
    check(judge_predictions(fake(10.0, 5, 6.0, 4, -6.0, 4, 8.0))[2].endswith("MISS"), "judge_predictions (c): a clearly positive shake sign is a miss")
    with io.open(os.path.abspath(__file__), encoding="utf-8") as f_:
        src = f_.read()
    check(not [c for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1) if chr(c) in src], "non-ASCII math glyphs in the source")
    if bad:
        print("t554_staleness self-test: FAILED")
        for m in bad:
            print("  - %s" % m)
        return 1
    print("t554_staleness self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--shape", action="store_true", help="the mini-run: counts and shapes of the first documents, NO statistics")
    ap.add_argument("--audit", action="store_true", help="the mini-run on all documents of the pairs: COUNTS only (documents, transitions, signs known), no statistics")
    ap.add_argument("--run", action="store_true", help="the count; writes docs/reports/T554_staleness.txt and .json")
    ap.add_argument("--pairs", default=",".join(PAIRS))
    ap.add_argument("--partial", action="store_true", help="let an unfinished era in (for a look; the verdict needs complete eras)")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    pairs = tuple(p for p in a.pairs.split(",") if p)
    if a.shape:
        shape(pairs, a.partial)
        return 0
    if a.audit:
        audit(pairs, a.partial)
        return 0
    if a.run:
        res, diag, meta = run(pairs, a.partial)
        txt = render(res, meta, diag)
        if a.no_write:
            print(txt)
        else:
            with io.open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
                json.dump(machine_summary(res, meta, diag), f, ensure_ascii=False, indent=1)
                f.write("\n")
            print("written: %s, %s" % (os.path.relpath(OUT_TXT, ROOT), os.path.relpath(OUT_JSON, ROOT)))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
