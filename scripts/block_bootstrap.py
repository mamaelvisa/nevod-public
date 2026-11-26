# -*- coding: utf-8 -*-
"""T4: BLOCK BOOTSTRAP of one walk-forward window - turning two anecdotes
into a distribution.

THE QUESTION IT SERVES
======================
Gold T42 fold7 (config 73730c78, OOS 2025-09-01..2025-12-01, deposit $1M)
ended at net +811 with net_profit_liquidation -67886: ONE sell basket stuck
at the 15-level ceiling. The same config on a price-INVERTED tape gave
+1372 with no hang at all. Two observations are not a distribution, and the
missing input to the ruin arithmetic of scripts/ruin_math.py is exactly a
PROBABILITY: break-even there is p* = r/L = 5.6 %/month (one ruin per ~18
months at 4.5 %/mo). This tool produces the sampling distribution of the
window's outcome, and with it P(hang deeper than the capital floor).

METHOD
======
1. BLOCKS, not ticks. Contiguous blocks of the source tape (default 7
   calendar days, --block-days) are drawn WITH REPLACEMENT from the source
   window and laid end to end. Block resampling keeps intra-block
   microstructure (volatility clustering, spread behaviour, the shape of a
   run) and destroys only the ORDER of the runs - which is the thing we
   want to vary. Prices are copied VERBATIM: unlike the T53 transforms,
   nothing here rescales or mirrors a quote, so every (bid, ask) pair on a
   resampled path is a pair that really traded.
2. Each path is written as a synthetic cache entry the engine eats through
   the ordinary tick_cache loaders (ticks parquet + .quality.json carrying
   synthetic_transform provenance + M1 bars + H1 bars + pip_sizes.json),
   under a per-path symbol suffix XAUUSD.bs00, .bs01, ... The writing
   primitives are IMPORTED from scripts/tape_transforms.py (WeekdayTimeline,
   M1Aggregator, GapCollector, the parquet/quality writers) rather than
   copied - one implementation of "what a synthetic cache entry looks like".
3. WHAT run_one_trial ACTUALLY NEEDS (learned the hard way, 2026-08-12):
   * H1 bars covering a LOOKBACK BEFORE the window start (400 bars of
     ADX/vol history: lookback_start = date_from - 400 h), so every path
     carries --lead-in-days of extra tape whose ticks are never written but
     whose M1/H1 bars are;
   * the symbol SPEC from the MAIN tick_cache (symbol_spec.load reads
     tick_cache/<SYMBOL>/spec.json and ignores cache_dir entirely), so a
     copy of XAUUSD's spec with its "symbol" field renamed is dropped into
     BOTH the synthetic cache dir and tick_cache/<SYMBOL.bsNN>/;
   * a grace tail past date_to (run_one_trial's default 21 days) so a grid
     still open at the cut plays out the same way the real fold's OOS leg
     let it.
4. Every path is then run with the walk-forward's own OOS recipe - the same
   call scripts/hang_side.py makes: kopilka ledger sweep, swap + commission,
   delay 0/0, leverage 1:500, check_stop_out + truncate, reference_deposit
   from --deposit, cache_dir + require_cache=True.

WHAT THE RESULT IS AND IS NOT (read before quoting a number)
============================================================
Block bootstrap assumes blocks are EXCHANGEABLE. The gold window contains a
persistent uptrend (gold went ~668 dollars while the sell ladder spans ~40),
and reshuffling blocks destroys that trend: the resampled world is LESS
trending than the real one. Therefore the P(hang) measured here is a LOWER
BOUND for a trending regime, not a forecast. The same caveat applies to the
capital floor: each path's floor is FITTED to that path, so floors are not
comparable across paths without saying so, and a floor is never a guarantee.

CLI
===
python -X utf8 scripts/block_bootstrap.py \
    --catalog run_catalog/T42_XAUUSD_1M/fold7_IS --run-id 73730c78 \
    --symbol XAUUSD --from 2025-09-01 --to 2025-12-01 \
    --deposit 1000000 --paths 30 --workers 2 \
    --out-dir run_catalog/T4_BOOTSTRAP_fold7

Resumable: every finished path is checkpointed into <out-dir>/paths.json
immediately, and a re-run skips what is already there (--restart to start
over). Each path's tape is DELETED as soon as its trial returns (~1 GB of
ticks per path otherwise), unless --keep-tapes.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge import tick_cache                                # noqa: E402
from scripts.capital_floor import floor_estimate                    # noqa: E402
from scripts.tape_transforms import (                               # noqa: E402
    GapCollector,
    M1Aggregator,
    WeekdayTimeline,
    _tick_schema,
    _write_quality,
    _write_tick_batch,
    locate_source_parquet,
    weekday_of_ns,
)

NS_SEC = 1_000_000_000
NS_DAY = 86_400 * NS_SEC

#: Monday, deliberately far in the PAST and before any cached real history
#: (gold's cache starts 2022-06-01) - tick_cache clamps future date_to to
#: "today" and would break the cache-key round trip, and a fictitious date
#: that could collide with a real window is an accident waiting to happen.
DEFAULT_ANCHOR = "2019-01-07"
DEFAULT_BLOCK_DAYS = 7
#: 5 weeks: keeps the anchor's Monday alignment (multiple of 7) and covers
#: the 400-bar H1 lookback (16.7 days) with room to spare.
DEFAULT_LEAD_IN_DAYS = 35
#: run_one_trial's own default grace tail - kept so a path's hang plays out
#: exactly as the real fold7 OOS leg's did.
DEFAULT_GRACE_DAYS = 21
DEFAULT_MAX_GAP_SEC = 1800.0
#: a block seam is a splice, not a real pause: hand WeekdayTimeline a delta
#: it is guaranteed to cap (> max_gap, < 1 day, which is its own guard).
JOIN_DELTA_NS = NS_DAY - 1

DEFAULT_OUT_DIR = os.path.join("run_catalog", "T4_BOOTSTRAP_fold7")

#: the two REAL observations this distribution exists to put in context
#: (run_catalog/T42_XAUUSD_1M/hang_side_fold7_*.json, 2026-08-11)
REAL_ORIGINAL_NET_LIQ = -67886.0
REAL_ORIGINAL_NET = 811.13
REAL_INVERTED_NET_LIQ = 1372.48
#: the real fold7 run's own so50 floor, from its saved hourly curves
#: (run_catalog/T42_XAUUSD_1M/fold7_OOS_curves/73730c78.json:
#: worst combined floating -75490.82, margin peak 960.89)
REAL_ORIGINAL_FMIN = -75490.82
REAL_ORIGINAL_MARGIN_PEAK = 960.89
#: NOT the symbol's floor, and deliberately so: this is ONE quarter
#: (2025-07), used as the "floor not fitted on this path" yardstick, and
#: the report says "пол задан ОДНИМ реальным наблюдением" out loud. For
#: reference, the same config over all 18 census quarters gives 122 799
#: (worst floating -97 702 in 2026-01, run_catalog/T71_FLOOR_AB_73730c78/
#: floor.json) against the 94 964 these two constants imply - so the
#: breach probability below is measured against a LOWER bar than the
#: symbol's own floor, which makes it conservative, not optimistic
#: (T-024, 2026-08-15).

#: scripts/ruin_math.py's break-even monthly ruin probability at 4.5 %/mo
P_STAR_MONTHLY = 0.056


# ==========================================================================
# 1. THE SAMPLER (pure, testable, no I/O)
# ==========================================================================

def draw_blocks(n_source_days: int, block_days: int, n_blocks: int,
                rng) -> list[int]:
    """Moving-block bootstrap: block START DAYS drawn uniformly WITH
    REPLACEMENT from [0, n_source_days - block_days].

    Overlapping (moving) blocks rather than a fixed non-overlapping tiling:
    the same source gives many more distinct blocks, and every block is
    still a contiguous slice of the real tape. Day granularity keeps a
    block's boundary on a calendar edge, which is what makes "block" mean
    the same thing to the reader as to the code.
    """
    if block_days <= 0:
        raise ValueError("block_days must be positive")
    hi = n_source_days - block_days
    if hi < 0:
        raise ValueError(
            f"block_days={block_days} exceeds the source window's "
            f"{n_source_days} days - no block fits")
    return [int(v) for v in rng.integers(0, hi + 1, size=n_blocks)]


def blocks_needed(total_days: int, block_days: int, slack: float = 2.0) -> int:
    """How many blocks to draw up front. A block of B calendar days carries
    ~B/7*5 weekdays of ticks and, once the fictitious clock jumps its
    weekends, advances the calendar by roughly B days - but only roughly,
    so the plan is drawn generously and the unused tail is recorded rather
    than re-drawn (a plan that grows on demand is not reproducible)."""
    base = math.ceil(total_days / block_days) + 2
    return int(math.ceil(base * slack)) + 2


class BlockTapeLayer:
    """Lays drawn blocks end to end on a fictitious WEEKDAY calendar.

    Each block's own inter-tick deltas are preserved; the seam between two
    blocks becomes one capped gap (--max-gap-sec, default 30 min); whenever
    the running clock would enter Saturday it jumps 48 h to Monday, so the
    tape carries NO Sat/Sun timestamps (fictitious weekends break the
    engine's weekly window - LAB_MANUAL "Synthetic cache"). All of that is
    WeekdayTimeline's behaviour, reused verbatim from T53.

    Iterating `.blocks()` yields (times_ns, bid, ask, source_start_day) per
    laid block and stops as soon as the clock passes `end_ns` (the last
    block is truncated exactly there).
    """

    def __init__(self, anchor_ns: int, max_gap_ns: int, end_ns: int):
        self._timeline = WeekdayTimeline(anchor_ns, max_gap_ns)
        self._end_ns = int(end_ns)
        self.blocks_used = 0
        self.blocks_empty = 0
        self.reached_end = False
        self.n_ticks = 0

    @property
    def weekend_joins(self) -> int:
        return self._timeline.weekend_joins

    @property
    def capped_gaps(self) -> int:
        """Gaps clipped to max_gap - INCLUDING the block seams themselves
        (one per block after the first)."""
        return self._timeline.capped_gaps

    def blocks(self, load_day, starts, block_days: int):
        for s in starts:
            parts = [load_day(d) for d in range(s, s + block_days)]
            t = np.concatenate([p[0] for p in parts]) if parts else np.empty(0, np.int64)
            if not len(t):
                self.blocks_empty += 1
                self.blocks_used += 1
                continue
            bid = np.concatenate([p[1] for p in parts])
            ask = np.concatenate([p[2] for p in parts])
            deltas = np.empty(len(t), dtype=np.int64)
            deltas[0] = JOIN_DELTA_NS
            deltas[1:] = np.diff(t.astype(np.int64))
            new_t = self._timeline.lay(deltas)
            self.blocks_used += 1
            if new_t[-1] >= self._end_ns:
                k = int(np.searchsorted(new_t, self._end_ns, side="right"))
                self.reached_end = True
                if k:
                    self.n_ticks += k
                    yield new_t[:k], bid[:k], ask[:k], s
                return
            self.n_ticks += len(new_t)
            yield new_t, bid, ask, s


# ==========================================================================
# 2. SOURCE STAGING (calendar-day slices of the real window, shared by all
#    paths so the source parquet is decoded exactly once)
# ==========================================================================

def stage_source_days(src_path: str, date_from: datetime, date_to: datetime,
                      stage_dir: str, log=print) -> int:
    """Split the source window into CALENDAR-DAY .npz chunks (time int64 ns,
    bid, ask). Empty days (weekends, holidays) are written as empty chunks
    so day indexing stays calendar-aligned and a block is always exactly
    `block_days` calendar days of the source."""
    import pyarrow.parquet as pq
    os.makedirs(stage_dir, exist_ok=True)
    lo = np.int64(pd.Timestamp(date_from).value)
    hi = np.int64(pd.Timestamp(date_to).value)
    n_days = int((pd.Timestamp(date_to) - pd.Timestamp(date_from)).days)
    if n_days <= 0:
        raise SystemExit("ОТКАЗ: окно источника пустое")

    buckets: dict[int, list] = {}
    pf = pq.ParquetFile(src_path)
    total = 0
    for batch in pf.iter_batches(batch_size=1_048_576, columns=["time", "bid", "ask"]):
        t = batch.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64)
        if not len(t):
            continue
        if t[0] > hi:
            break
        mask = (t >= lo) & (t < hi)
        if not mask.any():
            continue
        t = t[mask]
        b = batch.column("bid").to_numpy()[mask]
        a = batch.column("ask").to_numpy()[mask]
        day = ((t - lo) // NS_DAY).astype(np.int64)
        edges = np.flatnonzero(np.diff(day)) + 1
        starts = np.concatenate(([0], edges))
        ends = np.concatenate((edges, [len(day)]))
        for s, e in zip(starts, ends):
            buckets.setdefault(int(day[s]), []).append((t[s:e], b[s:e], a[s:e]))
        total += len(t)

    for d in range(n_days):
        parts = buckets.get(d) or []
        path = os.path.join(stage_dir, f"day_{d:04d}.npz")
        if parts:
            np.savez(path,
                     t=np.concatenate([p[0] for p in parts]),
                     bid=np.concatenate([p[1] for p in parts]),
                     ask=np.concatenate([p[2] for p in parts]))
        else:
            np.savez(path, t=np.empty(0, np.int64), bid=np.empty(0),
                     ask=np.empty(0))
    meta = {"source_file": os.path.basename(src_path),
            "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
            "n_days": n_days, "ticks": total,
            "staged_at": datetime.now().isoformat(timespec="seconds")}
    with open(os.path.join(stage_dir, "stage.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    log(f"[stage] {total} тиков источника разложены по {n_days} дням -> {stage_dir}")
    return n_days


class StagedDays:
    """Reader side of stage_source_days (one np.load per day, no caching -
    a path touches each day at most a handful of times and the whole point
    is to keep worker RSS bounded)."""

    def __init__(self, stage_dir: str):
        self.stage_dir = stage_dir
        with open(os.path.join(stage_dir, "stage.json"), encoding="utf-8") as f:
            self.meta = json.load(f)
        self.n_days = int(self.meta["n_days"])

    def __call__(self, d: int):
        z = np.load(os.path.join(self.stage_dir, f"day_{d:04d}.npz"))
        return z["t"], z["bid"], z["ask"]


# ==========================================================================
# 3. PATH GENERATION (one synthetic cache entry the engine can eat)
# ==========================================================================

@dataclass
class PathPlan:
    """Everything needed to rebuild path N byte-for-byte from its seed."""
    index: int
    symbol_out: str
    seed: int
    block_starts: list[int]
    block_days: int
    anchor: str
    tape_from: str          # fictitious tape start (lead-in begins here)
    window_from: str        # the judged window's start
    window_to: str          # the judged window's end
    fetch_to: str           # window_to + grace
    max_gap_sec: float = DEFAULT_MAX_GAP_SEC


def build_plan(index: int, symbol: str, n_source_days: int, block_days: int,
               anchor: str, lead_in_days: int, window_days: int,
               grace_days: int, seed: int,
               max_gap_sec: float = DEFAULT_MAX_GAP_SEC) -> PathPlan:
    anchor_ts = pd.Timestamp(anchor)
    if anchor_ts.weekday() >= 5:
        raise SystemExit("ОТКАЗ: якорная дата попадает на выходной")
    tape_from = anchor_ts
    window_from = tape_from + pd.Timedelta(days=lead_in_days)
    window_to = window_from + pd.Timedelta(days=window_days)
    fetch_to = window_to + pd.Timedelta(days=grace_days)
    total_days = lead_in_days + window_days + grace_days
    rng = np.random.default_rng(seed)
    starts = draw_blocks(n_source_days, block_days,
                         blocks_needed(total_days, block_days), rng)
    return PathPlan(index=index, symbol_out=f"{symbol}.bs{index:02d}", seed=seed,
                    block_starts=starts, block_days=block_days,
                    anchor=str(tape_from), tape_from=str(tape_from),
                    window_from=str(window_from), window_to=str(window_to),
                    fetch_to=str(fetch_to), max_gap_sec=max_gap_sec)


def h1_from_m1(m1: pd.DataFrame) -> pd.DataFrame:
    """60 M1 bars -> 1 H1 bar, in the cached-rates schema (time = epoch
    SECONDS at the hour's start, uint64 volumes, int32 spread). Hours with
    no M1 bar simply do not exist - exactly like a real rates cache over a
    weekend."""
    if not len(m1):
        return m1.copy()
    key = (m1["time"].to_numpy(dtype=np.int64) // 3600)
    g = m1.groupby(key, sort=True)
    out = pd.DataFrame({
        "time": (np.asarray(sorted(set(key.tolist())), dtype=np.int64) * 3600),
        "open": g["open"].first().to_numpy(dtype=np.float64),
        "high": g["high"].max().to_numpy(dtype=np.float64),
        "low": g["low"].min().to_numpy(dtype=np.float64),
        "close": g["close"].last().to_numpy(dtype=np.float64),
        "tick_volume": g["tick_volume"].sum().to_numpy(dtype=np.uint64),
        "spread": g["spread"].last().to_numpy(dtype=np.int32),
    })
    out["real_volume"] = np.zeros(len(out), dtype=np.uint64)
    return out


def write_spec_copy(src_spec: dict, symbol_out: str, *cache_dirs: str) -> None:
    """A copy of the source symbol's spec with its "symbol" field renamed,
    dropped into every given cache dir as <dir>/<symbol_out>/spec.json.
    The MAIN tick_cache is always one of them: symbol_spec.load() reads
    tick_cache/<SYMBOL>/spec.json from the repo root and IGNORES cache_dir,
    so a synthetic symbol with no spec there fails with FileNotFoundError
    halfway into the trial.

    NO EXTRA FIELDS. symbol_spec.SymbolSpec is a strict dataclass built as
    SymbolSpec(**json) - a helpful "synthetic_source_symbol" provenance key
    killed the first verification path with a TypeError. Provenance for a
    path lives in its .quality.json (synthetic_transform) instead.
    """
    doc = dict(src_spec)
    doc["symbol"] = symbol_out
    for d in cache_dirs:
        target = os.path.join(d, symbol_out)
        os.makedirs(target, exist_ok=True)
        with open(os.path.join(target, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)


def generate_path(plan: PathPlan, days: StagedDays, out_cache: str,
                  pip_size: float, source_meta: dict, main_cache: str,
                  src_spec: dict, log=print) -> dict:
    """Write one resampled path as a synthetic cache entry.

    TICKS are written only for the JUDGED window + grace (the lead-in's
    ticks are never needed - run_one_trial loads ticks from date_from), but
    M1/H1 BARS cover the lead-in too, because the schedule builder reads
    400 H1 bars BEFORE date_from.
    """
    import pyarrow.parquet as pq
    os.makedirs(out_cache, exist_ok=True)
    point = pip_size / 10.0
    tape_from = pd.Timestamp(plan.tape_from)
    window_from = pd.Timestamp(plan.window_from)
    fetch_to = pd.Timestamp(plan.fetch_to)
    write_lo, write_hi = np.int64(window_from.value), np.int64(fetch_to.value)

    layer = BlockTapeLayer(int(tape_from.value),
                           int(plan.max_gap_sec * NS_SEC), int(fetch_to.value))
    agg, gap_c = M1Aggregator(), GapCollector()
    tmp = os.path.join(out_cache, f"_bs_{os.getpid()}_{plan.index:02d}.tmp.parquet")
    writer = pq.ParquetWriter(tmp, _tick_schema())
    n_written = 0
    used_starts: list[int] = []
    t0 = time.perf_counter()
    try:
        for new_t, bid, ask, s in layer.blocks(days, plan.block_starts, plan.block_days):
            used_starts.append(int(s))
            spread_pts = np.rint((ask - bid) / point).astype(np.int64)
            agg.update(new_t, bid, spread_pts)
            m = (new_t >= write_lo) & (new_t <= write_hi)
            if m.any():
                _write_tick_batch(writer, new_t[m], bid[m], ask[m])
                gap_c.update(new_t[m])
                n_written += int(m.sum())
        writer.close()
    except BaseException:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise

    if not layer.reached_end:
        os.remove(tmp)
        raise RuntimeError(
            f"путь {plan.index}: блоков плана не хватило до {plan.fetch_to} "
            f"(использовано {layer.blocks_used} из {len(plan.block_starts)})")
    if n_written == 0:
        os.remove(tmp)
        raise RuntimeError(f"путь {plan.index}: в судимое окно не попал ни один тик")

    synthetic = dict(source_meta, transform="block_bootstrap",
                     block_days=plan.block_days, seed=plan.seed,
                     block_starts=used_starts, anchor=plan.anchor,
                     max_gap_sec=plan.max_gap_sec,
                     weekend_joins=layer.weekend_joins,
                     capped_gaps=layer.capped_gaps,
                     note="contiguous blocks of the source window, drawn with "
                          "replacement and laid on a fictitious weekday calendar; "
                          "every (bid, ask) pair is a real quote of the source")

    tick_path = tick_cache._cache_path(plan.symbol_out, window_from.to_pydatetime(),
                                       fetch_to.to_pydatetime(), out_cache)
    os.replace(tmp, tick_path)
    _write_quality(tick_path, plan.symbol_out, window_from.to_pydatetime(),
                   fetch_to.to_pydatetime(), gap_c.gaps, synthetic)

    m1 = agg.finish()
    m1_path = tick_cache._rate_cache_path(plan.symbol_out, "M1",
                                          tape_from.to_pydatetime(),
                                          fetch_to.to_pydatetime(), out_cache)
    m1.to_parquet(m1_path, index=False)
    h1 = h1_from_m1(m1)
    h1_path = tick_cache._rate_cache_path(plan.symbol_out, "H1",
                                          tape_from.to_pydatetime(),
                                          fetch_to.to_pydatetime(), out_cache)
    h1.to_parquet(h1_path, index=False)

    tick_cache.save_pip_size(plan.symbol_out, pip_size, cache_dir=out_cache)
    write_spec_copy(src_spec, plan.symbol_out, out_cache, main_cache)

    info = {"ticks_written": n_written, "m1_bars": int(len(m1)),
            "h1_bars": int(len(h1)), "blocks_used": layer.blocks_used,
            "blocks_empty": layer.blocks_empty,
            "block_starts": used_starts,
            "weekend_joins": layer.weekend_joins,
            "capped_gaps": layer.capped_gaps,
            "gaps_in_window": len(gap_c.gaps),
            "generate_seconds": round(time.perf_counter() - t0, 1),
            "files": {"ticks": os.path.basename(tick_path),
                      "m1": os.path.basename(m1_path),
                      "h1": os.path.basename(h1_path)}}
    log(f"[путь {plan.index:02d}] лента готова: {n_written} тиков, "
        f"H1 баров {len(h1)}, блоков {layer.blocks_used}, "
        f"{info['generate_seconds']} с")
    return info


# ==========================================================================
# 4. RUNNING ONE PATH (worker entry - must stay picklable / importable)
# ==========================================================================

def _side_table(cycles) -> dict:
    """Per-side closed/open/realized/floating/max-levels - the same
    breakdown scripts/hang_side.py prints."""
    per: dict = {}
    for c in cycles or []:
        d = c.get("direction")
        side = ("buy" if d in (1, "1", "buy", "B")
                else "sell" if d in (-1, "-1", "sell", "S") else str(d))
        s = per.setdefault(side, {"closed": 0, "open": 0, "realized": 0.0,
                                  "floating": 0.0, "levels_max": 0})
        if c.get("closed"):
            s["closed"] += 1
            s["realized"] += float(c.get("profit") or 0.0)
        else:
            s["open"] += 1
            s["floating"] += float(c.get("profit") or c.get("floating") or 0.0)
        s["levels_max"] = max(s["levels_max"], int(c.get("levels") or 0))
    return per


def combined_curve(hourly_curves: dict) -> tuple[list, list]:
    """Sides SUMMED, exactly as scripts/walk_forward.py::_save_oos_curves
    does it - the account is one, so its drawdown is one. Returns
    (floating_min, margin_close) aligned on the shared hour grid."""
    sides = [s for s in ("long", "short") if hourly_curves.get(s)]
    if not sides:
        return [], []
    n = len(hourly_curves[sides[0]].get("hour_epoch") or [])
    if not n:
        return [], []

    def _sum(field):
        out = [0.0] * n
        for s in sides:
            arr = (hourly_curves[s] or {}).get(field) or []
            for i in range(min(n, len(arr))):
                v = arr[i]
                if v is not None:
                    out[i] += float(v)
        return out

    return _sum("floating_min"), _sum("margin_close")


def _floors_from_curves(hourly_curves: dict) -> dict:
    """so50 capital floor of the account (sides summed) plus each side's own
    floor. FITTED PER PATH - see the module docstring's caveat."""
    out: dict = {}
    fm, mg = combined_curve(hourly_curves)
    if fm:
        est = floor_estimate(fm, mg, reserve_rule="so50")
        out["combined"] = {"worst_floating": est.fmin,
                           "margin_peak": est.margin_peak,
                           "floor_so50": est.floor}
    for name, key in (("buy", "long"), ("sell", "short")):
        cur = hourly_curves.get(key) or {}
        f = [x for x in (cur.get("floating_min") or []) if x is not None]
        m = [x for x in (cur.get("margin_close") or []) if x is not None]
        if not f:
            continue
        est = floor_estimate(f, m or None, margin_const=0.0, reserve_rule="so50")
        out[name] = {"worst_floating": est.fmin, "margin_peak": est.margin_peak,
                     "floor_so50": est.floor}
    return out


def run_path(job: dict) -> dict:
    """Generate one path, run the config on it, return the record. Runs in a
    pool child; every failure is CAUGHT AND REPORTED (a silently dropped
    path would bias exactly the statistic this tool exists to produce)."""
    plan = PathPlan(**job["plan"])
    rec: dict = {"index": plan.index, "symbol": plan.symbol_out,
                 "seed": plan.seed, "block_days": plan.block_days,
                 "window": [plan.window_from, plan.window_to],
                 "ok": False, "error": None}
    out_cache = os.path.join(job["tapes_dir"], f"bs{plan.index:02d}", "tick_cache")
    t0 = time.perf_counter()
    try:
        days = StagedDays(job["stage_dir"])
        rec["tape"] = generate_path(plan, days, out_cache, job["pip_size"],
                                    job["source_meta"], job["main_cache"],
                                    job["src_spec"])
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(job["config"], plan.symbol_out,
                            datetime.fromisoformat(plan.window_from),
                            datetime.fromisoformat(plan.window_to),
                            direction=job.get("direction", "both"),
                            cache_dir=out_cache, require_cache=True,
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=job["deposit"])
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # PAYLOAD FIRST (T-057, 2026-08-15). run_one_trial puts `cycles` and
        # `hourly_curves` BESIDE `metrics`, never inside it (see
        # supervisor_worker.py's payload dict), so `m.get("cycles")` is always
        # None and the old metrics-first order fell through to the payload on
        # every single call. Harmless, therefore - but it stated the opposite
        # of where the data lives, and the same misreading in quarter_census
        # is what published "0 hangs out of 18" while the table showed three.
        # Read from where it IS; keep `m` as the fallback for the degenerate
        # shape where `metrics` is absent and `m` IS `res`.
        _res = res if isinstance(res, dict) else {}
        cycles = _res.get("cycles") or m.get("cycles") or []
        hc = _res.get("hourly_curves") or m.get("hourly_curves") or {}
        per = _side_table(cycles)
        net = m.get("net_profit")
        net_liq = m.get("net_profit_liquidation")
        # СЛОМАННЫЙ ПРИБОР, А НЕ ТИХИЙ ПУТЬ (T-057). Торговал, а корзин ноль -
        # это отсутствие ИЗМЕРЕНИЯ, и запись обязана сказать это о себе сама.
        # T-055 ловит то же самое на ЧТЕНИИ (baskets_measured), и этого хватает
        # для счёта висяков; флаг нужен, чтобы вывод не приходилось выводить
        # заново каждому потребителю записи. Тот же приём, что в
        # quarter_census после T-054.
        silent_zero = bool(m.get("trades")) and not cycles
        # РЯДОМ с metrics, как cycles и hourly_curves двумя строками выше -
        # из metrics это всегда пусто (найдено 14.08)
        so = (res.get("stop_out") if isinstance(res, dict) else None) or {}
        rec.update({
            "ok": True,
            "net_profit": net,
            "net_profit_liquidation": net_liq,
            "hang": (None if net is None or net_liq is None else round(net_liq - net, 2)),
            "trades": m.get("trades"),
            # None, НИКОГДА не 0, когда измерения не было: ноль читается как
            # «висяков нет», и это ровно та подмена, что напечатала «0 из 18».
            "open_cycles": None if silent_zero else sum(v["open"] for v in per.values()),
            "per_side": None if silent_zero else per,
            "silent_zero": silent_zero,
            "floors": _floors_from_curves(hc),
            # у stop_out ещё один уровень - "outcome" (14.08); "breached"
            # такого ключа нет вовсе, поле читалось как False дважды подряд
            "stop_out_breached": bool((so.get("outcome") or {}).get("stopped_out")),
            "tick_count": res.get("tick_count") if isinstance(res, dict) else None,
        })
    except BaseException as e:                                   # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {e}"
        rec["traceback"] = traceback.format_exc()[-1500:]
    finally:
        rec["seconds"] = round(time.perf_counter() - t0, 1)
        if not job.get("keep_tapes"):
            shutil.rmtree(os.path.join(job["tapes_dir"], f"bs{plan.index:02d}"),
                          ignore_errors=True)
    return rec


# ==========================================================================
# 5. STATISTICS
# ==========================================================================

def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial share - the right interval for
    small n and shares near 0 or 1, where the normal approximation gives
    negative lower bounds and pretends 0/30 is certainty."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (max(0.0, centre - half), min(1.0, centre + half))


def rule_of_three(n: int) -> float:
    """95 % upper bound on a rate after ZERO events in n trials. Clamped at
    1.0: with n < 3 the rule says nothing, and "p <= 150 %" printed next to
    a money table is worse than useless."""
    return min(1.0, 3.0 / n) if n > 0 else 1.0


def quarterly_to_monthly(p_quarter: float) -> float:
    """One path = one quarter. A per-month rate that produces the same
    per-quarter survival: 1 - (1-p_m)^3 = p_q."""
    p_quarter = min(max(p_quarter, 0.0), 1.0)
    return 1.0 - (1.0 - p_quarter) ** (1.0 / 3.0)


def percentiles(values: list[float]) -> dict:
    if not values:
        return {}
    a = np.asarray(values, dtype=np.float64)
    return {"n": int(a.size), "min": float(a.min()),
            "p10": float(np.percentile(a, 10)),
            "median": float(np.median(a)),
            "p90": float(np.percentile(a, 90)),
            "max": float(a.max()), "mean": float(a.mean())}


#: Half a cent. A hang means "liquidating the still-open baskets changes the
#: result", and net / net_liq are computed by different paths, so a path that
#: really closed everything cannot be held to exact equality.
_HANG_EPS_USD = 0.005


def baskets_measured(rec: dict) -> bool:
    """True when the CYCLES source of this record was actually parsed.

    The failure this guards against is the one T-054 found in the T4b census:
    `cycles` never arrive, the per-side breakdown comes out empty and
    open_cycles 0 NEXT TO hundreds of trades, and the row then reads as "a
    path with no hang". A path that genuinely traded nothing honestly has an
    empty breakdown, so trades == 0 (or absent) counts as measured.

    A NON-EMPTY count is always a measurement: the broken instrument produces
    zeros and empty breakdowns, never a positive number of open baskets.
    """
    # Запись, написанная после T-057, говорит это о себе САМА. Проверяется
    # первым: это прямое свидетельство писателя, а всё ниже - вывод читателя
    # по косвенным признакам, нужный для записей, сделанных раньше.
    if rec.get("silent_zero"):
        return False
    per = rec.get("per_side")
    oc = rec.get("open_cycles")
    if per is None and oc is None:
        return False                    # no cycles source in this record at all
    if per or (oc or 0) > 0:
        return True                     # something was actually parsed
    return not rec.get("trades")        # empty beside trades = broken instrument


def open_baskets(rec: dict) -> int:
    """Open baskets according to the cycles source. run_path writes
    open_cycles as the sum of the per-side `open` counters; the breakdown is
    the fallback for a record that carries one without the other."""
    oc = rec.get("open_cycles")
    if oc is not None:
        return int(oc)
    per = rec.get("per_side") or {}
    return sum(int((v or {}).get("open") or 0) for v in per.values()
               if isinstance(v, dict))


def hang_from_column(rec: dict) -> bool | None:
    """MAIN count of a hang: the hang COLUMN, net_liq != net.

    Why this and not open_cycles (T-055, 2026-08-15). open_cycles is summed
    from `cycles`, and cycles can fail to arrive: the read in run_path has a
    fallback source today (metrics, then the payload), and the day that
    fallback stops matching the payload the count returns a SILENT ZERO. That
    is exactly how the T4b census printed "0 of 18" while its own table
    showed three - and this number feeds the ruin arithmetic. net_profit and
    net_profit_liquidation come from metrics and cannot go empty.

    None means "there is nothing to judge this record by": such a record
    leaves the DENOMINATOR instead of counting as a path without a hang.

    The blind spot this leaves, and the reason the cycles crosscheck stays: a
    basket open at exactly zero floating is invisible to this column, while
    open_cycles sees it.
    """
    net = rec.get("net_profit")
    liq = rec.get("net_profit_liquidation")
    if net is not None and liq is not None:
        return abs(float(liq) - float(net)) > _HANG_EPS_USD
    # The stored column is written from those same two numbers (run_path), so
    # it is the same source and not a second one - read only when one of the
    # two is missing from an older record.
    h = rec.get("hang")
    return None if h is None else abs(float(h)) > _HANG_EPS_USD


def hang_from_open_cycles(rec: dict) -> bool | None:
    """INDEPENDENT crosscheck: baskets still open at the cut.

    None means "the baskets of this record were never parsed", which is NOT
    "there are no hangs" - substituting one for the other is what printed the
    zero. The report prints those rows as their own number.
    """
    if not baskets_measured(rec):
        return None
    return open_baskets(rec) > 0


def hang_stats(records: list[dict], deposit: float) -> dict:
    """Hang frequency: share of paths ending with a hang, and the shares whose
    hang exceeds 1 % / 5 % of the deposit.

    TWO SOURCES, ONE OF THEM LEADING (T-055). The share is counted from the
    hang COLUMN (hang_from_column); the cycles source (open_cycles/per_side)
    is an independent CROSSCHECK whose disagreements are returned by path
    index, and paths whose baskets were never parsed are counted separately
    instead of quietly joining the "no hang" side.
    """
    ok = [r for r in records if r.get("ok")]
    judged = [r for r in ok if hang_from_column(r) is not None]
    hung = [r for r in judged if hang_from_column(r)]
    unjudged = [r for r in ok if hang_from_column(r) is None]
    crosschecked = [r for r in ok if hang_from_open_cycles(r) is not None]
    unmeasured = [r for r in ok if not baskets_measured(r)]
    with_open = [r for r in crosschecked if hang_from_open_cycles(r)]
    disagree = [r for r in crosschecked
                if hang_from_column(r) is not None
                and hang_from_open_cycles(r) != hang_from_column(r)]
    # Depth is read off the JUDGED rows, so it shares its denominator with the
    # share above; a row nobody can judge must not dilute it as a quiet zero.
    depth = [abs(float(r.get("hang") or 0.0)) for r in judged]
    over1 = [d for d in depth if d > 0.01 * deposit]
    over5 = [d for d in depth if d > 0.05 * deposit]
    n = len(judged)
    n_cross = len(crosschecked)
    return {
        "n": n,
        "n_ok": len(ok),
        "hangs": len(hung),
        "hang_indices": [r.get("index") for r in hung],
        "share_hang": (len(hung) / n) if n else float("nan"),
        "share_hang_ci": wilson_interval(len(hung), n),
        "unjudged": len(unjudged),
        "unjudged_indices": [r.get("index") for r in unjudged],
        # --- the crosscheck, NOT the source ---
        "crosschecked": n_cross,
        "unmeasured": len(unmeasured),
        "unmeasured_indices": [r.get("index") for r in unmeasured],
        "with_open_basket": len(with_open),
        "share_open": (len(with_open) / n_cross) if n_cross else float("nan"),
        "share_open_ci": wilson_interval(len(with_open), n_cross),
        "disagree": len(disagree),
        "disagree_indices": [r.get("index") for r in disagree],
        "disagree_rows": [{"index": r.get("index"),
                           "column": bool(hang_from_column(r)),
                           "open_cycles": open_baskets(r),
                           "hang": float(r.get("hang") or 0.0)}
                          for r in disagree],
        "over_1pct": len(over1),
        "share_over_1pct": (len(over1) / n) if n else float("nan"),
        "share_over_1pct_ci": wilson_interval(len(over1), n),
        "over_5pct": len(over5),
        "share_over_5pct": (len(over5) / n) if n else float("nan"),
        "share_over_5pct_ci": wilson_interval(len(over5), n),
    }


def floor_breach_stats(records: list[dict], reference_floor: float) -> dict:
    """P(the account's worst floating goes deeper than a floor that was NOT
    fitted on this path), per quarter - one path IS one quarter.

    TWO constructions, both reported, because they answer slightly
    different questions:
      * "reference": the floor the lab would actually have set, fitted on
        the ONE real observation of this window. This is the number the
        ruin arithmetic wants - it is the probability that capital sized
        from history proves too small on a rearranged path.
      * "loo" (leave-one-out): for each path, the floor fitted on the worst
        floating and margin peak of ALL OTHER paths. Answers the same
        question with the bootstrap itself as the only prior - stricter,
        because the worst of N-1 resampled paths is deeper than one
        historical path.
    """
    ok = [r for r in records if r.get("ok") and (r.get("floors") or {}).get("combined")]
    n = len(ok)
    fmin = np.array([abs(float(r["floors"]["combined"]["worst_floating"])) for r in ok])
    marg = np.array([float(r["floors"]["combined"]["margin_peak"]) for r in ok])
    breach_ref = [i for i in range(n) if fmin[i] > reference_floor]
    loo = []
    for i in range(n):
        others_f = np.delete(fmin, i)
        others_m = np.delete(marg, i)
        if not others_f.size:
            continue
        floor_i = (float(others_f.max()) + 0.5 * float(others_m.max())) * 1.25
        if fmin[i] > floor_i:
            loo.append(i)
    out = {"n": n,
           "reference_floor": reference_floor,
           "breaches_reference": len(breach_ref),
           "breach_indices_reference": [ok[i]["index"] for i in breach_ref],
           "p_quarter_reference": (len(breach_ref) / n) if n else float("nan"),
           "ci_reference": wilson_interval(len(breach_ref), n),
           "breaches_loo": len(loo),
           "breach_indices_loo": [ok[i]["index"] for i in loo],
           "p_quarter_loo": (len(loo) / n) if n else float("nan"),
           "ci_loo": wilson_interval(len(loo), n)}
    for tag in ("reference", "loo"):
        p = out[f"p_quarter_{tag}"]
        lo, hi = out[f"ci_{tag}"]
        out[f"p_month_{tag}"] = quarterly_to_monthly(p) if p == p else float("nan")
        out[f"p_month_ci_{tag}"] = (quarterly_to_monthly(lo), quarterly_to_monthly(hi))
        if out[f"breaches_{tag}"] == 0 and n:
            out[f"rule_of_three_quarter_{tag}"] = rule_of_three(n)
            out[f"rule_of_three_month_{tag}"] = quarterly_to_monthly(rule_of_three(n))
    return out


def rank_of(value: float, values: list[float]) -> float:
    """Share of the sample at or below `value` - used to mark the two real
    observations on the bootstrap distribution."""
    if not values:
        return float("nan")
    a = np.asarray(values, dtype=np.float64)
    return float((a <= value).sum()) / a.size


# ==========================================================================
# 6. CHECKPOINT / RESUME
# ==========================================================================

def load_checkpoint(path: str) -> dict:
    if not os.path.exists(path):
        return {"meta": {}, "paths": {}}
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {"meta": {}, "paths": {}}
    doc.setdefault("meta", {})
    doc.setdefault("paths", {})
    return doc


def save_checkpoint(path: str, doc: dict) -> None:
    """tmp + os.replace: a half-written checkpoint after a kill would make a
    resumed run silently skip a path it never actually ran."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def pending_indices(doc: dict, n_paths: int, retry_failed: bool = True) -> list[int]:
    """Which path indices still need running. A path recorded with an ERROR
    is retried by default (an infrastructure death is not a result), but it
    stays in the checkpoint either way so the report can name it."""
    todo = []
    for i in range(n_paths):
        rec = (doc.get("paths") or {}).get(str(i))
        if rec is None:
            todo.append(i)
        elif not rec.get("ok") and retry_failed:
            todo.append(i)
    return todo


# ==========================================================================
# 7. REPORT
# ==========================================================================

def _fmt_pct(x: float) -> str:
    return "н/д" if x != x else f"{100.0 * x:.1f}%"


def _m(x: float, width: int = 0) -> str:
    """Money with a THIN space as the thousands separator - never a comma
    inside a number (it reads as a decimal point to half the world) and
    never a non-ASCII glyph next to a digit (CLAUDE.md's standing rule)."""
    if x is None or x != x:
        return "н/д"
    return f"{x:>{width},.0f}".replace(",", " ") if width else f"{x:,.0f}".replace(",", " ")


def build_report(doc: dict, deposit: float) -> str:
    meta = doc.get("meta") or {}
    records = [doc["paths"][k] for k in sorted(doc.get("paths") or {}, key=int)]
    ok = [r for r in records if r.get("ok")]
    bad = [r for r in records if not r.get("ok")]
    nets = [float(r["net_profit_liquidation"]) for r in ok
            if r.get("net_profit_liquidation") is not None]
    floors = [float(r["floors"]["combined"]["floor_so50"]) for r in ok
              if (r.get("floors") or {}).get("combined")]
    fmins = [abs(float(r["floors"]["combined"]["worst_floating"])) for r in ok
             if (r.get("floors") or {}).get("combined")]
    hangs = [abs(float(r.get("hang") or 0.0)) for r in ok]

    real_floor = (abs(REAL_ORIGINAL_FMIN) + 0.5 * REAL_ORIGINAL_MARGIN_PEAK) * 1.25
    hs = hang_stats(records, deposit)
    fb = floor_breach_stats(records, real_floor)
    d_net = percentiles(nets)
    d_floor = percentiles(floors)
    d_fmin = percentiles(fmins)

    L: list[str] = []
    A = L.append
    A("Т4: БЛОЧНЫЙ БУТСТРЕП ОКНА fold7 - распределение вместо двух наблюдений")
    A("=" * 78)
    A(f"конфиг {meta.get('run_id')} на {meta.get('symbol')}, окно "
      f"{meta.get('window_from')}..{meta.get('window_to')} (квартал), "
      f"депозит {_m(deposit)} $")
    A(f"блок {meta.get('block_days')} дней, разыгранных путей заказано "
      f"{meta.get('paths_requested')}, посчитано {len(ok)}, отказов {len(bad)}")
    A(f"рецепт прогона: копилка, своп+комиссия, задержка 0/0, плечо 1:500, "
      f"стоп-аут+усечение (тот же вызов, что у scripts/hang_side.py)")
    A(f"собрано: {meta.get('finished_at') or '-'}")
    A("")

    A("-" * 78)
    A("1. РАСПРЕДЕЛЕНИЕ ИТОГА ПУТИ (net_profit_liquidation, $)")
    A("")
    if d_net:
        A(f"  минимум  {_m(d_net['min'], 12)}")
        A(f"  p10      {_m(d_net['p10'], 12)}")
        A(f"  медиана  {_m(d_net['median'], 12)}")
        A(f"  p90      {_m(d_net['p90'], 12)}")
        A(f"  максимум {_m(d_net['max'], 12)}")
        A(f"  среднее  {_m(d_net['mean'], 12)}   путей {d_net['n']}")
        A("")
        A("  ДВА РЕАЛЬНЫХ НАБЛЮДЕНИЯ НА ЭТОМ ЖЕ РАСПРЕДЕЛЕНИИ:")
        A(f"    исходная лента   net_liq {_m(REAL_ORIGINAL_NET_LIQ, 10)}  "
          f"-> перцентиль {100 * rank_of(REAL_ORIGINAL_NET_LIQ, nets):.0f}")
        A(f"    инвертированная  net_liq {_m(REAL_INVERTED_NET_LIQ, 10)}  "
          f"-> перцентиль {100 * rank_of(REAL_INVERTED_NET_LIQ, nets):.0f}")
    else:
        A("  НЕТ ДАННЫХ: ни один путь не досчитан")
    A("")

    A("-" * 78)
    A("2. ЧАСТОТА ВИСЯКА (путь = квартал)")
    A("")
    # T-055: главный счёт - КОЛОНКА ВИСЯК, корзины идут отдельной сверкой.
    # См. докстринги hang_from_column / hang_from_open_cycles.
    lo, hi = hs["share_hang_ci"]
    A(f"  путей с ВИСЯКОМ на срезе (net_liq != net): {hs['hangs']} из "
      f"{hs['n']} = {_fmt_pct(hs['share_hang'])} "
      f"(Уилсон 95%: {_fmt_pct(lo)}..{_fmt_pct(hi)})")
    if hs["unjudged"]:
        A(f"  путей, которые нечем судить (нет net/net_liq): {hs['unjudged']} "
          f"{hs['unjudged_indices']} - они НЕ в знаменателе")
    lo, hi = hs["share_over_1pct_ci"]
    A(f"  висяк глубже 1% депозита ({_m(0.01 * deposit)} $): {hs['over_1pct']} "
      f"= {_fmt_pct(hs['share_over_1pct'])} "
      f"(Уилсон 95%: {_fmt_pct(lo)}..{_fmt_pct(hi)})")
    lo, hi = hs["share_over_5pct_ci"]
    A(f"  висяк глубже 5% депозита ({_m(0.05 * deposit)} $): {hs['over_5pct']} "
      f"= {_fmt_pct(hs['share_over_5pct'])} "
      f"(Уилсон 95%: {_fmt_pct(lo)}..{_fmt_pct(hi)})")
    if hangs:
        dh = percentiles(hangs)
        A(f"  глубина висяка $: медиана {_m(dh['median'])}, p90 {_m(dh['p90'])}, "
          f"максимум {_m(dh['max'])}")
        A(f"  для сравнения: висяк реального fold7 = "
          f"{_m(abs(REAL_ORIGINAL_NET_LIQ - REAL_ORIGINAL_NET))} $")
    A(f"  стоп-аутов на депозите {_m(deposit)} $: "
      f"{sum(1 for r in ok if r.get('stop_out_breached'))} из {len(ok)}")
    A("")
    # СВЕРКА, а не источник. Печатается ВСЕГДА, в том числе когда сверять
    # нечем: «корзины не разобраны» обязано быть видно отдельным числом,
    # иначе оно снова притворится нулём висяков (T-054 -> T-055).
    A("  СВЕРКА ПО КОРЗИНАМ (open_cycles/per_side, независимый источник):")
    A(f"    корзины разобраны: {hs['crosschecked']} из {hs['n_ok']} путей")
    A(f"    путей с ОТКРЫТОЙ корзиной по корзинам: {hs['with_open_basket']} "
      f"из {hs['crosschecked']} = {_fmt_pct(hs['share_open'])}")
    if hs["unmeasured"]:
        A(f"    корзины НЕ разобраны: {hs['unmeasured']} путей "
          f"{hs['unmeasured_indices']} - по ним независимой сверки НЕТ.")
        A("    Это не «висяков нет»: пустая разбивка рядом с сотнями сделок -")
        A("    сломанный прибор. Ровно эта подмена и напечатала в переписи")
        A("    Т4b «0 из 18 = 0.0%» под порогом разорения.")
    if hs["disagree"]:
        A(f"    РАСХОЖДЕНИЕ с колонкой висяк: {hs['disagree']} путей -")
        for d in hs["disagree_rows"]:
            A(f"      путь {d['index']:02d}: колонка висяк "
              f"{'ДА' if d['column'] else 'нет'}, корзины "
              f"{'ДА' if d['open_cycles'] else 'нет'} "
              f"(висяк {_m(d['hang'])} $, открытых корзин {d['open_cycles']})")
    elif hs["crosschecked"]:
        A("    расхождений с колонкой висяк нет")
    A("")

    A("-" * 78)
    A("3. КАПИТАЛЬНЫЙ ПОЛ ПУТИ (so50, стороны сложены; ПОДОГНАН ПОД СВОЙ ПУТЬ)")
    A("")
    if d_floor:
        A(f"  минимум  {_m(d_floor['min'], 12)}")
        A(f"  p10      {_m(d_floor['p10'], 12)}")
        A(f"  медиана  {_m(d_floor['median'], 12)}")
        A(f"  p90      {_m(d_floor['p90'], 12)}")
        A(f"  максимум {_m(d_floor['max'], 12)}")
        A(f"  худшая плавающая пути (|мин|): медиана {_m(d_fmin['median'])}, "
          f"максимум {_m(d_fmin['max'])}")
        A("")
        A("  ЭТИ ПОЛЫ НЕЛЬЗЯ СРАВНИВАТЬ МЕЖДУ ПУТЯМИ КАК ОЦЕНКИ ОДНОЙ ВЕЛИЧИНЫ:")
        A("  каждый подогнан по худшей плавающей СВОЕГО пути, то есть это")
        A("  выборка из распределения подгонки, а не N измерений одного пола.")
        A("")
        A(f"  РЕАЛЬНЫЙ fold7 на этом же распределении: худшая плавающая "
          f"{_m(REAL_ORIGINAL_FMIN)} $")
        A(f"  (перцентиль {100 * rank_of(abs(REAL_ORIGINAL_FMIN), fmins):.0f} "
          f"среди |худших плавающих| путей), его пол so50 = {_m(real_floor)} $.")
    else:
        A("  НЕТ ДАННЫХ")
    A("")

    A("-" * 78)
    A("4. ЧИСЛО ДЛЯ АРИФМЕТИКИ РАЗОРЕНИЯ: P(висяк глубже пола) за квартал")
    A("")
    A("  СОБЫТИЕ: худшая плавающая счёта на пути ушла глубже пола, который")
    A("  на ЭТОМ пути не подгонялся. Путь = квартал, поэтому доля путей и")
    A("  есть квартальная вероятность.")
    A("")
    A(f"  (а) пол задан ОДНИМ реальным наблюдением ({_m(real_floor)} $) - "
      f"так лаборатория и выставляет капитал:")
    lo, hi = fb.get("ci_reference", (float("nan"), float("nan")))
    A(f"      пробоев {fb.get('breaches_reference')} из {fb.get('n')} = "
      f"{_fmt_pct(fb.get('p_quarter_reference', float('nan')))} за квартал "
      f"(Уилсон 95%: {_fmt_pct(lo)}..{_fmt_pct(hi)})")
    mlo, mhi = fb.get("p_month_ci_reference", (float("nan"), float("nan")))
    A(f"      в месяц: {_fmt_pct(fb.get('p_month_reference', float('nan')))} "
      f"(95%: {_fmt_pct(mlo)}..{_fmt_pct(mhi)})")
    if "rule_of_three_month_reference" in fb:
        A(f"      ноль событий -> правило трёх: p <= "
          f"{_fmt_pct(fb['rule_of_three_quarter_reference'])} за квартал = "
          f"{_fmt_pct(fb['rule_of_three_month_reference'])} в месяц")
    A("")
    A("  (б) пол выставлен ПО ОСТАЛЬНЫМ путям (leave-one-out) - тот же")
    A("      вопрос, но с бутстрепом в роли единственного априори:")
    lo, hi = fb.get("ci_loo", (float("nan"), float("nan")))
    A(f"      пробоев {fb.get('breaches_loo')} из {fb.get('n')} = "
      f"{_fmt_pct(fb.get('p_quarter_loo', float('nan')))} за квартал "
      f"(Уилсон 95%: {_fmt_pct(lo)}..{_fmt_pct(hi)})")
    mlo, mhi = fb.get("p_month_ci_loo", (float("nan"), float("nan")))
    A(f"      в месяц: {_fmt_pct(fb.get('p_month_loo', float('nan')))} "
      f"(95%: {_fmt_pct(mlo)}..{_fmt_pct(mhi)})")
    if "rule_of_three_month_loo" in fb:
        A(f"      ноль событий -> правило трёх: p <= "
          f"{_fmt_pct(fb['rule_of_three_quarter_loo'])} за квартал = "
          f"{_fmt_pct(fb['rule_of_three_month_loo'])} в месяц")
    A("")
    A(f"  ПОРОГ ИЗ scripts/ruin_math.py: p* = r/L = "
      f"{_fmt_pct(P_STAR_MONTHLY)} в месяц при 4.5%/мес и потере 80% "
      f"капитала, то есть одно разорение в "
      f"{1 / P_STAR_MONTHLY:.0f} мес.")
    p_m = fb.get("p_month_reference", float("nan"))
    mlo, mhi = fb.get("p_month_ci_reference", (float("nan"), float("nan")))
    if p_m == p_m:
        if mhi < P_STAR_MONTHLY:
            A("  ВЕСЬ доверительный интервал ниже порога - наблюдения "
              "СОВМЕСТИМЫ с прибыльностью на дистанции.")
        elif mlo > P_STAR_MONTHLY:
            A("  ВЕСЬ доверительный интервал ВЫШЕ порога - на этом окне "
              "стратегия не окупает свой хвост.")
        else:
            A("  Интервал НАКРЫВАЕТ порог - выборки не хватает, чтобы "
              "отличить прибыльную от убыточной.")
    A("")

    A("-" * 78)
    A("5. ОГРАНИЧЕНИЯ (весят больше результата)")
    A("")
    A("  * ТРЕНД РАЗРУШЕН. Блочный бутстреп предполагает ОБМЕНИВАЕМОСТЬ")
    A("    блоков. В окне fold7 сидит стойкий рост золота (лестница продаж")
    A("    растянута на ~40 $ цены, а цена ушла на ~668 $), и перестановка")
    A("    блоков этот тренд уничтожает: пересобранный мир МЕНЕЕ трендов,")
    A("    чем настоящий. Значит полученная P(висяк) - НИЖНЯЯ ГРАНИЦА для")
    A("    трендового режима, а не прогноз. Число «сколько висяков в год")
    A("    ждать на растущем золоте» отсюда НЕ следует.")
    A("  * ПОЛЫ ПОДОГНАНЫ. Пол каждого пути посчитан по худшей плавающей")
    A("    этого же пути (раздел 3) - сравнивать их между путями как оценки")
    A("    одной величины нельзя, и ни один из них не гарантия.")
    A("  * ФИКТИВНЫЙ КАЛЕНДАРЬ. Пути разложены на выдуманные будни: свопы")
    A("    (в том числе тройной в ночь на четверг) и недельное окно бота")
    A("    приходятся не туда, где они были в источнике. Тот же класс")
    A("    искажения, что у синтетического стенда (LAB_MANUAL).")
    A("  * ШВЫ БЛОКОВ. Стык двух блоков - это скачок цены, которого в")
    A("    источнике не было; пауза на стыке обрезана до "
      f"{int(DEFAULT_MAX_GAP_SEC)} с. На 3 месяца")
    A("    приходится ~20 таких швов; они добавляют разрывов, которых в")
    A("    реальной ленте меньше.")
    A("  * ОДНО ОКНО, ОДИН КОНФИГ. Всё сказанное относится к fold7 и к")
    A("    конфигу 73730c78 на депозите $1M, и ни к чему другому.")
    A("")

    A("-" * 78)
    A("6. ЧТО НЕ ПОСЧИТАЛОСЬ")
    A("")
    if bad:
        for r in bad:
            A(f"  путь {r.get('index'):02d} ({r.get('symbol')}): "
              f"{(r.get('error') or 'причина не записана')[:110]}")
    else:
        A("  отказов нет - все заказанные пути досчитаны")
    A("")

    A("-" * 78)
    A("7. ПУТИ ПОШТУЧНО")
    A("")
    A(f"  {'путь':>4} {'net':>9} {'net_liq':>11} {'висяк':>11} {'сделок':>7} "
      f"{'откр':>5} {'худш.плав':>11} {'пол so50':>10} {'сек':>6}")
    for r in records:
        if not r.get("ok"):
            A(f"  {r.get('index'):>4} {'ОТКАЗ':>9}")
            continue
        f = (r.get("floors") or {}).get("combined") or {}
        A(f"  {r['index']:>4} {_m(r.get('net_profit') or 0, 9)} "
          f"{_m(r.get('net_profit_liquidation') or 0, 11)} "
          f"{_m(r.get('hang') or 0, 11)} {r.get('trades') or 0:>7} "
          f"{r.get('open_cycles') or 0:>5} "
          f"{_m(f.get('worst_floating') or 0, 11)} "
          f"{_m(f.get('floor_so50') or 0, 10)} {r.get('seconds') or 0:>6.0f}")
    A("")
    A("  висяк = net_liq - net (плавающий результат незакрытых корзин на "
      "срезе);")
    A("  худш.плав и пол so50 - по сумме сторон "
      "((|худшая плавающая| + 0.5 x пик маржи) x 1.25).")
    return "\n".join(L) + "\n"


# ==========================================================================
# 8. CLI
# ==========================================================================

def load_config(catalog_dir: str, run_id: str) -> dict:
    """Same tolerant lookup scripts/hang_side.py uses."""
    for p in glob.glob(os.path.join(catalog_dir, "*.json")):
        if run_id in os.path.basename(p):
            return json.load(open(p, encoding="utf-8"))["config"]
    for p in glob.glob(os.path.join(catalog_dir, "*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:                                        # noqa: BLE001
            continue
        if d.get("run_id") == run_id:
            return d["config"]
    raise SystemExit(f"конфиг {run_id} не найден в {catalog_dir}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Т4: блочный бутстреп одного окна walk-forward")
    ap.add_argument("--catalog", default=os.path.join(
        ROOT, "run_catalog", "T42_XAUUSD_1M", "fold7_IS"))
    ap.add_argument("--run-id", default="73730c78")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--from", dest="date_from", default="2025-09-01")
    ap.add_argument("--to", dest="date_to", default="2025-12-01")
    ap.add_argument("--deposit", type=float, default=1_000_000.0)
    ap.add_argument("--direction", choices=["both", "buy", "sell"], default="both")
    ap.add_argument("--paths", type=int, default=30)
    ap.add_argument("--block-days", type=int, default=DEFAULT_BLOCK_DAYS)
    ap.add_argument("--lead-in-days", type=int, default=DEFAULT_LEAD_IN_DAYS)
    ap.add_argument("--grace-days", type=int, default=DEFAULT_GRACE_DAYS)
    ap.add_argument("--anchor", default=DEFAULT_ANCHOR)
    ap.add_argument("--max-gap-sec", type=float, default=DEFAULT_MAX_GAP_SEC)
    ap.add_argument("--seed", type=int, default=4,
                    help="базовое зерно; путь N получает seed ^ N")
    ap.add_argument("--workers", type=int, default=2,
                    help="сколько путей считать одновременно (2-3, не больше: "
                         "на машине живут walk-forward драйверы и кампания)")
    ap.add_argument("--cache-dir", default=os.path.join(ROOT, "tick_cache"))
    ap.add_argument("--out-dir", default=os.path.join(ROOT, DEFAULT_OUT_DIR))
    ap.add_argument("--keep-tapes", action="store_true",
                    help="не удалять ленту пути после прогона (~1 ГБ каждая)")
    ap.add_argument("--keep-stage", action="store_true")
    ap.add_argument("--restart", action="store_true",
                    help="начать заново, забыв чекпойнт")
    ap.add_argument("--report-only", action="store_true",
                    help="только пересобрать отчёт из paths.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    out_dir = args.out_dir
    os.makedirs(out_dir, exist_ok=True)
    ckpt_path = os.path.join(out_dir, "paths.json")
    report_path = os.path.join(out_dir, "report.txt")
    stage_dir = os.path.join(out_dir, "_stage")
    tapes_dir = os.path.join(out_dir, "_tapes")

    def log(msg):
        print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)

    if args.report_only:
        doc = load_checkpoint(ckpt_path)
        text = build_report(doc, args.deposit)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(text)
        print(text)
        log(f"отчёт -> {report_path}")
        return 0

    date_from = datetime.fromisoformat(args.date_from)
    date_to = datetime.fromisoformat(args.date_to)
    window_days = (date_to - date_from).days
    if window_days <= args.block_days:
        raise SystemExit("ОТКАЗ: окно короче блока")

    cfg = load_config(args.catalog, args.run_id)
    pip_size = tick_cache.load_pip_size(args.symbol, cache_dir=args.cache_dir)
    spec_path = os.path.join(args.cache_dir, args.symbol, "spec.json")
    if not os.path.exists(spec_path):
        raise SystemExit(f"ОТКАЗ: нет spec.json символа: {spec_path}")
    with open(spec_path, encoding="utf-8") as f:
        src_spec = json.load(f)

    doc = load_checkpoint(ckpt_path)
    if args.restart:
        doc = {"meta": {}, "paths": {}}
    doc["meta"].update({
        "tool": "scripts/block_bootstrap.py", "version": 1,
        "catalog": args.catalog, "run_id": args.run_id, "symbol": args.symbol,
        "window_from": args.date_from, "window_to": args.date_to,
        "deposit": args.deposit, "direction": args.direction,
        "paths_requested": args.paths, "block_days": args.block_days,
        "lead_in_days": args.lead_in_days, "grace_days": args.grace_days,
        "anchor": args.anchor, "seed": args.seed,
        "max_gap_sec": args.max_gap_sec,
        "started_at": doc["meta"].get("started_at")
        or datetime.now().isoformat(timespec="seconds"),
    })

    # ---- stage the source once -----------------------------------------
    if not os.path.exists(os.path.join(stage_dir, "stage.json")):
        src_path = locate_source_parquet(args.symbol, date_from, date_to,
                                         args.cache_dir)
        log(f"[stage] источник: {os.path.basename(src_path)}")
        if args.dry_run:
            log("[dry-run] нарезка источника пропущена")
        else:
            stage_source_days(src_path, date_from, date_to, stage_dir, log=log)
    n_source_days = (StagedDays(stage_dir).n_days
                     if os.path.exists(os.path.join(stage_dir, "stage.json"))
                     else window_days)
    source_meta = {"source_symbol": args.symbol,
                   "source_window": {"from": args.date_from, "to": args.date_to},
                   "source_days": n_source_days}

    plans = [build_plan(i, args.symbol, n_source_days, args.block_days,
                        args.anchor, args.lead_in_days, window_days,
                        args.grace_days, args.seed ^ (i + 1), args.max_gap_sec)
             for i in range(args.paths)]
    doc["meta"]["plans"] = [{"index": p.index, "symbol": p.symbol_out,
                             "seed": p.seed,
                             "block_starts": p.block_starts[:12],
                             "window": [p.window_from, p.window_to]}
                            for p in plans]

    todo = pending_indices(doc, args.paths)
    log(f"путей заказано {args.paths}, уже посчитано "
        f"{args.paths - len(todo)}, к расчёту {len(todo)}")
    if args.dry_run:
        for p in plans[:3]:
            log(f"  план {p.index:02d}: {p.symbol_out} "
                f"{p.window_from}..{p.window_to} (лента с {p.tape_from} "
                f"по {p.fetch_to}), блоков в плане {len(p.block_starts)}, "
                f"первые старты {p.block_starts[:6]}")
        return 0

    os.makedirs(tapes_dir, exist_ok=True)
    jobs = [{"plan": plans[i].__dict__, "config": cfg, "deposit": args.deposit,
             "direction": args.direction, "stage_dir": stage_dir,
             "tapes_dir": tapes_dir, "pip_size": pip_size,
             "source_meta": source_meta, "main_cache": args.cache_dir,
             "src_spec": src_spec, "keep_tapes": args.keep_tapes}
            for i in todo]

    save_checkpoint(ckpt_path, doc)
    t0 = time.perf_counter()
    done = 0
    if jobs:
        workers = max(1, min(args.workers, len(jobs)))
        log(f"пул {workers} процессов; чекпойнт после каждого пути -> {ckpt_path}")
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(run_path, j): j["plan"]["index"] for j in jobs}
            for fut in as_completed(futs):
                idx = futs[fut]
                try:
                    rec = fut.result()
                except BaseException as e:                       # noqa: BLE001
                    rec = {"index": idx, "ok": False,
                           "error": f"пул: {type(e).__name__}: {e}"}
                doc["paths"][str(idx)] = rec
                done += 1
                save_checkpoint(ckpt_path, doc)
                if rec.get("ok"):
                    log(f"путь {idx:02d} готов: net {rec.get('net_profit')} | "
                        f"net_liq {rec.get('net_profit_liquidation')} | "
                        f"висяк {rec.get('hang')} | открытых "
                        f"{rec.get('open_cycles')} | {rec.get('seconds')} с "
                        f"[{done}/{len(jobs)}]")
                else:
                    log(f"путь {idx:02d} ОТКАЗ: {str(rec.get('error'))[:160]} "
                        f"[{done}/{len(jobs)}]")

    doc["meta"]["finished_at"] = datetime.now().isoformat(timespec="seconds")
    doc["meta"]["wall_seconds"] = round(time.perf_counter() - t0, 1)
    save_checkpoint(ckpt_path, doc)

    text = build_report(doc, args.deposit)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    log(f"отчёт -> {report_path}")
    log(f"пути  -> {ckpt_path}")

    if not args.keep_stage and all(
            (doc["paths"].get(str(i)) or {}).get("ok") for i in range(args.paths)):
        shutil.rmtree(stage_dir, ignore_errors=True)
        shutil.rmtree(tapes_dir, ignore_errors=True)
        for p in plans:
            shutil.rmtree(os.path.join(args.cache_dir, p.symbol_out),
                          ignore_errors=True)
        log("промежуточные ленты, нарезка источника и синтетические spec-каталоги убраны")
    return 0


if __name__ == "__main__":
    sys.exit(main())
