"""LiveFeed - the streaming twin of TickGridEngine._prepare_run
(contract §5, §9.5).

The engine consumes ticks as parallel numpy arrays plus derived series
built once per run by _prepare_run. Live ticks arrive in batches
(copy_ticks_from polls); this class maintains growing buffers and computes
the SAME derived series INCREMENTALLY, publishing array views onto the
engines after every append - so the unchanged _step_tick machinery works
on a tape that is still being written.

Bit-parity is a hard requirement (tests/test_live_feed.py): for any chunk
split of the same raw ticks, every published array equals _prepare_run's
batch result exactly.

- spread_points: np.rint((ask-bid)/point) - stateless, per-append.
- bar_range_pips: the chunk body of fills.compute_running_bar_range_pips
  verbatim, with the SAME carry mechanism - that function is already
  chunked internally and proves the carry is bit-neutral, an append here
  is just a chunk there. Zero-vol configs get the same zero-strided
  broadcast view (never n materialized zeros).
- schedule: live v1 is static settings - engines must have schedule=None
  (asserted). Scheduled sets in live would need the anchor-rebuild
  machinery from checkpoint.py; out of scope until needed.
- spread padding / force_max_spread: backtest devices; live feeds RAW
  broker ticks (asserted off).

Compaction: a live process runs for weeks - compact(keep_last) drops the
buffer head and returns the index offset. The engine keeps NO per-index
state (times, not indices, key its caches; _rt_prev_time is a time), so
only the DRIVER's tick cursor and LiveAccount.cur_tick_idx need rebasing
by the returned offset (run_live_stream does both)."""

from __future__ import annotations

import numpy as np
import pandas as pd


class LiveFeed:
    def __init__(self, engines, capacity: int = 1 << 16):
        if not engines:
            raise ValueError("need at least one engine")
        e0 = engines[0]
        for e in engines:
            if e.schedule is not None:
                raise ValueError("live feed requires schedule=None engines (static settings)")
            if float(getattr(e.settings, "spread_pad_pips", 0.0) or 0.0) > 0.0 \
                    or (getattr(e.settings, "force_max_spread", False) and e.settings.max_spread > 0):
                raise ValueError("live feed forbids spread padding/force_max_spread - raw ticks only")
            if (e.settings.vol_candle_max_size, e.settings.vol_candle_timeframe_minutes) \
                    != (e0.settings.vol_candle_max_size, e0.settings.vol_candle_timeframe_minutes):
                raise ValueError("engines disagree on vol-candle settings")
            if (e.pip_size, e.point_size) != (e0.pip_size, e0.point_size):
                raise ValueError("engines disagree on pip/point size")
        self.engines = list(engines)
        self.use_vol = e0.settings.vol_candle_max_size != 0
        self.tf = e0.settings.vol_candle_timeframe_minutes
        self.pip = e0.pip_size
        self.point = e0.point_size

        self.n = 0
        self._times = np.empty(capacity, dtype="datetime64[ns]")
        self._bids = np.empty(capacity, dtype=np.float64)
        self._asks = np.empty(capacity, dtype=np.float64)
        self._spread = np.empty(capacity, dtype=np.float64)
        self._bar_range = np.empty(capacity, dtype=np.float64) if self.use_vol else None

        # bar-range carry (== compute_running_bar_range_pips' chunk carry)
        self._carry_bar: int | None = None
        self._carry_high = 0.0
        self._carry_low = 0.0

        self._published_once = False
        self._start_resolved = {id(e): e.start_time is None for e in engines}

    # ------------------------------------------------------------------

    def _grow(self, need: int) -> None:
        cap = len(self._times)
        if need <= cap:
            return
        while cap < need:
            cap *= 2
        for name in ("_times", "_bids", "_asks", "_spread", "_bar_range"):
            buf = getattr(self, name)
            if buf is None:
                continue
            new = np.empty(cap, dtype=buf.dtype)
            new[:self.n] = buf[:self.n]
            setattr(self, name, new)

    def _bar_range_chunk(self, times: np.ndarray, bids: np.ndarray) -> np.ndarray:
        # verbatim chunk body of fills.compute_running_bar_range_pips - an
        # append IS a chunk; the carry fold makes splits bit-neutral
        minutes = times.astype("datetime64[m]").astype(np.int64)
        bar_id = minutes // self.tf
        s = pd.Series(bids)
        running_high = s.groupby(bar_id).cummax().to_numpy(copy=True)
        running_low = s.groupby(bar_id).cummin().to_numpy(copy=True)
        if self._carry_bar is not None and bar_id[0] == self._carry_bar:
            k = int(np.searchsorted(bar_id, bar_id[0], side="right"))
            np.maximum(running_high[:k], self._carry_high, out=running_high[:k])
            np.minimum(running_low[:k], self._carry_low, out=running_low[:k])
        self._carry_bar = int(bar_id[-1])
        self._carry_high = float(running_high[-1])
        self._carry_low = float(running_low[-1])
        range_price = running_high - running_low
        if self.point:
            np.floor(range_price / self.point, out=range_price)
            return range_price / int(round(self.pip / self.point))
        return range_price / self.pip

    # ------------------------------------------------------------------

    def append(self, times, bids, asks) -> int:
        """Append one poll's ticks (arrays or array-likes, ascending time,
        each strictly after the current tail) and publish onto the engines.
        Returns the new total tick count."""
        times = np.asarray(times, dtype="datetime64[ns]")
        bids = np.asarray(bids, dtype=np.float64)
        asks = np.asarray(asks, dtype=np.float64)
        if not (len(times) == len(bids) == len(asks)):
            raise ValueError("times/bids/asks length mismatch")
        if len(times) == 0:
            return self.n
        if self.n and times[0] < self._times[self.n - 1]:
            raise ValueError("appended ticks must not precede the current tail")

        m = len(times)
        self._grow(self.n + m)
        sl = slice(self.n, self.n + m)
        self._times[sl] = times
        self._bids[sl] = bids
        self._asks[sl] = asks
        self._spread[sl] = np.rint((asks - bids) / self.point)
        if self.use_vol:
            self._bar_range[sl] = self._bar_range_chunk(times, bids)
        self.n += m
        self._publish()
        return self.n

    def _publish(self) -> None:
        n = self.n
        times = self._times[:n]
        times_ns = times.view("i8")
        bar_range = self._bar_range[:n] if self.use_vol \
            else np.broadcast_to(np.float64(0.0), n)
        for e in self.engines:
            e._rt_times = times
            e._rt_bids = self._bids[:n]
            e._rt_asks = self._asks[:n]
            e._rt_spread_points = self._spread[:n]
            e._rt_bar_range_pips = bar_range
            e._rt_times_ns = times_ns
            e._rt_n = n
            e._rt_schedule_idx_per_tick = None
            e._rt_current_schedule_idx = None
            if not self._start_resolved[id(e)]:
                e._rt_start_idx = int(times.searchsorted(e.start_time))
                if times[n - 1] >= e.start_time:
                    self._start_resolved[id(e)] = True
            elif not self._published_once and e.start_time is None:
                e._rt_start_idx = 0
            if not self._published_once:
                e._rt_prev_time = times[0]
        self._published_once = True

    # ------------------------------------------------------------------

    def compact(self, keep_last: int) -> int:
        """Drop everything but the last keep_last ticks. Returns the index
        offset the caller must subtract from every live cursor (driver tick
        cursor, LiveAccount.cur_tick_idx). Engine caches key on TIME, not
        index - nothing else to rebase."""
        if keep_last >= self.n:
            return 0
        off = self.n - keep_last
        for name in ("_times", "_bids", "_asks", "_spread", "_bar_range"):
            buf = getattr(self, name)
            if buf is None:
                continue
            buf[:keep_last] = buf[off:self.n]
        self.n = keep_last
        for e in self.engines:
            if not self._start_resolved[id(e)]:
                raise RuntimeError("compact before start_time resolved - keep more history")
            e._rt_start_idx = max(0, e._rt_start_idx - off)
        self._publish()
        return off
