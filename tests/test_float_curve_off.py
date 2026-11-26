# -*- coding: utf-8 -*-
"""collect_float_curve=False на fast-движках теперь честно отключает и
СЕГМЕНТНУЮ кривую (2026-07-10, бенчмарк XAUUSD: принудительные сегменты
на каждый посещённый тик стоили гигабайты RSS). Контракт: торговые
результаты бит-в-бит с curve-on прогоном, сегментов нет."""

import numpy as np
import pandas as pd

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, AccountGuards
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

PIP = 0.0001


def _ticks(seed=7, n=4000):
    rng = np.random.default_rng(seed)
    steps = rng.integers(-3, 4, size=n) * PIP
    bids = 1.1000 + np.cumsum(steps)
    times = pd.date_range("2025-01-01 10:00:00", periods=n, freq="1s")
    return pd.DataFrame({"time": times, "bid": bids, "ask": bids + 2 * PIP})


def _pair(collect):
    gates = GateTimers()
    s = EngineSettings(lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
                       multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
                       max_open_orders=5, vol_candle_max_size=0, max_spread=30)
    mk = lambda is_buy: VectorizedTickGridEngine(
        s, pip_size=PIP, contract_size=100_000.0, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=gates, collect_float_curve=collect)
    return mk(False), mk(True)


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time), c.profit, c.closed)
            for c in cycles]


def test_curve_off_is_bit_identical_and_segmentless():
    ticks = _ticks()
    guards = AccountGuards(bite_by_drawdown_percent=0.05, bite_interval_sec=60)

    on_s, on_l = _pair(collect=True)
    on = run_interleaved_fast(on_s, on_l, ticks, account_guards=guards,
                              deposit=10000.0, stop_out_level_percent=50.0,
                              ledger_sweep=True)
    off_s, off_l = _pair(collect=False)
    off = run_interleaved_fast(off_s, off_l, ticks, account_guards=guards,
                               deposit=10000.0, stop_out_level_percent=50.0,
                               ledger_sweep=True)

    assert _key(on[0]) == _key(off[0])
    assert _key(on[1]) == _key(off[1])
    assert on_s.ledger_withdrawn == off_s.ledger_withdrawn
    assert off_s.floating_segments is None and off_l.floating_segments is None
    assert on_s.floating_segments is not None  # curve-on путь не пострадал


def test_single_side_fast_run_curve_off():
    ticks = _ticks(seed=11)
    on_s, _ = _pair(collect=True)
    off_s, _ = _pair(collect=False)
    on_cycles = on_s.run(ticks)
    off_cycles = off_s.run(ticks)
    assert _key(on_cycles) == _key(off_cycles)
    assert off_s.floating_segments is None
    # curve-on: сегменты финализированы и материализуемы
    assert on_s.floating_pnl_curve is not None
