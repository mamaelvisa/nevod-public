# -*- coding: utf-8 -*-
"""Deferred set start - start_time (PLAN_CORE §2, 2026-07-10): until T the
side is completely dead ("the EA isn't attached yet"), from T on it lives
by its own rules. The correctness contract: a full-stream run with
start_time=T must equal, bit for bit, a plain run over the stream SLICED
at T - because that is literally what "attached at T" means. Schedule rows
before T are jumped by the cursor (only the landing row applies), and the
fast engines refuse start_time loudly."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.portfolio import PortfolioLeg, run_portfolio
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import (
    AccountGuards,
    GateTimers,
    TickGridEngine,
    run_interleaved,
)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 12:00:00")  # Wednesday
START = T0 + pd.Timedelta(seconds=100)


def _settings(**overrides):
    base = dict(
        lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, shared_gates=None, start_time=None, costs=False, cls=TickGridEngine, **overrides):
    kw = {}
    if costs:
        kw["swap_settings"] = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.85)
        kw["commission_settings"] = CommissionSettings(percent_of_notional=0.001)
    return cls(
        _settings(**overrides), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=shared_gates, start_time=start_time, **kw,
    )


def _pair(start_time=None, costs=False, **overrides):
    gates = GateTimers()
    return (_engine(False, shared_gates=gates, start_time=start_time, costs=costs, **overrides),
            _engine(True, shared_gates=gates, start_time=start_time, costs=costs, **overrides))


def _walk_ticks(seed, n=400):
    rng = np.random.default_rng(seed)
    steps = rng.integers(-3, 4, size=n) * PIP
    lurch_at = rng.integers(0, n, size=5)
    steps[lurch_at] += rng.choice([-25 * PIP, 25 * PIP], size=5)
    bids = 1.1000 + np.cumsum(steps)
    spreads = np.where(rng.random(n) < 0.03, 40 * PIP, 2 * PIP)
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=s), float(b), float(b + w))
         for s, (b, w) in enumerate(zip(bids, spreads))],
        columns=["time", "bid", "ask"],
    )


def _sliced(ticks, at):
    return ticks[ticks["time"] >= at].reset_index(drop=True)


def _cycle_key(cycles):
    return [(c.direction, c.levels, c.open_time, c.close_time, c.profit, c.closed)
            for c in cycles]


def _orders_key(engine):
    return [(o.lvl, o.open_time, o.open_price, o.lot) for o in engine.orders]


def test_sequential_start_time_equals_run_on_sliced_stream():
    ticks = _walk_ticks(seed=3)
    deferred = _engine(True, shared_gates=GateTimers(), start_time=START)
    deferred.run(ticks)
    plain = _engine(True, shared_gates=GateTimers())
    plain.run(_sliced(ticks, START))

    assert _cycle_key(deferred.cycles) == _cycle_key(plain.cycles)
    assert _orders_key(deferred) == _orders_key(plain)
    assert deferred.realized_total == plain.realized_total
    # the deferred side really was dead before T
    all_opens = [c.open_time for c in deferred.cycles]
    assert all(t >= np.datetime64(START) for t in all_opens)
    # ...and the scenario is non-trivial on both sides of T (a plain run
    # from tick 0 opens earlier)
    from_zero = _engine(True, shared_gates=GateTimers())
    from_zero.run(ticks)
    assert min(c.open_time for c in from_zero.cycles) < np.datetime64(START)


def test_interleaved_start_time_equals_sliced_with_guards_and_costs():
    guards = dict(
        bite_by_drawdown_percent=0.05, bite_interval_sec=60,
        stop_trade_by_drawdown_percent=0.20, stop_trade_by_drawdown_percent_off=0.10,
    )
    ticks = _walk_ticks(seed=17)

    d_short, d_long = _pair(start_time=START, costs=True)
    run_interleaved(d_short, d_long, ticks, account_guards=AccountGuards(**guards),
                    deposit=10000.0, stop_out_level_percent=50.0, ledger_sweep=True)

    p_short, p_long = _pair(costs=True)
    run_interleaved(p_short, p_long, _sliced(ticks, START), account_guards=AccountGuards(**guards),
                    deposit=10000.0, stop_out_level_percent=50.0, ledger_sweep=True)

    assert _cycle_key(d_short.cycles) == _cycle_key(p_short.cycles)
    assert _cycle_key(d_long.cycles) == _cycle_key(p_long.cycles)
    assert d_short.realized_total == p_short.realized_total
    assert d_short.ledger_withdrawn == p_short.ledger_withdrawn
    assert d_short.ledger_active_balance == p_short.ledger_active_balance


def test_schedule_rows_before_start_are_jumped_only_landing_applies():
    # row 1 (pre-start) narrows the grid to 5 and must NEVER apply; row 2
    # (in force at T) sets grid_step=50 - the landing row the cursor
    # applies at the first live tick
    base = _settings(grid_step=100, take_proffit=100)
    rows = [
        {"time": int(T0.timestamp()), "long": {"grid_step": 5}, "short": {}},
        {"time": int(T0.timestamp()) + 60, "long": {"grid_step": 50}, "short": {}},
    ]
    schedule = SettingsSchedule(base, rows, side="long")
    engine = TickGridEngine(
        base, pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        schedule=schedule, start_time=START,
    )
    ticks = pd.DataFrame([
        (T0 + pd.Timedelta(seconds=s), b, b + 2 * PIP)
        for s, b in [
            (0, 1.1000), (30, 1.0990), (90, 1.0990),
            (100, 1.1000),   # first live tick: opens lvl1 @ 1.1002 on the landing row
            (110, 1.0972),   # -30 pips: adds on grid 5 (jumped!) but NOT on grid 50
            (120, 1.0940),   # -62 pips: adds on the landing grid 50
        ]
    ], columns=["time", "bid", "ask"])

    engine.run(ticks)

    assert engine.settings.grid_step == 50
    assert [str(o.open_time)[11:19] for o in engine.orders] == ["12:01:40", "12:02:00"]


def test_portfolio_satellite_leg_joins_mid_run():
    # the "подсадка" experiment: leg A trades from tick 0, satellite leg B
    # (same symbol stream) is born at T; with fixed lots and no guards the
    # shared account is inert, so B must equal its own sliced single run
    ticks = _walk_ticks(seed=29)
    s_a, l_a = _pair()
    s_b, l_b = _pair(start_time=START)
    run_portfolio([
        PortfolioLeg("MAIN", s_a, l_a, ticks),
        PortfolioLeg("SATELLITE", s_b, l_b, ticks),
    ])

    r_short, r_long = _pair()
    run_interleaved(r_short, r_long, _sliced(ticks, START))

    assert _cycle_key(s_b.cycles) == _cycle_key(r_short.cycles)
    assert _cycle_key(l_b.cycles) == _cycle_key(r_long.cycles)
    # the main leg is unaffected by the satellite's late birth
    m_short, m_long = _pair()
    run_interleaved(m_short, m_long, ticks)
    assert _cycle_key(s_a.cycles) == _cycle_key(m_short.cycles)
    assert _cycle_key(l_a.cycles) == _cycle_key(m_long.cycles)


def test_fast_engine_refuses_start_time():
    eng = _engine(True, shared_gates=GateTimers(), start_time=START, cls=VectorizedTickGridEngine)
    with pytest.raises(ValueError, match="start_time"):
        eng.run(_walk_ticks(seed=1, n=10))

    gates = GateTimers()
    fs = _engine(False, shared_gates=gates, start_time=START, cls=VectorizedTickGridEngine)
    fl = _engine(True, shared_gates=gates, start_time=START, cls=VectorizedTickGridEngine)
    with pytest.raises(ValueError, match="start_time"):
        run_interleaved_fast(fs, fl, _walk_ticks(seed=1, n=10))
