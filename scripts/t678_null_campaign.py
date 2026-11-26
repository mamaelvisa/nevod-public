# -*- coding: utf-8 -*-
"""T-678: THE NULL CAMPAIGN - the same campaign machinery on a no-edge tape.

WHY. Every campaign selects the top of hundreds-to-thousands of trials, and the
expected value of that maximum under no edge is never calibrated. This driver
builds null worlds for EURUSD over the full-recipe window (5 months of 2025) and
runs the PRODUCTION campaign (python -m python_bridge.optimize_supervisor_config_fast)
on each world with the same bands, sampler and objective. The output is the null
distribution of the campaign maximum income_per_floor (q50/q90/q95) - the bar a
champion must clear to be called 'above the null'.

ARMS. A: a minute random walk with NO drift, sigma = the era's realized daily vol.
B: 7-day blocks of REAL EURUSD ticks drawn with replacement, re-laid on a
fictitious weekday calendar (every (bid, ask) pair is a real quote). Both are
written as ordinary cache entries by the ONE implementation (scripts/tape_transforms.py
+ the block_bootstrap.py pattern): ticks only inside the judged window + grace,
M1/H1 bars covering a 19-day lead-in (>= 400 H1 bars for the ADX/vol schedule),
spec copy and pip size into the main tick_cache.

    python -X utf8 scripts/t678_null_campaign.py --mini    # 2 worlds, 25 trials each, local 2 workers
    python -X utf8 scripts/t678_null_campaign.py --full    # 10+10 worlds, 500 trials each, local 4 workers (detach!)
    python -X utf8 scripts/t678_null_campaign.py --self-test

KNOWN DISTORTIONS (documented, not fought): swaps follow the fictitious
calendar of a re-laid tape; ARM A has one tick per minute (no microstructure);
ARM B destroys the trend of the source window (blocks are exchangeable by
construction) - its null is a LOWER bound for a trending regime. The window is
Monday-aligned 2025-01-02..2025-06-02 shifted by one day from the recipe window
(the WeekdayTimeline anchor rule).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tape_transforms as TT                  # noqa: E402
from block_bootstrap import h1_from_m1        # noqa: E402
from python_bridge import tick_cache          # noqa: E402

CACHE = os.path.join(ROOT, "tick_cache")
BASE_SYMBOL = "EURUSD"
# The null worlds are written under the REAL symbol EURUSD in an EMPTY window of
# the repo cache (2020-H1: the real coverage starts 2022-06, so no collision).
# The production campaign must stay byte-for-byte the production entry, and that
# entry asks the MT5 terminal for the representative price of the CAMPAIGN
# SYMBOL - only a real symbol exists in the terminal. The worlds overwrite one
# another (the cache key is (symbol, from, to)-deterministic); the campaign runs
# sequentially per world.
ANCHOR = dt.datetime(2019, 12, 13, 0, 0)     # Friday, the timeline anchor
LEAD_IN_DAYS = 19
WINDOW_FROM = dt.datetime(2020, 1, 1, 0, 0)  # anchor + 19 days
WINDOW_TO = dt.datetime(2020, 6, 1, 0, 0)
GRACE_DAYS = 21
FETCH_TO = WINDOW_TO + dt.timedelta(days=GRACE_DAYS)
# The block-bootstrap source: real EURUSD ticks we HAVE in the cache, re-dated
# onto the 2020 calendar by the timeline (the distortion is named in the report).
SOURCE_FROM = dt.datetime(2025, 1, 1, 0, 0)
SOURCE_TO = dt.datetime(2025, 6, 22, 0, 0)
N_WORLDS = 10
N_TRIALS = 500
MINI_TRIALS = 25
CATALOG_ROOT = os.path.join(ROOT, "run_catalog", "T678_NULL")
PIP = 1e-4
POINT = PIP / 10.0
SPREAD_POINTS = 2            # 0.2 pip: EURUSD robo-book spread


def weekday_minutes(start: dt.datetime, end: dt.datetime) -> np.ndarray:
    """Minute timestamps (ns) of Mon-Fri 00:00..23:59 inside [start, end)."""
    out = []
    d = start.replace(hour=0, minute=0, second=0, microsecond=0)
    one_day = dt.timedelta(days=1)
    while d < end:
        if d.weekday() < 5:
            day_start = int(pd.Timestamp(d).value)
            out.append(day_start + np.arange(1440, dtype=np.int64) * 60 * 10**9)
        d += one_day
    t = np.concatenate(out) if out else np.array([], dtype=np.int64)
    lo, hi = int(pd.Timestamp(start).value), int(pd.Timestamp(end).value)
    return t[(t >= lo) & (t < hi)]


def realized_daily_vol(symbol: str, d0: dt.datetime, d1: dt.datetime) -> float:
    """Std of daily log returns: D1 of the era from the TERMINAL (the campaign's
    own representative-price source), so the null vol is the era's, not ours."""
    from python_bridge import mt5_feed
    df = mt5_feed.fetch_rates_range(symbol, "D1", d0, d1)
    closes = df["close"].astype(float)
    ret = np.log(closes / closes.shift(1)).dropna()
    return float(ret.std())


def _stage_source_ticks(d0: dt.datetime, d1: dt.datetime):
    """Real (time, bid, ask) of the source window, sorted."""
    src = TT.locate_source_parquet(BASE_SYMBOL, d0, d1, CACHE)
    stage = os.path.join(os.environ.get("TEMP", "/tmp"), f"t678_stage_{os.getpid()}")
    chunks = TT.stage_source_chunks(src, d0, d1, stage)
    t, b, a = [], [], []
    for path in chunks:
        ct, cb, ca = TT._load_chunk(path)
        t.append(ct)
        b.append(cb)
        a.append(ca)
    shutil.rmtree(stage, ignore_errors=True)
    t = np.concatenate(t)
    order = np.argsort(t)
    return t[order], np.concatenate(b)[order], np.concatenate(a)[order]


def _ar1_stream(seed: int):
    """ARM A ticks: one per minute over [ANCHOR, FETCH_TO), no drift."""
    sigma_day = realized_daily_vol(BASE_SYMBOL, WINDOW_FROM, WINDOW_TO)
    sigma_min = sigma_day / np.sqrt(1440.0)
    rng = np.random.default_rng(seed)
    minutes = weekday_minutes(ANCHOR, FETCH_TO)
    r = rng.normal(0.0, sigma_min, len(minutes))
    mid = 1.08 * np.exp(np.cumsum(r))
    bid = np.floor((mid - SPREAD_POINTS * POINT) / POINT) * POINT
    ask = np.ceil((mid + SPREAD_POINTS * POINT) / POINT) * POINT
    # Random ms inside each minute: a second-floored tape is refused by the
    # cache's ms-resolution gate as LEGACY, and real ticks are not clock-aligned.
    minutes = minutes + rng.integers(0, 60_000, len(minutes)) * 10**6
    return minutes, bid, ask, sigma_day


def _bootstrap_stream(seed: int):
    """ARM B ticks: 7-day blocks of real ticks, drawn with replacement."""
    t, b, a = _stage_source_ticks(SOURCE_FROM, SOURCE_TO)
    week = t // (7 * 86400 * 10**9)
    masks = [week == w for w in np.unique(week)]
    rng = np.random.default_rng(seed)
    total = int(t[-1] - t[0])
    drawn_t, drawn_b, drawn_a = [], [], []
    span = 0
    while span < total:
        m = masks[rng.integers(0, len(masks))]
        drawn_t.append(t[m])
        drawn_b.append(b[m])
        drawn_a.append(a[m])
        span += int(t[m][-1] - t[m][0])
    dt_ = np.concatenate(drawn_t)
    order = np.argsort(dt_)
    deltas = np.concatenate(([0], np.diff(dt_[order])))
    deltas = np.clip(deltas, 0, int(1800 * TT.NS_SEC))
    timeline = TT.WeekdayTimeline(int(pd.Timestamp(ANCHOR).value), int(1800 * TT.NS_SEC))
    new_t = timeline.lay(deltas)
    return new_t, np.concatenate(drawn_b)[order], np.concatenate(drawn_a)[order], None


def write_world(symbol_out: str, stream_t: np.ndarray, bid: np.ndarray,
                ask: np.ndarray, synthetic: dict) -> dict:
    """One synthetic cache entry, the generate_path pattern: ticks inside the
    judged window + grace, M1/H1 bars over the lead-in too, spec + pip size."""
    import pyarrow.parquet as pq
    os.makedirs(CACHE, exist_ok=True)
    lo = int(pd.Timestamp(WINDOW_FROM).value)
    hi = int(pd.Timestamp(FETCH_TO).value)
    agg = TT.M1Aggregator()
    gap_c = TT.GapCollector()
    tmp = os.path.join(CACHE, f"_t678_{os.getpid()}.tmp.parquet")
    writer = pq.ParquetWriter(tmp, TT._tick_schema())
    n = 0
    try:
        spread_pts = np.rint((ask - bid) / POINT).astype(np.int64)
        agg.update(stream_t, bid, spread_pts)
        m = (stream_t >= lo) & (stream_t <= hi)
        if not m.any():
            raise RuntimeError(f"{symbol_out}: в судимое окно не попал ни один тик")
        TT._write_tick_batch(writer, stream_t[m], bid[m], ask[m])
        gap_c.update(stream_t[m])
        n = int(m.sum())
        writer.close()
    except BaseException:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    tick_path = tick_cache._cache_path(symbol_out, WINDOW_FROM, FETCH_TO, CACHE)
    # The worlds overwrite one cache entry: the stale mmap sidecars of the PREVIOUS world must go
    # (the loader reads .times/.bid/.ask.npy without re-checking the parquet - measured 22.11:
    # a replay of world 3 read world 2's ticks from the sidecars).
    for stale in [tick_path + ".times.npy", tick_path + ".bid.npy", tick_path + ".ask.npy",
                  tick_path + ".quality.json", tick_path + ".sha256"]:
        if os.path.exists(stale):
            os.remove(stale)
    os.replace(tmp, tick_path)
    TT._write_quality(tick_path, symbol_out, WINDOW_FROM, FETCH_TO, gap_c.gaps, synthetic)
    tick_cache.window_checksum_of_path(tick_path)
    m1 = agg.finish()
    m1_path = tick_cache._rate_cache_path(symbol_out, "M1", ANCHOR, FETCH_TO, CACHE)
    m1.to_parquet(m1_path, index=False)
    h1 = h1_from_m1(m1)
    h1_path = tick_cache._rate_cache_path(symbol_out, "H1", ANCHOR, FETCH_TO, CACHE)
    h1.to_parquet(h1_path, index=False)
    # The REAL symbol keeps its real spec and pip size: no write to EURUSD/spec.json.
    return {"symbol_out": symbol_out, "ticks": n, "m1_bars": int(len(m1)),
            "h1_bars": int(len(h1)), "gaps_in_window": len(gap_c.gaps),
            "files": {"ticks": os.path.basename(tick_path),
                      "m1": os.path.basename(m1_path),
                      "h1": os.path.basename(h1_path)}}


def run_campaign(symbol_out: str, catalog_dir: str, n_trials: int, workers: int,
                 remote: bool = False) -> dict:
    """The PRODUCTION campaign on one world; returns its best lines."""
    os.makedirs(catalog_dir, exist_ok=True)
    cmd = [sys.executable, "-X", "utf8", "-m",
           "python_bridge.optimize_supervisor_config_fast",
           symbol_out, WINDOW_FROM.strftime("%Y-%m-%d"), WINDOW_TO.strftime("%Y-%m-%d"),
           "--n-trials", str(n_trials),
           "--catalog-dir", catalog_dir,
           "--max-workers", str(workers),
           "--check-stop-out", "--truncate-at-stop-out",
           "--enable-swap", "--enable-commission",
           "--delay-min-ms", "0", "--delay-max-ms", "0",
           "--account-leverage", "500"]
    if remote:
        cmd += ["--remote-host", "worker@192.0.2.40",
                "--remote-repo-path", "/home/worker/setka",
                "--remote-max-workers", "28"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=10 * 3600)
    lines = (proc.stdout or "").splitlines()
    best = [ln.strip() for ln in lines
            if ("доход/пол" in ln or "income_per_floor" in ln
                or "FAILED" in ln or "чемпион" in ln)][-8:]
    return {"symbol": symbol_out, "rc": proc.returncode, "best": best,
            "tail": lines[-20:]}


def main() -> int:
    ap = argparse.ArgumentParser(description="T-678: the null campaign")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.mini:
        return mini()
    if args.full:
        return full()
    ap.print_help()
    return 1


def mini() -> int:
    print("T-678 МИНИ-ПРОГОН: по одному миру на руку, %d испытаний, локально 2 воркера"
          % MINI_TRIALS)
    for arm, stream_fn, tag in (("A", _ar1_stream, "ar1"), ("B", _bootstrap_stream, "bs")):
        sym = BASE_SYMBOL
        t, b, a, sd = stream_fn(1)
        synthetic = {"transform": f"t678_{tag}", "seed": 1,
                     "sigma_day": (round(sd, 6) if sd else None)}
        world = write_world(sym, t, b, a, synthetic)
        print(f"[{arm}] мир {tag}: {world['ticks']} тиков, H1 баров {world['h1_bars']}, "
              f"sigma_day {synthetic['sigma_day']}", flush=True)
        res = run_campaign(sym, os.path.join(CATALOG_ROOT, f"mini_{tag}"),
                           MINI_TRIALS, 2)
        print(f"[{arm}] кампания rc={res['rc']}")
        for ln in res["best"]:
            print("   ", ln)
        if res["rc"] != 0:
            print("   tail:")
            for ln in res["tail"][-8:]:
                print("   ", ln)
    return 0


def full() -> int:
    use_farm = os.environ.get("T678_NO_FARM", "0") != "1"
    for arm, stream_fn, tag in (("A", _ar1_stream, "ar1"), ("B", _bootstrap_stream, "bs")):
        for seed in range(1, N_WORLDS + 1):
            t, b, a, sd = stream_fn(seed)
            synthetic = {"transform": f"t678_{tag}", "seed": seed,
                         "sigma_day": (round(sd, 6) if sd else None)}
            world = write_world(BASE_SYMBOL, t, b, a, synthetic)
            print(f"[{arm}/{seed}] мир {tag}: {world['ticks']} тиков", flush=True)
            res = run_campaign(BASE_SYMBOL, os.path.join(CATALOG_ROOT, f"{tag}{seed}"),
                               N_TRIALS, 4, remote=use_farm)
            print(f"[{arm}/{seed}] кампания rc={res['rc']}", flush=True)
            for ln in res["best"]:
                print("   ", ln)
            if res["rc"] != 0:
                print("   tail:", flush=True)
                for ln in res["tail"][-8:]:
                    print("   ", ln)
    return 0


def self_test() -> int:
    minutes = weekday_minutes(dt.datetime(2025, 1, 6, 0, 0), dt.datetime(2025, 1, 8, 0, 0))
    assert len(minutes) == 2 * 1440, len(minutes)
    rng1 = np.random.default_rng(7)
    rng2 = np.random.default_rng(7)
    assert np.array_equal(rng1.normal(0, 1, 100), rng2.normal(0, 1, 100))
    assert ANCHOR.weekday() == 4 and WINDOW_FROM == ANCHOR + dt.timedelta(days=19)
    assert FETCH_TO == WINDOW_TO + dt.timedelta(days=21)
    print("самопроверка t678_null_campaign: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
