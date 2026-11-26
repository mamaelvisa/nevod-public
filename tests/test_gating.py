import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.gating import (
    is_close_pause_elapsed,
    is_leverage_valid,
    is_min_time_step_valid,
    is_within_final_grid_date,
    is_within_weekly_trade_window,
)
from python_bridge.engine.settings import EngineSettings


def test_final_grid_date_none_never_blocks():
    s = EngineSettings(final_stop_trading=None)
    assert is_within_final_grid_date(s, pd.Timestamp("2030-01-01"))


def test_final_grid_date_blocks_after_cutoff():
    s = EngineSettings(final_stop_trading=np.datetime64("2025-02-01"))
    assert is_within_final_grid_date(s, pd.Timestamp("2025-01-31"))
    assert not is_within_final_grid_date(s, pd.Timestamp("2025-02-01"))
    assert not is_within_final_grid_date(s, pd.Timestamp("2025-03-01"))


def _find_weekday(target_pandas_dayofweek: int, near="2025-01-01") -> pd.Timestamp:
    """target_pandas_dayofweek: pandas convention, Monday=0..Sunday=6."""
    ts = pd.Timestamp(near)
    while ts.dayofweek != target_pandas_dayofweek:
        ts += pd.Timedelta(days=1)
    return ts


def test_weekly_window_default_allows_a_weekday():
    s = EngineSettings()  # default Sun 00:00 -> Sat 12:00
    wednesday = _find_weekday(2)  # pandas Wed=2
    assert is_within_weekly_trade_window(s, wednesday + pd.Timedelta(hours=15))


def test_weekly_window_default_blocks_saturday_afternoon():
    s = EngineSettings()
    saturday = _find_weekday(5)  # pandas Sat=5
    assert is_within_weekly_trade_window(s, saturday + pd.Timedelta(hours=11))   # still morning, allowed
    assert not is_within_weekly_trade_window(s, saturday + pd.Timedelta(hours=13))  # afternoon, blocked


def test_weekly_window_default_allows_sunday_just_after_midnight():
    s = EngineSettings()
    sunday = _find_weekday(6)  # pandas Sun=6
    assert not is_within_weekly_trade_window(s, sunday)  # exactly midnight - boundary, blocked
    assert is_within_weekly_trade_window(s, sunday + pd.Timedelta(minutes=1))


def test_min_time_step_disabled_by_default():
    s = EngineSettings(min_time_step=0)
    t0 = pd.Timestamp("2025-01-01")
    assert is_min_time_step_valid(s, t0, t0)  # even zero elapsed time is fine when disabled


def test_min_time_step_blocks_until_elapsed():
    s = EngineSettings(min_time_step=60)
    t0 = np.datetime64("2025-01-01T00:00:00")
    assert not is_min_time_step_valid(s, t0, t0 + np.timedelta64(30, "s"))
    assert is_min_time_step_valid(s, t0, t0 + np.timedelta64(61, "s"))


def test_close_pause_disabled_by_default():
    s = EngineSettings(pause_on_close_in_sec=0)
    t0 = pd.Timestamp("2025-01-01")
    assert is_close_pause_elapsed(s, t0, t0)


def test_close_pause_blocks_until_elapsed():
    s = EngineSettings(pause_on_close_in_sec=60)
    t0 = np.datetime64("2025-01-01T00:00:00")
    assert not is_close_pause_elapsed(s, t0, t0 + np.timedelta64(30, "s"))
    assert is_close_pause_elapsed(s, t0, t0 + np.timedelta64(61, "s"))


def test_min_time_step_is_strict_at_the_exact_boundary():
    # EA: `min_time_step < (int)(now - open)` - elapsed EXACTLY == step is
    # still blocked, and milliseconds are truncated before comparing
    s = EngineSettings(min_time_step=60)
    t0 = np.datetime64("2025-01-01T00:00:00.700", "ns")
    # 60.2s of wall time (tick at 00:01:00.900), but MQL datetimes are whole
    # seconds: distance = 60 - 0 = 60, NOT > 60 -> blocked (the old float
    # comparison 60.2 > 60 let this through)
    assert not is_min_time_step_valid(s, t0, t0 + np.timedelta64(60_200, "ms"))
    # tick at 00:01:01.700 -> distance 61 > 60 -> allowed
    assert is_min_time_step_valid(s, t0, t0 + np.timedelta64(61_000, "ms"))


def test_close_pause_is_non_strict_at_the_exact_boundary():
    # EA: proceed when `pause <= (int)(now - close)` (logic_handler.mqh:1081)
    # - elapsed EXACTLY == pause already proceeds, unlike min_time_step
    s = EngineSettings(pause_on_close_in_sec=60)
    t0 = np.datetime64("2025-01-01T00:00:00", "ns")
    assert not is_close_pause_elapsed(s, t0, t0 + np.timedelta64(59_900, "ms"))
    assert is_close_pause_elapsed(s, t0, t0 + np.timedelta64(60_000, "ms"))


def test_close_pause_truncates_milliseconds_like_mql_datetimes():
    # close at X.900: MQL stores whole seconds, so a tick at X+60.050 already
    # reads distance=60 and proceeds - the old ms-precision math (59.15s
    # elapsed) kept blocking for another 850ms, landing on a different tick
    s = EngineSettings(pause_on_close_in_sec=60)
    close = np.datetime64("2025-01-01T00:00:00.900", "ns")
    assert is_close_pause_elapsed(s, close, close + np.timedelta64(59_150, "ms"))


def test_leverage_check_disabled_by_default():
    s = EngineSettings(min_leverage=0)
    assert is_leverage_valid(s, account_leverage=1)


def test_leverage_check_blocks_below_minimum():
    s = EngineSettings(min_leverage=500)
    assert not is_leverage_valid(s, account_leverage=100)
    assert is_leverage_valid(s, account_leverage=500)
