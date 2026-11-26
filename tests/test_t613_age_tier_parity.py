# -*- coding: utf-8 -*-
"""T-613 stage A: the CONDITIONAL falling take tier must be BIT-EXACT across the three engines.

Modeled on tests/test_t134_decay_parity.py: the off-invariant is proven by the determinism gate,
but only a parity run with the gate ARMED validates the feature ON. The subtle case: the same-tick
precedence of the age deadline (the slow loop flips _age_tier_active BEFORE the hit check on the
deadline tick, so the fast engines must evaluate that tick against the GATED line, inclusive).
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
    """Down 90 pips over 3h; an EARLY +30-pip bounce at ~20h that crosses the
    young basket's FLAT take (20) but not the tiered take (floored near zero)
    - the gate must change THIS close; then a drop back, ~100h dead flat (the
    gate arms at 48h), then the final recovery."""
    rows, s = [], 0
    px = 1.1000
    for _ in range(360):                 # plunge, 1 tick / 30s
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(1200):                # flat to ~20h
        rows.append((s, px)); s += 30
    for _ in range(220):                 # early +55-pip bounce: crosses the
        px += 0.25 * PIP                 # tiered breakeven (~+45) but not the
        rows.append((s, px)); s += 30    # young flat take (~+65)
    for _ in range(220):                 # drop back
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(9500):                # ~80h flat (age crosses 48h here)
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


# the falling tier + the age gate: the tier applies only to baskets older than 48h
ARMED = dict(take_proffit_level1=4, take_proffit_level1_corr=-5,
             take_proffit_level3=10, take_proffit_level3_fix_pips=4,
             take_proffit_level_age_hours=48.0, take_proffit_level_age_tier=1)
TIER_ONLY = dict(take_proffit_level1=4, take_proffit_level1_corr=-5,
                 take_proffit_level3=10, take_proffit_level3_fix_pips=4)


def test_slow_fast_agree_with_the_gate_armed():
    tape = _hang_tape()
    out = {}
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        eng = _engine(True, cls=cls, **ARMED)
        out[cls.__name__] = _key(eng.run(tape))
    assert out["TickGridEngine"] == out["VectorizedTickGridEngine"], (
        "slow и fast разошлись при ВООРУЖЁННЫХ воротах - дедлайн-кандидат "
        "или порядок на тике неверны")


def test_the_gate_changes_the_outcome_vs_the_bare_tier():
    """Guard against a hollow parity: the GATED run must differ from the same
    tape with the bare tier (the gate delays the cut) and from the lever-off
    run - otherwise the tape does not exercise the branch."""
    tape = _hang_tape()
    off = _key(_engine(True, cls=VectorizedTickGridEngine).run(tape))
    bare = _key(_engine(True, cls=VectorizedTickGridEngine, **TIER_ONLY).run(tape))
    gated = _key(_engine(True, cls=VectorizedTickGridEngine, **ARMED).run(tape))
    assert bare != off, "ярус не изменил исход - лента не нагружает ветку, тест пуст"
    assert gated != bare, "ворота не изменили исход - тест ворот пуст"


def test_interleaved_agrees_with_slow_with_the_gate_armed():
    tape = _hang_tape()
    g_slow = GateTimers()
    s_slow = _engine(False, gates=g_slow, **ARMED)
    l_slow = _engine(True, gates=g_slow, **ARMED)
    s_cyc_slow, l_cyc_slow = run_interleaved(s_slow, l_slow, tape,
                                             deposit=10_000.0,
                                             stop_out_level_percent=50.0)

    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast, **ARMED)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast, **ARMED)
    s_cyc_fast, l_cyc_fast = run_interleaved_fast(s_fast, l_fast, tape,
                                                  deposit=10_000.0,
                                                  stop_out_level_percent=50.0)
    assert _key(s_cyc_slow) == _key(s_cyc_fast), "interleaved SHORT разошёлся со slow"
    assert _key(l_cyc_slow) == _key(l_cyc_fast), "interleaved LONG разошёлся со slow"
