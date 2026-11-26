"""take_profit.py: both basket-price formulas ported from
framework/tool/tool_take_profit.mqh. See that module's docstring for the
2026-07-06 resolution of a previously-flagged (and previously unverified)
suspected 10x pip/point scaling risk in level_without_loss_price() - these
tests lock that resolution in with direct, hand-computed checks rather than
just removing the old warning."""

import pytest

from python_bridge.engine.take_profit import OpenOrder, avg_price, level_without_loss_price, tp_price

CONTRACT_SIZE = 100_000.0
PIP_SIZE = 0.0001


def test_level_without_loss_price_finds_the_true_breakeven_price():
    """Two buy orders at different open prices/lots - the returned price
    must make the basket's total profit exactly zero, by definition of
    "level without loss". Hand-computed: profit at 1.1050 is
    (1.1050-1.1000)*100000*0.01 + (1.1050-1.0990)*100000*0.02 = 5.0 + 12.0
    = 17.0, profit_per_lot = 17.0/0.03, price_shift = that / contract_size
    -> breakeven at 1.1050 - 0.0056667 = 1.0993333."""
    orders = [
        OpenOrder(open_price=1.1000, lot=0.01, is_buy=True),
        OpenOrder(open_price=1.0990, lot=0.02, is_buy=True),
    ]
    result = level_without_loss_price(orders, current_price=1.1050, contract_size=CONTRACT_SIZE)
    assert result == pytest.approx(1.0993333, abs=1e-6)

    # confirm it's genuinely breakeven: profit at the returned price is 0
    profit_at_result = sum(
        (result - o.open_price) * CONTRACT_SIZE * o.lot if o.is_buy else (o.open_price - result) * CONTRACT_SIZE * o.lot
        for o in orders
    )
    assert profit_at_result == pytest.approx(0.0, abs=1e-6)


def test_level_without_loss_price_sell_side_mirrors_buy():
    orders = [
        OpenOrder(open_price=1.1000, lot=0.01, is_buy=False),
        OpenOrder(open_price=1.1010, lot=0.02, is_buy=False),
    ]
    # symmetric to the buy case: price moved DOWN (favorable for sell)
    result = level_without_loss_price(orders, current_price=1.0950, contract_size=CONTRACT_SIZE)
    profit_at_result = sum((o.open_price - result) * CONTRACT_SIZE * o.lot for o in orders)
    assert profit_at_result == pytest.approx(0.0, abs=1e-6)


def test_level_without_loss_price_shifts_by_commission_and_swap():
    """A nonzero commission_and_swap_total shifts the breakeven price - a
    net cost (negative total) means the basket needs to travel FURTHER
    into profit before truly breaking even, so the no-loss price should be
    further from current_price in the favorable direction than the
    zero-cost case."""
    orders = [OpenOrder(open_price=1.1000, lot=0.01, is_buy=True)]

    no_cost = level_without_loss_price(orders, current_price=1.1000, contract_size=CONTRACT_SIZE)
    with_cost = level_without_loss_price(
        orders, current_price=1.1000, contract_size=CONTRACT_SIZE, commission_and_swap_total=-5.0,
    )
    assert no_cost == pytest.approx(1.1000, abs=1e-9)  # already flat, no cost -> already breakeven
    # a net cost of -$5 needs to be recovered too: breakeven must sit ABOVE
    # current price (buy) by enough to cover it
    assert with_cost > no_cost


def test_level_without_loss_price_returns_current_price_when_already_flat():
    orders = [OpenOrder(open_price=1.1000, lot=0.01, is_buy=True)]
    result = level_without_loss_price(orders, current_price=1.1000, contract_size=CONTRACT_SIZE)
    assert result == pytest.approx(1.1000, abs=1e-9)


def test_avg_price_is_lot_weighted():
    orders = [
        OpenOrder(open_price=1.1000, lot=0.01, is_buy=True),
        OpenOrder(open_price=1.1010, lot=0.02, is_buy=True),
    ]
    # weighted: (1.1000*0.01 + 1.1010*0.02) / 0.03
    expected = (1.1000 * 0.01 + 1.1010 * 0.02) / 0.03
    assert avg_price(orders) == pytest.approx(expected, abs=1e-9)


def test_tp_price_shifts_avg_price_in_the_profitable_direction():
    orders = [OpenOrder(open_price=1.1000, lot=0.01, is_buy=True)]
    buy_tp = tp_price(orders, tp_pips_value=50, pip_size=PIP_SIZE, is_buy=True)
    assert buy_tp == pytest.approx(1.1000 + 50 * PIP_SIZE, abs=1e-9)

    sell_orders = [OpenOrder(open_price=1.1000, lot=0.01, is_buy=False)]
    sell_tp = tp_price(sell_orders, tp_pips_value=50, pip_size=PIP_SIZE, is_buy=False)
    assert sell_tp == pytest.approx(1.1000 - 50 * PIP_SIZE, abs=1e-9)
