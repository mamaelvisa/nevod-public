"""Schedule-driven integration + cross-validation tests for
VectorizedTickGridEngine - the vectorized engine must handle a mid-run
supervisor/regime schedule change identically to the slow reference engine,
not just incidentally agree on static-settings scenarios."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _base(**overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
    )
    base.update(overrides)
    return EngineSettings(**base)


def _no_delay():
    return ExecutionDelayModel(min_ms=0, max_ms=0, seed=1)


def test_vectorized_grid_step_change_mid_run_affects_the_next_level_add():
    """Rows apply POST-tick (bridge_replay runs in the EA's
    post_tick_handler): the first tick at/after a row's time still TRADES
    the previous row's settings; the new row is first traded one tick
    later. Verified against the real dda15b8f pass 2026-07-08 (the EA
    opened on the SECOND tick of the 09:00 hour, not the first)."""
    base = _base(grid_step=100)
    rows = [
        {"time": 1735689600, "long": {"grid_step": 100}, "short": {}},
        {"time": 1735689610, "long": {"grid_step": 20}, "short": {}},
    ]
    schedule = SettingsSchedule(base, rows, side="long")
    engine = VectorizedTickGridEngine(base, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True,
                                       delay_model=_no_delay(), schedule=schedule)

    t0 = pd.Timestamp(1735689600, unit="s")
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        # first tick at/after row 2's time - still trades grid_step=100,
        # so the 20-pip dip must NOT open a level here...
        (t0 + pd.Timedelta(seconds=15), 1.0979, 1.0981),
        # ...but row 2 (grid_step=20) applied post-tick, so this one adds
        (t0 + pd.Timedelta(seconds=16), 1.0979, 1.0981),
    ], columns=["time", "bid", "ask"])

    engine.run(ticks)

    assert len(engine.orders) == 2
    assert engine.orders[1].open_price == pytest.approx(1.0981)


def _random_walk_ticks(n=4000, seed=11, start=1.1000, vol=0.00004, start_time="2025-01-01"):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    bid = mid - spread / 2
    ask = mid + spread / 2
    times = pd.date_range(start_time, periods=n, freq="500ms")
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def _assert_cycles_match(slow_cycles, fast_cycles):
    assert len(slow_cycles) == len(fast_cycles)
    for s, f in zip(slow_cycles, fast_cycles):
        assert s.direction == f.direction
        assert s.levels == f.levels
        assert s.closed == f.closed
        assert s.open_time == f.open_time
        if s.closed:
            assert s.close_time == f.close_time
            assert s.profit == pytest.approx(f.profit, abs=1e-6)


@pytest.mark.parametrize("is_buy", [True, False])
def test_cross_validation_with_a_regime_switching_schedule(is_buy):
    """A schedule that flips grid_step/take_proffit/mult several times AND
    fires the open_first_order trending kill-switch partway through - the
    slow and vectorized engines must agree exactly, not just on a static
    schedule-free scenario."""
    base = _base(grid_step=80, take_proffit=40, multi_lots_factor=1.3, mult_stop=6, max_lot=0.0)
    ticks = _random_walk_ticks(n=4000, seed=23, vol=0.00003)
    t0 = ticks["time"].iloc[0]

    def _t(seconds):
        return int((t0 + pd.Timedelta(seconds=seconds)).timestamp())

    rows = [
        {"time": _t(0), "long": {"open_positions": True, "open_first_order": True,
                                  "grid_step": 80, "take_proffit": 40, "multi_lots_factor": 1.3, "mult_stop": 6, "max_lot": 0.0}, "short": {}},
        {"time": _t(300), "long": {"open_positions": True, "open_first_order": False}, "short": {}},  # trending kill-switch
        {"time": _t(600), "long": {"open_positions": True, "open_first_order": True,
                                    "grid_step": 40, "take_proffit": 20, "multi_lots_factor": 1.6}, "short": {}},  # back to ranging, tighter grid
        {"time": _t(1200), "long": {"grid_step": 100, "take_proffit": 60}, "short": {}},
    ]
    for r in rows:
        r["short"] = r["long"]
    schedule_slow = SettingsSchedule(base, rows, side="long")
    schedule_fast = SettingsSchedule(base, rows, side="long")

    slow = TickGridEngine(base, PIP_SIZE, CONTRACT_SIZE, is_buy,
                           delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=5), schedule=schedule_slow)
    fast = VectorizedTickGridEngine(base, PIP_SIZE, CONTRACT_SIZE, is_buy,
                                     delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=5), schedule=schedule_fast)

    slow_cycles = slow.run(ticks)
    fast_cycles = fast.run(ticks)

    _assert_cycles_match(slow_cycles, fast_cycles)
