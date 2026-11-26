import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel, pad_spread


def test_pad_spread_widens_around_mid():
    ticks = pd.DataFrame({"bid": [1.1000], "ask": [1.1002]})
    padded = pad_spread(ticks, padding_pips=2.0, pip_size=0.0001)

    mid = (1.1000 + 1.1002) / 2
    assert padded["bid"].iloc[0] < 1.1000
    assert padded["ask"].iloc[0] > 1.1002
    assert (padded["ask"].iloc[0] + padded["bid"].iloc[0]) / 2 == pytest.approx(mid)
    # original spread (1.1002-1.1000=0.0002 -> 2 pips at pip_size=0.0001) + 2 pip padding = 4 pip total
    new_spread_pips = (padded["ask"].iloc[0] - padded["bid"].iloc[0]) / 0.0001
    assert new_spread_pips == pytest.approx(4.0, abs=1e-6)


def test_pad_spread_zero_is_noop():
    ticks = pd.DataFrame({"bid": [1.1000], "ask": [1.1002]})
    padded = pad_spread(ticks, padding_pips=0.0, pip_size=0.0001)
    assert padded["bid"].iloc[0] == 1.1000
    assert padded["ask"].iloc[0] == 1.1002


def test_execution_delay_advances_to_later_tick():
    times = pd.Series(pd.date_range("2025-01-01", periods=5, freq="100ms"))
    model = ExecutionDelayModel(min_ms=150, max_ms=150, seed=1)  # fixed delay for determinism
    idx = model.advance(times, from_idx=0)
    # trigger at t=0, +150ms lands exactly on the tick at t=200ms (index 2)
    assert idx == 2


def test_execution_delay_clamps_at_end_of_data():
    times = pd.Series(pd.date_range("2025-01-01", periods=3, freq="100ms"))
    model = ExecutionDelayModel(min_ms=10_000, max_ms=10_000, seed=1)
    idx = model.advance(times, from_idx=0)
    assert idx == len(times) - 1


def test_execution_delay_zero_never_goes_backward_on_duplicate_timestamps():
    # Real tick data carries runs of identical timestamps. With a zero delay,
    # searchsorted(side="left") lands on the FIRST tick of the trigger's
    # timestamp group - before the fix this rewound the engines' cursor into
    # a close/reopen livelock (v4 campaign, 2026-07-08).
    t = pd.Timestamp("2025-01-01 00:00:00.000")
    times = pd.Series([t, t, t, t, t + pd.Timedelta(milliseconds=1)]).values
    model = ExecutionDelayModel(min_ms=0, max_ms=0, seed=1)
    for from_idx in range(4):
        assert model.advance(times, from_idx=from_idx) == from_idx


def test_execution_delay_zero_is_instant_fill_at_trigger_tick():
    times = pd.Series(pd.date_range("2025-01-01", periods=5, freq="100ms")).values
    model = ExecutionDelayModel(min_ms=0, max_ms=0, seed=1)
    assert model.advance(times, from_idx=3) == 3
