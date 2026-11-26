"""The first-order candle filter (engine/candle.py) wired into the tick
engines via first_order_bars (2026-07-07, per the user's decision after the
divergence investigation: implemented but DISABLED by default - the master
switch candles_for_open_first_order defaults to 0, unlike the native EA's
shipped 3).

Covers: default-off means no behavior change and no bars required; enabled
without bars fails loudly at construction; enabled filter actually blocks/
allows first orders per the M1 pattern; level-adds are NOT gated by it;
slow and fast engines agree tick-for-tick with the filter on."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP = 0.0001


def _settings(**overrides):
    base = dict(
        lots=0.01, grid_step=10, take_proffit=10, mult_stop=4, multi_lots_factor=1.4,
        max_lot=8.0, max_open_orders=15, tp_type="tp_avg",
        take_profit_control_timing=0, vol_candle_max_size=0, max_spread=0,
    )
    base.update(overrides)
    return EngineSettings(**base)


def _filter_settings(**overrides):
    base = dict(
        candles_for_open_first_order=3,
        candles_for_open_first_order_min_pips=0,
        candles_for_open_first_order_max_pips=0,
        revers_signal_to_open_first_order=False,
    )
    base.update(overrides)
    return _settings(**base)


def _flat_ticks(start="2025-01-01 10:00:00", n=600, price=1.1000, spread=0.00002):
    times = pd.date_range(start, periods=n, freq="1s")
    return pd.DataFrame({"time": times, "bid": [price] * n, "ask": [price + spread] * n})


def _bars(start, open_close_pairs, minutes=1):
    times = pd.date_range(start, periods=len(open_close_pairs), freq=f"{minutes}min")
    return pd.DataFrame([
        {"time": t, "open": o, "close": c, "high": max(o, c), "low": min(o, c)}
        for t, (o, c) in zip(times, open_close_pairs)
    ])


BULLISH = [(1.1000, 1.1001), (1.1001, 1.1002), (1.1002, 1.1003)]
BEARISH = [(1.1003, 1.1002), (1.1002, 1.1001), (1.1001, 1.1000)]


def _engine(cls, settings, bars=None, is_buy=True):
    return cls(
        settings, pip_size=PIP, contract_size=100_000.0, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        first_order_bars=bars,
    )


def test_enabled_filter_without_bars_raises():
    with pytest.raises(ValueError, match="first_order_bars"):
        _engine(TickGridEngine, _filter_settings())


def test_default_off_needs_no_bars_and_opens_normally():
    engine = _engine(TickGridEngine, _settings())  # no bars passed at all
    engine.run(_flat_ticks())
    assert len(engine.orders) == 1  # first order opened on the very first tick


@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_matching_pattern_allows_first_order(cls):
    # 3 bullish M1 bars closed before the ticks start -> buy side may open
    bars = _bars("2025-01-01 09:57:00", BULLISH)  # closes 09:58,09:59,10:00
    engine = _engine(cls, _filter_settings(), bars=bars, is_buy=True)
    engine.run(_flat_ticks(start="2025-01-01 10:00:00"))
    assert len(engine.orders) == 1


@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_wrong_pattern_blocks_first_order_entirely(cls):
    # bearish history for a buy side (revers off) -> never opens on flat ticks
    bars = _bars("2025-01-01 09:57:00", BEARISH)
    engine = _engine(cls, _filter_settings(), bars=bars, is_buy=True)
    cycles = engine.run(_flat_ticks(start="2025-01-01 10:00:00"))
    assert len(engine.orders) == 0
    assert cycles == []


def test_revers_signal_inverts_direction_requirement():
    # native shipped ReversSignal=true: a BUY needs BEARISH candles
    bars = _bars("2025-01-01 09:57:00", BEARISH)
    engine = _engine(TickGridEngine, _filter_settings(revers_signal_to_open_first_order=True),
                      bars=bars, is_buy=True)
    engine.run(_flat_ticks(start="2025-01-01 10:00:00"))
    assert len(engine.orders) == 1


def test_filter_blocks_only_until_pattern_appears():
    # first 3 closed bars bearish, next 3 bullish: buy side must open only
    # after the bullish run has fully closed (>= 10:06)
    bars = _bars("2025-01-01 10:00:00", BEARISH + BULLISH)  # closes 10:01..10:06
    ticks = _flat_ticks(start="2025-01-01 10:03:00", n=600)  # 10:03:00..10:12:59
    engine = _engine(TickGridEngine, _filter_settings(), bars=bars, is_buy=True)
    engine.run(ticks)
    assert len(engine.orders) == 1
    open_time = engine.orders[0].open_time
    assert open_time >= np.datetime64("2025-01-01T10:06:00")


def test_adds_are_not_gated_by_candle_filter():
    # open allowed by a bullish run, then price falls a grid step while the
    # candle history stays bearish - the add must still happen (the filter
    # gates FIRST orders only, mirroring logic_handler.mqh)
    bars = _bars("2025-01-01 09:57:00", BULLISH + BEARISH)  # bullish closes by 10:00, bearish by 10:03
    times = pd.date_range("2025-01-01 10:00:00", periods=600, freq="1s")
    prices = np.full(600, 1.1000)
    prices[300:] = 1.1000 - 15 * PIP  # drop past the 10-pip grid step at 10:05
    ticks = pd.DataFrame({"time": times, "bid": prices, "ask": prices + 0.00002})

    engine = _engine(TickGridEngine, _filter_settings(), bars=bars, is_buy=True)
    engine.run(ticks)
    assert len(engine.orders) == 2  # first order + one add, despite bearish recent candles


def test_slow_and_fast_engines_agree_with_filter_on():
    rng = np.random.default_rng(7)
    n = 4000
    times = pd.date_range("2025-01-01 10:00:00", periods=n, freq="1s")
    mid = 1.1000 + np.cumsum(rng.normal(0, 0.5, n)) * PIP
    ticks = pd.DataFrame({"time": times, "bid": mid, "ask": mid + 0.00002})

    bar_times = pd.date_range("2025-01-01 09:50:00", "2025-01-01 11:10:00", freq="1min")
    opens = 1.1000 + rng.normal(0, 2, len(bar_times)) * PIP
    closes = opens + rng.normal(0, 2, len(bar_times)) * PIP
    bars = pd.DataFrame({
        "time": bar_times, "open": opens, "close": closes,
        "high": np.maximum(opens, closes), "low": np.minimum(opens, closes),
    })

    results = {}
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        engine = _engine(cls, _filter_settings(), bars=bars, is_buy=True)
        cycles = engine.run(ticks)
        results[cls.__name__] = [
            (c.levels, str(c.open_time), str(c.close_time), round(c.profit, 6), c.closed) for c in cycles
        ]

    assert results["TickGridEngine"] == results["VectorizedTickGridEngine"]
