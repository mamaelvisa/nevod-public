# -*- coding: utf-8 -*-
"""Per-tick DERIVED arrays: the keys are computed, the rest is shared (T-222).

A worker's tape is an mmap that every process on the box shares. What made a
four-year FX worker cost 6-8 GB of PRIVATE memory was not the tape but six
full-length arrays derived FROM it - 67 bytes per tick, private in every
slot, so the farm's ceiling for that class of job was 20 processes on 192 GB
(T-212 п.3, 05.09.2026). This module removes two of those classes.

* `MinuteKeys` - the minute and calendar-day keys the interleaved driver used
  to materialise as two int64 arrays of the tape's own length (8 bytes per
  tick each: `minutes` and `days`). A datetime64[ns] tape IS its own
  nanosecond count, so `times.view("i8")` is a ZERO-COPY int64 view of the
  same mmap, and every question those two arrays answered is one integer
  division of one element or one searchsorted on that view:

      minute(i)          = t[i] // 60e9
      next_minute_idx(i) = searchsorted(t, (minute(i) + 1) * 60e9)
      day(i)             = t[i] // 86400e9
      next_day_idx(d)    = searchsorted(t, (d + 1) * 86400e9)

  Identical numbers, not merely close ones: floor(floor(x/60e9)/1440) ==
  floor(x/86400e9) for every x, and a searchsorted over a monotone key is the
  searchsorted over its monotone preimage. A caller that ALREADY has a
  minutes array (a bench sweep over one tape hands one in through
  `_precomputed_derived["minutes_i64"]`) keeps using it - same answers, and
  the mmap sidecar it passes is shared rather than private anyway.

* `shared_bar_range_pips` - the running bar range genuinely has to be
  COMPUTED (a per-bar cummax/cummin over the bid), so it cannot be answered
  from a view. It is computed ONCE into an on-disk .npy next to the tick
  sidecars and served to every worker with np.load(mmap_mode="r") - the same
  trick engine/spread_prep.py plays for padded prices, with the same stampede
  lock. BIT-IDENTITY is by construction rather than by argument: it is the
  very same fills.compute_running_bar_range_pips writing into a memmap `out`
  instead of into a private np.empty.

Every consumer of both arrays was audited for writes before this landed
(T-222 п.3): `bar_range_pips` is only ever indexed (tick_core's
_can_open_first_order / _can_add_level / _pending_mode_step / _reopen_after_
tp_close, and the fast twins) and `minutes`/`days` were only ever indexed and
searchsorted. The proof was already in the tree: the vol-filter-off branch has
served `np.broadcast_to(0.0, n)` - a read-only zero-strided view - to those
same consumers since 2026-07-10, and a write would have raised there.
"""
from __future__ import annotations

import os
import time

import numpy as np

from . import lockpulse

NS_MIN = 60_000_000_000
NS_DAY = 86_400_000_000_000
MIN_PER_DAY = 1440

# Below this the private array is under ~40 MB and a disk round-trip buys
# nothing; spread_prep uses 20M for the same reason on arrays it must also
# WRITE. A bar-range sidecar is 8 bytes per tick on disk against 8 bytes per
# tick per WORKER in RAM, so the trade turns positive much earlier.
_MIN_DISK_LEN = 5_000_000
_LOCK_WAIT_SEC = 1800


class MinuteKeys:
    """Minute / calendar-day keys of a tape without a full-length array.

    `times_ns` is the int64 nanosecond VIEW of the tape (engine
    `_rt_times_ns`); `arr` is an optional already-materialised minutes array
    (an mmap sidecar from `_precomputed_derived["minutes_i64"]`), used when
    given. See the module docstring for why the two forms agree exactly.
    """

    __slots__ = ("ns", "arr")

    def __init__(self, times_ns, arr=None):
        self.ns = times_ns
        self.arr = arr

    def minute(self, i: int) -> int:
        arr = self.arr
        if arr is not None:
            return int(arr[i])
        return int(self.ns[i]) // NS_MIN

    def next_minute_idx(self, i: int) -> int:
        """First tick index of the NEXT minute after tick i's."""
        arr = self.arr
        if arr is not None:
            return int(np.searchsorted(arr, arr[i] + 1, side="left"))
        return int(np.searchsorted(self.ns, (int(self.ns[i]) // NS_MIN + 1) * NS_MIN,
                                   side="left"))

    def day(self, i: int) -> int:
        arr = self.arr
        if arr is not None:
            return int(arr[i]) // MIN_PER_DAY
        return int(self.ns[i]) // NS_DAY

    def next_day_idx(self, day_key: int) -> int:
        """First tick index of calendar day `day_key` + 1."""
        arr = self.arr
        if arr is not None:
            return int(np.searchsorted(arr, (int(day_key) + 1) * MIN_PER_DAY, side="left"))
        return int(np.searchsorted(self.ns, (int(day_key) + 1) * NS_DAY, side="left"))


def times_ns_i8(times) -> np.ndarray:
    """int64 nanosecond view of a datetime64[ns] time array, WITHOUT a copy.

    `arr.astype("datetime64[ns]").astype("int64")` - the shape this project
    wrote five times (costs.py, portfolio.py x4) - materialises TWO private
    full-length copies: a datetime64[ns] transient and the int64 result. On a
    conversion tape that is 19.3 bytes per tick of private memory per worker
    for a number the mmap already holds. A datetime64[ns] array IS its own ns
    count, so `.view("i8")` reads the same integers at zero cost and
    searchsorted compares exactly the same values.

    Anything that is NOT datetime64[ns] (object dtype, datetime64[us], a
    plain list from a synthetic test frame) keeps the old conversion -
    correctness first, sharing second.
    """
    arr = np.asarray(times)
    if arr.dtype == np.dtype("datetime64[ns]"):
        return arr.view("i8")
    return arr.astype("datetime64[ns]").astype("int64")


def _whole_file_root(arr, suffix: str) -> str | None:
    """Path stem of the sidecar `arr` IS, or None when it is not one.

    A SLICE of a memmap keeps `.filename`, so the length is checked against
    the file's own header: two different slices of one covering window must
    never collide on one derived sidecar.
    """
    fn = getattr(arr, "filename", None)
    if not fn or not str(fn).endswith(suffix):
        return None
    try:
        if np.load(fn, mmap_mode="r").shape != (len(arr),):
            return None
    except (OSError, ValueError, EOFError):
        return None
    return str(fn)[:-len(suffix)]


def _brp_tag(timeframe_minutes, pip_size, point_size) -> str:
    def f(x):
        return repr(float(x)).replace(".", "d").replace("-", "n")
    return "brp_t%d_p%s_q%s" % (int(timeframe_minutes), f(pip_size),
                                f(point_size) if point_size else "none")


def shared_bar_range_pips(ticks, timeframe_minutes: int, pip_size: float,
                          point_size: float | None = None):
    """fills.compute_running_bar_range_pips, mmap-shared across workers.

    Falls back to the private in-RAM array for a small window, a synthetic
    frame, or any failure of the disk path - sharing is an optimisation,
    the array is not.
    """
    from .fills import compute_running_bar_range_pips

    n = len(ticks)
    bid = ticks["bid"].to_numpy()
    root = _whole_file_root(bid, ".bid.npy")
    if root is None or n < _MIN_DISK_LEN:
        return compute_running_bar_range_pips(ticks, timeframe_minutes, pip_size,
                                              point_size=point_size)

    out_path = "%s.%s.npy" % (root, _brp_tag(timeframe_minutes, pip_size, point_size))

    def _load():
        try:
            got = np.load(out_path, mmap_mode="r")
        except (OSError, ValueError, EOFError):
            try:
                os.remove(out_path)
            except OSError:
                pass
            return None
        return got if got.shape == (n,) else None

    if os.path.exists(out_path):
        got = _load()
        if got is not None:
            return got

    lock = out_path + ".lock"
    got_lock = lockpulse.take(lock)
    try:
        if not got_lock:
            # T-263. Здесь сборка идёт ОДНИМ вызовом, промежуточного пульса нет -
            # поэтому решающий признак живости это сам владелец (pid на этой машине),
            # а молчание судится по ПОЛНОМУ времени ожидания, не по короткому порогу:
            # иначе честную длинную сборку объявили бы мёртвой и запустили второй раз.
            got_lock = lockpulse.wait_or_claim(lock, stale_sec=_LOCK_WAIT_SEC)
            got = _load() if os.path.exists(out_path) else None
            if got is not None:
                if got_lock:
                    lockpulse.release(lock)
                    got_lock = False
                return got
            if not got_lock:
                return compute_running_bar_range_pips(ticks, timeframe_minutes,
                                                      pip_size, point_size=point_size)
        tmp = "%s.%d.tmp" % (out_path, os.getpid())
        buf = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.float64, shape=(n,))
        try:
            compute_running_bar_range_pips(ticks, timeframe_minutes, pip_size,
                                           point_size=point_size, out=buf)
            buf.flush()
        finally:
            del buf
        os.replace(tmp, out_path)
        got = _load()
        if got is not None:
            return got
        return compute_running_bar_range_pips(ticks, timeframe_minutes, pip_size,
                                              point_size=point_size)
    finally:
        if got_lock:
            lockpulse.release(lock)
