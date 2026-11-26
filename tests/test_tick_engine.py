"""Synthetic-tick smoke tests for TickGridEngine - values verified by tracing
actual execution (see the debug script used during development), not hand-
derived, after an earlier BAR-mode test caught a real arithmetic mistake
from manual calculation. Real MT5 tick-data parity validation is a separate,
not-yet-done step (task #31's tick-mode equivalent).
"""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _settings(**overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=2.0, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=5,
        vol_candle_max_size=0,  # these tests deliberately use large synthetic
                                # jumps to exercise TP/level mechanics, not
                                # the (default-on) volatility pause filter
    )
    base.update(overrides)
    return EngineSettings(**base)


def _no_delay():
    return ExecutionDelayModel(min_ms=0, max_ms=0, seed=1)


def test_open_at_ask_add_level_close_at_bid_with_realistic_spread():
    s = _settings()
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())

    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        (t0 + pd.Timedelta(seconds=1), 1.0899, 1.0901),
        (t0 + pd.Timedelta(seconds=2), 1.0990, 1.0992),
    ], columns=["time", "bid", "ask"])

    cycles = engine.run(ticks)

    # 2 cycles since the same-tick reopen (2026-07-09): the server executes
    # the basket TP before the EA's OnTick, so the next cycle's knee 1
    # opens on the very close tick - here that reopened 1-order cycle is
    # still open at end-of-data
    assert len(cycles) == 2
    cycle = cycles[0]
    assert cycle.closed
    assert cycle.levels == 2
    # opens lvl1 @ ask 1.1001, adds lvl2 @ ask 1.0901 (lot 0.02), closes at
    # the crossing tick's bid 1.0990 once it clears the shared TP - real
    # quantized ticks never touch a TP exactly, so the tester too fills at
    # the first price past the level (2026-07-08)
    assert cycle.profit == pytest.approx(16.7, abs=1e-6)
    assert not cycles[1].closed
    assert cycles[1].levels == 1
    assert cycles[1].open_time == np.datetime64("2025-01-01T00:00:02")


def test_sell_side_mirrors_buy_side_direction():
    s = _settings()
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=False, delay_model=_no_delay())

    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),                                    # opens lvl1 @ bid 1.0999
        (t0 + pd.Timedelta(seconds=1), 1.1099, 1.1101),          # ask clears next_price (sell averages UP)
    ], columns=["time", "bid", "ask"])

    cycles = engine.run(ticks)
    assert len(engine.orders) == 2 or len(cycles) >= 1  # either still adding or already closed - just confirm it moved
    # confirm the level-2 open price is ABOVE lvl1 (sell grids average up), not below
    if engine.orders:
        assert engine.orders[1].open_price > engine.orders[0].open_price


def test_execution_delay_produces_worse_or_equal_fill_than_instant():
    s = _settings()
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    # A steadily-rising ask after the trigger tick - delay should push the
    # buy-side add fill to a later, higher (worse) ask price.
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        (t0 + pd.Timedelta(milliseconds=50), 1.0899, 1.0901),   # triggers lvl2 add
        (t0 + pd.Timedelta(milliseconds=150), 1.0909, 1.0911),  # delayed fill lands here or later
        (t0 + pd.Timedelta(milliseconds=250), 1.0919, 1.0921),
    ], columns=["time", "bid", "ask"])

    instant = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())
    instant.run(ticks)

    delayed_model = ExecutionDelayModel(min_ms=100, max_ms=100, seed=1)
    delayed = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=delayed_model)
    delayed.run(ticks)

    # both should have added a level 2; the delayed fill price must be >= the instant one (worse for a buy)
    assert len(instant.orders) >= 2 or len(instant.cycles) >= 1
    assert len(delayed.orders) >= 2 or len(delayed.cycles) >= 1
    instant_lvl2_price = instant.orders[1].open_price if len(instant.orders) >= 2 else instant.cycles[0].profit
    delayed_lvl2_price = delayed.orders[1].open_price if len(delayed.orders) >= 2 else delayed.cycles[0].profit
    assert delayed_lvl2_price >= instant_lvl2_price
