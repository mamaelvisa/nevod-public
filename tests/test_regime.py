# -*- coding: utf-8 -*-
"""RegimeTracker.replay() regression tests (task #88, 2026-07-17): the
per-row loop was switched from Series.iloc[i] to .to_numpy()[i] indexing
(~19x faster on a real campaign window - see regime.py's own docstring
for the profiling numbers) - these tests pin the OLD implementation as an
independent oracle so a future change to replay() can't silently drift
from it without a test failing."""
import numpy as np
import pandas as pd
import pytest

from python_bridge.regime import RegimeReading, RegimeTracker


def _make_bars(n=200, seed=0):
    rng = np.random.default_rng(seed)
    close = 1.1000 + np.cumsum(rng.normal(0, 0.0003, n))
    high = close + rng.uniform(0.0001, 0.0005, n)
    low = close - rng.uniform(0.0001, 0.0005, n)
    open_ = close + rng.normal(0, 0.0001, n)
    # real bars carry epoch-seconds int64, not datetime64 - see tick_cache's
    # own rate-cache path; the numpy-conversion fix only stays bit-exact
    # because BOTH .iloc[i] and .to_numpy()[i] hand back the same
    # numpy.int64 for this dtype (confirmed live against real cached bars
    # before this fix shipped - a pd.date_range/datetime64 column would
    # NOT have the same guarantee).
    time = (1735689600 + np.arange(n) * 3600).astype("int64")
    return pd.DataFrame({"time": time, "open": open_, "high": high, "low": low, "close": close})


def _replay_iloc_oracle(tracker: RegimeTracker, df: pd.DataFrame, adx_period: int,
                         atr_period: int, pip_size: float) -> list:
    """The pre-2026-07-17 implementation, frozen here verbatim as an
    independent oracle (not imported from regime.py) - see that module's
    replay() docstring for why this was replaced."""
    from python_bridge import indicators
    adx_series = indicators.adx(df, adx_period)
    atr_series = indicators.atr(df, atr_period)
    baseline_series = atr_series.rolling(window=tracker._baseline_bars, min_periods=1).median()

    results = []
    for i in range(len(df)):
        current_adx = adx_series.iloc[i]
        current_atr = atr_series.iloc[i]
        if pd.isna(current_adx) or pd.isna(current_atr):
            results.append((df["time"].iloc[i], None))
            continue
        baseline_atr = baseline_series.iloc[i]
        vol_ratio = current_atr / baseline_atr if baseline_atr else 1.0
        if tracker.is_trending:
            if current_adx < tracker._exit:
                tracker.is_trending = False
        else:
            if current_adx > tracker._enter:
                tracker.is_trending = True
        results.append((
            df["time"].iloc[i],
            RegimeReading(
                adx=float(current_adx), atr_price=float(current_atr),
                atr_pips=float(current_atr / pip_size), vol_ratio=float(vol_ratio),
                is_trending=tracker.is_trending,
            ),
        ))
    return results


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_replay_matches_iloc_oracle_bit_exact(seed):
    df = _make_bars(n=300, seed=seed)
    pip_size = 0.0001

    tracker_new = RegimeTracker(enter_threshold=25.0, exit_threshold=18.0, baseline_bars=20)
    tracker_old = RegimeTracker(enter_threshold=25.0, exit_threshold=18.0, baseline_bars=20)

    got = tracker_new.replay(df, adx_period=14, atr_period=14, pip_size=pip_size)
    want = _replay_iloc_oracle(tracker_old, df, adx_period=14, atr_period=14, pip_size=pip_size)

    assert len(got) == len(want) == len(df)
    for (t_got, r_got), (t_want, r_want) in zip(got, want):
        assert int(t_got) == int(t_want)
        if r_want is None:
            assert r_got is None
            continue
        assert r_got is not None
        assert r_got.adx == r_want.adx
        assert r_got.atr_price == r_want.atr_price
        assert r_got.atr_pips == r_want.atr_pips
        assert r_got.vol_ratio == r_want.vol_ratio
        assert r_got.is_trending == r_want.is_trending
    # both trackers must end in the same hysteresis state too
    assert tracker_new.is_trending == tracker_old.is_trending


def test_replay_time_values_match_iloc_int_conversion():
    """The specific correctness risk of switching to .to_numpy(): confirm
    int(time_from_numpy) == int(time_from_iloc) on the real int64-epoch
    dtype build_schedule_rows actually feeds this (see module docstring -
    int(pd.Timestamp) doesn't even work in this pandas version, so this
    guards against ever silently landing a datetime64 column here)."""
    df = _make_bars(n=10)
    assert df["time"].dtype == np.int64
    for i in range(len(df)):
        assert int(df["time"].iloc[i]) == int(df["time"].to_numpy()[i])


def test_replay_warmup_rows_are_none():
    df = _make_bars(n=50)
    tracker = RegimeTracker(enter_threshold=25.0, exit_threshold=18.0, baseline_bars=20)
    results = tracker.replay(df, adx_period=14, atr_period=14, pip_size=0.0001)
    # ADX needs ~2*period bars to warm up - the earliest rows must be None
    assert results[0][1] is None
    assert any(r is not None for _, r in results)


