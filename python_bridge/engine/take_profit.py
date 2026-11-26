"""Ports of framework/tool/tool_take_profit.mqh's two basket-price formulas.

Both are fully verified. tp_avg (get_avg_price_by_lot_factor) is a
straightforward lot-weighted average. tp_level_without_loss
(get_level_without_loss) was flagged for a long time (until 2026-07-06) as
carrying an unresolved suspected 10x pip/point scaling bug - resolved by
reading framework/layer/layer_market.mqh directly instead of inferring its
behavior from the name: `to_points(pips) { return pips * point(); }` just
multiplies a point-COUNT by the point's own raw price size to get a price
DELTA - it does NOT apply bit_multiplier or any pip<->point unit
conversion, despite what the name suggests. Once that's understood,
tool_take_profit.mqh's chain -
    profit_pips  = (profit/lots) / tick_value()        # $ -> points ($1/point/lot on this spec)
    profit_points = to_points(profit_pips)             # points -> raw price delta
- collapses to exactly profit_per_lot / contract_size (since tick_value()
== contract_size * point() on a standard 5-digit EURUSD/USD setup,
confirmed against the live BrokerR-ECN spec, 2026-07-05: point =
trade_tick_size = 0.00001, trade_tick_value_profit = $1.00/lot). That is
precisely what level_without_loss_price() below computes directly (skipping
the confusingly-named intermediate "points" unit entirely) - the two
derivations are algebraically identical.

This was a real, previously-unknown contributor to a whole evening
(2026-07-06) of margin_check.py/stop_out.py convergence-chasing against
real MT5: engine/settings.py's EngineSettings.tp_type defaulted to
"tp_avg" specifically because of this then-unresolved concern, while the
real EA's actual shipped default (defines.mqh) is tp_level_without_loss -
every Python-vs-real-MT5 comparison up to that point used a DIFFERENT
take-profit algorithm than what real MT5 was actually running.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OpenOrder:
    open_price: float
    lot: float
    is_buy: bool


def avg_price(orders: list[OpenOrder]) -> float:
    """Port of tool_take_profit::get_avg_price_by_lot_factor() for the
    no_gap case (no pending stop orders to skip, no virtual order)."""
    total_lot = sum(o.lot for o in orders)
    weighted_sum = sum(o.open_price * o.lot for o in orders)
    return weighted_sum / total_lot


def tp_price(orders: list[OpenOrder], tp_pips_value: int, pip_size: float, is_buy: bool) -> float:
    """avg_price() shifted by the tiered TP pip offset, in the profitable
    direction - mirrors calc_take_profit::get()'s tool_order::add_point call
    for the tp_avg case."""
    base = avg_price(orders)
    offset = tp_pips_value * pip_size
    return base + offset if is_buy else base - offset


@dataclass
class BasketEntry:
    """One row of the depth-sorted combined basket (market orders AND
    pending gap-ladder stops) that calc_take_profit::get() iterates over.
    cost: the order's accrued commission+swap in USD as the MQL5 kernel
    reports it for an OPEN position (= the ENTRY deal's commission;
    accrued swap is 0 until close - see basket_tp_price's docstring).
    Always 0.0 for pendings (kernel returns 0 for KERNEL_ORDER_ORDER)."""
    open_price: float
    lot: float
    is_stop: bool
    cost: float = 0.0


def basket_tp_price(
    entries: list[BasketEntry],
    tp_type: str,
    tp_pips_value: int,
    pip_size: float,
    contract_size: float,
    current_price: float,
    is_buy: bool,
    extra_cost: float = 0.0,
) -> float:
    """Port of calc_take_profit::get()'s pending-stop fixed point: start
    with every stop EXCLUDED from the basket-price formula, compute the TP
    line, count the stops that sit BEFORE that line (the ones price will
    fill on its way to the TP), and re-include them one at a time - from
    the DEEP end, which is exactly the order they fill in - until the
    before-line count stops growing. entries must be depth-sorted
    (shallowest first), matching layer_order::get()'s price sort; the
    skip-counter consumes stops in list order, so skipping the first N
    stops keeps the deepest ones in, same as the MQL loop.

    With no stops this collapses to one pass over the market orders -
    numerically identical to tp_price()/level_without_loss_price() on the
    same list.

    Costs term (tool_take_profit.mqh:59 adds `last_order.commission +
    last_order.swap` for market orders), as the MQL5 kernel actually
    reports it for an OPEN position (sums over the position's history
    deals, i.e. the ENTRY deal only):
    - SWAP: always 0 - the entry deal's DEAL_SWAP is 0 (accrued swap lives
      in POSITION_SWAP and only lands in the EXIT deal at close).
      Confirmed empirically on dda15b8f: the real TP after WEEKS of
      holding was exactly wavg - 39 pips, zero swap correction. (The MT4
      build WOULD include live swap via OrderSwap() - a real MT4-vs-MT5
      behavioral difference in the original EA, not in this port.)
    - COMMISSION: the ENTRY leg IS present and nonzero - the demo tester
      DOES charge the spec's 0.001%-of-notional per deal (an earlier
      2026-07-06 note claimed otherwise and is hereby corrected). Found
      2026-07-08 by solving three independent real TP values on 3c0fb03d:
      every no-loss TP sat exactly Sum(entry commissions)/lots above the
      pure wavg line (~1 point: e.g. wavg 1.028875 + $0.0412/0.04 lots ->
      1.0288853, +150 points offset -> NormalizeDouble -> 1.03039, the
      real pass's stored TP to the point). Passed in via each market
      entry's `cost` field (negative USD); pendings carry 0.

    extra_cost (T-415, NEVOD-ONLY, default 0.0 = the EA's own behaviour):
    ONE scalar in account currency added to the same costs term, for the
    accrued swap of the WHOLE basket. Zero here is not an approximation -
    it is what the real MT5 build does (see the SWAP note above), so the
    default keeps this function byte-identical. With it non-zero the
    no-loss line stops lying to a long-lived basket: a basket that has
    been carrying for months closes at "breakeven + offset" in PRICE and
    still lands in the red, because the carry it already paid was never in
    the line. Measured on EURUSD 2026-09-22: ALL FIVE losing baskets out of
    940 were 2-5 months old, -357 against +5306 gross.
    Added as a SCALAR rather than per-entry on purpose: swap exists only
    for market orders, pendings carry none, and the sum does not depend on
    where it is added - while a per-entry loop would change the float
    addition order and move the result by 1 ulp (the class already caught
    in _accumulate_cost_split)."""
    stop_count = sum(1 for e in entries if e.is_stop)
    skip = stop_count
    before = 0
    while True:
        included = []
        to_skip = skip
        for e in entries:
            if to_skip != 0 and e.is_stop:
                to_skip -= 1
                continue
            included.append(e)

        if tp_type == "tp_avg":
            total_lot = sum(e.lot for e in included)
            weighted = sum(e.open_price * e.lot for e in included)
            base = weighted / total_lot
        else:  # tp_level_without_loss
            total_lot = sum(e.lot for e in included)
            profit = 0.0
            for e in included:
                distance = (current_price - e.open_price) if is_buy else (e.open_price - current_price)
                profit += distance * contract_size * e.lot
                if not e.is_stop:
                    # tool_take_profit.mqh:59 - commission (+swap, always
                    # 0 for open MT5 positions) for MARKET orders only
                    profit += e.cost
            # T-415: `if extra_cost:` and NOT an unconditional `+= 0.0` -
            # adding a zero is free arithmetically but not bit-wise, and the
            # whole regression claim of this lever is "off changes nothing".
            if extra_cost:
                profit += extra_cost
            if profit == 0.0:
                base = current_price
            else:
                base = current_price - profit / total_lot / contract_size if is_buy \
                    else current_price + profit / total_lot / contract_size

        offset = tp_pips_value * pip_size
        result = base + offset if is_buy else base - offset

        if stop_count == 0 or skip <= 0:
            return result

        last_before = before
        before = sum(
            1 for e in entries
            if e.is_stop and ((e.open_price < result) if is_buy else (result < e.open_price))
        )
        if last_before == before:
            return result

        skip -= 1


def level_without_loss_price(
    orders: list[OpenOrder],
    current_price: float,
    contract_size: float,
    commission_and_swap_total: float = 0.0,
) -> float:
    """Verified against tool_take_profit.mqh::get_level_without_loss() - see
    module docstring for the derivation showing this is algebraically
    identical to the native profit -> points -> price-delta chain."""
    total_lot = sum(o.lot for o in orders)
    profit = commission_and_swap_total
    for o in orders:
        distance = (current_price - o.open_price) if o.is_buy else (o.open_price - current_price)
        profit += distance * contract_size * o.lot

    if profit == 0.0:
        return current_price

    profit_per_lot = profit / total_lot
    price_shift = profit_per_lot / contract_size
    is_buy = orders[0].is_buy
    # Recover to breakeven: shift current price backward by the amount it's
    # currently ahead (profit) or forward by the amount it's behind (loss).
    return current_price - price_shift if is_buy else current_price + price_shift
