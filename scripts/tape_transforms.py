# -*- coding: utf-8 -*-
"""Tape transforms (T53): TIME-REVERSED and PRICE-INVERTED synthetic tapes.

Takes a (symbol, window) from the local tick cache and emits synthetic
cache entries (ticks parquet + M1 bars parquet + quality sidecar + pip
size + manifest) that the engine can eat through the ordinary
tick_cache loaders pointed at the output cache dir. Farm campaigns over
these tapes come later (after T42 frees the farm) - this module is the
generator only.

TRANSFORM DEFINITIONS
=====================

REVERSED (symbol suffix ".rev")
    The mid-price path is reversed in time: volatility clustering
    survives, trend directions flip - free "new" trends for stressing a
    config that may be fitted to the historical path. Each tick keeps
    its ORIGINAL spread magnitude: bid/ask are rebuilt as
    mid -+ spread/2 around the reversed mid path, which is arithmetically
    identical to keeping every (bid, ask) PAIR intact and only reversing
    the order of the pairs - that is what the code does, so per-tick
    prices survive a double reversal bit-exactly.
    Timestamps are re-laid monotonically onto a fictitious WEEKDAY
    calendar: the original inter-tick deltas are preserved, any delta
    above --max-gap-sec (default 1800 s, safely under the 60-min
    hole-detector threshold) is capped to it - this is the weekend-join
    rule of the synthetic-cache stand generalized: a spliced tape must
    not reproduce multi-hour dead air in the middle of a fictitious
    week. When the running clock would enter Saturday it jumps 48 h to
    Monday, so the tape carries NO Sat/Sun ticks (fictitious weekends
    break the engine's weekly window, see LAB_MANUAL "Synthetic cache")
    and the resulting wall gap starts on a Friday with ~48 h duration,
    which the cache's gap detector recognizes as an ordinary weekly
    closure. The anchor date is IN THE PAST (default Monday 2020-01-06,
    before any cached real data) because tick_cache clamps future
    date_to to "today" and would break the cache-key round trip.

INVERTED (symbol suffix ".inv")
    Prices are mirrored around the window's first mid:
        p' = 2*p0 - p
    computed exactly in integer POINT units (point = pip/10):
        bid'_i = S - ask_i,  ask'_i = S - bid_i,  S = bid0_i + ask0_i
    which keeps the pip scale, the spread structure (spread'_i ==
    spread_i exactly) and buy/sell symmetry, and makes DOUBLE
    INVERSION an exact identity in integer space (S is self-conjugate:
    the inverted tape's first mid equals the original first mid).
    A true reciprocal inversion p' = 1/p was considered and REJECTED:
    it changes pip economics - a fixed pip of 0.0001 corresponds to a
    non-constant relative move on the reciprocal scale, so grid step /
    TP distances measured in pips would no longer mean what they mean
    on the source tape; the mirror keeps pip arithmetic intact.
    Timestamps are NOT re-dated (the source calendar is already real
    weekdays), so swaps stay on the true calendar for this transform.
    GUARD: if the mirror would push any price to <= 0 (possible for
    cheap symbols over long windows), the generator refuses loudly
    BEFORE writing anything.

KNOWN, ACCEPTED DISTORTIONS (document, do not fight)
====================================================
- SWAPS follow the FICTITIOUS calendar of a re-dated tape: rollover
  nights (and the triple Wednesday night) land wherever the re-laid
  clock says, not where the source history had them. Same class of
  distortion the synthetic-cache stand measures to the cent.
- Gap capping (REVERSED) compresses every quiet spell longer than
  --max-gap-sec (daily rollover breaks ~65 min on some symbols become
  30 min): fewer no-tick midnights than the source had.
- Intraday gates / daily close / weekly window bind to the fictitious
  clock of the re-dated tape.
- M1 bars are built FROM THE TRANSFORMED TICK STREAM itself (bid OHLC,
  the same construction the synthetic stand uses), because the candle
  filter must read bars from the same splice; they are not transformed
  copies of the source bars.
- Float caveat: prices are emitted as point-grid doubles
  (int * point). Source quotes are on that grid already; a source
  double that is not bit-identical to its grid representation (sub-ulp
  difference) round-trips to the grid value, not to its own bits.

ROUND-TRIP GUARANTEES (tested in tests/test_tape_transforms.py)
    reverse(reverse(tape)) == tape on every (bid, ask) pair, bit-exact,
        modulo the re-dated timestamps;
    invert(invert(tape)) == tape exactly (integer-space identity),
        timestamps untouched;
    both transforms preserve the tick COUNT of the source window.

CLI
===
python -X utf8 scripts/tape_transforms.py EURUSD --from 2025-01-06 --to 2025-01-09 \
    --transform both --out-tag SMOKE_JAN25 [--engine-smoke]

Output layout (traceable, isolated from the real cache):
run_catalog/TAPE_TRANSFORMS/<out-tag>/
    manifest.json                     source window, transform, params
    smoke_report.txt                  (only with --engine-smoke)
    tick_cache/                       standalone cache_dir for the engine
        <SYM.rev>_<from>_<to>_<hash>.parquet (+ .quality.json)
        <SYM.rev>_M1_..._rates.parquet
        pip_sizes.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from python_bridge import tick_cache  # noqa: E402

NS_SEC = 1_000_000_000
NS_MIN = 60 * NS_SEC
NS_DAY = 86_400 * NS_SEC
_GAP_THRESHOLD_SEC = 3600.0          # mirror of tick_cache's 60-min hole detector
_WEEKEND_MIN_H, _WEEKEND_MAX_H = 40.0, 58.0
_STAGE_CHUNK_ROWS = 1_048_576        # ~24 MB per staged (time, bid, ask) chunk

DEFAULT_ANCHOR = "2020-01-06"        # Monday, in the past (see module docstring)
DEFAULT_MAX_GAP_SEC = 1800.0
DEFAULT_OUT_ROOT = os.path.join("run_catalog", "TAPE_TRANSFORMS")


# --------------------------------------------------------------- primitives

def weekday_of_ns(t_ns) -> np.ndarray:
    """Vectorized weekday (Mon=0..Sun=6) of int64 epoch-nanosecond times.
    1970-01-01 was a Thursday (weekday 3)."""
    days = np.asarray(t_ns, dtype=np.int64) // NS_DAY
    return ((days + 3) % 7).astype(np.int64)


def to_points(prices: np.ndarray, point: float) -> np.ndarray:
    """Prices -> integer point units, refusing if they are not on the grid."""
    scaled = np.asarray(prices, dtype=np.float64) / point
    ints = np.rint(scaled)
    dev = float(np.max(np.abs(scaled - ints))) if len(scaled) else 0.0
    if dev > 0.25:
        raise SystemExit(
            f"ОТКАЗ: цены не лежат на сетке пункта {point:g} "
            f"(максимальное отклонение {dev:.3f} пункта) - проверьте pip_size символа"
        )
    return ints.astype(np.int64)


class WeekdayTimeline:
    """Lays inter-tick deltas monotonically onto a fictitious weekday
    calendar: every delta is capped at max_gap_ns, and whenever the
    running clock enters Saturday it jumps 48 h to Monday (no Sat/Sun
    timestamps ever emitted). Stateful across chunks."""

    def __init__(self, anchor_ns: int, max_gap_ns: int):
        if int(weekday_of_ns(np.array([anchor_ns]))[0]) >= 5:
            raise SystemExit("ОТКАЗ: якорная дата попадает на выходной - нужен будний день")
        if max_gap_ns >= NS_DAY:
            raise SystemExit("ОТКАЗ: --max-gap-sec должен быть меньше суток")
        self._cursor = int(anchor_ns)
        self._max_gap = int(max_gap_ns)
        self._first = True
        self.capped_gaps = 0
        self.weekend_joins = 0

    def lay(self, deltas_ns: np.ndarray) -> np.ndarray:
        d = np.asarray(deltas_ns, dtype=np.int64).copy()
        if len(d) == 0:
            return d
        if self._first:
            d[0] = 0
            self._first = False
        np.clip(d, 0, None, out=d)
        self.capped_gaps += int((d > self._max_gap).sum())
        np.clip(d, None, self._max_gap, out=d)
        times = self._cursor + np.cumsum(d)
        # weekend skip: capped deltas (< 1 day) can only ENTER a weekend
        # through Saturday; +48h maps Sat->Mon and preserves monotonicity
        while True:
            wd = weekday_of_ns(times)
            bad = np.flatnonzero(wd >= 5)
            if not len(bad):
                break
            times[bad[0]:] += 2 * NS_DAY
            self.weekend_joins += 1
        self._cursor = int(times[-1])
        return times


def reverse_tape(df: pd.DataFrame, anchor: datetime | str = DEFAULT_ANCHOR,
                 max_gap_sec: float = DEFAULT_MAX_GAP_SEC) -> pd.DataFrame:
    """In-memory REVERSED transform (the streaming writer uses the same
    primitives chunk-wise). Keeps every (bid, ask) pair bit-exact, only
    reverses their order and re-lays timestamps onto weekdays."""
    t = df["time"].values.astype("datetime64[ns]").astype(np.int64)
    rb = df["bid"].to_numpy()[::-1].copy()
    ra = df["ask"].to_numpy()[::-1].copy()
    rt = t[::-1]
    deltas = np.concatenate(([0], rt[:-1] - rt[1:]))
    tl = WeekdayTimeline(int(pd.Timestamp(anchor).value), int(max_gap_sec * NS_SEC))
    new_t = tl.lay(deltas)
    return pd.DataFrame({"time": new_t.astype("datetime64[ns]"), "bid": rb, "ask": ra})


def invert_tape(df: pd.DataFrame, point: float) -> pd.DataFrame:
    """In-memory INVERTED transform: integer-exact mirror around the first
    mid, timestamps untouched. Refuses if any mirrored price <= 0."""
    bid_i = to_points(df["bid"].to_numpy(), point)
    ask_i = to_points(df["ask"].to_numpy(), point)
    s = int(bid_i[0] + ask_i[0])
    new_bid_i = s - ask_i
    if int(new_bid_i.min()) <= 0:
        raise SystemExit(
            "ОТКАЗ: зеркальная цена уходит в <= 0 (дешевый символ / длинное окно) - "
            "инверсия вокруг первого мида для этого окна невозможна"
        )
    new_ask_i = s - bid_i
    return pd.DataFrame({"time": df["time"].values,
                         "bid": new_bid_i.astype(np.float64) * point,
                         "ask": new_ask_i.astype(np.float64) * point})


class M1Aggregator:
    """Streaming M1 OHLC builder over the (transformed) tick stream - the
    same bid-based construction the synthetic-cache stand uses, emitted in
    the cached-rates schema (epoch-second time ints)."""

    def __init__(self):
        self._rows: list[dict] = []
        self._cur: dict | None = None

    def update(self, t_ns: np.ndarray, bid: np.ndarray, spread_pts: np.ndarray) -> None:
        if not len(t_ns):
            return
        mins = np.asarray(t_ns, dtype=np.int64) // NS_MIN
        change = np.flatnonzero(np.diff(mins)) + 1
        starts = np.concatenate(([0], change))
        ends = np.concatenate((change, [len(mins)]))
        for s, e in zip(starts, ends):
            mk = int(mins[s])
            seg = bid[s:e]
            if self._cur is not None and mk == self._cur["m"]:
                c = self._cur
                c["h"] = max(c["h"], float(seg.max()))
                c["l"] = min(c["l"], float(seg.min()))
                c["c"] = float(seg[-1])
                c["n"] += int(e - s)
                c["sp"] = int(spread_pts[e - 1])
            else:
                if self._cur is not None:
                    self._rows.append(self._cur)
                self._cur = {"m": mk, "o": float(seg[0]), "h": float(seg.max()),
                             "l": float(seg.min()), "c": float(seg[-1]),
                             "n": int(e - s), "sp": int(spread_pts[e - 1])}

    def finish(self) -> pd.DataFrame:
        if self._cur is not None:
            self._rows.append(self._cur)
            self._cur = None
        rows = self._rows
        return pd.DataFrame({
            "time": np.array([r["m"] * 60 for r in rows], dtype=np.int64),
            "open": np.array([r["o"] for r in rows], dtype=np.float64),
            "high": np.array([r["h"] for r in rows], dtype=np.float64),
            "low": np.array([r["l"] for r in rows], dtype=np.float64),
            "close": np.array([r["c"] for r in rows], dtype=np.float64),
            "tick_volume": np.array([r["n"] for r in rows], dtype=np.uint64),
            "spread": np.array([r["sp"] for r in rows], dtype=np.int32),
            "real_volume": np.zeros(len(rows), dtype=np.uint64),
        })


def m1_bars_from_ticks(t_ns: np.ndarray, bid: np.ndarray, ask: np.ndarray,
                       point: float) -> pd.DataFrame:
    """Convenience one-shot wrapper over M1Aggregator (tests, small tapes)."""
    agg = M1Aggregator()
    spread_pts = np.rint((np.asarray(ask) - np.asarray(bid)) / point).astype(np.int64)
    agg.update(np.asarray(t_ns, dtype=np.int64), np.asarray(bid, dtype=np.float64), spread_pts)
    return agg.finish()


class GapCollector:
    """Streaming re-implementation of the cache's hole detector for the
    quality sidecar: gaps > 60 min, excluding the Friday ~48 h weekly
    closure shape (which weekday re-laying produces at weekend joins)."""

    def __init__(self):
        self._prev: int | None = None
        self.gaps: list[dict] = []

    def update(self, t_ns: np.ndarray) -> None:
        if not len(t_ns):
            return
        t = np.asarray(t_ns, dtype=np.int64)
        if self._prev is not None:
            t = np.concatenate(([self._prev], t))
        deltas = np.diff(t) / NS_SEC
        for i in np.flatnonzero(deltas > _GAP_THRESHOLD_SEC):
            start = pd.Timestamp(int(t[i]))
            hours = float(deltas[i]) / 3600.0
            if start.weekday() == 4 and _WEEKEND_MIN_H <= hours <= _WEEKEND_MAX_H:
                continue
            self.gaps.append({"start": start.isoformat(),
                              "end": pd.Timestamp(int(t[i + 1])).isoformat(),
                              "duration_hours": round(hours, 2)})
        self._prev = int(t[-1])


# --------------------------------------------------------------- source I/O

def locate_source_parquet(symbol: str, date_from: datetime, date_to: datetime,
                          cache_dir: str) -> str:
    """Path of the cache entry that would serve this window: exact hash
    first, else the smallest verified covering window (tick_cache's own
    selection logic - reused, not reimplemented, so the tool always reads
    the same bytes a real run would)."""
    exact = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    if os.path.exists(exact) and tick_cache._parquet_ok(exact):
        return exact
    covering = tick_cache._find_covering_window(symbol, date_from, date_to, cache_dir)
    if covering is None:
        raise SystemExit(
            f"ОТКАЗ: в кэше {cache_dir} нет тиков {symbol} за окно "
            f"{date_from:%Y-%m-%d}..{date_to:%Y-%m-%d} (ни точного, ни покрывающего)"
        )
    return covering


def stage_source_chunks(src_path: str, date_from: datetime, date_to: datetime,
                        stage_dir: str) -> list[str]:
    """Forward pass over the source parquet's batches, window-filtered,
    stored as small .npz chunks (time int64 ns, bid, ask float64). Keeps
    RSS bounded regardless of the source file's row-group layout and
    gives the reversal pass random access in reverse order."""
    import pyarrow.parquet as pq
    os.makedirs(stage_dir, exist_ok=True)
    lo = np.int64(pd.Timestamp(date_from).value)
    hi = np.int64(pd.Timestamp(date_to).value)
    pf = pq.ParquetFile(src_path)
    chunks: list[str] = []
    for batch in pf.iter_batches(batch_size=_STAGE_CHUNK_ROWS, columns=["time", "bid", "ask"]):
        t = batch.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64)
        if not len(t) or t[0] > hi:
            if len(t) and t[0] > hi:
                break
            continue
        mask = (t >= lo) & (t <= hi)
        if not mask.any():
            continue
        path = os.path.join(stage_dir, f"chunk_{len(chunks):05d}.npz")
        np.savez(path, t=t[mask],
                 bid=batch.column("bid").to_numpy()[mask],
                 ask=batch.column("ask").to_numpy()[mask])
        chunks.append(path)
    if not chunks:
        raise SystemExit("ОТКАЗ: в запрошенном окне не оказалось ни одного тика")
    return chunks


def _load_chunk(path: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    z = np.load(path)
    return z["t"], z["bid"], z["ask"]


# ------------------------------------------------------------ entry writers

def _tick_schema():
    import pyarrow as pa
    return pa.schema([("time", pa.timestamp("ns")), ("bid", pa.float64()),
                      ("ask", pa.float64())])


def _write_tick_batch(writer, t_ns: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> None:
    import pyarrow as pa
    writer.write_table(pa.Table.from_arrays(
        [pa.array(t_ns.astype("datetime64[ns]")), pa.array(bid), pa.array(ask)],
        schema=_tick_schema()))


def _write_quality(parquet_path: str, symbol_out: str, date_from: datetime,
                   date_to: datetime, gaps: list[dict], synthetic: dict) -> None:
    lo, hi = pd.Timestamp(date_from), pd.Timestamp(date_to)
    hole = 0.0
    for g in gaps:
        a = max(pd.Timestamp(g["start"]), lo)
        b = min(pd.Timestamp(g["end"]), hi)
        if b > a:
            hole += (b - a).total_seconds()
    quality = {
        "symbol": symbol_out,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "gaps": gaps,
        "bad_data_percent": round(
            100.0 * hole / tick_cache._trading_seconds(date_from, date_to), 3),
        "verified": True,
        "verified_at": datetime.now().isoformat(timespec="seconds"),
        "verified_by": "tape_transforms (synthetic tape, gaps are by construction)",
        "synthetic_transform": synthetic,
    }
    with open(parquet_path + ".quality.json", "w", encoding="utf-8") as f:
        json.dump(quality, f, indent=2, ensure_ascii=False)


def _finish_entry(out_cache: str, symbol_out: str, date_from: datetime,
                  date_to: datetime, tmp_parquet: str, bars: pd.DataFrame,
                  gaps: list[dict], synthetic: dict) -> dict:
    tick_path = tick_cache._cache_path(symbol_out, date_from, date_to, out_cache)
    os.replace(tmp_parquet, tick_path)
    _write_quality(tick_path, symbol_out, date_from, date_to, gaps, synthetic)
    rate_path = tick_cache._rate_cache_path(symbol_out, "M1", date_from, date_to, out_cache)
    bars.to_parquet(rate_path, index=False)
    return {"ticks_parquet": os.path.basename(tick_path),
            "m1_rates_parquet": os.path.basename(rate_path)}


def generate_reversed(chunks: list[str], out_cache: str, symbol_out: str,
                      point: float, anchor: datetime, max_gap_sec: float,
                      source_meta: dict) -> dict:
    """Streaming REVERSED writer: source chunks in reverse order, rows
    reversed within each, timestamps re-laid onto weekdays."""
    import pyarrow.parquet as pq
    timeline = WeekdayTimeline(int(pd.Timestamp(anchor).value), int(max_gap_sec * NS_SEC))
    agg, gap_c = M1Aggregator(), GapCollector()
    tmp = os.path.join(out_cache, f"_rev_{os.getpid()}.tmp.parquet")
    writer = pq.ParquetWriter(tmp, _tick_schema())
    n = 0
    first_ns = last_ns = None
    prev_src: int | None = None
    try:
        for path in reversed(chunks):
            t, b, a = _load_chunk(path)
            rt, rb, ra = t[::-1].copy(), b[::-1].copy(), a[::-1].copy()
            if prev_src is None:
                deltas = np.concatenate(([0], rt[:-1] - rt[1:]))
            else:
                deltas = np.concatenate(([prev_src - rt[0]], rt[:-1] - rt[1:]))
            prev_src = int(rt[-1])
            new_t = timeline.lay(deltas)
            _write_tick_batch(writer, new_t, rb, ra)
            spread_pts = np.rint((ra - rb) / point).astype(np.int64)
            agg.update(new_t, rb, spread_pts)
            gap_c.update(new_t)
            n += len(new_t)
            if first_ns is None:
                first_ns = int(new_t[0])
            last_ns = int(new_t[-1])
        writer.close()
    except BaseException:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    date_from = pd.Timestamp(first_ns).to_pydatetime()
    date_to = (pd.Timestamp(last_ns).normalize() + pd.Timedelta(days=1)).to_pydatetime()
    synthetic = dict(source_meta, transform="reversed",
                     anchor=str(pd.Timestamp(anchor)), max_gap_sec=max_gap_sec,
                     capped_gaps=timeline.capped_gaps,
                     weekend_joins=timeline.weekend_joins)
    files = _finish_entry(out_cache, symbol_out, date_from, date_to, tmp,
                          agg.finish(), gap_c.gaps, synthetic)
    return {"transform": "reversed", "symbol_out": symbol_out, "ticks": n,
            "window": {"from": date_from.isoformat(), "to": date_to.isoformat()},
            "params": {"anchor": str(pd.Timestamp(anchor)), "max_gap_sec": max_gap_sec,
                       "point": point, "capped_gaps": timeline.capped_gaps,
                       "weekend_joins": timeline.weekend_joins},
            "files": files}


def generate_inverted(chunks: list[str], out_cache: str, symbol_out: str,
                      point: float, date_from: datetime, date_to: datetime,
                      source_meta: dict) -> dict:
    """Streaming INVERTED writer: forward order, integer-exact mirror,
    timestamps untouched. Pre-scans the price ceiling so the <= 0 guard
    fires BEFORE anything is written."""
    import pyarrow.parquet as pq
    t0, b0, a0 = _load_chunk(chunks[0])
    s = int(to_points(b0[:1], point)[0] + to_points(a0[:1], point)[0])
    max_ask_i = 0
    for path in chunks:
        _, _, a = _load_chunk(path)
        max_ask_i = max(max_ask_i, int(to_points(np.array([a.max()]), point)[0]))
    if s - max_ask_i <= 0:
        raise SystemExit(
            f"ОТКАЗ: инверсия окна невозможна - зеркальный минимум {(s - max_ask_i)} "
            f"пунктов <= 0 (первый мид {s / 2:.1f} пунктов, максимум цены {max_ask_i} пунктов)"
        )
    agg, gap_c = M1Aggregator(), GapCollector()
    tmp = os.path.join(out_cache, f"_inv_{os.getpid()}.tmp.parquet")
    writer = pq.ParquetWriter(tmp, _tick_schema())
    n = 0
    try:
        for path in chunks:
            t, b, a = _load_chunk(path)
            bid_i, ask_i = to_points(b, point), to_points(a, point)
            nb = (s - ask_i).astype(np.float64) * point
            na = (s - bid_i).astype(np.float64) * point
            _write_tick_batch(writer, t, nb, na)
            agg.update(t, nb, (ask_i - bid_i).astype(np.int64))
            gap_c.update(t)
            n += len(t)
        writer.close()
    except BaseException:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    synthetic = dict(source_meta, transform="inverted", twice_mid0_points=s, point=point)
    files = _finish_entry(out_cache, symbol_out, date_from, date_to, tmp,
                          agg.finish(), gap_c.gaps, synthetic)
    return {"transform": "inverted", "symbol_out": symbol_out, "ticks": n,
            "window": {"from": date_from.isoformat(), "to": date_to.isoformat()},
            "params": {"point": point, "twice_mid0_points": s},
            "files": files}


# -------------------------------------------------------------- engine smoke

def engine_smoke(out_cache: str, symbol_out: str, date_from: datetime,
                 date_to: datetime) -> dict:
    """Feeds a generated tape to the engine through the SAME public entry
    the synthetic-cache stand uses (tests/test_synthetic_cache.py):
    EngineSettings + VectorizedTickGridEngine.run over a (time, bid, ask)
    frame served by the ordinary cache loader. Pass criterion: the engine
    eats the tape without refusing - profit is NOT the point."""
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

    df = tick_cache.load_or_fetch(symbol_out, date_from, date_to,
                                  cache_dir=out_cache, require_cache=True)
    pip = tick_cache.load_pip_size(symbol_out, cache_dir=out_cache)
    settings = EngineSettings(
        lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    eng = VectorizedTickGridEngine(
        settings, pip_size=pip, contract_size=100_000.0, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )
    cycles = eng.run(df)
    closed = [c for c in cycles if c.closed]
    return {"symbol": symbol_out, "ticks": int(len(df)),
            "cycles_total": len(cycles), "cycles_closed": len(closed),
            "realized_profit": round(sum(c.profit for c in closed), 2)}


# ----------------------------------------------------------------------- CLI

def _source_sha256(src_path: str) -> str | None:
    sidecar = src_path + ".sha256"
    try:
        with open(sidecar, encoding="utf-8") as f:
            lines = f.read().strip().splitlines()
        return lines[1] if len(lines) > 1 else None
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="T53: генератор трансформированных лент (разворот времени / инверсия цены)")
    ap.add_argument("symbol")
    ap.add_argument("--from", dest="date_from", required=True)
    ap.add_argument("--to", dest="date_to", required=True)
    ap.add_argument("--transform", choices=["reversed", "inverted", "both"], default="both")
    ap.add_argument("--out-tag", required=True)
    ap.add_argument("--cache-dir", default=os.path.join(_ROOT, "tick_cache"))
    ap.add_argument("--out-root", default=os.path.join(_ROOT, DEFAULT_OUT_ROOT))
    ap.add_argument("--anchor", default=DEFAULT_ANCHOR,
                    help="fictitious weekday start for the reversed tape (past date!)")
    ap.add_argument("--max-gap-sec", type=float, default=DEFAULT_MAX_GAP_SEC)
    ap.add_argument("--engine-smoke", action="store_true",
                    help="run a tiny engine config on a generated tape afterwards")
    ap.add_argument("--force", action="store_true", help="overwrite an existing out-tag dir")
    args = ap.parse_args(argv)

    date_from = datetime.fromisoformat(args.date_from)
    date_to = datetime.fromisoformat(args.date_to)
    if date_to <= date_from:
        raise SystemExit("ОТКАЗ: --to должен быть позже --from")
    anchor = datetime.fromisoformat(str(args.anchor))

    out_dir = os.path.join(args.out_root, args.out_tag)
    if os.path.isdir(out_dir) and os.listdir(out_dir) and not args.force:
        raise SystemExit(f"ОТКАЗ: {out_dir} уже существует и не пуст (используйте --force)")
    if args.force and os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    out_cache = os.path.join(out_dir, "tick_cache")
    os.makedirs(out_cache, exist_ok=True)

    src_path = locate_source_parquet(args.symbol, date_from, date_to, args.cache_dir)
    pip = tick_cache.load_pip_size(args.symbol, cache_dir=args.cache_dir)
    point = pip / 10.0
    print(f"[tape_transforms] источник: {os.path.basename(src_path)}, pip {pip:g}", flush=True)

    stage_dir = os.path.join(out_dir, "_stage")
    chunks = stage_source_chunks(src_path, date_from, date_to, stage_dir)
    n_src = sum(len(np.load(c)["t"]) for c in chunks)
    print(f"[tape_transforms] тиков в окне: {n_src} ({len(chunks)} чанков)", flush=True)

    source_meta = {
        "source_symbol": args.symbol,
        "source_window": {"from": date_from.isoformat(), "to": date_to.isoformat()},
        "source_file": os.path.basename(src_path),
        "source_sha256": _source_sha256(src_path),
    }
    results = []
    try:
        if args.transform in ("reversed", "both"):
            sym = f"{args.symbol}.rev"
            r = generate_reversed(chunks, out_cache, sym, point, anchor,
                                  args.max_gap_sec, source_meta)
            tick_cache.save_pip_size(sym, pip, cache_dir=out_cache)
            assert r["ticks"] == n_src, "reversed: tick count must match the source"
            results.append(r)
            print(f"[tape_transforms] reversed готов: {r['ticks']} тиков, "
                  f"склеек выходных {r['params']['weekend_joins']}, "
                  f"обрезанных пауз {r['params']['capped_gaps']}", flush=True)
        if args.transform in ("inverted", "both"):
            sym = f"{args.symbol}.inv"
            r = generate_inverted(chunks, out_cache, sym, point, date_from,
                                  date_to, source_meta)
            tick_cache.save_pip_size(sym, pip, cache_dir=out_cache)
            assert r["ticks"] == n_src, "inverted: tick count must match the source"
            results.append(r)
            print(f"[tape_transforms] inverted готов: {r['ticks']} тиков, "
                  f"2*mid0 = {r['params']['twice_mid0_points']} пунктов", flush=True)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    manifest = {
        "tool": "scripts/tape_transforms.py", "version": 1,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "symbol": args.symbol, "pip_size": pip, "point": point,
        "source": source_meta, "source_ticks": n_src,
        "transforms": results,
        "notes": "swaps follow the fictitious calendar of re-dated tapes; "
                 "M1 bars are built from the transformed tick stream itself; "
                 "see the module docstring for the full distortion list",
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"[tape_transforms] манифест: {os.path.join(out_dir, 'manifest.json')}", flush=True)

    if args.engine_smoke and results:
        r = results[0]
        wf = datetime.fromisoformat(r["window"]["from"])
        wt = datetime.fromisoformat(r["window"]["to"])
        smoke = engine_smoke(out_cache, r["symbol_out"], wf, wt)
        report = [
            "ДЫМОВОЙ ПРОГОН ДВИЖКА НА ТРАНСФОРМИРОВАННОЙ ЛЕНТЕ (Т53)",
            f"лента: {r['symbol_out']} ({r['transform']}), окно {r['window']['from']} .. {r['window']['to']}",
            f"тиков съедено: {smoke['ticks']}",
            f"циклов всего: {smoke['cycles_total']}, закрытых: {smoke['cycles_closed']}",
            f"реализованный результат: {smoke['realized_profit']} (число не критерий - "
            f"критерий в том, что движок съел ленту без отказа)",
        ]
        smoke_path = os.path.join(out_dir, "smoke_report.txt")
        with open(smoke_path, "w", encoding="utf-8") as f:
            f.write("\n".join(report) + "\n")
        for line in report:
            print("[smoke] " + line, flush=True)
        manifest["engine_smoke"] = smoke
        with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
