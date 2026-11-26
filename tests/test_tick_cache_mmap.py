"""Speed step 3: load_or_fetch_mmap must serve bit-identical arrays to the
parquet path through the TickArrays duck type, build its .npy sidecars
exactly once, and fall back to wrapping a synthetic frame when the parquet
entry doesn't exist (mocked-fetch tests)."""

import os
from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd

from python_bridge import tick_cache


def _ticks(n=500):
    times = pd.date_range("2025-03-01", periods=n, freq="250ms")
    bid = 1.1 + np.random.default_rng(3).normal(0, 1e-4, n).cumsum()
    return pd.DataFrame({"time": times, "bid": bid, "ask": bid + 2e-5})


def test_mmap_roundtrip_and_sidecars(tmp_path):
    df = _ticks()
    d1, d2 = datetime(2025, 3, 1), datetime(2025, 3, 2)
    cache_dir = str(tmp_path)

    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=df, create=True):
        ta = tick_cache.load_or_fetch_mmap("EURUSD", d1, d2, cache_dir=cache_dir)

    assert len(ta) == len(df)
    assert np.array_equal(ta["time"].values, df["time"].values)
    assert np.array_equal(ta["bid"].to_numpy(), df["bid"].to_numpy())
    assert np.array_equal(ta["ask"].to_numpy(), df["ask"].to_numpy())
    # .values and .to_numpy() are the same object (zero-copy duck type)
    assert ta["bid"].values is ta["bid"].to_numpy()

    sidecars = [p for p in os.listdir(cache_dir) if p.endswith(".npy")]
    assert len(sidecars) == 3
    assert not [p for p in os.listdir(cache_dir) if p.endswith(".tmp")]

    # second load: pure cache hit, mmap-backed
    ta2 = tick_cache.load_or_fetch_mmap("EURUSD", d1, d2, cache_dir=cache_dir, require_cache=True)
    assert isinstance(ta2["bid"].to_numpy(), np.memmap)
    assert np.array_equal(ta2["bid"].to_numpy(), df["bid"].to_numpy())
    assert np.array_equal(ta2["time"].values, df["time"].values)
    assert ta2["time"].values.dtype == np.dtype("datetime64[ns]")


def test_mmap_wraps_frame_when_no_parquet(tmp_path):
    """Mocked load_or_fetch (the pattern the worker tests use) - no parquet
    on disk, so no sidecars may be written and the frame is wrapped."""
    df = _ticks(50)
    with patch("python_bridge.tick_cache.load_or_fetch", return_value=df):
        ta = tick_cache.load_or_fetch_mmap(
            "EURUSD", datetime(2025, 4, 1), datetime(2025, 4, 2), cache_dir=str(tmp_path))
    assert len(ta) == 50
    assert np.array_equal(ta["ask"].to_numpy(), df["ask"].to_numpy())
    assert os.listdir(str(tmp_path)) == []
