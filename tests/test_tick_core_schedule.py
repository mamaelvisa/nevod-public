"""Integration test: TickGridEngine actually driven by a SettingsSchedule
mid-run, not just constructed with one and never checked."""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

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


def test_grid_step_change_mid_run_affects_the_next_level_add():
    base = _base(grid_step=100)
    rows = [
        {"time": 1735689600, "long": {"grid_step": 100}, "short": {}},  # 2025-01-01 00:00:00 UTC
        {"time": 1735689610, "long": {"grid_step": 20}, "short": {}},   # 10s later - narrower grid
    ]
    schedule = SettingsSchedule(base, rows, side="long")
    engine = TickGridEngine(base, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True,
                             delay_model=_no_delay(), schedule=schedule)

    t0 = pd.Timestamp(1735689600, unit="s")
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),                                  # opens lvl1 @ 1.1001 (trades base, grid_step 100)
        # rows apply POST-tick (bridge_replay runs in post_tick_handler):
        # the first tick at/after row 2's time still trades grid_step=100,
        # so this 20-pip dip must NOT add a level yet...
        (t0 + pd.Timedelta(seconds=15), 1.0979, 1.0981),
        # ...but grid_step=20 is in force from the NEXT tick on
        (t0 + pd.Timedelta(seconds=16), 1.0979, 1.0981),
    ], columns=["time", "bid", "ask"])

    engine.run(ticks)

    assert len(engine.orders) == 2
    # lvl2 triggers at 1.1001 - 0.0020 = 1.0981 (20 pips), NOT 1.1001-0.0100=1.0901 (100 pips)
    assert engine.orders[1].open_price == pytest.approx(1.0981)


def test_schedule_kill_switch_blocks_new_cycles_but_not_existing_grid():
    base = _base()
    rows = [
        {"time": 1735689600, "long": {"open_positions": True, "open_first_order": True, "grid_step": 100}, "short": {}},
        {"time": 1735689605, "long": {"open_positions": True, "open_first_order": False}, "short": {}},  # trending kill-switch
    ]
    schedule = SettingsSchedule(base, rows, side="long")
    engine = TickGridEngine(base, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True,
                             delay_model=_no_delay(), schedule=schedule)

    t0 = pd.Timestamp(1735689600, unit="s")
    ticks = pd.DataFrame([
        # the run's first tick trades the input defaults (rows apply
        # post-tick) - opens lvl1; the kill-switch row is in force from
        # the next tick on
        (t0 + pd.Timedelta(seconds=10), 1.0999, 1.1001),
        # kill-switch keeps open_positions=True: the EXISTING grid still
        # adds levels (100-pip dip)
        (t0 + pd.Timedelta(seconds=11), 1.0899, 1.0901),
        # spike far above the basket TP - the cycle closes normally
        (t0 + pd.Timedelta(seconds=12), 1.1301, 1.1303),
        # ...but no NEW cycle may open while the kill-switch holds
        (t0 + pd.Timedelta(seconds=13), 1.0999, 1.1001),
    ], columns=["time", "bid", "ask"])

    cycles = engine.run(ticks)
    closed = [c for c in cycles if c.closed]
    assert len(closed) == 1
    assert closed[0].levels == 2  # the add under the kill-switch counted
    assert len(engine.orders) == 0  # and no new first order afterwards


def test_no_schedule_behaves_exactly_as_a_static_settings_run():
    base = _base()
    engine = TickGridEngine(base, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame([(t0, 1.0999, 1.1001)], columns=["time", "bid", "ask"])
    engine.run(ticks)
    assert len(engine.orders) == 1
    assert engine.settings is base
