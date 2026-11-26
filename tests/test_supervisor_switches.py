"""open_positions/open_first_order - the supervisor's master switches
(bridge_apply.mqh) - see EngineSettings' docstring for the exact gating
semantics this mirrors."""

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
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
    )
    base.update(overrides)
    return EngineSettings(**base)


def _no_delay():
    return ExecutionDelayModel(min_ms=0, max_ms=0, seed=1)


def test_open_positions_false_blocks_first_order():
    s = _settings(open_positions=False)
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame([(t0, 1.0999, 1.1001)], columns=["time", "bid", "ask"])
    engine.run(ticks)
    assert len(engine.orders) == 0


def test_open_first_order_false_blocks_new_cycle_but_open_positions_still_allows_adds():
    s = _settings(open_positions=True, open_first_order=False)
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame([(t0, 1.0999, 1.1001)], columns=["time", "bid", "ask"])
    engine.run(ticks)
    assert len(engine.orders) == 0  # no first order ever opened

    # a grid already open, though, should still be able to add levels -
    # open_first_order alone never gates is_can_add_order()
    engine2 = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())
    engine2._open_first_order(t0, 1.1001)  # simulate a cycle that was already open before the switch flipped
    ticks2 = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        (t0 + pd.Timedelta(seconds=1), 1.0899, 1.0901),
    ], columns=["time", "bid", "ask"])
    engine2.run(ticks2)
    assert len(engine2.orders) == 2  # the add went through


def test_open_positions_false_blocks_adds_to_an_already_open_grid():
    s = _settings(open_positions=False, open_first_order=True)
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    engine._open_first_order(t0, 1.1001)  # a cycle already open before open_positions flipped False
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        (t0 + pd.Timedelta(seconds=1), 1.0899, 1.0901),
    ], columns=["time", "bid", "ask"])
    engine.run(ticks)
    assert len(engine.orders) == 1  # frozen at whatever depth it was, no add


def test_defaults_true_behave_exactly_as_before():
    s = _settings()
    assert s.open_positions is True
    assert s.open_first_order is True
