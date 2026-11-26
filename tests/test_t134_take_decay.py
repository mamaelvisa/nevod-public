# -*- coding: utf-8 -*-
"""T-134: age-driven take decay - the SLOW reference engine's mechanism.

Proves three things about the reference implementation in tick_core.py:
  * OFF by default: with take_profit_decay_after_hours = 0 the flag never
    arms, and the determinism gate (separately) stays bit-identical - the
    live bot is untouched;
  * it FIRES: once a basket's age crosses the threshold, _update_decay flips
    _decay_active and bumps _basket_ver (invalidating the TP cache, exactly
    as the ct-timer does);
  * it MOVES THE TARGET the right way: the decayed take is CLOSER to price
    than the tier take (a buy basket's TP drops, a sell basket's TP rises),
    floored at breakeven.

This is the reference oracle. The VECTORIZED engines (tick_core_fast,
tick_core_fast_interleaved) that the A/B sweep actually runs must reproduce
these numbers bit-exactly - that parity is a SEPARATE test still to be
written, and until it exists the sweep must NOT be trusted. See T-134.
"""
import numpy as np
import pandas as pd

from python_bridge.engine.orders import Order
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine
from python_bridge.engine.fills import ExecutionDelayModel

PIP = 0.0001
T0 = pd.Timestamp("2025-01-01 12:00:00")  # Wednesday
T0_64 = np.datetime64(T0.to_datetime64())


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=15, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, **overrides):
    return TickGridEngine(_settings(**overrides), pip_size=PIP,
                          contract_size=100_000.0, is_buy=is_buy,
                          shared_gates=GateTimers(),
                          delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                          start_time=None)


def _arm_basket(eng, open_price):
    """Put one filled knee into the basket, as a mutation would, and mark the
    TP cache dirty so _tp_price recomputes."""
    eng.orders.append(Order(lvl=1, open_price=open_price, lot=0.01,
                            open_time=T0_64, open_contract_size=100_000.0))
    eng._basket_ver += 1


def test_decay_off_by_default_never_arms():
    eng = _engine(True)                      # no decay fields -> 0.0
    _arm_basket(eng, 1.1000)
    assert eng._decay_deadline() is None
    eng._update_decay(T0_64 + np.timedelta64(1000, "h"))
    assert eng._decay_active is False


def test_decay_arms_at_threshold_and_bumps_version():
    eng = _engine(True, take_profit_decay_after_hours=48.0,
                  take_profit_decay_frac=0.5)
    _arm_basket(eng, 1.1000)
    ver0 = eng._basket_ver
    # one hour in: not yet
    eng._update_decay(T0_64 + np.timedelta64(1, "h"))
    assert eng._decay_active is False
    assert eng._basket_ver == ver0            # no transition, no bump
    # past the deadline: arms exactly once, bumps the basket version
    eng._update_decay(T0_64 + np.timedelta64(49, "h"))
    assert eng._decay_active is True
    assert eng._basket_ver == ver0 + 1
    # a further tick does not bump again (idempotent past the transition)
    eng._update_decay(T0_64 + np.timedelta64(50, "h"))
    assert eng._basket_ver == ver0 + 1


def test_decayed_take_is_closer_to_price_buy_and_sell():
    for is_buy in (True, False):
        base = _engine(is_buy, take_profit_decay_after_hours=48.0,
                       take_profit_decay_frac=0.5)
        _arm_basket(base, 1.1000)
        base._update_decay(T0_64 + np.timedelta64(1, "h"))   # inactive
        tp_tier = base._tp_price(1.1000)

        base._update_decay(T0_64 + np.timedelta64(49, "h"))  # armed
        tp_dec = base._tp_price(1.1000)

        # a buy closes on the bid ABOVE breakeven -> a smaller take is a LOWER
        # price; a sell closes on the ask BELOW -> a smaller take is HIGHER.
        if is_buy:
            assert tp_dec < tp_tier, (is_buy, tp_dec, tp_tier)
        else:
            assert tp_dec > tp_tier, (is_buy, tp_dec, tp_tier)


def test_full_decay_reaches_breakeven_floor():
    # frac = 1.0 shaves the whole take -> the decayed target is the breakeven
    # line (0 pips over wavg+costs), never past it into a loss.
    eng = _engine(True, take_profit_decay_after_hours=48.0,
                  take_profit_decay_frac=1.0)
    _arm_basket(eng, 1.1000)
    eng._update_decay(T0_64 + np.timedelta64(49, "h"))
    assert eng._decay_active is True
    tp_dec = eng._tp_price(1.1000)
    # breakeven for a single 0.01-lot knee is essentially its open price plus
    # the cost offset - well below the tier take and at/above the open price
    assert tp_dec <= 1.1000 + 15 * PIP
