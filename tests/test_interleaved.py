"""run_interleaved / GateTimers - the EA-faithful both-sides mode (task #6,
2026-07-09): per tick the SHORT handler steps first, then the LONG one
(entry_point.mqh:363/369), and the spread/vol cooldown timers are ONE shared
state like the EA's file-scope globals (logic_handler.mqh:7-8). The a49bc09e
post-mortem showed the per-side sequential model shifting a knee fill by 9
pips on the 2025-04-02 tariff night, flipping the whole config's outcome."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved

PIP = 0.0001
CONTRACT = 100_000.0
# Wednesday - MQL day-of-week 3
T0 = pd.Timestamp("2025-01-01 12:00:00")


def _engine(is_buy, shared_gates=None, **setting_overrides):
    base = dict(
        lots=0.01, grid_step=16, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        # raw EA input semantics: 5 -> 50 points threshold (defines.mqh:844)
        max_open_orders=10, vol_candle_max_size=0, max_spread=5,
        max_spread_stop_trading_timing=30,
    )
    base.update(setting_overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=shared_gates,
    )


def _ticks(rows):
    """rows: (offset_seconds, bid, ask)"""
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


# The asymmetric cross-side scenario the sequential model cannot represent:
# a flat LONG side (weekly window opens at 12:01) evaluates its first-order
# gate on a wide-spread tick and arms the SHARED timer; 20s later the SHORT
# side's level-add trigger fires on an already-narrow spread - the EA (and
# interleaved mode) still blocks it on the other side's timer.
_CROSS_SIDE_TICKS = [
    (0, 1.1000, 1.10002),    # 12:00:00 spread 2pt ok - SHORT opens; LONG window shut
    (60, 1.1010, 1.1020),    # 12:01:00 spread 100pt - LONG (now in window) arms shared timer -> 12:01:30
    (80, 1.1020, 1.10202),   # 12:01:20 spread ok, SHORT add trigger (20p >= 16p) - timer still live
    (100, 1.1021, 1.10212),  # 12:01:40 timer expired - SHORT adds, LONG opens
]
# weekly-window port is strict on the start minute (start_minutes >= minutes
# blocks), so a 12:00 start means "open from 12:01" - shuts LONG out of the
# 12:00:00 tick only
_LONG_WINDOW = dict(trade_start_day=3, trade_start_hour=12, trade_start_minute=0)


def test_shared_timer_blocks_the_other_side_like_the_ea():
    gates = GateTimers()
    short_eng = _engine(False, shared_gates=gates)
    long_eng = _engine(True, shared_gates=gates, **_LONG_WINDOW)

    run_interleaved(short_eng, long_eng, _ticks(_CROSS_SIDE_TICKS))

    # SHORT's add was blocked at 12:01:20 by the timer LONG armed at 12:01:00
    # and landed only after expiry
    assert [str(o.open_time)[11:19] for o in short_eng.orders] == ["12:00:00", "12:01:40"]
    assert short_eng.orders[1].open_price == pytest.approx(1.1021)
    # LONG was itself blocked at 12:01:20 and opened after expiry
    assert [str(o.open_time)[11:19] for o in long_eng.orders] == ["12:01:40"]


def test_sequential_per_side_timers_do_not_cross_block():
    # identical data, historical sequential mode: SHORT never armed anything
    # itself, so its add fires at 12:01:20 - the divergence class the
    # interleaved mode exists to close
    short_eng = _engine(False)
    long_eng = _engine(True, **_LONG_WINDOW)
    short_eng.run(_ticks(_CROSS_SIDE_TICKS))
    long_eng.run(_ticks(_CROSS_SIDE_TICKS))

    assert [str(o.open_time)[11:19] for o in short_eng.orders] == ["12:00:00", "12:01:20"]
    assert short_eng.orders[1].open_price == pytest.approx(1.1020)
    assert [str(o.open_time)[11:19] for o in long_eng.orders] == ["12:01:40"]


def test_interleaved_matches_sequential_when_no_timer_ever_arms():
    # spread never exceeds max_spread -> shared state is never touched ->
    # interleaved must equal the sequential runs side by side (guards the
    # run()/_step_tick refactor itself)
    rows = [
        (0, 1.1000, 1.10002),
        (30, 1.0980, 1.09802),   # LONG adds (buy adds as price falls)
        (60, 1.1020, 1.10202),   # SHORT adds
        (90, 1.0999, 1.09992),
    ]
    gates = GateTimers()
    i_short = _engine(False, shared_gates=gates)
    i_long = _engine(True, shared_gates=gates)
    run_interleaved(i_short, i_long, _ticks(rows))

    s_short = _engine(False)
    s_long = _engine(True)
    s_short.run(_ticks(rows))
    s_long.run(_ticks(rows))

    for interleaved, sequential in ((i_short, s_short), (i_long, s_long)):
        assert [(o.open_time, o.open_price, o.lot) for o in interleaved.orders] == \
               [(o.open_time, o.open_price, o.lot) for o in sequential.orders]
        assert len(interleaved.cycles) == len(sequential.cycles)


def test_interleaved_rejects_wrong_side_order():
    gates = GateTimers()
    with pytest.raises(ValueError, match="in that order"):
        run_interleaved(_engine(True, shared_gates=gates), _engine(False, shared_gates=gates),
                        _ticks([(0, 1.1, 1.10002)]))


def test_interleaved_rejects_nonzero_delay():
    gates = GateTimers()
    slow = TickGridEngine(
        EngineSettings(lots=0.01), pip_size=PIP, contract_size=CONTRACT, is_buy=False,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1), shared_gates=gates,
    )
    with pytest.raises(ValueError, match="requires ExecutionDelayModel"):
        run_interleaved(slow, _engine(True, shared_gates=gates), _ticks([(0, 1.1, 1.10002)]))


def test_interleaved_rejects_unshared_gates():
    with pytest.raises(ValueError, match="share one GateTimers"):
        run_interleaved(_engine(False), _engine(True), _ticks([(0, 1.1, 1.10002)]))
