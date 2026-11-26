"""Cross-validation: VectorizedTickGridEngine must produce IDENTICAL cycles
to TickGridEngine (the slow, trace-verified reference) on the same input.
This is the critical check for the vectorized engine - it is not trusted
until it matches the slow engine exactly, on more than one kind of scenario
(quick closes, stagnation triggering the ct-timer, multi-level adds, both
directions)."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _random_walk_ticks(n=3000, seed=7, start=1.1000, vol=0.00004):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    bid = mid - spread / 2
    ask = mid + spread / 2
    times = pd.date_range("2025-01-01", periods=n, freq="500ms")
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def _run_both(settings: EngineSettings, ticks: pd.DataFrame, is_buy: bool, delay_seed=1):
    slow = TickGridEngine(
        settings, PIP_SIZE, CONTRACT_SIZE, is_buy,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=delay_seed),
    )
    fast = VectorizedTickGridEngine(
        settings, PIP_SIZE, CONTRACT_SIZE, is_buy,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=delay_seed),
    )
    slow_cycles = slow.run(ticks)
    fast_cycles = fast.run(ticks)
    return slow, fast, slow_cycles, fast_cycles


def _assert_cycles_match(slow_cycles, fast_cycles):
    assert len(slow_cycles) == len(fast_cycles)
    for s, f in zip(slow_cycles, fast_cycles):
        assert s.direction == f.direction
        assert s.levels == f.levels
        assert s.closed == f.closed
        assert s.open_time == f.open_time
        assert s.close_time == f.close_time
        assert s.profit == pytest.approx(f.profit, abs=1e-6)
        assert s.lifetime_hours == pytest.approx(f.lifetime_hours, abs=1e-9)


@pytest.mark.parametrize("is_buy", [True, False])
def test_matches_slow_engine_on_random_walk(is_buy):
    s = EngineSettings(
        lots=0.01, grid_step=80, take_proffit=40, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0,  # isolate price-driven behavior first
    )
    ticks = _random_walk_ticks(n=4000, seed=11)
    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy)
    _assert_cycles_match(slow_cycles, fast_cycles)


@pytest.mark.parametrize("is_buy", [True, False])
def test_matches_slow_engine_with_ct_timer_active(is_buy):
    s = EngineSettings(
        lots=0.01, grid_step=80, take_proffit=50,
        take_proffit_level1=2, take_proffit_level1_corr=-55,  # forces a negative offset at order_count=2, same trick as test_ct_timer.py
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=6,
        take_profit_control_timing=30, take_profit_control_noloss_fixpips=5,
    )
    ticks = _random_walk_ticks(n=6000, seed=23, vol=0.00003)
    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy)
    _assert_cycles_match(slow_cycles, fast_cycles)


def test_matches_on_explicit_stagnation_scenario():
    """Same scenario as tests/test_ct_timer.py - deliberately stagnant
    prices so the ct-timer is the only thing that can move the story
    forward, plus a delay model so the vectorized/slow fill timing must
    also agree exactly."""
    s = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50,
        take_proffit_level1=2, take_proffit_level1_corr=-55,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=5,
        take_profit_control_timing=60, take_profit_control_noloss_fixpips=5,
        vol_candle_max_size=0,
    )
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    rows = [(t0, 1.0999, 1.1001), (t0 + pd.Timedelta(seconds=1), 1.0899, 1.0901)]
    for sec in range(2, 200, 2):
        rows.append((t0 + pd.Timedelta(seconds=sec), 1.0900, 1.0902))
    # finally let it recover enough to close on the shrunk TP
    rows.append((t0 + pd.Timedelta(seconds=200), 1.0950, 1.0952))
    ticks = pd.DataFrame(rows, columns=["time", "bid", "ask"])

    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy=True, delay_seed=5)
    _assert_cycles_match(slow_cycles, fast_cycles)
    assert slow_cycles[0].closed  # sanity: the scenario actually exercises a close, not just an open snapshot


@pytest.mark.parametrize("is_buy", [True, False])
def test_matches_slow_engine_with_vol_filter_active_at_default(is_buy):
    # vol_candle_max_size defaults to 15 (the EA's real default) - deliberately
    # NOT disabled here, on a genuinely volatile random walk likely to trip it.
    s = EngineSettings(
        lots=0.01, grid_step=60, take_proffit=30, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0,
    )
    ticks = _random_walk_ticks(n=8000, seed=31, vol=0.00008)
    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy)
    _assert_cycles_match(slow_cycles, fast_cycles)


def test_open_cycle_snapshot_carries_end_of_data_mark_to_market():
    """A grid still open when the data ends must report its end-of-data
    floating P&L in the snapshot (what a real tester pass realizes by
    force-closing) - it was a 0.0 placeholder before 2026-07-08, which made
    a stuck losing grid invisible to profit metrics (the dominant term of
    the v4 basket's py-vs-MT5 gaps, worst case -77.7% on dda15b8f)."""
    s = EngineSettings(
        lots=0.01, grid_step=500, take_proffit=100, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0, vol_candle_max_size=0,
    )
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    rows = [
        (t0 + pd.Timedelta(seconds=i), b, b + 0.0002)
        for i, b in enumerate([1.1000, 1.0990, 1.0980, 1.0970])
    ]
    ticks = pd.DataFrame(rows, columns=["time", "bid", "ask"])

    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy=True)
    _assert_cycles_match(slow_cycles, fast_cycles)

    assert len(fast_cycles) == 1
    snap = fast_cycles[0]
    assert not snap.closed and snap.close_time is None
    # buy opened at the first ask (1.1002), marked at the final bid (1.0970)
    assert snap.profit == pytest.approx((1.0970 - 1.1002) * CONTRACT_SIZE * 0.01, abs=1e-9)
    assert snap.lifetime_hours == pytest.approx(3 / 3600.0, abs=1e-9)


def test_zero_delay_fill_inside_duplicate_timestamp_group_never_rewinds():
    """Regression for the 2026-07-08 v4-campaign livelock: real tick data
    carries runs of identical timestamps, and with a zero-delay model a TP
    triggering on a LATER member of such a group used to fill at the group's
    FIRST tick - behind the cursor - rewinding both engines into an endless
    close/reopen loop with unbounded cycles/curve growth."""
    s = EngineSettings(
        lots=0.01, grid_step=80, take_proffit=40, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0, vol_candle_max_size=0,
    )
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    t1 = t0 + pd.Timedelta(seconds=30)
    t2 = t1 + pd.Timedelta(seconds=30)
    rows = [
        (t0, 1.0999, 1.1001),  # first order opens at ask=1.1001, TP at bid>=1.1041
        (t1, 1.1020, 1.1022),  # same-timestamp group: TP is crossed only by
        (t1, 1.1030, 1.1032),  # the group's later members
        (t1, 1.1042, 1.1044),
        (t1, 1.1042, 1.1044),
        (t2, 1.1042, 1.1044),
    ]
    ticks = pd.DataFrame(rows, columns=["time", "bid", "ask"])

    slow = TickGridEngine(
        s, PIP_SIZE, CONTRACT_SIZE, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )
    fast = VectorizedTickGridEngine(
        s, PIP_SIZE, CONTRACT_SIZE, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )
    slow_cycles = slow.run(ticks)
    fast_cycles = fast.run(ticks)
    _assert_cycles_match(slow_cycles, fast_cycles)

    closed = [c for c in fast_cycles if c.closed]
    assert len(closed) == 1
    # filled at the trigger tick's own bid (1.1042) - the group's LATER
    # member, not its first (1.1020)
    assert closed[0].profit == pytest.approx((1.1042 - 1.1001) * CONTRACT_SIZE * 0.01, abs=1e-6)
    assert len(fast_cycles) <= 2  # no phantom close/reopen churn


@pytest.mark.parametrize("is_buy", [True, False])
def test_matches_slow_engine_with_max_spread_cooldown_active(is_buy):
    s = EngineSettings(
        lots=0.01, grid_step=50, take_proffit=25, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0, vol_candle_max_size=0,
        # raw EA input semantics (x10 inside): 2 -> 20-point threshold, so
        # the +50-point widened ticks below still trip the cooldown
        max_spread=2, max_spread_stop_trading_timing=45,
    )
    ticks = _random_walk_ticks(n=6000, seed=41, vol=0.00005)
    # widen the spread on roughly a third of ticks so max_spread trips
    # repeatedly and its cooldown actually gets exercised
    rng = np.random.default_rng(5)
    wide = rng.random(len(ticks)) < 0.33
    ticks.loc[wide, "ask"] = ticks.loc[wide, "ask"] + 0.0005
    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy)
    _assert_cycles_match(slow_cycles, fast_cycles)


def test_matches_slow_engine_with_final_grid_date_cutoff():
    s = EngineSettings(
        lots=0.01, grid_step=60, take_proffit=30, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=6,
        take_profit_control_timing=0, vol_candle_max_size=0,
        final_stop_trading=np.datetime64("2025-01-01T12:00:00"),
    )
    ticks = _random_walk_ticks(n=8000, seed=51, vol=0.00004)
    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy=True)
    _assert_cycles_match(slow_cycles, fast_cycles)
    # sanity: the cutoff actually did something - no cycle opens after it
    assert all(pd.Timestamp(c.open_time) < pd.Timestamp("2025-01-01T12:00:00") for c in slow_cycles)


def test_matches_slow_engine_with_weekly_schedule_active():
    s = EngineSettings(
        lots=0.01, grid_step=60, take_proffit=30, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=6,
        take_profit_control_timing=0, vol_candle_max_size=0,
        # narrow the weekly window so it's actually exercised over a
        # multi-day span, not just the default (nearly the whole week)
        trade_start_day=1, trade_start_hour=0, trade_start_minute=0,
        trade_end_day=4, trade_end_hour=0, trade_end_minute=0,
    )
    # span a whole week of 1-minute bars so the window boundary is crossed
    # several times
    t0 = pd.Timestamp("2025-01-01")  # a Wednesday
    n = 7 * 24 * 60
    times = pd.date_range(t0, periods=n, freq="1min")
    rng = np.random.default_rng(61)
    mid = 1.10 + rng.normal(0, 0.00002, n).cumsum()
    ticks = pd.DataFrame({"time": times, "bid": mid - 0.00001, "ask": mid + 0.00001})

    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy=True)
    _assert_cycles_match(slow_cycles, fast_cycles)


@pytest.mark.parametrize("is_buy", [True, False])
def test_matches_slow_engine_with_op_stop_gap_chain(is_buy):
    s = EngineSettings(
        lots=0.01, grid_step=80, take_proffit=40, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10,
        take_profit_control_timing=0, vol_candle_max_size=0,
        gap_control="op_stop",
    )
    ticks = _random_walk_ticks(n=2000, seed=71, vol=0.00003)
    # splice in a single-tick gap partway through, big enough to cross
    # several grid_step levels at once regardless of direction
    gap_row = ticks.iloc[500].copy()
    direction = -1 if is_buy else 1  # move price against the grid's average-in direction
    gap_row["bid"] += direction * 0.0350
    gap_row["ask"] += direction * 0.0350
    ticks = pd.concat([ticks.iloc[:500], pd.DataFrame([gap_row]), ticks.iloc[501:]], ignore_index=True)

    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy)
    _assert_cycles_match(slow_cycles, fast_cycles)
    # sanity: the gap actually produced a multi-level jump at some point
    assert any(c.levels >= 2 for c in slow_cycles)


def test_matches_slow_engine_with_max_open_orders_reached():
    # tight grid_step + strong trend so the level cap gets exercised
    s = EngineSettings(
        lots=0.01, grid_step=20, take_proffit=500, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.3, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=4,
        take_profit_control_timing=0,
    )
    ticks = _random_walk_ticks(n=5000, seed=99, vol=0.00006)
    slow, fast, slow_cycles, fast_cycles = _run_both(s, ticks, is_buy=True)
    _assert_cycles_match(slow_cycles, fast_cycles)
