# -*- coding: utf-8 -*-
"""T-349/T-346: a bite must resample margin AND lot.

The bite is a real position close - it removes an order from the basket -
so used margin and the side's open lot both change at that instant. Every
other mutator samples them through _record_margin; this one did not, and
neither does either caller, unlike the guard-close branch standing right
beside them. The curves therefore kept the bitten order's notional and lot
for the rest of the run, and when the bite took the LAST order nothing
would ever zero them again. stop_out.py reads margin_curve as
combined_margin, hourly_curves["margin_close"] carries it into the capital
floor's margin peak, and lot_curve feeds the hedged-margin overlap term.
"""
import numpy as np
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.orders import Order
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import AccountGuards, TickGridEngine

# БЕЗ ЭТОЙ МЕТКИ У ПРОВЕРКИ НЕТ ВЫЗЫВАЮЩЕГО. Быстрый набор предполётной проверки
# отбирается маркером -m "guard and not slow" (scripts/test_sweep.py), и тест без
# метки просто не запускается ни на одном коммите - в этом проекте это считается
# тем же отказом, что и отсутствие теста.
pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0


def _engine():
    s = EngineSettings(lots=1.0, grid_step=10, take_proffit=50,
                       take_proffit_level1=0, multi_lots_level1=0,
                       multi_lots_level2=0, max_lot=0.0, mult_stop=0,
                       max_open_orders=10, vol_candle_max_size=0, max_spread=5)
    return TickGridEngine(s, pip_size=PIP, contract_size=CONTRACT, is_buy=True,
                          delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                          shared_gates=AccountGuards())


def test_bite_of_the_last_order_zeroes_margin_and_lot_curves():
    eng = _engine()
    t0 = np.datetime64("2025-01-06T12:00:00")
    eng.orders = [Order(lvl=1, open_price=1.1000, lot=0.10, open_time=t0)]
    eng.pending_stops = []
    eng._record_margin(t0)
    assert eng.lot_curve.values[-1] == 0.10 and eng.margin_curve.values[-1] > 0.0

    assert eng.bite_worst_order(np.datetime64("2025-01-08T12:00:00"), 1.0990) is not None
    assert not eng.orders

    assert eng.lot_curve.values[-1] == 0.0, (
        "lot_curve still carries %.4f lots after the bite emptied the basket"
        % eng.lot_curve.values[-1])
    assert eng.margin_curve.values[-1] == 0.0, (
        "margin_curve still carries %.2f of used margin after the bite emptied the basket"
        % eng.margin_curve.values[-1])


def test_bite_of_one_of_two_orders_resamples_the_remainder():
    eng = _engine()
    t0 = np.datetime64("2025-01-06T12:00:00")
    eng.orders = [Order(lvl=1, open_price=1.1000, lot=0.10, open_time=t0),
                  Order(lvl=2, open_price=1.0990, lot=0.20, open_time=t0)]
    eng.pending_stops = []
    eng._record_margin(t0)
    assert eng.lot_curve.values[-1] == pytest.approx(0.30)

    eng.bite_worst_order(np.datetime64("2025-01-08T12:00:00"), 1.0980)
    assert len(eng.orders) == 1
    assert eng.lot_curve.values[-1] == pytest.approx(sum(o.lot for o in eng.orders)), (
        "lot_curve last=%.4f, basket really holds %.4f"
        % (eng.lot_curve.values[-1], sum(o.lot for o in eng.orders)))
