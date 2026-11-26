"""Piecewise-analytic floating-P&L curve storage (speed step 2B).

Between two basket mutations the mark-to-market floating P&L of a FIXED
basket is a fixed function of the close-side price:

    buy:  pnl(p) = contract * (p * total_lot - weighted_sum)
    sell: pnl(p) = contract * (weighted_sum - p * total_lot)

so instead of materializing one float per tick (18.6M points / ~300MB per
engine per 5-month EURUSD window, and multi-GB more in the consumers that
forward-fill and combine those curves), the fast engine records one
SEGMENT per interval jump: (start_tick, end_tick, total_lot, weighted_sum).
A flat stretch is the same segment with total_lot = weighted_sum = 0.0
(the formula then yields exactly 0.0, bit-identical to the np.zeros the
old code recorded). The rare per-tick appends from the shared pending-mode
step are stored as LITERAL segments whose values live in a (now small)
CurveBuffer.

Bit-exactness contract: values are computed with the EXACT SAME float
expression the old per-tick recorder used (contract * (prices * L - W),
elementwise), so any consumer reading through ffill_values()/materialize()
sees bit-identical numbers to the old dense curve. ffill_values()
reproduces stop_out.forward_fill_series()'s TIME-based alignment exactly,
including its two subtle behaviors:

- duplicate timestamps: forward-fill by time with side="right" makes every
  tick of an equal-timestamp block read the value of the block's LAST
  tick (the old dense curve had one entry per tick, and searchsorted picks
  the last one with time <= t);
- unrecorded ticks (the delay model can push a fill past ticks that never
  get recorded): the value read is the last RECORDED tick's value at or
  before that time, and ticks before the first record read the first
  record's value (np.clip in forward_fill_series).
"""

from __future__ import annotations

import numpy as np

from .curves import CurveBuffer

_LINEAR = 0
_LITERAL = 1


class FloatingSegments:
    """Append-only recorder + vectorized evaluator for one engine side.

    Recording (during run): add_range() per interval jump, add_tick() per
    pending-mode tick (coalesced into literal runs). finalize() freezes the
    lists into numpy arrays; every read API requires it (the engine calls
    it at the end of run()).
    """

    def __init__(self, contract_size: float, is_buy: bool):
        self.contract_size = contract_size
        self.is_buy = is_buy
        self._starts: list[int] = []
        self._ends: list[int] = []
        self._kinds: list[int] = []
        self._lots: list[float] = []    # literal: offset into literal buffer
        self._wsums: list[float] = []
        self.literal_values: list[float] = []
        self._frozen = False

    # --- recording ---------------------------------------------------------

    def add_range(self, start: int, end: int, total_lot: float, weighted_sum: float) -> None:
        if start >= end:
            return
        # Lossless coalescing (task A2, 2026-07-20): the interval walk stops
        # at every gate/vol/session check, so consecutive add_range calls
        # overwhelmingly describe the SAME unchanged basket - measured
        # 1,484,334 of 1,484,347 appends (100.0%) on a real 1-month EURUSD
        # run, i.e. only 13 actual basket mutations. Extending the previous
        # segment when it is contiguous and has bit-equal (lot, wsum) is
        # EXACT: evaluation applies the same analytic formula with the same
        # parameters over the merged range, so every consumer (stop-out
        # ffill, hourly extremes, materialize) reads bit-identical values.
        # Without this the segment lists grew ~1.7GB/year of boxed floats -
        # the linear RSS climb the task-A profile exposed.
        if (self._kinds and self._kinds[-1] == _LINEAR and self._ends[-1] == start
                and self._lots[-1] == total_lot and self._wsums[-1] == weighted_sum):
            self._ends[-1] = end
            return
        self._starts.append(start)
        self._ends.append(end)
        self._kinds.append(_LINEAR)
        self._lots.append(total_lot)
        self._wsums.append(weighted_sum)

    def add_tick(self, idx: int, value: float) -> None:
        """One explicitly-valued tick (pending-mode per-tick step) -
        consecutive ticks coalesce into a single literal run."""
        if (self._kinds and self._kinds[-1] == _LITERAL and self._ends[-1] == idx):
            self._ends[-1] = idx + 1
        else:
            self._starts.append(idx)
            self._ends.append(idx + 1)
            self._kinds.append(_LITERAL)
            self._lots.append(float(len(self.literal_values)))  # buffer offset
            self._wsums.append(0.0)
        self.literal_values.append(value)

    def finalize(self) -> None:
        self.starts = np.asarray(self._starts, dtype=np.int64)
        self.ends = np.asarray(self._ends, dtype=np.int64)
        self.kinds = np.asarray(self._kinds, dtype=np.int8)
        self.lots = np.asarray(self._lots, dtype=np.float64)
        self.wsums = np.asarray(self._wsums, dtype=np.float64)
        self.lit_values = np.asarray(self.literal_values, dtype=np.float64)
        self._frozen = True

    def __len__(self) -> int:
        return len(self._starts)

    # --- evaluation ---------------------------------------------------------

    def _values_at_indices(self, idx: np.ndarray, seg: np.ndarray, prices: np.ndarray) -> np.ndarray:
        """Exact per-tick values for RECORDED tick indices idx, each known
        to belong to segment seg (parallel arrays). Same float expression
        as the old dense recorder - see module docstring."""
        p = prices[idx]
        L = self.lots[seg]
        W = self.wsums[seg]
        if self.is_buy:
            out = self.contract_size * (p * L - W)
        else:
            out = self.contract_size * (W - p * L)
        lit = np.flatnonzero(self.kinds[seg] == _LITERAL)
        if lit.size:
            s = seg[lit]
            off = self.lots[s].astype(np.int64) + (idx[lit] - self.starts[s])
            out[lit] = self.lit_values[off]
        return out

    def ffill_values(self, times: np.ndarray, prices: np.ndarray, lo: int, hi: int) -> np.ndarray:
        """values[lo:hi] as stop_out.forward_fill_series() would return them
        for this side's old dense curve against the full timeline - see the
        module docstring for the duplicate-timestamp / unrecorded-tick
        semantics being reproduced. times/prices are the RUN's full arrays
        (prices = close side: bids for a buy engine, asks for a sell one)."""
        assert self._frozen, "finalize() first"
        n = hi - lo
        if n <= 0:
            return np.empty(0, dtype=np.float64)
        if len(self.starts) == 0:
            return np.zeros(n)

        # last tick index of each tick's equal-timestamp block. The block
        # of the last tick in the chunk can extend past hi - stretch the
        # window to that block's true end so r is exact. O(n) backward
        # min-scan of run-end positions (a searchsorted of the window
        # against itself was O(n log n) and ~15% of a whole worker pass,
        # py-spy 2026-07-08).
        w_hi = hi
        n_all = len(times)
        while w_hi < n_all and times[w_hi] == times[hi - 1]:
            w_hi += 1
        w = times[lo:w_hi]
        same = w[1:] == w[:-1]
        if not same.any():
            r = np.arange(lo, lo + n, dtype=np.int64)
        else:
            m = len(w)
            pos = np.arange(m, dtype=np.int64)
            pos[:-1][same] = m  # not a run end -> +inf sentinel
            r = np.minimum.accumulate(pos[::-1])[::-1][:n] + lo

        # snap down to the last RECORDED index at or before r:
        # k(j) = (number of segment starts <= r_j) - 1, computed by the
        # inverse searchsorted (few-element queries against the monotone r
        # + one bincount/cumsum pass) instead of 2M-element queries
        pos_s = np.searchsorted(r, self.starts, side="left")
        k = np.cumsum(np.bincount(pos_s, minlength=n + 1)[:n]) - 1
        k = np.clip(k, 0, None)  # before the first record: clamp to it (ffill's np.clip)
        idx = np.minimum(r, self.ends[k] - 1)
        idx = np.maximum(idx, self.starts[k])  # r before segment k's start (pre-first-record ticks)
        return self._values_at_indices(idx, k, prices)

    def value_at_time(self, times: np.ndarray, prices: np.ndarray, t) -> float:
        """stop_out._floating_pnl_at() semantics: value of the last recorded
        tick with time <= t, 0.0 if t precedes every record."""
        assert self._frozen, "finalize() first"
        if len(self.starts) == 0:
            return 0.0
        r = int(np.searchsorted(times, t, side="right")) - 1
        if r < 0:
            return 0.0
        k = int(np.searchsorted(self.starts, r, side="right")) - 1
        if k < 0:
            return 0.0
        idx = min(r, int(self.ends[k]) - 1)
        one = np.array([idx], dtype=np.int64)
        seg = np.array([k], dtype=np.int64)
        return float(self._values_at_indices(one, seg, prices)[0])

    def hourly_extremes(self, times: np.ndarray, prices: np.ndarray, edge_idx: np.ndarray):
        """(min, max, close) of this side's floating P&L per bucket, where
        edge_idx (len = n_buckets + 1, non-decreasing tick indices) are the
        bucket boundaries - the extreme-preserving downsample for the
        seismo-score analysis (task #9: a drawdown NEEDLE inside an hour
        must survive downsampling).

        EXACT extremes, not sampled: within a linear segment the value is
        monotone in the close-side price (contract*(p*L - W) with L >= 0),
        so the value extreme over any tick range IS the value at the range's
        price extreme - price min/max per piece come from one
        minimum/maximum.reduceat pass. Buckets with no ticks (weekends) get
        NaN in all three and are the caller's to forward-fill."""
        assert self._frozen, "finalize() first"
        nh = len(edge_idx) - 1
        vmin = np.full(nh, np.nan)
        vmax = np.full(nh, np.nan)
        vclose = np.full(nh, np.nan)
        if nh == 0:
            return vmin, vmax, vclose

        # close = ffill value at each bucket's last tick (buckets that end
        # before the first record keep NaN - nothing was ever recorded yet)
        last_tick = np.asarray(edge_idx[1:], dtype=np.int64) - 1
        nonempty = last_tick >= np.asarray(edge_idx[:-1], dtype=np.int64)
        if len(self.starts) and nonempty.any():
            r = last_tick[nonempty]
            k = np.clip(np.searchsorted(self.starts, r, side="right") - 1, 0, None)
            idx = np.maximum(np.minimum(r, self.ends[k] - 1), self.starts[k])
            vclose[nonempty] = self._values_at_indices(idx, k, prices)

        if not len(self.starts):
            return vmin, vmax, vclose

        # pieces = intersections of (segments + inter-segment gaps) with buckets
        n = int(edge_idx[-1])
        bounds = np.unique(np.concatenate([
            self.starts, self.ends, np.asarray(edge_idx, dtype=np.int64)]))
        bounds = bounds[(bounds >= int(edge_idx[0])) & (bounds <= n)]
        p_lo, p_hi = bounds[:-1], bounds[1:]
        keep = p_hi > p_lo
        p_lo, p_hi = p_lo[keep], p_hi[keep]
        if not len(p_lo):
            return vmin, vmax, vclose

        pmin = np.minimum.reduceat(prices[:n], p_lo)
        pmax = np.maximum.reduceat(prices[:n], p_lo)
        # reduceat reduces from p_lo[i] to p_lo[i+1]-1 and from p_lo[-1] to
        # n-1; both match our pieces because bounds are consecutive and end at n

        k = np.clip(np.searchsorted(self.starts, p_lo, side="right") - 1, 0, None)
        in_gap = (p_lo >= self.ends[k]) | (p_lo < self.starts[k])
        L, W = self.lots[k], self.wsums[k]
        if self.is_buy:
            va = self.contract_size * (pmin * L - W)
            vb = self.contract_size * (pmax * L - W)
        else:
            va = self.contract_size * (W - pmin * L)
            vb = self.contract_size * (W - pmax * L)
        piece_min = np.minimum(va, vb)
        piece_max = np.maximum(va, vb)

        # gap pieces hold the previous segment's last recorded value; pieces
        # before the first record hold its first value (ffill clip semantics)
        gaps = np.flatnonzero(in_gap)
        if gaps.size:
            gk = k[gaps]
            gi = np.maximum(np.minimum(p_lo[gaps], self.ends[gk] - 1), self.starts[gk])
            gv = self._values_at_indices(gi, gk, prices)
            piece_min[gaps] = gv
            piece_max[gaps] = gv

        # literal segments (pending-mode stretches, rare): exact min/max of
        # the stored values, python loop per overlapping piece
        for j in np.flatnonzero(~in_gap & (self.kinds[k] == _LITERAL)):
            s = int(k[j])
            off = int(self.lots[s])
            a = off + int(p_lo[j]) - int(self.starts[s])
            b = off + int(p_hi[j]) - int(self.starts[s])
            piece_min[j] = self.lit_values[a:b].min()
            piece_max[j] = self.lit_values[a:b].max()

        hour_ids = np.searchsorted(edge_idx, p_lo, side="right") - 1
        np.fmin.at(vmin, hour_ids, piece_min)
        np.fmax.at(vmax, hour_ids, piece_max)
        return vmin, vmax, vclose

    def per_cycle_extremes(self, times, prices, cycles) -> list:
        """Ядро-5 (PLAN_CORE §6): точный (min, max) floating ВНУТРИ каждого
        закрытого цикла - пер-цикловый MAE/MFE ПОСТ-ОБРАБОТКОЙ сегментов
        (ноль стоимости в горячем пути, экстремумы точны до тика через
        монотонность значения по цене - та же механика, что hourly_extremes).
        Возвращает [(min, max)] в порядке cycles; открытые снапшоты и
        пустые диапазоны - (nan, nan). Требует finalize()."""
        assert self._frozen, "finalize() first"
        nan = float("nan")
        out = [(nan, nan)] * len(cycles)
        closed = [(k, c) for k, c in enumerate(cycles)
                  if c.closed and c.open_time is not None and c.close_time is not None]
        if not closed:
            return out
        opens = times.searchsorted(np.array([np.datetime64(c.open_time) for _, c in closed]), side="left")
        closes = times.searchsorted(np.array([np.datetime64(c.close_time) for _, c in closed]), side="right")
        edges = np.unique(np.concatenate([opens, closes]))
        vmin, vmax, _ = self.hourly_extremes(times, prices, edges)
        for (k, _), o, cl in zip(closed, opens, closes):
            b0 = int(np.searchsorted(edges, o))
            b1 = int(np.searchsorted(edges, cl))
            if b1 <= b0:
                continue
            lo = vmin[b0:b1]
            hi = vmax[b0:b1]
            lo = lo[~np.isnan(lo)]
            hi = hi[~np.isnan(hi)]
            if lo.size and hi.size:
                out[k] = (float(lo.min()), float(hi.max()))
        return out

    def materialize(self, times: np.ndarray, prices: np.ndarray) -> CurveBuffer:
        """The old dense CurveBuffer, bit-identical to what the per-tick
        recorder produced: one (time, value) entry per RECORDED tick (gaps
        the delay model skipped stay absent, exactly as before)."""
        assert self._frozen, "finalize() first"
        buf = CurveBuffer(initial_capacity=max(1024, int((self.ends - self.starts).sum()) if len(self.starts) else 1024))
        for i in range(len(self.starts)):
            s, e = int(self.starts[i]), int(self.ends[i])
            if self.kinds[i] == _LITERAL:
                off = int(self.lots[i])
                buf.extend_arrays(times[s:e], self.lit_values[off:off + (e - s)])
                continue
            p = prices[s:e]
            L, W = self.lots[i], self.wsums[i]
            if self.is_buy:
                vals = self.contract_size * (p * L - W)
            else:
                vals = self.contract_size * (W - p * L)
            buf.extend_arrays(times[s:e], vals)
        return buf
