# -*- coding: utf-8 -*-
"""run_portfolio (PLAN_CORE §1, 2026-07-10): K symbols x 2 sides on one
shared account. The validation contract from the plan:

- K=1 must equal run_interleaved BIT-FOR-BIT with every account feature
  on (guards, копилка, costs, stop-out) - the two drivers implement the
  same account semantics and this is the anti-drift gate between them;
- K legs that never interact through the account (fixed lots, no guards,
  ample margin, no stop-out) must equal their per-leg run_interleaved
  results bit-for-bit;
- the account-wide stop-out liquidates EVERY leg and terminates the test;
- a ConversionFeed re-marks a cross leg's profit at the conversion pair's
  CURRENT rate (close-time), not a static snapshot."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings, commission_usd
from python_bridge.engine.curves import curve_arrays
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.portfolio import (
    ConversionFeed,
    PortfolioLeg,
    _build_merged_events,
    run_portfolio,
)
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import (
    AccountGuards,
    GateTimers,
    TickGridEngine,
    run_interleaved,
)

PIP = 0.0001
CONTRACT = 100_000.0
# Wednesday - MQL day-of-week 3
T0 = pd.Timestamp("2025-01-01 12:00:00")


def _engine(is_buy, shared_gates=None, costs=False, **setting_overrides):
    base = dict(
        lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    base.update(setting_overrides)
    kw = {}
    if costs:
        kw["swap_settings"] = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.85)
        kw["commission_settings"] = CommissionSettings(percent_of_notional=0.001)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=shared_gates, **kw,
    )


def _pair(costs=False, **setting_overrides):
    gates = GateTimers()
    return (_engine(False, shared_gates=gates, costs=costs, **setting_overrides),
            _engine(True, shared_gates=gates, costs=costs, **setting_overrides))


def _ticks(rows, t0=T0):
    """rows: (offset_seconds, bid, ask)"""
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


def _random_walk_rows(seed, n=600, start=1.1000, pip=PIP):
    """A pseudo-random tick path rich enough to exercise TP closes, grid
    adds, bites and the копилка: +-3-pip steps, occasional 25-pip lurches,
    occasional wide-spread ticks."""
    rng = np.random.default_rng(seed)
    steps = rng.integers(-3, 4, size=n) * pip
    lurch_at = rng.integers(0, n, size=6)
    steps[lurch_at] += rng.choice([-25 * pip, 25 * pip], size=6)
    bids = start + np.cumsum(steps)
    spreads = np.where(rng.random(n) < 0.03, 40 * pip, 2 * pip)
    return [(s, float(b), float(b + w)) for s, (b, w) in enumerate(zip(bids, spreads))]


def _cycle_key(cycles):
    return [(c.direction, c.levels, c.open_time, c.close_time, c.profit, c.closed)
            for c in cycles]


def _orders_key(engine):
    return [(o.lvl, o.open_time, o.open_price, o.lot) for o in engine.orders]


GUARDS = dict(
    bite_by_drawdown_percent=0.05, bite_interval_sec=60,
    stop_trade_by_drawdown_percent=0.20, stop_trade_by_drawdown_percent_off=0.10,
    close_all_by_drawdown_percent=0.60,
)


def test_k1_equals_run_interleaved_with_guards_piggy_and_costs():
    rows = _random_walk_rows(seed=7)
    ticks = _ticks(rows)

    i_short, i_long = _pair(costs=True)
    p_short, p_long = _pair(costs=True)

    i_res = run_interleaved(i_short, i_long, ticks, account_guards=AccountGuards(**GUARDS),
                            deposit=10000.0, stop_out_level_percent=50.0, ledger_sweep=True)
    p_res = run_portfolio(
        [PortfolioLeg("EURUSD", p_short, p_long, ticks, account_guards=AccountGuards(**GUARDS))],
        deposit=10000.0, stop_out_level_percent=50.0, ledger_sweep=True,
    )[0]

    assert _cycle_key(i_res[0]) == _cycle_key(p_res[0])
    assert _cycle_key(i_res[1]) == _cycle_key(p_res[1])
    assert _orders_key(i_short) == _orders_key(p_short)
    assert _orders_key(i_long) == _orders_key(p_long)
    assert i_short.realized_total == p_short.realized_total
    assert i_long.realized_total == p_long.realized_total
    assert i_short.stopped_out_at == p_short.stopped_out_at
    assert i_short.ledger_withdrawn == p_short.ledger_withdrawn
    assert i_short.ledger_active_balance == p_short.ledger_active_balance
    # the scenario actually exercised the account: cycles closed and the
    # копилка took something out
    assert any(c.closed for c in i_res[0] + i_res[1])
    assert i_short.ledger_withdrawn > 0.0


# The spread-explosion stop-out scenario: both hedged sides mark negative
# (long at the collapsed bid, short at the inflated ask), so equity dives
# while the hedged used margin stays put -> the minute-open check trips.
_SO_ROWS = [
    (0, 1.0000, 1.00002),     # both sides open 1.0 lot
    (10, 1.0000, 1.00002),
    (60, 0.9900, 1.0100),     # minute 12:01 opens: equity 600-2002 -> level < 50%
    (70, 1.0000, 1.00002),    # never reached
]


# --- T-345 (18.09.2026): the account guard's close is a MARKET order, and
# the venue refuses it inside the symbol's daily trade break. The
# single-symbol driver has gated it since T82 (tick_core.tick_prelude's
# `guard_market_closed` branch); the portfolio driver carries its OWN copy
# of that block (_guard_block) and the copy had no session check at all, so
# a portfolio run with any non-zero close_all_by_* booked both baskets at a
# price the venue never offered.
_BREAK_ROWS = [
    ("2025-01-08 23:58:00", 1.10000, 1.10002),   # session open: both sides take knee 1
    ("2025-01-08 23:58:10", 1.10000, 1.10002),
    ("2025-01-09 00:01:00", 1.09000, 1.12000),   # inside [00:00, 00:05): the guard trips
    ("2025-01-09 00:03:00", 1.09000, 1.12000),   # ... and trips again
    ("2025-01-09 00:06:00", 1.09500, 1.11500),   # first tradable tick - the close lands HERE
    ("2025-01-09 00:07:00", 1.09500, 1.11500),
]


def _break_pair():
    """A leg whose symbol trades everywhere except [00:00, 00:05) - the
    probed FX morning break (tests/test_trade_session_gate.py uses the same
    window). Grid step and TP are far out of reach on these rows, so the
    account guard is the only thing that can act."""
    gates = GateTimers()

    def one(is_buy):
        return TickGridEngine(
            EngineSettings(
                lots=0.01, grid_step=500, take_proffit=500, take_proffit_level1=0,
                multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
                max_open_orders=5, vol_candle_max_size=0, max_spread=30,
                max_spread_stop_trading_timing=30,
            ),
            pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            shared_gates=gates, trade_closed_windows=[(0, 5)],
        )

    return one(False), one(True)


def test_guard_close_defers_to_the_first_tradable_tick():
    ticks = pd.DataFrame(
        [(pd.Timestamp(t), b, a) for t, b, a in _BREAK_ROWS],
        columns=["time", "bid", "ask"],
    )
    guards = dict(close_all_by_drawdown_money=10.0)

    i_short, i_long = _break_pair()
    i_res = run_interleaved(i_short, i_long, ticks,
                            account_guards=AccountGuards(**guards), deposit=10000.0)
    p_short, p_long = _break_pair()
    p_res = run_portfolio(
        [PortfolioLeg("EURUSD", p_short, p_long, ticks,
                      account_guards=AccountGuards(**guards))],
        deposit=10000.0,
    )[0]

    open_tick = np.datetime64("2025-01-09T00:06:00")
    # the guard tripped at 00:01, but the close belongs to 00:06
    assert [c.close_time for c in p_res[0]] == [open_tick]
    assert [c.close_time for c in p_res[1]] == [open_tick]
    assert [c.close_reason for c in p_res[0] + p_res[1]] == ["guard_close_all"] * 2
    # the refusal is counted once per in-break tick, on both sides
    assert p_short.gate_denials.get("guard_market_closed") == 2
    assert p_long.gate_denials.get("guard_market_closed") == 2
    # and the deferral is worth money here: closing at 00:01 books -30.02 on
    # the pair, closing at 00:06 books -20.02
    assert round(p_short.realized_total + p_long.realized_total, 2) == -20.02
    # K=1 parity with run_interleaved - this file's own validation contract
    assert _cycle_key(i_res[0]) == _cycle_key(p_res[0])
    assert _cycle_key(i_res[1]) == _cycle_key(p_res[1])
    assert i_short.gate_denials == p_short.gate_denials


def test_k1_stop_out_termination_equals_run_interleaved():
    ticks = _ticks(_SO_ROWS)
    i_short, i_long = _pair(lots=1.0, take_proffit=500, grid_step=500)
    p_short, p_long = _pair(lots=1.0, take_proffit=500, grid_step=500)

    i_res = run_interleaved(i_short, i_long, ticks, deposit=600.0, stop_out_level_percent=50.0)
    p_res = run_portfolio(
        [PortfolioLeg("EURUSD", p_short, p_long, ticks)],
        deposit=600.0, stop_out_level_percent=50.0,
    )[0]

    assert i_short.stopped_out_at is not None
    assert i_short.stopped_out_at == p_short.stopped_out_at
    assert _cycle_key(i_res[0]) == _cycle_key(p_res[0])
    assert _cycle_key(i_res[1]) == _cycle_key(p_res[1])
    assert not p_short.orders and not p_long.orders


def test_independent_legs_equal_their_single_runs():
    # two symbols on offset time grids (equal timestamps included via the
    # 2s cadence overlap) - fixed lots, no guards/SO -> the shared account
    # is inert and every leg must reproduce its single-symbol run
    rows_a = _random_walk_rows(seed=11, start=1.1000)
    rows_b = [(s + 1, b, a) for s, b, a in _random_walk_rows(seed=23, start=1.3000)]
    ticks_a, ticks_b = _ticks(rows_a), _ticks(rows_b)

    s_a, l_a = _pair()
    run_interleaved(s_a, l_a, ticks_a)
    s_b, l_b = _pair()
    run_interleaved(s_b, l_b, ticks_b)

    ps_a, pl_a = _pair()
    ps_b, pl_b = _pair()
    res = run_portfolio([
        PortfolioLeg("EU", ps_a, pl_a, ticks_a),
        PortfolioLeg("GU", ps_b, pl_b, ticks_b),
    ])

    assert _cycle_key(res[0][0]) == _cycle_key(s_a.cycles)
    assert _cycle_key(res[0][1]) == _cycle_key(l_a.cycles)
    assert _cycle_key(res[1][0]) == _cycle_key(s_b.cycles)
    assert _cycle_key(res[1][1]) == _cycle_key(l_b.cycles)
    assert _orders_key(ps_a) == _orders_key(s_a)
    assert _orders_key(pl_b) == _orders_key(l_b)


def test_account_wide_stop_out_liquidates_every_leg():
    # leg A digs the hole (1.0 lots, spread explosion), leg B holds a tiny
    # healthy basket - the ACCOUNT stop-out must close B's orders too and
    # terminate the whole test at the same second
    ticks_a = _ticks(_SO_ROWS)
    ticks_b = _ticks([(0, 1.3000, 1.30002), (10, 1.3000, 1.30002),
                      (65, 1.3000, 1.30002), (70, 1.3000, 1.30002)])
    s_a, l_a = _pair(lots=1.0, take_proffit=500, grid_step=500)
    s_b, l_b = _pair(lots=0.01, take_proffit=500, grid_step=500)

    run_portfolio(
        [PortfolioLeg("A", s_a, l_a, ticks_a), PortfolioLeg("B", s_b, l_b, ticks_b)],
        deposit=600.0, stop_out_level_percent=50.0,
    )

    so_time = np.datetime64(T0 + pd.Timedelta(seconds=60))
    for eng in (s_a, l_a, s_b, l_b):
        assert eng.stopped_out_at == so_time
        assert not eng.orders
        # the force-close realized into a closed remnant cycle
        assert eng.cycles and eng.cycles[-1].closed


def test_conversion_marks_profit_at_the_current_rate():
    # a GBP-profit leg (EURGBP-like): one long (BUY) cycle, TP-closed when
    # GBPUSD quotes 1.30/1.30002 -> the cycle's USD profit must use the
    # CLOSE-time rate (continuous conversion), not the open-time snapshot,
    # AND (2026-07-16, verified live against MT5's order_calc_profit) the
    # conversion pair's ASK - a BUY position's own direction, not a static
    # "always BID" pick (see test_conversion_direct_feed_sell_uses_bid for
    # the SELL side of the same rule).
    rows = [
        (0, 0.8500, 0.85002),
        (30, 0.8500, 0.85002),
        (60, 0.8525, 0.85252),   # +>20 pips: long TP crosses here
        (90, 0.8525, 0.85252),
    ]
    ticks = _ticks(rows)
    conv = _ticks([(-10, 1.2500, 1.25002), (40, 1.3000, 1.30002)])
    s, l = _pair(take_proffit=20, grid_step=500)

    res = run_portfolio([PortfolioLeg(
        "EURGBP", s, l, ticks, conversion=ConversionFeed(ticks=conv),
    )])

    long_cycles = [c for c in res[0][1] if c.closed]
    assert len(long_cycles) == 1
    # opened at ask 0.85002, closed at bid 0.8525, 0.01 lot, GBP->USD via
    # GBPUSD's ASK (BUY position) = 1.30002
    expected = (0.8525 - 0.85002) * CONTRACT * 1.30002 * 0.01
    assert long_cycles[0].profit == pytest.approx(expected, abs=1e-9)


def test_conversion_direct_feed_sell_uses_bid():
    # the SELL-side half of the same live-verified rule: a SELL position on
    # a direct-feed leg converts at the conversion pair's BID, opposite of
    # the BUY side above (same feed, same leg, only the direction differs).
    rows = [
        (0, 0.8500, 0.85002),
        (30, 0.8500, 0.85002),
        (60, 0.8475, 0.84752),   # -25 pips: short TP crosses here
        (90, 0.8475, 0.84752),
    ]
    ticks = _ticks(rows)
    conv = _ticks([(-10, 1.2500, 1.25002), (40, 1.3000, 1.30002)])
    s, l = _pair(take_proffit=20, grid_step=500)

    res = run_portfolio([PortfolioLeg(
        "EURGBP", s, l, ticks, conversion=ConversionFeed(ticks=conv),
    )])

    short_cycles = [c for c in res[0][0] if c.closed]
    assert len(short_cycles) == 1
    # opened at bid 0.8500, closed at ask 0.84752, 0.01 lot, GBP->USD via
    # GBPUSD's BID (SELL position) = 1.3000
    expected = (0.8500 - 0.84752) * CONTRACT * 1.3000 * 0.01
    assert short_cycles[0].profit == pytest.approx(expected, abs=1e-9)


def test_conversion_inverse_feed():
    # a JPY-profit leg with the USDJPY feed itself: USD = JPY / rate. This
    # is a BUY position on an INVERSE feed, whose live-verified rule (see
    # test_conversion_marks_profit_at_the_current_rate) picks the feed's
    # BID - the same value this test asserted before the 2026-07-16 fix,
    # so its expected value is unchanged (see
    # test_conversion_inverse_feed_sell_uses_ask for the SELL side, which
    # DOES differ from the pre-fix always-BID behavior).
    rows = [
        (0, 150.000, 150.002),
        (60, 150.210, 150.212),  # +>20 "pips" (JPY pip = 0.01): long TP
        (90, 150.210, 150.212),
    ]
    t0 = T0
    ticks = pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), b, a) for s, b, a in rows],
        columns=["time", "bid", "ask"],
    )
    conv = _ticks([(-10, 150.000, 150.002), (30, 152.000, 152.002)])
    gates = GateTimers()
    kw = dict(
        lots=0.01, grid_step=500, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    s = TickGridEngine(EngineSettings(**kw), pip_size=0.01, contract_size=CONTRACT,
                       is_buy=False, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                       point_size=0.001, shared_gates=gates)
    l = TickGridEngine(EngineSettings(**kw), pip_size=0.01, contract_size=CONTRACT,
                       is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                       point_size=0.001, shared_gates=gates)

    res = run_portfolio([PortfolioLeg(
        "USDJPY", s, l, ticks, conversion=ConversionFeed(ticks=conv, inverse=True),
    )])

    long_cycles = [c for c in res[0][1] if c.closed]
    assert len(long_cycles) == 1
    expected = (150.210 - 150.002) * CONTRACT / 152.000 * 0.01
    assert long_cycles[0].profit == pytest.approx(expected, abs=1e-9)


def test_conversion_inverse_feed_sell_uses_ask():
    # SELL side of test_conversion_inverse_feed's INVERSE feed: the
    # live-verified rule flips to the feed's ASK for a SELL position,
    # unlike the BUY side above which took the BID - this is the case
    # that DOES differ from the pre-2026-07-16 always-BID behavior.
    rows = [
        (0, 150.000, 150.002),
        (60, 149.790, 149.792),  # -21 "pips": short TP crosses here
        (90, 149.790, 149.792),
    ]
    t0 = T0
    ticks = pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), b, a) for s, b, a in rows],
        columns=["time", "bid", "ask"],
    )
    conv = _ticks([(-10, 150.000, 150.002), (30, 152.000, 152.002)])
    gates = GateTimers()
    kw = dict(
        lots=0.01, grid_step=500, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    s = TickGridEngine(EngineSettings(**kw), pip_size=0.01, contract_size=CONTRACT,
                       is_buy=False, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                       point_size=0.001, shared_gates=gates)
    l = TickGridEngine(EngineSettings(**kw), pip_size=0.01, contract_size=CONTRACT,
                       is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                       point_size=0.001, shared_gates=gates)

    res = run_portfolio([PortfolioLeg(
        "USDJPY", s, l, ticks, conversion=ConversionFeed(ticks=conv, inverse=True),
    )])

    short_cycles = [c for c in res[0][0] if c.closed]
    assert len(short_cycles) == 1
    # opened at bid 150.000, closed at ask 149.792, 0.01 lot, JPY->USD via
    # USDJPY's ASK (SELL position, inverse feed) = 152.002
    expected = (150.000 - 149.792) * CONTRACT / 152.002 * 0.01
    assert short_cycles[0].profit == pytest.approx(expected, abs=1e-9)


def test_conversion_charges_entry_commission_at_the_open_time_rate():
    # 2026-07-16 fix: the entry deal's commission is a real charge locked
    # in the moment the order opens - it must use the conversion rate that
    # was live THEN, not whatever the rate has drifted to by close time.
    # Same GBP-profit scenario as test_conversion_marks_profit_at_the_
    # current_rate, but with costs=True so the two rates (1.25 at open,
    # 1.30 at close) hit both commission legs differently.
    #
    # round_costs_to_cents IS PINNED OFF HERE, and not because the test is
    # old: cent rounding would DESTROY the very distinction this test exists
    # to make. The right entry commission (-0.010625, priced at the open-time
    # rate) and the wrong one (-0.011050, priced at close time) round to the
    # SAME cent, -0.01, so with the flag on `expected` and `wrong` below are
    # equal and the assertion passes no matter which behaviour the engine has.
    # A cent is coarser than the effect, so this question can only be asked at
    # full precision. The flag became the default on 2026-08-18.
    rows = [
        (0, 0.8500, 0.85002),
        (30, 0.8500, 0.85002),
        (60, 0.8525, 0.85252),   # +>20 pips: long TP crosses here
        (90, 0.8525, 0.85252),
    ]
    ticks = _ticks(rows)
    conv = _ticks([(-10, 1.2500, 1.25002), (40, 1.3000, 1.30002)])
    s, l = _pair(take_proffit=20, grid_step=500, costs=True,
                 round_costs_to_cents=False)

    res = run_portfolio([PortfolioLeg(
        "EURGBP", s, l, ticks, conversion=ConversionFeed(ticks=conv),
    )])

    long_cycles = [c for c in res[0][1] if c.closed]
    assert len(long_cycles) == 1
    # BUY position on a direct feed -> ASK (see
    # test_conversion_marks_profit_at_the_current_rate)
    open_contract = CONTRACT * 1.25002
    close_contract = CONTRACT * 1.30002
    settings = l.commission_settings
    entry_commission = commission_usd(0.01, 0.85002, open_contract, settings)
    exit_commission = commission_usd(0.01, 0.8525, close_contract, settings)
    expected = ((0.8525 - 0.85002) * close_contract * 0.01
                + entry_commission + exit_commission)
    assert long_cycles[0].profit == pytest.approx(expected, abs=1e-9)
    # and NOT the old (pre-fix) behavior of pricing both legs at the
    # close-time rate
    wrong = ((0.8525 - 0.85002) * close_contract * 0.01
             + commission_usd(0.01, 0.85002, close_contract, settings) + exit_commission)
    assert long_cycles[0].profit != pytest.approx(wrong, abs=1e-9)


def test_conversion_floating_curve_marks_each_tick_at_its_own_rate():
    # The engine's floating_pnl_curve (collect_float_curve defaults True)
    # must record each tick's mark-to-market at THAT tick's own re-marked
    # contract_size, not the final rate the conversion feed ends on -
    # verifies _apply_conversion runs before the per-tick step that
    # captures the curve point, for every visited tick.
    rows = [
        (0, 0.8500, 0.85002),
        (30, 0.8600, 0.86002),
        (65, 0.8700, 0.87002),
    ]
    ticks = _ticks(rows)
    conv = _ticks([(-10, 1.2000, 1.20002), (20, 1.2500, 1.25002), (50, 1.3000, 1.30002)])
    s, l = _pair(take_proffit=2000, grid_step=2000)  # no TP/add: stays open throughout

    run_portfolio([PortfolioLeg(
        "EURGBP", s, l, ticks, conversion=ConversionFeed(ticks=conv),
    )])

    times, values = curve_arrays(l.floating_pnl_curve)
    open_price = 0.85002
    # rate active at (or before) each tick's own time: 1.25002 @ t=30,
    # 1.30002 @ t=65 (BUY position on a direct feed -> ASK; t=0 is the tick
    # the first order opens ON - its curve point is recorded before the
    # open, at 0.0 with no orders yet, same as any ordinary first-order
    # tick)
    expected_rate_by_offset = {30: 1.25002, 65: 1.30002}
    seen_offsets = [int((pd.Timestamp(t) - T0).total_seconds()) for t in times]
    assert set(expected_rate_by_offset) <= set(seen_offsets)
    for offs, rate in expected_rate_by_offset.items():
        idx = seen_offsets.index(offs)
        bid = rows[[r[0] for r in rows].index(offs)][1]
        expected = (bid - open_price) * CONTRACT * rate * 0.01
        assert values[idx] == pytest.approx(expected, abs=1e-9)


def test_conversion_swap_prices_each_rollover_night_at_its_own_rate():
    # task #60: a cross-currency leg held across 3 real rollovers (Wed
    # noon -> Mon evening: Thu 00:00 x3-weighted, Fri 00:00, Mon 00:00 -
    # Sat/Sun don't roll over) with the GBPUSD feed stepping its rate
    # at each rollover instant. _swap_rate_at must price each rollover at
    # ITS OWN rate, not one final snapshot for the whole holding period.
    DAY = 86400
    rows = [
        (0, 0.8500, 0.85002),           # Wed 12:00 - opens
        (DAY, 0.8500, 0.85002),         # Thu 12:00
        (2 * DAY, 0.8500, 0.85002),     # Fri 12:00
        (5 * DAY, 0.8500, 0.85002),     # Mon 12:00 (weekend has no ticks)
    ]
    ticks = _ticks(rows)
    thu_rollover = 12 * 3600         # Wed 12:00 -> Thu 00:00
    fri_rollover = 36 * 3600         # -> Fri 00:00
    mon_rollover = 108 * 3600        # -> Mon 00:00 (Sat/Sun don't roll over)
    assert (T0 + pd.Timedelta(seconds=thu_rollover)).dayofweek == 3  # Thursday: x3
    assert (T0 + pd.Timedelta(seconds=fri_rollover)).dayofweek == 4
    assert (T0 + pd.Timedelta(seconds=mon_rollover)).dayofweek == 0
    conv = _ticks([
        (-3600, 1.2000, 1.20002),
        (thu_rollover, 1.2500, 1.25002),
        (fri_rollover, 1.2800, 1.28002),
        (mon_rollover, 1.3000, 1.30002),
    ])
    s, l = _pair(take_proffit=2000, grid_step=2000, costs=True)  # no TP/add: stays open

    run_portfolio([PortfolioLeg(
        "EURGBP", s, l, ticks, conversion=ConversionFeed(ticks=conv),
    )])

    open_time = l.orders[0].open_time
    final_time = ticks["time"].iloc[-1]
    actual_swap = l._swap_cost(open_time, final_time, l.orders[0].lot)

    # BUY position, direct feed -> ASK (see test_conversion_marks_profit_
    # at_the_current_rate) - the rate active at each of the 3 rollovers.
    # `* CONTRACT` (2026-07-18 fix, task #105): _make_swap_rate_at() must
    # return the LEG's own contract_size at that rollover instant (native
    # contract * rate), not the bare conversion rate - swap_usd_by_night()
    # plugs this value into the exact slot swap_usd() fills with
    # `contract_size`. Omitting it silently undercharged every cross-
    # currency leg's per-night swap by ~native_contract (see
    # portfolio.py::_make_swap_rate_at's docstring for the real-MT5 flea-
    # hunt that found this).
    lot = l.orders[0].lot
    points_per_day = l.swap_settings.long_points_per_day
    expected_swap = lot * points_per_day * l.point_size * CONTRACT * (
        1.25002 * 3.0 + 1.28002 * 1.0 + 1.30002 * 1.0
    )
    assert actual_swap == pytest.approx(expected_swap, abs=1e-9)

    # NOT the same as the old single-snapshot model (all weighted nights
    # priced at the final/close-time rate)
    wrong_single_rate = lot * points_per_day * l.point_size * CONTRACT * 1.30002 * 5.0
    assert actual_swap != pytest.approx(wrong_single_rate, abs=1e-9)


def test_merged_events_equal_times_follow_leg_order():
    a = _ticks([(0, 1.0, 1.1), (2, 1.0, 1.1)])
    b = _ticks([(0, 1.0, 1.1), (1, 1.0, 1.1), (2, 1.0, 1.1)])
    legs = [
        PortfolioLeg("A", None, None, a),
        PortfolioLeg("B", None, None, b),
    ]
    ev_leg, ev_idx = _build_merged_events(legs)
    assert ev_leg.tolist() == [0, 1, 1, 0, 1]
    assert ev_idx.tolist() == [0, 0, 1, 1, 2]


def test_rejects_gate_timers_shared_across_legs():
    gates = GateTimers()
    s_a = _engine(False, shared_gates=gates)
    l_a = _engine(True, shared_gates=gates)
    s_b = _engine(False, shared_gates=gates)
    l_b = _engine(True, shared_gates=gates)
    with pytest.raises(ValueError, match="ACROSS legs"):
        run_portfolio([
            PortfolioLeg("A", s_a, l_a, _ticks([(0, 1.1, 1.10002)])),
            PortfolioLeg("B", s_b, l_b, _ticks([(0, 1.3, 1.30002)])),
        ])


def test_rejects_nonzero_delay_and_empty_ticks():
    gates = GateTimers()
    slow = TickGridEngine(
        EngineSettings(lots=0.01), pip_size=PIP, contract_size=CONTRACT, is_buy=False,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1), shared_gates=gates,
    )
    with pytest.raises(ValueError, match="ExecutionDelayModel"):
        run_portfolio([PortfolioLeg("A", slow, _engine(True, shared_gates=gates),
                                    _ticks([(0, 1.1, 1.10002)]))])
    s, l = _pair()
    with pytest.raises(ValueError, match="empty tick stream"):
        run_portfolio([PortfolioLeg("A", s, l, _ticks([]))])
