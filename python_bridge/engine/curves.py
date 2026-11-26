"""Compact append-only (time, value) curve storage for the tick engines.

Why this exists (2026-07-07): floating_pnl_curve/margin_curve used to be
plain Python lists of one (np.datetime64, float) tuple PER TICK. At 18.6M
ticks per 5-month EURUSD window that is ~4.8GB of tuple/object overhead per
engine per worker - the single biggest term in the 9.7GB/worker footprint
that pushed the v4 campaign's first launch into pagefile thrashing (25.8GB
peak) and killed three workers with MemoryError inside these very appends
(tick_core.py _record_margin / tick_core_fast.py _record_floating_pnl_range).
The same data as two parallel numpy arrays (int64 ns timestamps + float64)
is ~300MB - a 16x reduction - and vectorized range-extends stop allocating
millions of transient tuples via zip().

CurveBuffer deliberately mimics the little slice of list behavior the
existing consumers rely on (len(), truthiness, iteration yielding (t, v)
tuples), so tests and any code still holding plain lists keep working -
curve_arrays() below is the one canonical "give me numpy arrays out of
either representation" helper for the vectorized consumers
(stop_out.forward_fill_series, equity.build_equity_curve).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


class CurveBuffer:
    """Growable pair of parallel numpy arrays (datetime64[ns] times +
    float64 values) with amortized O(1) append and vectorized extend.
    Grows geometrically (x2) like CPython's list, so per-tick appends in
    the slow reference engine stay cheap too."""

    __slots__ = ("_times", "_values", "_n")

    def __init__(self, initial_capacity: int = 1024):
        self._times = np.empty(initial_capacity, dtype="datetime64[ns]")
        self._values = np.empty(initial_capacity, dtype=np.float64)
        self._n = 0

    def _ensure_capacity(self, need: int) -> None:
        cap = len(self._times)
        if need <= cap:
            return
        new_cap = max(cap * 2, need)
        new_times = np.empty(new_cap, dtype="datetime64[ns]")
        new_values = np.empty(new_cap, dtype=np.float64)
        new_times[: self._n] = self._times[: self._n]
        new_values[: self._n] = self._values[: self._n]
        self._times = new_times
        self._values = new_values

    def append(self, time, value: float) -> None:
        self._ensure_capacity(self._n + 1)
        self._times[self._n] = time
        self._values[self._n] = value
        self._n += 1

    def extend_arrays(self, times: np.ndarray, values: np.ndarray) -> None:
        """Vectorized bulk append - times and values must be equal-length
        1-D arrays (times datetime64-castable, values float-castable)."""
        k = len(times)
        if k == 0:
            return
        self._ensure_capacity(self._n + k)
        self._times[self._n : self._n + k] = times
        self._values[self._n : self._n + k] = values
        self._n += k

    @property
    def times(self) -> np.ndarray:
        """View (no copy) of the recorded times."""
        return self._times[: self._n]

    @property
    def values(self) -> np.ndarray:
        """View (no copy) of the recorded values."""
        return self._values[: self._n]

    def to_series(self) -> pd.Series:
        return pd.Series(self.values, index=self.times)

    def __len__(self) -> int:
        return self._n

    def __bool__(self) -> bool:
        return self._n > 0

    def __iter__(self):
        # tuple-compatibility for consumers/tests written against the old
        # list[tuple] representation - NOT for hot paths (allocates per row).
        return zip(self.times, self.values)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return list(zip(self._times[: self._n][i], self._values[: self._n][i]))
        return (self._times[: self._n][i], float(self._values[: self._n][i]))


def curve_arrays(curve) -> tuple[np.ndarray, np.ndarray]:
    """(times, values) numpy arrays out of either a CurveBuffer or the
    legacy list[tuple[time, float]] representation (still used by tests and
    hand-built fixtures). Empty input -> two empty arrays."""
    if isinstance(curve, CurveBuffer):
        return curve.times, curve.values
    if not curve:
        return np.empty(0, dtype="datetime64[ns]"), np.empty(0, dtype=np.float64)
    times = np.array([t for t, _ in curve])
    values = np.array([v for _, v in curve], dtype=np.float64)
    return times, values
