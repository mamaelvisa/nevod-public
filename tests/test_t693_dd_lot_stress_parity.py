# -*- coding: utf-8 -*-
"""T-693 S3: the account-stress lot-slope switch must be BIT-EXACT across the interleaved
drivers, and the armed run must DIFFER from the off run (the hollow check). Modeled on
tests/test_t613_age_tier_parity.py's interleaved shape (the per-side eng.run refuses the lever).
"""
import numpy as np
import pandas as pd

from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.tick_core import (
    AccountGuards, GateTimers, TickGridEngine, run_interleaved)

PIP = 0.0001
CONTRACT = 100_000.0
T0 = "2025-01-06 00:00:00"


def _settings(**overrides):
    base = dict(lots=0.1, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=6,
                multi_lots_level2_corr=0.02, multi_lots_level3=0, mult_stop=0,
                max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, gates=None, **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _hang_tape():
    """The LONG side plunges (the joint account drawdown crosses the threshold while the
    basket sits deep at the level2 knees), then recovers - the stress multiplier must
    change the deep lots and therefore the outcome."""
    rows, s = [], 0
    px = 1.1000
    for _ in range(400):                 # plunge 100 pips, 1 tick / 30s
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(2400):                # ~20h flat at depth (the dd stays >= the threshold)
        rows.append((s, px)); s += 30
    for _ in range(160):                 # a SECOND plunge: the deep knees open UNDER the stress
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(400):                 # recovery
        px += 0.25 * PIP
        rows.append((s, px)); s += 30
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(c.profit, 6), c.closed) for c in cycles]


STRESS = dict(dd_lot_stress_percent=0.5, dd_lot_stress_factor=4.0)


def _run_pair(tape, armed):
    g_slow = GateTimers()
    s_slow = _engine(False, gates=g_slow, **armed)
    l_slow = _engine(True, gates=g_slow, **armed)
    return run_interleaved(s_slow, l_slow, tape, deposit=10_000.0,
                           stop_out_level_percent=50.0,
                           account_guards=AccountGuards())


def test_interleaved_stress_is_bit_exact_slow_vs_fast():
    tape = _hang_tape()
    slow = _run_pair(tape, STRESS)
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast, **STRESS)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast, **STRESS)
    fast = run_interleaved_fast(s_fast, l_fast, tape, deposit=10_000.0,
                                stop_out_level_percent=50.0,
                                account_guards=AccountGuards())
    assert _key(slow[0]) == _key(fast[0]), "long разошёлся"
    assert _key(slow[1]) == _key(fast[1]), "short разошёлся"


def test_the_stress_changes_the_outcome_vs_off():
    """The hollow check: the armed run must differ from the off run - else the tape does not
    exercise the branch."""
    tape = _hang_tape()
    off = _run_pair(tape, dict(STRESS, dd_lot_stress_percent=0.0))
    on = _run_pair(tape, STRESS)
    assert _key(off[0]) != _key(on[0]), "стресс не изменил исход - лента не нагружает ветку, тест пуст"


TAKE_STRESS = dict(take_proffit_level1=4, take_proffit_level1_corr=-5,
                   take_proffit_level3=10, take_proffit_level3_fix_pips=4,
                   dd_take_stress_percent=0.5, dd_take_stress_factor=2.0)


def _run_pair_take(tape, armed):
    g = GateTimers()
    s = _engine(False, gates=g, **armed)
    l = _engine(True, gates=g, **armed)
    return run_interleaved(s, l, tape, deposit=10_000.0,
                           stop_out_level_percent=50.0,
                           account_guards=AccountGuards())


def test_take_side_stress_is_bit_exact_slow_vs_fast():
    tape = _hang_tape()
    slow = _run_pair_take(tape, TAKE_STRESS)
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast, **TAKE_STRESS)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast, **TAKE_STRESS)
    fast = run_interleaved_fast(s_fast, l_fast, tape, deposit=10_000.0,
                                stop_out_level_percent=50.0,
                                account_guards=AccountGuards())
    assert _key(slow[0]) == _key(fast[0]), "take-side long разошёлся"
    assert _key(slow[1]) == _key(fast[1]), "take-side short разошёлся"


def test_take_side_stress_changes_the_outcome_vs_off():
    """The take side has NO lot quantization - the armed run must differ visibly."""
    tape = _hang_tape()
    off = _run_pair_take(tape, dict(TAKE_STRESS, dd_take_stress_percent=0.0))
    on = _run_pair_take(tape, TAKE_STRESS)
    assert _key(off[0]) != _key(on[0]), "тейк-стресс не изменил исход - тест пуст"
