"""checkpoint.py: the on-disk (pickle) version of the in-process __dict__
transplant already proven in test_engine_state_resume_probe.py. These
tests exercise the same "split run vs continuous run" comparison but
through save_checkpoint()/load_checkpoint() instead of a raw vars() copy,
confirming pickling doesn't lose anything the in-process transplant
didn't."""
import os

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.checkpoint import load_checkpoint, save_checkpoint
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _random_walk_ticks(n=6000, seed=3, start=1.1000, vol=0.00008):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    bid = mid - spread / 2
    ask = mid + spread / 2
    times = pd.date_range("2025-01-01", periods=n, freq="500ms")
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def test_checkpoint_round_trip_reproduces_a_continuous_run(tmp_path):
    base = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8, take_profit_control_timing=0,
    )
    t0 = 1735689600
    rows = [
        {"time": t0, "long": {"grid_step": 100, "take_proffit": 50}, "short": {}},
        {"time": t0 + 600, "long": {"grid_step": 30, "take_proffit": 20}, "short": {}},
        {"time": t0 + 1500, "long": {"grid_step": 60, "take_proffit": 35}, "short": {}},
        {"time": t0 + 2400, "long": {"grid_step": 25, "take_proffit": 15}, "short": {}},
    ]
    ticks = _random_walk_ticks()
    split = 2400

    def _engine():
        schedule = SettingsSchedule(base, rows, side="long")
        return VectorizedTickGridEngine(
            base, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True,
            delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
            schedule=schedule,
        )

    baseline_cycles = _engine().run(ticks)
    assert any(c.closed and c.close_reason == "tp" for c in baseline_cycles), (
        "fixture assumption broke - needs a real TP close to be a meaningful test"
    )

    part1 = _engine()
    part1_cycles = part1.run(ticks.iloc[:split].reset_index(drop=True))

    checkpoint_path = os.path.join(str(tmp_path), "checkpoint.pkl")
    save_checkpoint(part1, checkpoint_path)
    assert os.path.exists(checkpoint_path)

    part2 = _engine()  # fresh instance, same construction args - gets overwritten anyway
    load_checkpoint(part2, checkpoint_path)
    part2_cycles = part2.run(ticks.iloc[split:].reset_index(drop=True))

    part1_closed = [c for c in part1_cycles if c.closed]
    combined = part1_closed + part2_cycles
    assert len(combined) == len(baseline_cycles)
    for i, (b, c) in enumerate(zip(baseline_cycles, combined)):
        assert b.closed == c.closed and b.close_reason == c.close_reason, f"cycle {i}: close mismatch"
        assert b.levels == c.levels, f"cycle {i}: levels mismatch"
        assert b.close_time == c.close_time, f"cycle {i}: close_time mismatch"
        assert b.profit == pytest.approx(c.profit, abs=1e-6), f"cycle {i}: profit mismatch"


def test_checkpoint_state_excludes_output_only_containers():
    base = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
    )
    engine = VectorizedTickGridEngine(base, PIP_SIZE, CONTRACT_SIZE, True,
                                       delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    engine.run(_random_walk_ticks(n=500))

    from python_bridge.engine.checkpoint import checkpoint_state
    state = checkpoint_state(engine)

    assert "cycles" not in state
    assert "_curve_times" not in state
    assert "_curve_prices" not in state
    assert "_float_mat" not in state
    assert "orders" in state  # the actual state that matters IS present


def test_load_checkpoint_refuses_an_engine_without_resume_support(tmp_path):
    # 2026-07-15: TickGridEngine (the slow/reference engine) has the exact
    # same unconditional schedule fresh-start pattern VectorizedTickGridEngine
    # used to have (see checkpoint.py's module docstring), but was never
    # fixed - nothing wires checkpoints into it today (satellites/
    # run_portfolio never resume). load_checkpoint() must refuse loudly
    # instead of silently letting a future caller reproduce that bug.
    #
    # 07.09.2026 (T-221): TickGridEngine.run() GAINED a `resume` parameter -
    # for the JSON carry-over path (engine/basket_state.py), which hands the
    # engine the mid-schedule cursor position a pickled checkpoint does not
    # carry. The old signature probe therefore started answering "yes" for a
    # checkpoint it still cannot honour, and this test caught it: the guard is
    # now an explicit `supports_checkpoint_resume` class declaration. The
    # refusal this test asserts is unchanged in meaning.
    base = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
    )
    fast = VectorizedTickGridEngine(base, PIP_SIZE, CONTRACT_SIZE, True,
                                     delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    fast.run(_random_walk_ticks(n=200))
    checkpoint_path = os.path.join(str(tmp_path), "checkpoint.pkl")
    save_checkpoint(fast, checkpoint_path)

    slow = TickGridEngine(base, PIP_SIZE, CONTRACT_SIZE, True,
                           delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    with pytest.raises(NotImplementedError, match="TickGridEngine"):
        load_checkpoint(slow, checkpoint_path)
