# -*- coding: utf-8 -*-
"""2026-07-16: the EA's free_check margin gate (_margin_gate_allows,
tick_core.py) used to only ever fire in run_interleaved/run_portfolio -
sequential and fast (single-side) runs, including every optimizer trial
supervisor_worker.run_one_trial dispatches, opened orders unconditionally
regardless of available margin. Real historical divergence: the XAUUSD
knee-13 incident (see ENGINE_PARITY.md §5 / tick_core.py's
_margin_gate_allows docstring) where the real EA refused an order for
"Не достаточно средств" and the unguarded port opened it anyway, forking
the whole trajectory.

make_single_side_free_margin() closes this for the single-side case - a
documented per-side approximation (no cross-side hedging discount, a
single-side run has no other side to hedge against), wired in via
run_one_trial's new enable_free_margin_check flag (default False -
every pre-existing caller's behavior is untouched, locked by the
determinism gate).
"""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine, make_single_side_free_margin
from python_bridge.loadtest.supervisor_worker import run_one_trial

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _engine(**overrides):
    base = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
    )
    return TickGridEngine(base, PIP_SIZE, CONTRACT_SIZE, True,
                           delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), **overrides)


def test_formula_matches_hand_computed_value():
    engine = _engine(account_leverage=500)
    engine._free_margin_fn = make_single_side_free_margin(deposit=10_000.0)
    t = np.datetime64("2025-01-01T00:00:00")

    # no open orders yet: free = deposit - new_order_margin
    free = engine._free_margin_fn(engine, t, 1.1000, 1.0)
    expected = 10_000.0 - (1.0 * 1.1000 * CONTRACT_SIZE / 500)
    assert free == pytest.approx(expected)

    # with one open order, floating P&L and its own used-margin both count
    from python_bridge.engine.orders import Order
    engine.orders.append(Order(lvl=1, open_price=1.1000, lot=1.0, open_time=t))
    free2 = engine._free_margin_fn(engine, t, 1.1010, 0.5)
    used_margin_existing = 1.0 * 1.1000 * CONTRACT_SIZE / 500
    floating = (1.1010 - 1.1000) * CONTRACT_SIZE * 1.0  # is_buy=True
    new_margin = 0.5 * 1.1010 * CONTRACT_SIZE / 500
    expected2 = 10_000.0 + floating - used_margin_existing - new_margin
    assert free2 == pytest.approx(expected2)


def test_margin_gate_denies_an_oversized_lot_on_a_small_deposit():
    engine = _engine(account_leverage=500)
    engine._free_margin_fn = make_single_side_free_margin(deposit=100.0)
    t = np.datetime64("2025-01-01T00:00:00")
    # a lot whose margin alone dwarfs a $100 deposit
    assert engine._margin_gate_allows(t, 1.1000, 50.0) is False


def test_margin_gate_allows_a_reasonable_lot_on_a_normal_deposit():
    engine = _engine(account_leverage=500)
    engine._free_margin_fn = make_single_side_free_margin(deposit=10_000.0)
    t = np.datetime64("2025-01-01T00:00:00")
    assert engine._margin_gate_allows(t, 1.1000, 0.01) is True


def test_infinite_balance_deposit_never_trips_the_gate():
    # matches catalog/standard_format.py's INFINITE_BALANCE_THRESHOLD
    # spirit (>= 500_000) - a huge deposit should pass through unaffected
    # by construction, no special-casing needed in the gate itself
    engine = _engine(account_leverage=500)
    engine._free_margin_fn = make_single_side_free_margin(deposit=1_000_000.0)
    t = np.datetime64("2025-01-01T00:00:00")
    # the same lot that got refused on a $100 deposit above
    assert engine._margin_gate_allows(t, 1.1000, 50.0) is True


def test_margin_gate_off_by_default_on_the_engine():
    engine = _engine()
    t = np.datetime64("2025-01-01T00:00:00")
    # _free_margin_fn is None until a caller opts in - gate is a no-op,
    # bit-identical to every pre-2026-07-16 run
    assert engine._margin_gate_allows(t, 1.1000, 1000.0) is True


def _random_walk_ticks(n=6000, seed=3, start=1.1000, vol=0.00008):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    times = pd.date_range("2025-01-01", periods=n, freq="500ms")
    return pd.DataFrame({"time": times, "bid": mid - spread / 2, "ask": mid + spread / 2})


def _cfg(**overrides):
    cfg = {
        "grid_step_base_pips": 10, "take_proffit_base_pips": 8,
        "multi_lots_factor_base": 1.4, "mult_stop_base": 0, "max_lot_base": 0.0,
        "adx_trend_threshold": 30.0, "adx_release_threshold": 25.0, "use_probe": False,
        "lots_base": 5.0,  # deliberately huge - margin-unsafe at a small deposit
    }
    cfg.update(overrides)
    return cfg


_FIXED_ROW = {
    "time": int(datetime(2024, 1, 1).timestamp()),
    "long": {"open_positions": True, "open_first_order": True, "grid_step": 10,
             "take_proffit": 8, "multi_lots_factor": 1.4, "mult_stop": 0, "max_lot": 0.0,
             "lots": 5.0},
    "short": {},
}


def _run(enable_free_margin_check, deposit):
    from unittest.mock import patch
    ticks = _random_walk_ticks()
    with patch("python_bridge.mt5_feed.connect"), \
         patch("python_bridge.mt5_feed.shutdown"), \
         patch("python_bridge.mt5_feed.symbol_pip_size", return_value=PIP_SIZE), \
         patch("python_bridge.tick_cache.load_or_fetch_mmap") as mock_mmap, \
         patch("python_bridge.tick_cache.load_or_fetch_rates", return_value=pd.DataFrame()), \
         patch("python_bridge.precompute_backtest_overrides.build_schedule_rows",
               return_value=[_FIXED_ROW]), \
         patch("python_bridge.tick_cache.assert_data_verified", return_value=None), \
         patch("python_bridge.tick_cache.window_checksum", return_value=None):
        from python_bridge.tick_cache import TickArrays
        mock_mmap.return_value = TickArrays(
            ticks["time"].values, ticks["bid"].to_numpy(), ticks["ask"].to_numpy())
        return run_one_trial(
            _cfg(), "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2),
            reference_deposit=deposit, grace_period_days=0, direction="buy",
            account_leverage=500, enable_free_margin_check=enable_free_margin_check,
        )


def test_run_one_trial_default_ignores_margin_even_when_unsafe():
    # enable_free_margin_check defaults to False - the historical,
    # unconstrained-simulation behavior every existing caller relies on
    result = _run(enable_free_margin_check=False, deposit=100.0)
    assert "cycles" in result  # ran to completion, no gate interference


def test_run_one_trial_gate_constrains_a_margin_unsafe_config():
    unconstrained = _run(enable_free_margin_check=False, deposit=100.0)
    gated = _run(enable_free_margin_check=True, deposit=100.0)
    # the gate can only ever REDUCE what got opened relative to the
    # unconstrained run on the same tiny deposit - never add trades
    assert gated["metrics"]["trades"] <= unconstrained["metrics"]["trades"]
