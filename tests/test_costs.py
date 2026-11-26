"""engine/costs.py: swap/commission modeling from the broker's real EURUSD
spec (BrokerR-ECN, screenshotted 2026-07-06) - see that module's docstring
for the confirmed values and the gap this closes (commission_and_swap_total
existed as a parameter but was never actually wired to a nonzero value
anywhere)."""

import pandas as pd
import pytest

from python_bridge.engine.costs import (
    CommissionSettings,
    SwapSettings,
    commission_usd,
    cross_currency_contract_rate_at,
    order_cost_usd,
    swap_nights,
    swap_usd,
    swap_usd_by_night,
)
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
POINT_SIZE = PIP_SIZE / 10.0
CONTRACT_SIZE = 100_000.0


def test_swap_nights_zero_within_the_same_day():
    assert swap_nights(pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-06 20:00:00")) == 0.0


def test_swap_nights_counts_one_rollover():
    # opened before midnight, closed the next morning - crosses exactly one rollover
    nights = swap_nights(pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"))
    assert nights == 1.0


def test_swap_nights_weights_wednesday_triple():
    # 2025-01-06 is a Monday; holding through Mon->Tue->Wed->Thu rollovers
    # (3 rollovers total: into Tue, into Wed, into Thu) - the Wed one (the
    # 2025-01-08 00:00 rollover, since 01-08 is a Wednesday) counts 3x
    nights = swap_nights(pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-09 10:00:00"))
    assert pd.Timestamp("2025-01-08").dayofweek == 2  # sanity: confirms 01-08 is this week's Wednesday
    assert nights == 1.0 + 3.0 + 1.0  # into Tue, into Wed (x3), into Thu


def test_swap_usd_sign_matches_direction():
    settings = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.5)
    long_swap = swap_usd(
        pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"),
        lot=0.1, is_buy=True, point_size=POINT_SIZE, contract_size=CONTRACT_SIZE, settings=settings,
    )
    short_swap = swap_usd(
        pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"),
        lot=0.1, is_buy=False, point_size=POINT_SIZE, contract_size=CONTRACT_SIZE, settings=settings,
    )
    assert long_swap < 0  # -10 points/day: a cost for buys
    assert short_swap > 0  # +2.5 points/day: a credit for sells


def test_swap_usd_by_night_prices_each_rollover_at_its_own_rate():
    # task #60: a position held across the SAME 3 rollovers as
    # test_swap_nights_weights_wednesday_triple (Mon->Tue->Wed(x3)->Thu),
    # with a conversion rate that steps up each night - swap_usd_by_night
    # must weight EACH rollover by the rate active AT THAT ROLLOVER, not
    # one final snapshot applied to the whole holding period.
    open_t = pd.Timestamp("2025-01-06 10:00:00")
    close_t = pd.Timestamp("2025-01-09 10:00:00")
    settings = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.5)
    rates_by_rollover = {
        pd.Timestamp("2025-01-07"): 1.20,  # rollover into Tue
        pd.Timestamp("2025-01-08"): 1.25,  # rollover into Wed
        pd.Timestamp("2025-01-09"): 1.30,  # rollover into Thu == Wed NIGHT: x3
    }

    def rate_at(t):
        return rates_by_rollover[pd.Timestamp(t)]

    actual = swap_usd_by_night(open_t, close_t, lot=0.1, is_buy=True, point_size=POINT_SIZE,
                                rate_at=rate_at, settings=settings)
    expected = 0.1 * settings.long_points_per_day * POINT_SIZE * (
        1.20 * 1.0 + 1.25 * 1.0 + 1.30 * 3.0
    )
    assert actual == pytest.approx(expected)

    # NOT the same as pricing all 5 weighted nights at a single snapshot
    # rate (swap_usd's model) - the whole point of the per-night split
    single_rate_equivalent = swap_usd(open_t, close_t, lot=0.1, is_buy=True, point_size=POINT_SIZE,
                                       contract_size=1.30, settings=settings)
    assert actual != pytest.approx(single_rate_equivalent)


def test_order_cost_usd_swap_rate_at_defaults_to_the_single_rate_snapshot():
    # swap_rate_at=None (every non-portfolio caller) must stay byte-
    # identical to before this parameter existed
    settings = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.5)
    open_t = pd.Timestamp("2025-01-06 10:00:00")
    close_t = pd.Timestamp("2025-01-09 10:00:00")
    without_param = swap_usd(open_t, close_t, lot=0.1, is_buy=True, point_size=POINT_SIZE,
                              contract_size=CONTRACT_SIZE, settings=settings)
    via_order_cost_usd = order_cost_usd(
        open_t, close_t, 1.1000, 1.1000, lot=0.1, is_buy=True, point_size=POINT_SIZE,
        contract_size=CONTRACT_SIZE, swap_settings=settings, commission_settings=None,
    )
    assert via_order_cost_usd == pytest.approx(without_param)


def test_commission_usd_is_always_a_cost():
    settings = CommissionSettings(percent_of_notional=0.001)
    fee = commission_usd(lot=1.0, price=1.10, contract_size=CONTRACT_SIZE, settings=settings)
    assert fee < 0
    # 0.001% of (1.0 * 100_000 * 1.10) = 0.001/100 * 110_000 = 1.10
    assert fee == pytest.approx(-1.10, abs=1e-9)


def test_order_cost_usd_combines_both_and_can_be_disabled_independently():
    swap_settings = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.5)
    commission_settings = CommissionSettings(percent_of_notional=0.001)

    both = order_cost_usd(
        pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"),
        open_price=1.10, close_price=1.10, lot=0.1, is_buy=True,
        point_size=POINT_SIZE, contract_size=CONTRACT_SIZE,
        swap_settings=swap_settings, commission_settings=commission_settings,
    )
    swap_only = order_cost_usd(
        pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"),
        open_price=1.10, close_price=1.10, lot=0.1, is_buy=True,
        point_size=POINT_SIZE, contract_size=CONTRACT_SIZE,
        swap_settings=swap_settings, commission_settings=None,
    )
    commission_only = order_cost_usd(
        pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"),
        open_price=1.10, close_price=1.10, lot=0.1, is_buy=True,
        point_size=POINT_SIZE, contract_size=CONTRACT_SIZE,
        swap_settings=None, commission_settings=commission_settings,
    )
    neither = order_cost_usd(
        pd.Timestamp("2025-01-06 10:00:00"), pd.Timestamp("2025-01-07 08:00:00"),
        open_price=1.10, close_price=1.10, lot=0.1, is_buy=True,
        point_size=POINT_SIZE, contract_size=CONTRACT_SIZE,
        swap_settings=None, commission_settings=None,
    )
    assert neither == 0.0
    assert both == pytest.approx(swap_only + commission_only, abs=1e-9)
    assert swap_only < 0  # buy swap is a cost here
    assert commission_only < 0


def _conv_ticks(rows):
    return pd.DataFrame(rows, columns=["time", "bid", "ask"])


def test_cross_currency_contract_rate_at_direct_feed_picks_ask_for_buy_bid_for_sell():
    # task #106: mirrors engine/portfolio.py's live-verified bid/ask rule
    # (see test_portfolio.py::test_conversion_marks_profit_at_the_current_rate
    # / test_conversion_direct_feed_sell_uses_bid) - a direct-quoted feed
    # (e.g. GBPUSD for a GBP-profit symbol) prices a BUY at its ASK, a SELL
    # at its BID.
    conv = _conv_ticks([(pd.Timestamp("2025-01-01"), 1.2500, 1.25002)])
    buy_rate_at = cross_currency_contract_rate_at(conv, inverse=False, native_contract=100_000.0, is_buy=True)
    sell_rate_at = cross_currency_contract_rate_at(conv, inverse=False, native_contract=100_000.0, is_buy=False)
    assert buy_rate_at(pd.Timestamp("2025-01-01")) == pytest.approx(1.25002 * 100_000.0)
    assert sell_rate_at(pd.Timestamp("2025-01-01")) == pytest.approx(1.2500 * 100_000.0)


def test_cross_currency_contract_rate_at_inverse_feed_takes_reciprocal_and_flips_pick():
    # inverse-quoted feed (e.g. USDCAD/USDJPY for a CAD/JPY-profit symbol):
    # the rate is 1/price, and the bid/ask pick flips relative to the
    # direct case (BUY picks BID, SELL picks ASK) - same live-verified rule
    # as test_portfolio.py::test_conversion_inverse_feed /
    # test_conversion_inverse_feed_sell_uses_ask.
    conv = _conv_ticks([(pd.Timestamp("2025-01-01"), 1.3500, 1.35002)])
    buy_rate_at = cross_currency_contract_rate_at(conv, inverse=True, native_contract=100_000.0, is_buy=True)
    sell_rate_at = cross_currency_contract_rate_at(conv, inverse=True, native_contract=100_000.0, is_buy=False)
    assert buy_rate_at(pd.Timestamp("2025-01-01")) == pytest.approx((1.0 / 1.3500) * 100_000.0)
    assert sell_rate_at(pd.Timestamp("2025-01-01")) == pytest.approx((1.0 / 1.35002) * 100_000.0)


def test_cross_currency_contract_rate_at_looks_up_the_rate_active_at_the_given_instant():
    # task #106's whole point: NOT a single "now" snapshot - querying an
    # EARLIER timestamp must return the rate that was active then, not the
    # feed's latest tick (the exact staleness bug this function exists to
    # close: SymbolSpec.usd_per_unit_per_lot used whatever the spec cache
    # held at fetch time, unrelated to the backtest window).
    conv = _conv_ticks([
        (pd.Timestamp("2025-01-01 00:00:00"), 1.2000, 1.20002),
        (pd.Timestamp("2025-01-15 00:00:00"), 1.3000, 1.30002),
    ])
    rate_at = cross_currency_contract_rate_at(conv, inverse=False, native_contract=100_000.0, is_buy=True)
    early = rate_at(pd.Timestamp("2025-01-02"))
    late = rate_at(pd.Timestamp("2025-01-20"))
    assert early == pytest.approx(1.20002 * 100_000.0)
    assert late == pytest.approx(1.30002 * 100_000.0)
    assert early != pytest.approx(late)


def _settings():
    return EngineSettings(
        lots=0.1, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=2.0, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=5, vol_candle_max_size=0,
        take_profit_control_timing=0,  # disabled - this test's multi-day gaps between
                                        # ticks would otherwise trigger the ct-timer's
                                        # own TP-shrinking behavior, an unrelated confound
    )


def test_close_all_applies_swap_and_commission_and_matches_between_slow_and_fast_engines():
    """A position opened Monday and closed Thursday (crossing Mon->Tue,
    Tue->Wed (x3), Wed->Thu rollovers) must show LOWER realized profit for
    a buy (swap is a cost, -10 points/day) once swap_settings/
    commission_settings are supplied, versus the same run with them left at
    the default None - and the slow (TickGridEngine) and fast
    (VectorizedTickGridEngine) engines must agree exactly, since
    _close_all() is inherited unchanged by the fast engine."""
    swap_settings = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.5)
    commission_settings = CommissionSettings(percent_of_notional=0.001)

    t0 = pd.Timestamp("2025-01-06 10:00:00")  # a Monday
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        (t0 + pd.Timedelta(days=1), 1.0999, 1.1001),
        (t0 + pd.Timedelta(days=2), 1.0999, 1.1001),
        (t0 + pd.Timedelta(days=3), 1.1060, 1.1062),  # Thursday - clears the ~1.1051 TP for a buy
    ], columns=["time", "bid", "ask"])

    def _run(cls, **cost_kwargs):
        engine = cls(
            _settings(), pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), **cost_kwargs,
        )
        return engine.run(ticks)

    baseline_slow = _run(TickGridEngine)
    baseline_fast = _run(VectorizedTickGridEngine)
    with_costs_slow = _run(TickGridEngine, swap_settings=swap_settings, commission_settings=commission_settings)
    with_costs_fast = _run(
        VectorizedTickGridEngine, swap_settings=swap_settings, commission_settings=commission_settings,
    )

    assert baseline_slow[0].profit == pytest.approx(baseline_fast[0].profit, abs=1e-9)
    assert with_costs_slow[0].profit == pytest.approx(with_costs_fast[0].profit, abs=1e-9)
    # buy swap is a cost and commission is always a cost, so this must be strictly lower
    assert with_costs_slow[0].profit < baseline_slow[0].profit
