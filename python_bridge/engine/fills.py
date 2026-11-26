"""The two realism knobs from the project plan, TICK-mode only:

- Spread padding: widen the historical bid/ask by a fixed extra amount
  before the engine ever sees the series - vectorized, one pass, done once
  up front.
- Execution delay: when a trigger (TP or level-add) fires on a given tick,
  don't fill at that tick's price - advance to the first tick at or after
  trigger_time + a sampled delay, and fill there instead. Always as-bad-or-
  worse than an instant fill, since price has had time to move further.
"""

from __future__ import annotations

import random

import numpy as np
import pandas as pd

# Chunk length (ticks) for compute_running_bar_range_pips's bounded-memory
# pass - ~16MB per float64 intermediate at 2M. See its docstring.
_RANGE_CHUNK = 2_000_000


def pad_spread(ticks: pd.DataFrame, padding_pips: float, pip_size: float) -> pd.DataFrame:
    """Returns a copy of ticks with bid/ask widened by padding_pips/2 on each
    side around the original mid price. padding_pips=0 is a no-op copy."""
    if padding_pips == 0:
        return ticks.copy()

    padded = ticks.copy()
    mid = (padded["bid"] + padded["ask"]) / 2.0
    half_spread = (padded["ask"] - padded["bid"]) / 2.0 + (padding_pips * pip_size) / 2.0
    padded["bid"] = mid - half_spread
    padded["ask"] = mid + half_spread
    return padded


def compute_running_bar_range_pips(ticks: pd.DataFrame, timeframe_minutes: int, pip_size: float,
                                    point_size: float | None = None,
                                    out: np.ndarray | None = None) -> np.ndarray:
    """For every tick, the CURRENT (in-progress) bar's high-low range SO FAR,
    in pips - port of is_vol_valid()'s
    tool_candle::get_candle_size_by_high_low_p(..., shift=0) (the currently-
    forming bar, not the last fully-closed one). Built from the bid price
    (MT5 chart bars are historically bid-based), vectorized via a groupby +
    cummax/cummin so no per-tick Python loop is needed.

    point_size: the EA's `get_candle_size_by_high_low_p` returns a whole
    INTEGER number of points (tool_candle.mqh) via `layer_market::to_pips`,
    which is a C-style TRUNCATING `(int)(points / Point())` cast, not
    round-to-nearest - confirmed by reading the real MQL5 source directly
    (framework/layer/layer_market.mqh). A plain (high-low)/pip_size
    division carries "19.999999-style" floating-point noise on EITHER side
    of an exact integer touch, so the rounding step must truncate (floor,
    since a high-low range is always >= 0), not round-to-nearest - found
    2026-07-18 (task #105/#107 GBPJPY follow-up) in two parts:
    (1) bar_range_pips=2.000000000001023 for a genuinely-exact 20-point/2-
    pip candle, one ulp ABOVE 2 - both floor and round-to-nearest happen to
    agree here (both give 2), so an EARLIER version of this fix used
    np.rint and appeared to work;
    (2) a SECOND divergent cycle later the same night, root-caused all the
    way to a real Tester dispatch: at GBPJPY 2025-01-09 19:06:58.369, a
    controlled MQL probe (candle_probe.mq5, CORE_LOG.md "CONTROLLED MQL5
    PROBE") confirmed MT5's own CopyHigh/CopyLow(shift=0) gives exactly
    (194.515, 194.494) at the tick where the real EA's is_vol_valid()
    check PASSED and opened add-level 4 - but (194.515-194.494)/0.001 =
    20.999999999986585 in IEEE754, one ulp BELOW 21. `np.rint` of that is
    21 (WRONG - matches neither the true 21-point intent nor real's
    behavior), but the real EA's `(int)` cast truncates to 20 (correct -
    the reason it silently passed a check this project's earlier analysis
    assumed it should have failed). `np.rint` and truncation only agree
    when noise lands ABOVE the true integer; below it, they disagree by
    exactly 1 - matching this project's own whole-month systematic finding
    of a stable ~38% "python reads exactly +1 point higher than real"
    bucket (CORE_LOG.md's DEEP-DIVE entry) exactly as predicted by this
    root cause. `np.floor` (== truncation here, range_price is always
    non-negative) matches the EA's `(int)` cast in BOTH directions at
    once, so it replaces `np.rint` outright rather than needing a second
    parameter. None (default) skips rounding - every pre-existing caller
    that doesn't pass point_size keeps its previous (imprecise but
    unchanged) behavior; only tick_core.py/tick_core_fast.py have been
    updated to pass it.

    Chunked (task A, 2026-07-20): the old single-shot pandas groupby
    materialized ~9 full-length intermediates at once (minutes, bar_id,
    factorization codes, two result Series, range_price...) - ~1GB of
    transient peak per 13M-tick year, ~4GB for a 4-year window, and THE
    dominant reason multi-year jobs couldn't fit more workers per box.
    Processing in _RANGE_CHUNK-tick chunks bounds the transient peak at
    ~10 chunk-length arrays (~150MB) regardless of window size, with only
    the (required) full-length output allocated up front. Bit-identical
    by construction: bar_id is NON-DECREASING (tick times are sorted), so
    a bar can only straddle a chunk boundary as the chunk's first bar,
    and folding the carried running high/low into that first bar's prefix
    via np.maximum/np.minimum is exact - cummax/cummin are comparisons,
    no float arithmetic to reorder.

    out: the destination buffer (T-222). Default None keeps the old
    behaviour - a private np.empty(n). engine/derived_prep passes a
    WRITABLE memmap instead, so the result is built straight into the
    on-disk sidecar every worker then mmap-shares, and the peak stays at
    the chunk transients rather than a full private copy. Bit-identity is
    not an argument here: it is the same function, the same chunks, the
    same expressions - only the destination differs."""
    bid_full = ticks["bid"].to_numpy()
    times_full = ticks["time"].values
    n = len(bid_full)
    if out is None:
        out = np.empty(n, dtype=np.float64)
    elif out.shape != (n,):
        raise ValueError(f"out has shape {out.shape}, ticks are {n}")
    carry_bar = None
    carry_high = carry_low = 0.0
    for start in range(0, n, _RANGE_CHUNK):
        stop = min(start + _RANGE_CHUNK, n)
        bid = bid_full[start:stop]
        minutes = times_full[start:stop].astype("datetime64[m]").astype(np.int64)
        bar_id = minutes // timeframe_minutes

        s = pd.Series(bid)
        # copy=True is not decoration: pandas 3.0 (FARMNODE runs numpy 2.5/pandas
        # 3.0 against this box's 1.26/2.3) returns a READ-ONLY view here, and
        # the carry-fold below writes into it via out= - the remote engine
        # died with "output array is read-only" on every year-long job. The
        # copy is value-neutral; the 38-job local/FARMNODE overlap is identical
        # to the cent with it in place.
        running_high = s.groupby(bar_id).cummax().to_numpy(copy=True)
        running_low = s.groupby(bar_id).cummin().to_numpy(copy=True)

        if carry_bar is not None and bar_id[0] == carry_bar:
            # the chunk's first bar continues across the boundary: fold the
            # carried extremes into its prefix (bar_id sorted -> prefix)
            k = int(np.searchsorted(bar_id, bar_id[0], side="right"))
            np.maximum(running_high[:k], carry_high, out=running_high[:k])
            np.minimum(running_low[:k], carry_low, out=running_low[:k])
        carry_bar = int(bar_id[-1])
        carry_high = float(running_high[-1])
        carry_low = float(running_low[-1])

        range_price = running_high - running_low
        if point_size:
            np.floor(range_price / point_size, out=range_price)
            # Scale back by the INTEGER points-per-pip, not by multiplying
            # point_size and dividing pip_size (core #108, 2026-07-22): that
            # roundtrip re-introduces the rounding error the floor above
            # removes, one ulp ABOVE the true value at exactly the integer
            # touches the gate decides on - e.g. 110 points reading back as
            # 11.000000000000002 and tripping VolCandleMaxSize=11, where the
            # EA's own integer `110 > 110` does not. Dividing by the integer
            # ratio is exact whenever the result is an integer, which is the
            # only case where the comparison is close enough to flip. Same
            # defect, same day, as candle.py's first-order filter, where it
            # cost a real basket - see that module's can_open_first_order.
            out[start:stop] = range_price / int(round(pip_size / point_size))
        else:
            out[start:stop] = range_price / pip_size
    return out


class ExecutionDelayModel:
    """Samples a fill delay in milliseconds and finds the first tick at or
    after trigger_time + delay. Falls back to the last available tick if the
    delay window runs past the end of the data (documented approximation -
    happens only right at the edge of whatever tick range was fetched)."""

    def __init__(self, min_ms: float = 50.0, max_ms: float = 200.0, seed: int | None = None):
        self.min_ms = min_ms
        self.max_ms = max_ms
        self._rng = random.Random(seed)

    def sample_delay_ms(self) -> float:
        return self._rng.uniform(self.min_ms, self.max_ms)

    def advance(self, times: np.ndarray, from_idx: int) -> int:
        """times: a sorted-ascending numpy datetime64[ns] array (e.g.
        ticks["time"].values) - NOT a pandas Series, to avoid per-call
        Series overhead in what's normally a tight per-tick loop. Returns
        the index of the first tick at or after times[from_idx] + delay."""
        delay_ns = int(self.sample_delay_ms() * 1_000_000)
        target_time = times[from_idx] + np.timedelta64(delay_ns, "ns")
        idx = times.searchsorted(target_time, side="left")
        # A fill can never precede its trigger tick: real tick data carries
        # runs of duplicate timestamps, and with a zero delay side="left"
        # lands on the FIRST tick of the trigger's timestamp group - possibly
        # before from_idx. Both engines advance their cursor to fill_idx + 1,
        # so an un-clamped backward fill rewinds the simulation into a
        # close/reopen livelock on the same ticks (2026-07-08, v4 campaign).
        return min(max(int(idx), from_idx), len(times) - 1)
