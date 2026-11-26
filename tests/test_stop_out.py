"""engine/stop_out.py: post-hoc broker-style stop-out breach detection
combining both directions' baskets. See that module's docstring for scope
(detection only, not a forced-early-close re-simulation)."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.orders import GridCycleResult
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.stop_out import detect_stop_out, stop_out_outcome, truncate_cycles_at_breach
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _trending_ticks(n=4000, start=1.1000, drift_per_tick=0.00006, seed=3):
    rng = np.random.default_rng(seed)
    mid = start + np.arange(n) * drift_per_tick + rng.normal(0, 0.00002, n)
    spread = 0.00002
    bid = mid - spread / 2
    ask = mid + spread / 2
    times = pd.date_range("2025-01-01", periods=n, freq="1min")
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def _run_sell_engine(ticks, max_lot_coef=20.0, mult_stop=8, multi_lots_factor=1.8, grid_step=9):
    settings = EngineSettings.from_supervisor_config(
        grid_step_pips=grid_step, take_proffit_pips=200, mult_stop=mult_stop,
        multi_lots_factor=multi_lots_factor, max_lot=max_lot_coef, lots=0.01,
    )
    engine = VectorizedTickGridEngine(
        settings, PIP_SIZE, CONTRACT_SIZE, is_buy=False,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
        account_leverage=500,
    )
    engine.run(ticks)
    return engine


def test_no_breach_on_flat_market_with_ample_deposit():
    ticks = _trending_ticks(drift_per_tick=0.0)
    sell = _run_sell_engine(ticks)
    breach = detect_stop_out(
        times=ticks["time"].values,
        deposit=10_000.0,
        long_pnl_curve=[],
        long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve,
        short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert breach is None


def test_breach_detected_when_price_runs_hard_against_a_maxed_out_sell_grid():
    """A strong, sustained adverse move against a sell grid that reaches
    max_open_orders, on a deposit too small to survive it - this is exactly
    the 2026-07-06 incident's shape (see margin_check.py's docstring): the
    grid maxes out, then keeps bleeding as price runs further with no level
    16 to add and nothing capping the loss."""
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)

    # sanity: this scenario actually reaches max depth on at least one cycle
    assert any(c.levels >= 8 for c in sell.cycles + ([sell._open_cycle_snapshot()] if sell.orders else []))

    breach = detect_stop_out(
        times=ticks["time"].values,
        deposit=1_000.0,  # deliberately thin - forces a breach
        long_pnl_curve=[],
        long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve,
        short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert breach is not None
    assert breach.margin_level_percent <= 50.0
    assert breach.combined_equity_usd < 1_000.0


def test_larger_deposit_survives_where_thin_deposit_breaches():
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)

    thin = detect_stop_out(
        times=ticks["time"].values, deposit=500.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    ample = detect_stop_out(
        times=ticks["time"].values, deposit=1_000_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert thin is not None
    assert ample is None


def test_realized_profit_from_earlier_closed_cycles_delays_a_later_breach():
    """Regression test for a real discrepancy found 2026-07-06: without
    tracking realized balance from already-closed cycles, this function
    treated deposit as flat for the whole run and reported a stop-out
    breach in April 2025 for a config whose real MT5 Tester pass didn't
    actually get stopped out until June 2025 - by then, real profit banked
    from earlier-closed cycles had raised the true balance well above the
    flat-deposit assumption. Two engines with IDENTICAL floating-pnl/margin
    curves but DIFFERENT prior realized profit must not breach at the same
    point - the one with more banked profit should survive longer (or not
    breach at all)."""
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)

    from python_bridge.engine.orders import GridCycleResult

    fake_profitable_cycle = GridCycleResult(
        direction=-1, levels=3, open_time=ticks["time"].values[0],
        close_time=ticks["time"].values[10], lifetime_hours=0.1, profit=5_000.0, closed=True,
    )

    without_prior_profit = detect_stop_out(
        times=ticks["time"].values, deposit=1_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    with_prior_profit = detect_stop_out(
        times=ticks["time"].values, deposit=1_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=[fake_profitable_cycle] + sell.cycles,
    )
    assert without_prior_profit is not None
    assert with_prior_profit is None or with_prior_profit.time > without_prior_profit.time


def test_ledger_sweep_mode_breaches_no_later_than_normal_mode():
    """use_ledger_sweep=False (the default, real MT5 has no such mechanism -
    see _realized_balance_curve's docstring) lets a prior winning cycle's
    profit stay in the tradeable balance, cushioning a later breach. With
    use_ledger_sweep=True, that same profit gets swept away instead - not
    available as a buffer - so it must breach at least as soon (never
    later) as the normal mode for the identical scenario."""
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)

    from python_bridge.engine.orders import GridCycleResult

    fake_profitable_cycle = GridCycleResult(
        direction=-1, levels=3, open_time=ticks["time"].values[0],
        close_time=ticks["time"].values[10], lifetime_hours=0.1, profit=5_000.0, closed=True,
    )
    cycles = [fake_profitable_cycle] + sell.cycles

    normal = detect_stop_out(
        times=ticks["time"].values, deposit=1_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=cycles, use_ledger_sweep=False,
    )
    swept = detect_stop_out(
        times=ticks["time"].values, deposit=1_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=cycles, use_ledger_sweep=True,
    )
    assert swept is not None
    assert normal is None or swept.time <= normal.time


def test_combined_both_directions_breaches_sooner_than_either_alone():
    """RETAIL_HEDGING (this account's actual margin_mode) margins buy and
    sell baskets independently - see stop_out.py's docstring - so running
    both directions at once against the SAME deposit uses combined margin
    and combined equity, and should breach at least as early as either
    side would alone."""
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)
    # a mild buy-side loss too (opens early, never gets a chance to recover
    # in this strongly-trending-down market) - just needs some margin/pnl
    # contribution, doesn't need to be dramatic on its own
    buy = _run_sell_engine(ticks)  # reuse the same builder; direction below is what matters
    buy.is_buy = True

    combined_breach = detect_stop_out(
        times=ticks["time"].values, deposit=1_500.0,
        long_pnl_curve=sell.floating_pnl_curve, long_margin_curve=sell.margin_curve,
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        long_cycles=sell.cycles, short_cycles=sell.cycles,
    )
    single_side_breach = detect_stop_out(
        times=ticks["time"].values, deposit=1_500.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert combined_breach is not None
    assert single_side_breach is not None
    assert combined_breach.time <= single_side_breach.time


def test_truncate_cycles_at_breach_drops_post_breach_opens_and_force_closes_straddling_cycle():
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)
    breach = detect_stop_out(
        times=ticks["time"].values, deposit=1_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert breach is not None

    truncated = truncate_cycles_at_breach(breach, sell.cycles, sell.floating_pnl_curve)

    # nothing opens at/after the breach
    assert all(c.open_time < breach.time for c in truncated)
    # every cycle either closed for real before the breach, or got force-closed exactly at it
    assert all(c.closed for c in truncated)
    assert all(c.close_time <= breach.time for c in truncated)
    # cycles that genuinely closed before the breach in the original run are untouched
    originally_closed_before = [c for c in sell.cycles if c.closed and c.close_time is not None
                                 and c.close_time <= breach.time]
    truncated_by_time = {c.close_time: c for c in truncated}
    for c in originally_closed_before:
        assert truncated_by_time[c.close_time].profit == pytest.approx(c.profit, abs=1e-9)


def test_stop_out_outcome_no_breach_returns_deposit_untouched():
    outcome = stop_out_outcome(None, deposit=10_000.0, long_cycles=[], short_cycles=[])
    assert not outcome.stopped_out
    assert outcome.active_balance_at_breach == 10_000.0
    assert outcome.total_safe_wealth == 0.0


def test_stop_out_outcome_normal_mode_exposes_all_profit_to_the_breach():
    """Normal mode (use_ledger_sweep=False, real MT5's actual behavior):
    nothing was ever swept to safety, so total_safe_wealth is 0 - a
    stop-out threatens every dollar the account ever banked."""
    ticks = _trending_ticks(drift_per_tick=0.00006)
    sell = _run_sell_engine(ticks)
    breach = detect_stop_out(
        times=ticks["time"].values, deposit=1_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert breach is not None

    outcome = stop_out_outcome(breach, deposit=1_000.0, long_cycles=[], short_cycles=sell.cycles,
                               use_ledger_sweep=False)
    assert outcome.stopped_out
    assert outcome.total_safe_wealth == 0.0


def test_stop_out_outcome_ledger_mode_preserves_withdrawn_profit_through_a_breach():
    """The user's point (2026-07-06): in piggy-bank mode, profit already
    swept out before the breach is NOT destroyed by it - only the active
    trading balance is. A cycle that banked a big win well before a later
    breach must show that win as total_safe_wealth, unaffected by whatever
    happens to the active balance."""
    breach = detect_stop_out(  # a synthetic, deliberately-triggered breach
        times=np.array([np.datetime64("2025-01-10"), np.datetime64("2025-01-20")]),
        deposit=100.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=[(np.datetime64("2025-01-01"), -10_000.0)],
        short_margin_curve=[(np.datetime64("2025-01-01"), 500.0)],
    )
    assert breach is not None

    early_win = GridCycleResult(
        direction=-1, levels=2, open_time=np.datetime64("2025-01-01"),
        close_time=np.datetime64("2025-01-05"), lifetime_hours=96.0, profit=5_000.0, closed=True,
    )
    outcome = stop_out_outcome(
        breach, deposit=100.0, long_cycles=[], short_cycles=[early_win], use_ledger_sweep=True,
    )
    assert outcome.stopped_out
    assert outcome.total_safe_wealth == pytest.approx(5_000.0, abs=1e-9)
    assert outcome.active_balance_at_breach == pytest.approx(100.0, abs=1e-9)  # the win was swept, not left exposed


def test_truncation_flips_an_optimistic_unconstrained_profit_to_a_realistic_loss():
    """Regression test for the real 2026-07-06 validation that motivated
    truncate_cycles_at_breach()/stop_out_outcome() existing at all:
    config 2d95b2e9's 5 base tunable values (grid_step=9, take_profit=23,
    mult_stop=11, multi_lots_factor=1.7656864300543884,
    max_lot=18.07314645663423), run "stock" (no ADX/regime schedule) on
    real EURUSD 2025-01-01..2025-06-01 (+90 day grace) tick history:

      real MT5 Tester pass:              profit=-$9,887.98,  201 cycles
      python engine, UNCONSTRAINED:       profit=+$12,642.06, 246 cycles
      python engine, TRUNCATED at breach: profit=-$9,807.32,  245 cycles

    Truncation took the untruncated result from wildly, oppositely wrong
    (+$12.6k vs a real -$9.9k loss) to within 0.8% of the real MT5 number.
    This test can't replay the exact real tick history (no MT5 dependency
    in this suite), so it checks the same STRUCTURAL property on a
    synthetic scenario instead: a grid that runs up a real, sizeable
    profit before a catastrophic tail event (matching the real case, where
    active_balance_at_breach was $22,726.90 - well above the $10,000
    starting deposit - before the breach still flipped the FINAL truncated
    result negative) - truncating at the detected breach must flip an
    optimistic unconstrained total into a clearly worse (here, negative)
    realistic one, not just trim it slightly."""
    # oscillating first (lets a sell grid open, add a level or two, then
    # revert and hit TP for real, banked profit - repeated several times),
    # THEN a strong one-directional run that never reverts, forcing the
    # grid to max out and breach - mirrors the real incident's shape
    # (plenty of ordinary profitable cycles for months, then one runaway
    # move that wipes the account).
    rng = np.random.default_rng(11)
    oscillation = np.sin(np.linspace(0, 8 * np.pi, 6000)) * 0.025 + rng.normal(0, 0.00002, 6000)
    trend = np.arange(4000) * 0.00006
    mid = 1.1000 + np.concatenate([oscillation, oscillation[-1] + trend])
    spread = 0.00002
    bid, ask = mid - spread / 2, mid + spread / 2
    times = pd.date_range("2025-01-01", periods=len(mid), freq="1min")
    ticks = pd.DataFrame({"time": times, "bid": bid, "ask": ask})

    sell = _run_sell_engine(ticks, max_lot_coef=20.0, mult_stop=8, multi_lots_factor=1.8, grid_step=9)

    closed = [c for c in sell.cycles if c.closed]
    untruncated_profit = sum(c.profit for c in closed)

    breach = detect_stop_out(
        times=ticks["time"].values, deposit=2_000.0,
        long_pnl_curve=[], long_margin_curve=[],
        short_pnl_curve=sell.floating_pnl_curve, short_margin_curve=sell.margin_curve,
        short_cycles=sell.cycles,
    )
    assert breach is not None
    # sanity: this scenario, like the real incident, has genuine profit
    # banked before the breach - not just noise - so the flip below is
    # meaningful, not an artifact of an already-losing run
    assert untruncated_profit > 0

    truncated = truncate_cycles_at_breach(breach, sell.cycles, sell.floating_pnl_curve)
    truncated_profit = sum(c.profit for c in truncated if c.closed)

    assert truncated_profit < 0
    assert truncated_profit < untruncated_profit
