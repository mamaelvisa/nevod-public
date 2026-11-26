"""Account-level guards (task #7, 2026-07-09) - the EA's tick_handler block
entry_point.mqh:283-361, ported into run_interleaved's per-tick account
step: close-all by profit/drawdown, StopTrade_ByDrawdown hysteresis (worse
side only), No1Order drawdown block (first orders only), and the bite
de-risking tier. lots=1.0 so 1 pip = $10 and percent thresholds are easy
to stage against a $10k deposit."""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import (
    AccountGuards, GateTimers, TickGridEngine, run_interleaved,
)

PIP = 0.0001
CONTRACT = 100_000.0
# Wednesday - MQL day-of-week 3 (weekly-window tricks below)
T0 = pd.Timestamp("2025-01-01 12:00:00")


def _engine(is_buy, gates, **overrides):
    base = dict(
        lots=1.0, grid_step=10, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=10, vol_candle_max_size=0, max_spread=5,
    )
    base.update(overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=gates,
    )


def _ticks(rows):
    """rows: (offset_seconds, bid, ask)"""
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


def _pair(short_overrides=None, long_overrides=None):
    gates = GateTimers()
    return (_engine(False, gates, **(short_overrides or {})),
            _engine(True, gates, **(long_overrides or {})))


def test_close_all_by_drawdown_money_closes_both_and_can_stop_trade():
    short_eng, long_eng = _pair(short_overrides=dict(open_first_order=False))
    guards = AccountGuards(close_all_by_drawdown_money=150.0,
                           close_all_by_drawdown_stop_trade=True)
    # LONG opens @ask 1.10002; -20 pips = -$200 floating >= $150 -> close-all
    rows = [
        (0, 1.1000, 1.10002),
        (10, 1.0980, 1.09802),   # dd $200: both sides closed HERE, no reopen
        (20, 1.1000, 1.10002),   # favorable again - but stop-trade is permanent
        (30, 1.1010, 1.10102),
    ]
    _, long_cycles = run_interleaved(short_eng, long_eng, _ticks(rows), guards)
    closed = [c for c in long_cycles if c.closed]
    assert len(closed) == 1
    assert str(closed[0].close_time)[11:19] == "12:00:10"
    # closed at the trigger tick's bid
    assert closed[0].profit == pytest.approx((1.0980 - 1.10002) * CONTRACT, abs=1e-6)
    # stop-trade flag blocks any further opens on both sides, permanently
    assert long_eng.orders == [] and short_eng.orders == []
    assert long_eng._is_block_work and short_eng._is_block_work


def test_stop_trade_hysteresis_blocks_worse_side_until_off():
    short_eng, long_eng = _pair(short_overrides=dict(open_first_order=False))
    guards = AccountGuards(stop_trade_by_drawdown_percent=1.5,
                           stop_trade_by_drawdown_percent_off=0.75)
    rows = [
        (0, 1.1000, 1.10002),    # LONG opens @1.10002
        (10, 1.0984, 1.09842),   # fl=-$162 dd 1.62% >= ON -> LONG blocked; add trigger on but denied
        (20, 1.0985, 1.09852),   # dd 1.52% still >= OFF (latched) -> still blocked
        (30, 1.1005, 1.10052),   # floating positive -> released (below OFF)
        (40, 1.0989, 1.09892),   # dd 1.12% < ON: not re-latched -> add ALLOWED here
    ]
    run_interleaved(short_eng, long_eng, _ticks(rows), guards)
    assert [str(o.open_time)[11:19] for o in long_eng.orders] == ["12:00:00", "12:00:40"]
    assert long_eng.orders[1].open_price == pytest.approx(1.09892)


def test_no1order_blocks_first_orders_but_not_adds():
    # SHORT side may open first orders only from 12:01 (weekly-window trick)
    short_eng, long_eng = _pair(
        short_overrides=dict(trade_start_day=3, trade_start_hour=12, trade_start_minute=0))
    guards = AccountGuards(no1order_by_drawdown_percent=1.0)
    rows = [
        (0, 1.1000, 1.10002),    # LONG opens; SHORT window shut
        (70, 1.0984, 1.09842),   # dd 1.62% > 1.0: SHORT first order BLOCKED; LONG still ADDS
        (130, 1.0995, 1.09952),  # 2-order LONG fl = -$5+$108 > 0 -> dd < 1: SHORT opens
    ]
    run_interleaved(short_eng, long_eng, _ticks(rows), guards)
    assert [str(o.open_time)[11:19] for o in long_eng.orders] == ["12:00:00", "12:01:10"]
    assert [str(o.open_time)[11:19] for o in short_eng.orders] == ["12:02:10"]


def test_bite_removes_the_wavg_closest_removal_and_respects_interval():
    short_eng, long_eng = _pair(short_overrides=dict(open_first_order=False))
    guards = AccountGuards(bite_by_drawdown_percent=1.0, bite_interval_sec=60)
    rows = [
        (0, 1.1000, 1.10002),    # LONG lvl1 @1.10002
        (5, 1.0989, 1.09892),    # lvl2 @1.09892 (11-pip fall clears the 10-pip step)
        (65, 1.0981, 1.09812),   # dd $274 = 2.74% >= 1%, 65s >= 60 -> bite lvl1 (deepest);
                                 # remaining lvl2 is only 8p away - no re-add
        (95, 1.0981, 1.09812),   # 30s since bite < interval -> no second bite
        (140, 1.0978, 1.09782),  # dd 1.12% >= 1%, 75s since bite -> bites the last
                                 # order -> the cycle ends as a remnant
    ]
    _, long_cycles = run_interleaved(short_eng, long_eng, _ticks(rows), guards)
    closed = [c for c in long_cycles if c.closed]
    assert len(closed) == 1
    # both orders left via bites: levels counted like fuse closes
    assert closed[0].levels == 2
    assert str(closed[0].close_time)[11:19] == "12:02:20"
    bite1 = (1.0981 - 1.10002) * CONTRACT   # lvl1 @ bid 1.0981
    bite2 = (1.0978 - 1.09892) * CONTRACT   # lvl2 @ bid 1.0978
    assert closed[0].profit == pytest.approx(bite1 + bite2, abs=1e-6)
    assert long_eng.realized_total == pytest.approx(bite1 + bite2, abs=1e-6)


def test_all_zero_guards_change_nothing():
    rows = [
        (0, 1.1000, 1.10002),
        (30, 1.0980, 1.09802),
        (60, 1.1020, 1.10202),
        (90, 1.0999, 1.09992),
    ]
    g_short, g_long = _pair()
    run_interleaved(g_short, g_long, _ticks(rows), AccountGuards())
    p_short, p_long = _pair()
    run_interleaved(p_short, p_long, _ticks(rows), None)
    for a, b in ((g_short, p_short), (g_long, p_long)):
        assert [(o.open_time, o.open_price, o.lot) for o in a.orders] == \
               [(o.open_time, o.open_price, o.lot) for o in b.orders]
        assert len(a.cycles) == len(b.cycles)
