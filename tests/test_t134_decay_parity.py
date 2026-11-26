# -*- coding: utf-8 -*-
"""T-134: the age-decay lever must be BIT-EXACT across the three engines.

The determinism gate proves default-0 inertness, but it never arms the flag,
so it cannot validate the feature ON. This does: the SAME hanging tape,
decay ENABLED, run through the slow reference (TickGridEngine), the fast
vectorized engine (VectorizedTickGridEngine) and the interleaved driver
(run_interleaved), asserting identical cycles. The subtle case this guards
is the same-tick precedence - the slow loop flips the flag BEFORE the hit
check on the deadline tick, so the fast engines must evaluate that tick
against the DECAYED line (inclusive re-search), not the next one (ct's
semantics). An off-by-one there diverges only with the field ON.
"""
import numpy as np
import pandas as pd

from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.tick_core import (
    GateTimers, TickGridEngine, run_interleaved)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = "2025-01-06 00:00:00"   # Monday, no induced weekend inside the window


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, gates=None, **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _hang_tape():
    """Down 90 pips over 3h (the long basket deepens and can't take), 100h
    dead flat (age crosses a 48h decay threshold with the basket open, so
    decay MUST fire mid-hang), then a 60-pip recovery that the DECAYED (but
    not the tier) take can catch - the arm has to change the outcome."""
    rows, s = [], 0
    px = 1.1000
    for _ in range(360):                 # plunge, 1 tick / 30s
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(12000):               # ~100h flat at 30s cadence
        rows.append((s, px)); s += 30
    for _ in range(240):                 # partial recovery
        px += 0.25 * PIP
        rows.append((s, px)); s += 30
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(c.profit, 6), c.closed) for c in cycles]


DECAY = dict(take_profit_decay_after_hours=48.0, take_profit_decay_frac=0.5)


def test_slow_fast_agree_with_decay_on():
    tape = _hang_tape()
    out = {}
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        eng = _engine(True, cls=cls, **DECAY)
        out[cls.__name__] = _key(eng.run(tape))
    assert out["TickGridEngine"] == out["VectorizedTickGridEngine"], (
        "slow и fast разошлись при ВКЛЮЧЁННОМ декее - дедлайн-кандидат "
        "или порядок на тике неверны")


def test_decay_changes_the_outcome_vs_off():
    """Guard against a hollow parity: if the arm never fired, slow==fast
    would pass trivially. The decayed run must DIFFER from the same tape
    with the lever off - otherwise the tape doesn't exercise the branch."""
    tape = _hang_tape()
    off = _key(_engine(True, cls=VectorizedTickGridEngine).run(tape))
    on = _key(_engine(True, cls=VectorizedTickGridEngine, **DECAY).run(tape))
    assert on != off, "декей не изменил исход - лента не нагружает ветку, тест пуст"


def test_interleaved_agrees_with_slow_with_decay_on():
    tape = _hang_tape()
    g_slow = GateTimers()
    s_slow = _engine(False, gates=g_slow, **DECAY)
    l_slow = _engine(True, gates=g_slow, **DECAY)
    s_ref, l_ref = [], []
    # slow reference via the shared per-tick driver (run_interleaved drives
    # _step_tick on both sides - the same path the sweep's --interleaved uses,
    # but here on the pure-python engines)
    s_cyc_slow, l_cyc_slow = run_interleaved(s_slow, l_slow, tape,
                                             deposit=10_000.0,
                                             stop_out_level_percent=50.0)

    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast, **DECAY)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast, **DECAY)
    s_cyc_fast, l_cyc_fast = run_interleaved_fast(s_fast, l_fast, tape,
                                                  deposit=10_000.0,
                                                  stop_out_level_percent=50.0)
    assert _key(s_cyc_slow) == _key(s_cyc_fast), "interleaved SHORT разошёлся со slow"
    assert _key(l_cyc_slow) == _key(l_cyc_fast), "interleaved LONG разошёлся со slow"
