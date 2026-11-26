# -*- coding: utf-8 -*-
"""T-222: derived per-tick arrays - keys instead of arrays, sidecar instead
of a private copy.

The point of these tests is not that the new code runs; it is that the new
answers are the OLD numbers. Each one holds the pre-T-222 expression beside
the new one and compares them element by element, and the sidecar test
asserts the path actually FIRED (an mmap, read-only, on disk) rather than
quietly falling back to the private array it was meant to replace.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine import derived_prep
from python_bridge.engine.derived_prep import MinuteKeys, shared_bar_range_pips, times_ns_i8
from python_bridge.engine.fills import compute_running_bar_range_pips


def _times(n=200_000, seed=7):
    """Uneven tick times with duplicate stamps, like a real tape."""
    rng = np.random.default_rng(seed)
    step_ms = rng.integers(0, 4000, n).cumsum()
    return (np.datetime64("2025-01-01T00:00:00.000000000")
            + step_ms.astype("timedelta64[ms]").astype("timedelta64[ns]"))


def _synth_ticks(n=200_000, seed=7):
    t = _times(n, seed)
    rng = np.random.default_rng(seed + 1)
    mid = 1.10 + np.cumsum(rng.normal(0, 2e-6, n))
    half = np.abs(rng.normal(3e-5, 1e-5, n)) + 1e-5
    return pd.DataFrame({"time": t, "bid": mid - half, "ask": mid + half})


# ------------------------------------------------------------ the view ---

def test_times_ns_i8_is_a_view_and_the_same_integers():
    t = _times(10_000)
    old = t.astype("datetime64[ns]").astype("int64")   # the pre-T-222 chain
    got = times_ns_i8(t)
    assert np.array_equal(got, old)
    assert got.base is not None, "must be a view, not a copy"
    assert np.shares_memory(got, t)


def test_times_ns_i8_falls_back_for_a_non_ns_dtype():
    t = _times(1_000).astype("datetime64[us]")
    got = times_ns_i8(t)
    assert got.dtype == np.int64
    assert np.array_equal(got, t.astype("datetime64[ns]").astype("int64"))


# ------------------------------------------------------------- the keys ---

def test_minute_and_day_keys_equal_the_arrays_they_replace():
    t = _times(50_000)
    ns = times_ns_i8(t)
    minutes = t.astype("datetime64[m]").astype("int64")          # old `minutes`
    days = ns // 86_400_000_000_000                              # old `days`
    keys = MinuteKeys(ns)
    for i in (0, 1, 17, 4321, 25_000, len(t) - 1):
        assert keys.minute(i) == minutes[i]
        assert keys.day(i) == days[i]
        # the two searchsorted forms the drivers used
        assert keys.next_minute_idx(i) == int(
            np.searchsorted(minutes, minutes[i] + 1, side="left"))
        assert keys.next_day_idx(int(days[i])) == int(
            np.searchsorted(days, days[i] + 1, side="left"))


def test_a_supplied_minutes_sidecar_gives_the_same_answers():
    t = _times(50_000)
    ns = times_ns_i8(t)
    minutes = t.astype("datetime64[m]").astype("int64")
    view_keys = MinuteKeys(ns)
    sidecar_keys = MinuteKeys(ns, minutes)          # _precomputed_derived path
    for i in (0, 3, 999, 49_999):
        assert sidecar_keys.minute(i) == view_keys.minute(i)
        assert sidecar_keys.day(i) == view_keys.day(i)
        assert sidecar_keys.next_minute_idx(i) == view_keys.next_minute_idx(i)
        d = view_keys.day(i)
        assert sidecar_keys.next_day_idx(d) == view_keys.next_day_idx(d)


# ---------------------------------------------------------- the sidecar ---

def test_small_or_synthetic_window_keeps_the_in_ram_array():
    ticks = _synth_ticks(20_000)
    got = shared_bar_range_pips(ticks, 15, 0.0001, point_size=0.00001)
    ref = compute_running_bar_range_pips(ticks, 15, 0.0001, point_size=0.00001)
    assert np.array_equal(got, ref)
    assert getattr(got, "filename", None) is None


def test_out_buffer_is_bit_identical_to_the_allocating_form():
    ticks = _synth_ticks(120_000)
    ref = compute_running_bar_range_pips(ticks, 15, 0.0001, point_size=0.00001)
    buf = np.empty(len(ticks), dtype=np.float64)
    got = compute_running_bar_range_pips(ticks, 15, 0.0001, point_size=0.00001, out=buf)
    assert got is buf
    assert np.array_equal(got, ref), "out= must not change a single bit"
    with pytest.raises(ValueError):
        compute_running_bar_range_pips(ticks, 15, 0.0001, point_size=0.00001,
                                       out=np.empty(7))


def test_sidecar_path_fires_and_is_a_read_only_mmap(tmp_path, monkeypatch):
    """The path the farm actually takes: bid/ask/times are .npy sidecars.

    Threshold lowered for the test only - the mechanics under test are the
    build, the mmap and the read-only-ness, not the size at which they pay.
    """
    monkeypatch.setattr(derived_prep, "_MIN_DISK_LEN", 1_000)
    ticks = _synth_ticks(60_000)
    root = str(tmp_path / "EURUSD_2025-01-01_2025-06-01_deadbeef.parquet")
    np.save(root + ".times.npy", ticks["time"].values)
    np.save(root + ".bid.npy", ticks["bid"].to_numpy())
    np.save(root + ".ask.npy", ticks["ask"].to_numpy())

    class _Col:
        def __init__(self, a):
            self._a = a

        @property
        def values(self):
            return self._a

        def to_numpy(self, copy=False):
            return self._a

    class _Arrays:
        def __init__(self, t, b, a):
            self._c = {"time": t, "bid": b, "ask": a}

        def __getitem__(self, k):
            return _Col(self._c[k])

        def __len__(self):
            return len(self._c["time"])

    mm = _Arrays(np.load(root + ".times.npy", mmap_mode="r"),
                 np.load(root + ".bid.npy", mmap_mode="r"),
                 np.load(root + ".ask.npy", mmap_mode="r"))

    ref = compute_running_bar_range_pips(ticks, 15, 0.0001, point_size=0.00001)
    got = shared_bar_range_pips(mm, 15, 0.0001, point_size=0.00001)
    assert getattr(got, "filename", None), "the disk path did NOT fire"
    assert not got.flags.writeable, "a shared sidecar must be read-only"
    assert np.array_equal(got, ref)

    # second call serves the cache, same bytes, no rebuild
    again = shared_bar_range_pips(mm, 15, 0.0001, point_size=0.00001)
    assert np.array_equal(again, ref)
    # a different vol timeframe is a DIFFERENT sidecar, not the same one
    other = shared_bar_range_pips(mm, 5, 0.0001, point_size=0.00001)
    assert not np.array_equal(other, ref)


def test_a_slice_of_a_sidecar_is_not_mistaken_for_the_file(tmp_path, monkeypatch):
    """Two different slices of one covering window must not collide on one
    derived sidecar - the length is checked against the file's own header."""
    monkeypatch.setattr(derived_prep, "_MIN_DISK_LEN", 1_000)
    ticks = _synth_ticks(40_000)
    root = str(tmp_path / "EURUSD_2024-01-01_2026-01-01_cafe.parquet")
    np.save(root + ".bid.npy", ticks["bid"].to_numpy())
    full = np.load(root + ".bid.npy", mmap_mode="r")
    assert derived_prep._whole_file_root(full, ".bid.npy") == root
    assert derived_prep._whole_file_root(full[:10_000], ".bid.npy") is None
