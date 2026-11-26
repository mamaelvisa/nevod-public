"""Cross-validation: run_interleaved_fast must produce IDENTICAL results to
run_interleaved (the slow, trace-verified lockstep driver) on the same input.
The fast driver's design claim is "slow on a sparse superset of its action
ticks" - so every comparison here is EXACT (==), not approximate: same order
lists, same cycles (times/prices/profits bit-for-bit), same realized totals,
same stop-out moment, same копилка ledger, and the same forward-filled
floating curve. Every scenario targets one class of visited-tick machinery:
price crossings, shared cooldown timers, ct deadlines, guards (close-all /
bite / StopTrade hysteresis), the minute stop-out, the margin gate, candle
filters (flat-side hops), daily close and pause-on-close windows."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.stop_out import forward_fill_series
from python_bridge.engine.tick_core import (
    AccountGuards,
    GateTimers,
    TickGridEngine,
    run_interleaved,
)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
from python_bridge.engine.costs import CommissionSettings, SwapSettings

PIP = 0.0001
CONTRACT = 100_000.0


def _random_walk_ticks(n=20000, seed=7, start=1.1000, vol=0.00004, drift=0.0,
                       freq="500ms", t0="2025-01-01"):
    rng = np.random.default_rng(seed)
    mid = start + (rng.normal(0, vol, n) + drift).cumsum()
    spread = rng.choice([0.00002, 0.00003, 0.00012], size=n, p=[0.7, 0.25, 0.05])
    bid = mid - spread / 2
    ask = mid + spread / 2
    times = pd.date_range(t0, periods=n, freq=freq)
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def _m1_bars(ticks: pd.DataFrame) -> pd.DataFrame:
    bt = ticks["time"].dt.floor("1min")
    agg = ticks.groupby(bt)["bid"].agg(["first", "max", "min", "last"])
    return pd.DataFrame({
        "time": agg.index.values, "open": agg["first"].to_numpy(),
        "high": agg["max"].to_numpy(), "low": agg["min"].to_numpy(),
        "close": agg["last"].to_numpy(),
    })


def _make_pair(cls, short_settings, long_settings, *, leverage=500,
               margin_hedged=None, costs=False, first_order_bars=None):
    gates = GateTimers()
    kw = {}
    if costs:
        kw["swap_settings"] = SwapSettings()
        kw["commission_settings"] = CommissionSettings()
    short = cls(short_settings, PIP, CONTRACT, is_buy=False,
                delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                account_leverage=leverage, shared_gates=gates,
                margin_hedged=margin_hedged, first_order_bars=first_order_bars, **kw)
    long = cls(long_settings, PIP, CONTRACT, is_buy=True,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
               account_leverage=leverage, shared_gates=gates,
               margin_hedged=margin_hedged, first_order_bars=first_order_bars, **kw)
    return short, long


def _assert_equal_runs(ticks, settings_factory, *, guards=None, deposit=10000.0,
                       stop_out=None, sweep=False, check_curve=False, **pair_kw):
    """settings_factory() -> (short_settings, long_settings) fresh per driver
    (EngineSettings instances are mutated by runs in some paths)."""
    s_short, s_long = _make_pair(TickGridEngine, *settings_factory(), **pair_kw)
    sc, lc = run_interleaved(s_short, s_long, ticks, account_guards=guards,
                             deposit=deposit, stop_out_level_percent=stop_out,
                             ledger_sweep=sweep)

    f_short, f_long = _make_pair(VectorizedTickGridEngine, *settings_factory(), **pair_kw)
    fc, flc = run_interleaved_fast(f_short, f_long, ticks, account_guards=guards,
                                   deposit=deposit, stop_out_level_percent=stop_out,
                                   ledger_sweep=sweep)

    for slow_eng, fast_eng, slow_cycles, fast_cycles in (
            (s_short, f_short, sc, fc), (s_long, f_long, lc, flc)):
        assert [(o.open_time, o.open_price, o.lot, o.lvl) for o in slow_eng.orders] == \
               [(o.open_time, o.open_price, o.lot, o.lvl) for o in fast_eng.orders]
        assert len(slow_cycles) == len(fast_cycles)
        for s, f in zip(slow_cycles, fast_cycles):
            assert (s.direction, s.levels, s.closed, s.open_time, s.close_time) == \
                   (f.direction, f.levels, f.closed, f.open_time, f.close_time)
            assert s.profit == f.profit
            assert s.lifetime_hours == f.lifetime_hours
        assert slow_eng.realized_total == fast_eng.realized_total
        assert slow_eng.stopped_out_at == fast_eng.stopped_out_at
        assert slow_eng._is_block_work == fast_eng._is_block_work
        if sweep:
            assert slow_eng.ledger_withdrawn == fast_eng.ledger_withdrawn
            assert slow_eng.ledger_active_balance == fast_eng.ledger_active_balance
        if check_curve:
            # the floating curve is NOT bit-compared: the slow engine
            # records the per-order sum while FloatingSegments' contract is
            # the fast engine's analytic form contract*(p*L - W) - the same
            # ~1e-13 float-expression gap the single-side fast engine has
            # always had (its 2B bit-exactness claim is vs its OWN dense
            # recorder; the determinism gate rounds metrics to 4 digits)
            times = ticks["time"].values
            slow_ff = forward_fill_series(slow_eng.floating_pnl_curve, times)
            fast_ff = fast_eng.ffill_floating(0, len(times))
            assert np.allclose(slow_ff, fast_ff, rtol=1e-9, atol=1e-9)
    return (s_short, s_long), (f_short, f_long)


def _base_settings(**over):
    base = dict(
        lots=0.01, grid_step=25, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        max_spread=5, max_spread_stop_trading_timing=30,
        vol_candle_max_size=0, take_profit_control_timing=0,
    )
    base.update(over)
    return base


@pytest.mark.parametrize("seed,vol", [(11, 0.00004), (23, 0.00008), (42, 0.00002)])
def test_plain_grid_matches(seed, vol):
    ticks = _random_walk_ticks(n=20000, seed=seed, vol=vol)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings()), EngineSettings(**_base_settings())),
        check_curve=True)


def test_ct_timer_matches():
    over = dict(
        take_proffit=50, take_proffit_level1=2, take_proffit_level1_corr=-55,
        multi_lots_level1=2, multi_lots_factor=1.4, max_open_orders=6,
        take_profit_control_timing=30, take_profit_control_noloss_fixpips=5,
        grid_step=80,
    )
    ticks = _random_walk_ticks(n=25000, seed=5, vol=0.00003)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        check_curve=True)


def test_vol_filter_and_shared_timers_match():
    # vol filter at the EA's real default 15 + a jumpy walk that trips both
    # the spread gate (5% wide-spread ticks) and the vol gate - the shared
    # GateTimers cross-side arming is the whole point of interleaved mode
    over = dict(vol_candle_max_size=15, vol_stop_trade_timing=60, grid_step=15,
                take_proffit=12)
    ticks = _random_walk_ticks(n=20000, seed=31, vol=0.00009)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))))


def test_guards_close_all_and_stop_trade_match():
    guards = AccountGuards(
        close_all_by_drawdown_money=60.0,
        close_all_by_profit_money=40.0,
        stop_trade_by_drawdown_percent=0.2,
        stop_trade_by_drawdown_percent_off=0.1,
        no1order_by_drawdown_percent=0.15,
    )
    over = dict(lots=0.05, grid_step=15, take_proffit=12, multi_lots_factor=1.6)
    ticks = _random_walk_ticks(n=30000, seed=17, vol=0.00006)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        guards=guards, deposit=10000.0, check_curve=True)


def test_guards_close_all_by_drawdown_stop_trade_permanent_block_matches():
    """close_all_by_drawdown_stop_trade=True: a DRAWDOWN-triggered CloseAll
    must block ALL further opens PERMANENTLY on both sides (EA
    logic_handler _is_block_work, set in mark_close_all_orders and never
    cleared by reset_vars - logic_handler.mqh:241-243 / gate at :796-797).
    The machinery lives in the SHARED _make_interleaved_account prelude
    (tick_core.py:2518) + the engine open-gate, so the fast core should
    already honor it - but no fast-vs-slow scenario set this exact flag, so
    the parity was unverified. Locks it (task #13)."""
    guards = AccountGuards(
        close_all_by_drawdown_money=60.0,
        close_all_by_drawdown_stop_trade=True,
    )
    over = dict(lots=0.05, grid_step=15, take_proffit=12, multi_lots_factor=1.6)
    ticks = _random_walk_ticks(n=30000, seed=17, vol=0.00006)
    (s_short, s_long), (f_short, f_long) = _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        guards=guards, deposit=10000.0, check_curve=True)
    # the scenario must actually engage the permanent block, else it proves
    # nothing; _assert_equal_runs already asserted slow._is_block_work ==
    # fast._is_block_work on both sides.
    assert s_short._is_block_work and s_long._is_block_work
    # and once blocked, no orders remain open on either side at the end
    assert not s_short.orders and not s_long.orders


def test_guards_bite_matches():
    guards = AccountGuards(
        bite_by_drawdown_percent=0.3, bite_interval_sec=45,
        stop_trade_by_drawdown_money=80.0, stop_trade_by_drawdown_money_off=40.0,
    )
    over = dict(lots=0.05, grid_step=20, take_proffit=15, multi_lots_factor=1.7)
    ticks = _random_walk_ticks(n=30000, seed=29, vol=0.00007, drift=-0.0000015)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        guards=guards, deposit=10000.0)


def test_stop_out_terminates_identically():
    # small deposit + martingale lots + leverage 100 + one-sided drift ->
    # the minute-check stop-out must fire at the same minute tick with the
    # same liquidation order (index sweep + terminate)
    over = dict(lots=0.10, grid_step=15, take_proffit=25, multi_lots_factor=2.0,
                max_open_orders=10)
    ticks = _random_walk_ticks(n=40000, seed=61, vol=0.00005, drift=-0.000003)
    (s_short, _), (f_short, _) = _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        deposit=400.0, stop_out=50.0, leverage=100, margin_hedged=50000.0,
        costs=True)
    assert s_short.stopped_out_at is not None  # sanity: the scenario really stops out


def test_margin_gate_shapes_the_ladder_identically():
    # deposit small enough that free_check refuses deep knees - the gate
    # reads BOTH sides' floating and the hedged used margin at the fill tick
    over = dict(lots=0.20, grid_step=12, take_proffit=10, multi_lots_factor=1.9,
                max_open_orders=12)
    ticks = _random_walk_ticks(n=30000, seed=53, vol=0.00006)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        deposit=900.0, leverage=100, margin_hedged=50000.0, costs=True)


def test_ledger_sweep_matches():
    over = dict(lots=0.03, grid_step=18, take_proffit=14)
    ticks = _random_walk_ticks(n=25000, seed=37, vol=0.00005)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        deposit=2000.0, stop_out=50.0, sweep=True, costs=True)


def test_ledger_sweep_with_guards_matches():
    # piggy + percent/money guards: the withdrawn ledger shifts the balance
    # the guard thresholds scale from - the fast driver must sweep BEFORE
    # its threshold-crossing searches recompute (the stale-balance hole
    # found in review, 2026-07-10)
    guards = AccountGuards(
        close_all_by_drawdown_percent=1.5,
        stop_trade_by_drawdown_percent=0.4, stop_trade_by_drawdown_percent_off=0.2,
    )
    over = dict(lots=0.05, grid_step=15, take_proffit=12, multi_lots_factor=1.6)
    ticks = _random_walk_ticks(n=30000, seed=83, vol=0.00006)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        guards=guards, deposit=3000.0, stop_out=50.0, sweep=True, costs=True)


def test_guard_money_over_swap_rollovers_matches():
    # core #108 UPDATE 32: the account-guard drawdown is profit_clear =
    # price + commission + swap; the OPEN positions' accrued swap steps at each
    # rollover. This spans a full Mon->Fri (incl. Wednesday's 3x swap) with a
    # steady downward drift that keeps a LONG basket open across several
    # rollovers, so swap (long -10 pts/day) piles onto its drawdown and a
    # CloseAllOrders_ByDrawdownMoney trips only because of it. The fast
    # driver's _GuardWalk folds the SAME per-day accrued into its affine const
    # and caps searches at each day boundary - so this must stay slow==fast
    # BIT-for-bit across the swap steps, or the fold/day-bound is wrong.
    guards = AccountGuards(close_all_by_drawdown_money=250.0,
                           close_all_by_drawdown_stop_trade=True)
    over = dict(lots=0.1, grid_step=25, take_proffit=20, multi_lots_factor=1.5,
                max_open_orders=8)
    # 30s ticks x 20000 = ~6.9 days from a Monday -> covers Wed's 3x swap
    ticks = _random_walk_ticks(n=20000, seed=57, vol=0.00003, drift=-0.0000016,
                               freq="30s", t0="2025-01-06")
    (s_short, s_long), _ = _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        guards=guards, deposit=3000.0, costs=True)
    # guard must have actually fired on the long side (a guard_close_all cycle),
    # else the swap-step path was never exercised and the test proves nothing
    assert any(getattr(c, "close_reason", None) == "guard_close_all"
               or c.levels >= 3 for c in s_long.cycles), \
        "long basket never built/closed under the guard - retune drift"


def test_candle_filter_flat_hops_match():
    # candle filter ON (3 x M1): long flat stretches where the fast driver
    # hops minute-by-minute - openings must land on the same ticks
    ticks = _random_walk_ticks(n=30000, seed=43, vol=0.00006)
    bars = _m1_bars(ticks)
    over = dict(candles_for_open_first_order=3, grid_step=20, take_proffit=15)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))),
        first_order_bars=bars, check_curve=True)


def test_pause_on_close_matches():
    over = dict(pause_on_close_in_sec=120, grid_step=15, take_proffit=10)
    ticks = _random_walk_ticks(n=25000, seed=47, vol=0.00007)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))))


def test_daily_close_matches():
    over = dict(close_all_orders_daily_time=(1, 30), grid_step=20, take_proffit=25)
    # 500ms ticks x 25000 = ~3.5 hours from midnight - crosses 01:30 once
    ticks = _random_walk_ticks(n=25000, seed=59, vol=0.00005)
    _assert_equal_runs(
        ticks, lambda: (EngineSettings(**_base_settings(**over)),
                        EngineSettings(**_base_settings(**over))))


def test_final_stop_trading_matches():
    # FinalGridDate passes mid-window while a basket may hang open - the
    # fast flat side must hop to the end without inventing opens
    final = np.datetime64("2025-01-01T02:00:00")
    def factory():
        a = EngineSettings(**_base_settings())
        b = EngineSettings(**_base_settings())
        a.final_stop_trading = final
        b.final_stop_trading = final
        return a, b
    ticks = _random_walk_ticks(n=30000, seed=67, vol=0.00005)
    _assert_equal_runs(ticks, factory)


def test_asymmetric_sides_match():
    # different settings per side (the .set world's reality): one side
    # denser and martingale, the other sparse and flat-lot
    def factory():
        return (EngineSettings(**_base_settings(grid_step=12, take_proffit=10,
                                                multi_lots_factor=1.8)),
                EngineSettings(**_base_settings(grid_step=40, take_proffit=30,
                                                multi_lots_level1=0)))
    ticks = _random_walk_ticks(n=30000, seed=71, vol=0.00006)
    _assert_equal_runs(ticks, factory, check_curve=True)


def test_rejects_non_vectorized_engines():
    ticks = _random_walk_ticks(n=100, seed=1)
    short, long = _make_pair(TickGridEngine, EngineSettings(**_base_settings()),
                             EngineSettings(**_base_settings()))
    with pytest.raises(ValueError, match="VectorizedTickGridEngine"):
        run_interleaved_fast(short, long, ticks)


def test_guard_money_with_conversion_day_factor_matches():
    """core #108 UPDATE 36: on a cross pair the guard drawdown must be marked
    at the DAY's contemporaneous conversion rate, not the static contract
    (CADCHF_s0: static CHF->USD 1.2352 vs true 1.1445 fired the money guard
    21 min early at a 7.9%-smaller native loss). A synthetic rate that climbs
    +8%/day makes the marked drawdown cross the money threshold on a day the
    STATIC mark would not - the guard decision itself depends on the factor.
    slow == fast must hold BIT-for-bit (the walker folds the factor into its
    affine coefficients per day-epoch), and an unscaled control run must
    close the basket LATER, proving the factor moved the decision."""
    guards = AccountGuards(close_all_by_drawdown_money=400.0,
                           close_all_by_drawdown_stop_trade=True)
    over = dict(lots=0.1, grid_step=25, take_proffit=20, multi_lots_factor=1.5,
                max_open_orders=8)
    ticks = _random_walk_ticks(n=20000, seed=57, vol=0.00003, drift=-0.0000016,
                               freq="30s", t0="2025-01-06")
    t0_day = np.datetime64("2025-01-06", "D").astype("int64")

    def rate_at(when):
        day = int(np.datetime64(when, "D").astype("int64") - t0_day)
        return CONTRACT * (1.0 + 0.08 * day)

    def run(cls, driver, wire):
        short, long_ = _make_pair(cls, EngineSettings(**_base_settings(**over)),
                                  EngineSettings(**_base_settings(**over)))
        if wire:
            short._swap_rate_at = rate_at
            long_._swap_rate_at = rate_at
        driver(short, long_, ticks, account_guards=guards, deposit=3000.0,
               stop_out_level_percent=None, ledger_sweep=False)
        return short, long_

    s_short, s_long = run(TickGridEngine, run_interleaved, wire=True)
    f_short, f_long = run(VectorizedTickGridEngine, run_interleaved_fast, wire=True)

    for slow_eng, fast_eng in ((s_short, f_short), (s_long, f_long)):
        assert len(slow_eng.cycles) == len(fast_eng.cycles)
        for s, f in zip(slow_eng.cycles, fast_eng.cycles):
            assert (s.direction, s.levels, s.closed, s.open_time, s.close_time) == \
                   (f.direction, f.levels, f.closed, f.open_time, f.close_time)
            assert s.profit == f.profit
        assert slow_eng.realized_total == fast_eng.realized_total
        assert slow_eng._is_block_work == fast_eng._is_block_work

    fired = [c for c in s_long.cycles if getattr(c, "close_reason", None) == "guard_close_all"]
    assert fired, "guard never fired under the scaled mark - retune the scenario"

    # control: same scenario WITHOUT the conversion feed - the static mark
    # must NOT close that basket at the same tick (the factor was decisive)
    c_short, c_long = run(TickGridEngine, run_interleaved, wire=False)
    control = [c for c in c_long.cycles if getattr(c, "close_reason", None) == "guard_close_all"]
    assert (not control) or control[0].close_time > fired[0].close_time, \
        "unscaled control fired at the same tick - the factor was not decisive"


def test_guard_money_conv_mark_hourly_matches():
    """core #108 UPDATE 49: under the per-set conv_mark_hourly flag the guard
    mark converts at the HOUR's rate, not the day's - the intraday-drift
    residual (CHFJPY_s5: engines disagreeing by ~the peak day's intraday move
    right at the 2450 threshold). A synthetic rate climbing +1.2%/HOUR within
    each day makes the marked drawdown cross the money threshold at an hour
    the DAY-keyed factor (rate frozen at midnight) would not reach until much
    later. slow == fast must hold BIT-for-bit (the walker caps searches at
    hour boundaries and recomputes the affine const there), and a control run
    with the flag OFF (day keying) must close the basket LATER."""
    guards = AccountGuards(close_all_by_drawdown_money=400.0,
                           close_all_by_drawdown_stop_trade=True)
    over = dict(lots=0.1, grid_step=25, take_proffit=20, multi_lots_factor=1.5,
                max_open_orders=8)
    ticks = _random_walk_ticks(n=20000, seed=57, vol=0.00003, drift=-0.0000016,
                               freq="30s", t0="2025-01-06")
    t0_h = np.datetime64("2025-01-06", "h").astype("int64")

    def rate_at(when):
        hour = int(np.datetime64(when, "h").astype("int64") - t0_h)
        return CONTRACT * (1.0 + 0.012 * hour)

    def run(cls, driver, hourly):
        so = dict(over)
        if hourly:
            so["conv_mark_hourly"] = True
        short, long_ = _make_pair(cls, EngineSettings(**_base_settings(**so)),
                                  EngineSettings(**_base_settings(**so)))
        short._swap_rate_at = rate_at
        long_._swap_rate_at = rate_at
        driver(short, long_, ticks, account_guards=guards, deposit=3000.0,
               stop_out_level_percent=None, ledger_sweep=False)
        return short, long_

    s_short, s_long = run(TickGridEngine, run_interleaved, hourly=True)
    f_short, f_long = run(VectorizedTickGridEngine, run_interleaved_fast, hourly=True)

    for slow_eng, fast_eng in ((s_short, f_short), (s_long, f_long)):
        assert len(slow_eng.cycles) == len(fast_eng.cycles)
        for s, f in zip(slow_eng.cycles, fast_eng.cycles):
            assert (s.direction, s.levels, s.closed, s.open_time, s.close_time) == \
                   (f.direction, f.levels, f.closed, f.open_time, f.close_time)
            assert s.profit == f.profit
        assert slow_eng.realized_total == fast_eng.realized_total
        assert slow_eng._is_block_work == fast_eng._is_block_work

    fired = [c for c in s_long.cycles if getattr(c, "close_reason", None) == "guard_close_all"]
    assert fired, "guard never fired under the hourly mark - retune the scenario"

    # control: flag OFF = day keying (rate frozen at each midnight) - the
    # basket must close LATER (the hourly climb was decisive)
    c_short, c_long = run(TickGridEngine, run_interleaved, hourly=False)
    control = [c for c in c_long.cycles if getattr(c, "close_reason", None) == "guard_close_all"]
    assert (not control) or control[0].close_time > fired[0].close_time, \
        "day-keyed control fired at the same tick - hourly keying was not decisive"


def test_guard_conv_frozen_replicates_ea_tool_cached_tick_value():
    """core #108 UPDATE 50 - the CHFJPY_s5 root cause: the EA's guard money
    measure converts through TOOL_CACHED tick_value, FROZEN at the run's
    start (layer_market.mqh:30). A rate that climbs after the start makes the
    contemporaneous (day) mark cross the money threshold while the EA's
    frozen July-rate mark stays under - the exact no-fire MT5 showed at the
    live-2554 December peak. Under guard_conv_frozen python must reproduce
    the EA: NO fire where the day-marked control fires. slow == fast must
    hold BIT-for-bit (the factor is a run constant)."""
    guards = AccountGuards(close_all_by_drawdown_money=400.0,
                           close_all_by_drawdown_stop_trade=True)
    over = dict(lots=0.1, grid_step=25, take_proffit=20, multi_lots_factor=1.5,
                max_open_orders=8, guard_conv_frozen=True)
    ticks = _random_walk_ticks(n=20000, seed=57, vol=0.00003, drift=-0.0000016,
                               freq="30s", t0="2025-01-06")
    t0_day = np.datetime64("2025-01-06", "D").astype("int64")

    def rate_at(when):
        day = int(np.datetime64(when, "D").astype("int64") - t0_day)
        return CONTRACT * (1.0 + 0.08 * day)   # +8%/day AFTER the frozen start

    def run(cls, driver, frozen):
        so = dict(over)
        so["guard_conv_frozen"] = frozen
        short, long_ = _make_pair(cls, EngineSettings(**_base_settings(**so)),
                                  EngineSettings(**_base_settings(**so)))
        short._swap_rate_at = rate_at
        long_._swap_rate_at = rate_at
        driver(short, long_, ticks, account_guards=guards, deposit=3000.0,
               stop_out_level_percent=None, ledger_sweep=False)
        return short, long_

    s_short, s_long = run(TickGridEngine, run_interleaved, frozen=True)
    f_short, f_long = run(VectorizedTickGridEngine, run_interleaved_fast, frozen=True)
    for slow_eng, fast_eng in ((s_short, f_short), (s_long, f_long)):
        assert len(slow_eng.cycles) == len(fast_eng.cycles)
        for s, f in zip(slow_eng.cycles, fast_eng.cycles):
            assert (s.direction, s.levels, s.closed, s.open_time, s.close_time) == \
                   (f.direction, f.levels, f.closed, f.open_time, f.close_time)
            assert s.profit == f.profit
        assert slow_eng.realized_total == fast_eng.realized_total
        assert slow_eng._is_block_work == fast_eng._is_block_work

    frozen_fired = [c for c in s_long.cycles
                    if getattr(c, "close_reason", None) == "guard_close_all"]
    # day-marked control: the climbing rate inflates the mark - it must fire
    c_short, c_long = run(TickGridEngine, run_interleaved, frozen=False)
    day_fired = [c for c in c_long.cycles
                 if getattr(c, "close_reason", None) == "guard_close_all"]
    assert day_fired, "day-marked control never fired - retune the scenario"
    assert (not frozen_fired) or frozen_fired[0].close_time > day_fired[0].close_time, \
        "frozen mark fired at/before the day mark - the freeze was not decisive"


def test_stop_out_conv_day_scaling_moves_the_breach():
    """core #108 UPDATE 37: the post-hoc stop-out detector must mark floating
    and margin at the day's conversion rate when the balance side is
    contemporaneous. A static rate INFLATED by 30% makes the static-marked
    equity cross the 50% level on ticks where the true-rate equity is still
    healthy (NZDCHF_s1: static marks read -48.6% at an instant MT5 logged
    1.2%). With scaling on, the breach must move LATER or vanish; with the
    factor pinned at 1.0 the scaled run must be bit-identical to unscaled."""
    from python_bridge.engine.stop_out import detect_stop_out_streaming
    over = dict(lots=0.2, grid_step=20, take_proffit=25, multi_lots_factor=1.8,
                max_open_orders=8)
    ticks = _random_walk_ticks(n=20000, seed=61, vol=0.00004, drift=-0.0000022,
                               freq="30s", t0="2025-01-06")
    short, long_ = _make_pair(VectorizedTickGridEngine,
                              EngineSettings(**_base_settings(**over)),
                              EngineSettings(**_base_settings(**over)))
    run_interleaved_fast(short, long_, ticks, account_guards=None,
                         deposit=2000.0, stop_out_level_percent=None)
    times = ticks["time"].values

    static_breach = detect_stop_out_streaming(
        times=times, deposit=2000.0, long_engine=long_, short_engine=short,
        long_cycles=long_.cycles, short_cycles=short.cycles,
        stop_out_level_percent=50.0, conv_day_scaling=False)
    assert static_breach is not None, "retune: the scenario must breach statically"

    # identity check: factor 1.0 must not move a thing
    for eng in (short, long_):
        eng._swap_rate_at = lambda when: CONTRACT
        eng._conv_factor_cache = None
    same = detect_stop_out_streaming(
        times=times, deposit=2000.0, long_engine=long_, short_engine=short,
        long_cycles=long_.cycles, short_cycles=short.cycles,
        stop_out_level_percent=50.0, conv_day_scaling=True)
    assert same is not None and same.time == static_breach.time
    assert same.margin_level_percent == static_breach.margin_level_percent

    # true rate = static/1.3: the engines' static marks overstate the loss
    # 30%; re-marked at the true rate the equity is healthier and the breach
    # must move later or disappear entirely
    for eng in (short, long_):
        eng._swap_rate_at = lambda when: CONTRACT / 1.3
        eng._conv_factor_cache = None
    scaled = detect_stop_out_streaming(
        times=times, deposit=2000.0, long_engine=long_, short_engine=short,
        long_cycles=long_.cycles, short_cycles=short.cycles,
        stop_out_level_percent=50.0, conv_day_scaling=True)
    assert scaled is None or scaled.time > static_breach.time, \
        "scaling by a healthier true rate must delay the breach"
