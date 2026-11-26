# -*- coding: utf-8 -*-
"""T-151: the money-close lever must be BIT-EXACT across the three engines,
and its threshold is NET of full closing costs, not the raw floating.

The determinism gate proves default-0 inertness, but it never arms the
lever, so it cannot validate the feature ON. This does: the SAME hanging
tape, close_basket_at_floating_money ENABLED, run through the slow
reference (TickGridEngine), the fast vectorized engine
(VectorizedTickGridEngine) and both interleaved drivers, asserting
identical cycles. Swap + commission are ON in the parity runs so the
day-keyed trigger cache and the cent-rounding refinement are exercised,
not just the pure-price algebra.

The NET contract gets its own test: a basket whose raw floating crosses X
while floating-minus-costs stays below it must NOT close - and the same
tape with costs disabled MUST close, proving the threshold itself would
otherwise fire.
"""
import numpy as np
import pandas as pd

from python_bridge.engine.costs import CommissionSettings, SwapSettings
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


def _engine(is_buy, cls=TickGridEngine, gates=None, swap=None, comm=None,
            **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates,
               swap_settings=swap, commission_settings=comm,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _hang_tape():
    """Down 90 pips over 3h (the long basket deepens and can't take), 100h
    dead flat (several midnights pass with the basket open, so the
    swap-moved trigger day-steps mid-hang), then a 60-pip recovery. The
    money trigger sits ~0.5 pip above the basket's cost-adjusted breakeven,
    far below the tier take - the lever MUST fire first on the way up."""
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


MONEY = dict(close_basket_at_floating_money=5.0)
COSTS = dict(swap=SwapSettings(), comm=CommissionSettings())


def test_slow_fast_agree_with_money_close_on():
    tape = _hang_tape()
    out = {}
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        eng = _engine(True, cls=cls, **COSTS, **MONEY)
        out[cls.__name__] = _key(eng.run(tape))
    assert out["TickGridEngine"] == out["VectorizedTickGridEngine"], (
        "slow и fast разошлись при ВКЛЮЧЁННОМ money-close - кандидат-линия, "
        "суточная граница или порядок на тике неверны")


def test_money_close_changes_the_outcome_vs_off():
    """Guard against a hollow parity: if the lever never fired, slow==fast
    would pass trivially. The armed run must DIFFER from the same tape with
    the lever off, and at least one cycle must carry the basket_money
    reason - otherwise the tape doesn't exercise the branch."""
    tape = _hang_tape()
    off_eng = _engine(True, cls=VectorizedTickGridEngine, **COSTS)
    off = _key(off_eng.run(tape))
    on_eng = _engine(True, cls=VectorizedTickGridEngine, **COSTS, **MONEY)
    on_cycles = on_eng.run(tape)
    on = _key(on_cycles)
    assert on != off, "money-close не изменил исход - лента не нагружает ветку, тест пуст"
    assert any(c.close_reason == "basket_money" for c in on_cycles), (
        "исход изменился, но ни один цикл не закрыт по basket_money - "
        "изменение пришло не из проверяемого механизма")


def test_interleaved_agrees_with_slow_with_money_close_on():
    tape = _hang_tape()
    g_slow = GateTimers()
    s_slow = _engine(False, gates=g_slow, **COSTS, **MONEY)
    l_slow = _engine(True, gates=g_slow, **COSTS, **MONEY)
    s_cyc_slow, l_cyc_slow = run_interleaved(s_slow, l_slow, tape,
                                             deposit=10_000.0,
                                             stop_out_level_percent=50.0)

    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast,
                     **COSTS, **MONEY)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast,
                     **COSTS, **MONEY)
    s_cyc_fast, l_cyc_fast = run_interleaved_fast(s_fast, l_fast, tape,
                                                  deposit=10_000.0,
                                                  stop_out_level_percent=50.0)
    assert _key(s_cyc_slow) == _key(s_cyc_fast), "interleaved SHORT разошёлся со slow"
    assert _key(l_cyc_slow) == _key(l_cyc_fast), "interleaved LONG разошёлся со slow"


def _rise_tape():
    """One buy knee at ask 1.1002, then a 16-pip rise (bid tops at 1.1016)
    and a hold. Raw floating crosses X = 1.0 USD at bid 1.1012; with the
    fat test commission (0.03% per deal, ~0.33 USD per leg) the NET
    trigger sits near 1.10186 - above the tape's top - while the tier
    take (20 pips) is further still. Nothing but the lever can close."""
    rows, s = [], 0
    px = 1.1000
    rows.append((s, px)); s += 30
    for _ in range(64):
        px += 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(40):                  # hold at the top
        rows.append((s, px)); s += 30
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def test_threshold_is_net_of_costs_not_raw_floating():
    """The NET contract itself: raw floating >= X is NOT enough - the close
    must wait until floating MINUS full closing costs reaches X."""
    tape = _rise_tape()
    fat_comm = CommissionSettings(percent_of_notional=0.03)
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        # with costs: raw floating tops at 1.4 USD >= X=1.0, net tops at
        # ~0.74 USD < X - the basket must stay OPEN
        eng = cls(_settings(take_profit_control_timing=0,
                            close_basket_at_floating_money=1.0),
                  pip_size=PIP, contract_size=CONTRACT, is_buy=True,
                  commission_settings=fat_comm,
                  delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
        cycles = eng.run(tape)
        assert not any(c.close_reason == "basket_money" for c in cycles), (
            f"{cls.__name__}: закрылся по сырой плавающей - порог обязан "
            f"считаться ЗА ВЫЧЕТОМ издержек")
        assert cycles and not cycles[-1].closed, (
            f"{cls.__name__}: корзина не осталась открытой - ленту закрыло "
            f"что-то постороннее, тест не изолирует контракт")
        # same tape, costs off: net == raw, the lever MUST close - proves
        # the threshold itself was reachable and only costs held it back
        eng0 = cls(_settings(take_profit_control_timing=0,
                             close_basket_at_floating_money=1.0),
                   pip_size=PIP, contract_size=CONTRACT, is_buy=True,
                   delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
        cycles0 = eng0.run(tape)
        assert any(c.close_reason == "basket_money" for c in cycles0), (
            f"{cls.__name__}: без издержек рычаг не сработал - порог "
            f"недостижим и первая половина теста пуста")
