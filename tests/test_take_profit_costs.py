"""The no-loss basket TP must include each MARKET order's entry-deal
commission (tool_take_profit.mqh:59 via the MQL5 kernel's deals-sum) -
solved 2026-07-08 from three independent real-pass TP values (3c0fb03d):
every stored TP sat exactly Sum(entry commissions)/lots above the pure
wavg line. Swap stays excluded (0 for open MT5 positions)."""
import pytest

from python_bridge.engine.take_profit import BasketEntry, basket_tp_price

CONTRACT = 100_000.0
POINT = 0.00001


def _comm(lot, price):
    return -abs(lot * CONTRACT * price * 0.001 / 100.0)


def test_no_loss_line_includes_entry_commission_jan17_case():
    # the real 2025-01-17 11:00 basket: TP stored by the tester = 1.03039
    entries = [
        BasketEntry(1.02992, 0.01, False, _comm(0.01, 1.02992)),
        BasketEntry(1.02900, 0.01, False, _comm(0.01, 1.02900)),
        BasketEntry(1.02829, 0.02, False, _comm(0.02, 1.02829)),
    ]
    tp = basket_tp_price(entries, "tp_level_without_loss", 150, POINT, CONTRACT,
                         current_price=1.02960, is_buy=True)
    assert round(tp, 5) == pytest.approx(1.03039, abs=1e-9)


def test_no_loss_line_without_cost_is_pure_wavg_plus_offset():
    entries = [
        BasketEntry(1.02992, 0.01, False),
        BasketEntry(1.02900, 0.01, False),
        BasketEntry(1.02829, 0.02, False),
    ]
    tp = basket_tp_price(entries, "tp_level_without_loss", 150, POINT, CONTRACT,
                         current_price=1.02960, is_buy=True)
    assert round(tp, 5) == pytest.approx(1.03038, abs=1e-9)
