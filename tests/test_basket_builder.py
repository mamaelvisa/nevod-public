# -*- coding: utf-8 -*-
"""B1 (ROADMAP.md, rescoped 2026-07-12): basket_builder.py builds
run_portfolio() legs straight from SupervisorConfig objects (the catalog's
own config shape) instead of .set files. Two things get tested in
isolation (no engine needed): conversion_rule_for_currency()'s quoting
table and its "unknown currency raises" guard. The rest is an end-to-end
synthetic basket - MT5/tick_cache/symbol_spec/the regime-schedule builder
are all monkeypatched (no real cache/MT5 needed, same technique as
test_supervisor_worker_direction.py and test_addon_grids.py) - that proves
build_legs_from_configs() assembles engines run_portfolio() actually
accepts and runs correctly, including BOTH conversion-feed directions
(direct-quoted GBP, inverse-quoted JPY) end to end, not just the pure
currency-rule function."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

import python_bridge.precompute_backtest_overrides as pbo
import python_bridge.symbol_spec as symbol_spec
import python_bridge.tick_cache as tick_cache
from python_bridge.basket_builder import (
    build_legs_from_configs,
    conversion_rule_for_currency,
    leg_factory_from_configs,
)
from python_bridge.basket_seismo import basket_leave_one_out
from python_bridge.config import SupervisorConfig
from python_bridge.engine.portfolio import PortfolioLeg, run_portfolio
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.symbol_spec import SymbolSpec

CONTRACT = 100_000.0
# Wednesday midday - inside the default trade window AND clear of the FX
# daily [00:00, 00:05) trade break the engine now models (task #107,
# trade_closed_windows): the old midnight T0 landed the whole synthetic
# tape inside the break, correctly denying every open
T0 = pd.Timestamp("2025-01-01 12:00:00")


# --------------------------------------------------------------------------
# conversion_rule_for_currency - pure function, no engine
# --------------------------------------------------------------------------

def test_usd_profit_needs_no_conversion():
    assert conversion_rule_for_currency("USD") is None


@pytest.mark.parametrize("ccy", ["EUR", "GBP", "AUD", "NZD"])
def test_direct_quoted_currencies(ccy):
    assert conversion_rule_for_currency(ccy) == (f"{ccy}USD", False)


@pytest.mark.parametrize("ccy", ["JPY", "CAD", "CHF"])
def test_inverse_quoted_currencies(ccy):
    assert conversion_rule_for_currency(ccy) == (f"USD{ccy}", True)


def test_unknown_currency_raises():
    with pytest.raises(ValueError, match="no quoting rule"):
        conversion_rule_for_currency("ZAR")


# --------------------------------------------------------------------------
# build_legs_from_configs - synthetic end-to-end (all I/O monkeypatched)
# --------------------------------------------------------------------------

def _ticks(rows, t0=T0):
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


# One flat schedule row, well before T0, enabling trading on both sides with
# a huge grid_step (no accidental level-adds - only a straight TP close
# matters for this test) - mirrors test_supervisor_worker_direction.py's
# _FIXED_ROW technique for bypassing the real ADX/regime replay.
_FIXED_ROW = {
    "time": int(datetime(2024, 1, 1).timestamp()),
    "long": {"open_positions": True, "open_first_order": True, "grid_step": 500,
             "take_proffit": 20, "multi_lots_factor": 1.4, "mult_stop": 0, "max_lot": 0.0},
    "short": {"open_positions": True, "open_first_order": True, "grid_step": 500,
              "take_proffit": 20, "multi_lots_factor": 1.4, "mult_stop": 0, "max_lot": 0.0},
}

# EURUSD (USD profit, no conversion): +24.8 pips -> long TP crosses the
# 20-pip schedule threshold.
_EURUSD_ROWS = [(0, 1.1000, 1.10002), (30, 1.1000, 1.10002),
               (60, 1.1025, 1.10252), (90, 1.1025, 1.10252)]

# TESTGBP (a synthetic EURGBP-shaped symbol, GBP profit, DIRECT quote via
# GBPUSD): identical numbers to test_portfolio.py's own
# test_conversion_marks_profit_at_the_current_rate, reused here so the
# expected profit is a known-good cross-check.
_TESTGBP_ROWS = [(0, 0.8500, 0.85002), (30, 0.8500, 0.85002),
                 (60, 0.8525, 0.85252), (90, 0.8525, 0.85252)]
_GBPUSD_ROWS = [(-10, 1.2500, 1.25002), (40, 1.3000, 1.30002)]

# TESTJPY (a synthetic USDJPY-shaped symbol, JPY profit, INVERSE quote via
# USDJPY itself): identical numbers to test_portfolio.py's own
# test_conversion_inverse_feed.
_TESTJPY_ROWS = [(0, 150.000, 150.002), (60, 150.210, 150.212), (90, 150.210, 150.212)]
_USDJPY_ROWS = [(-10, 150.000, 150.002), (30, 152.000, 152.002)]

_TAPES = {
    "EURUSD": _ticks(_EURUSD_ROWS),
    "TESTGBP": _ticks(_TESTGBP_ROWS),
    "GBPUSD": _ticks(_GBPUSD_ROWS),
    "TESTJPY": _ticks(_TESTJPY_ROWS),
    "USDJPY": _ticks(_USDJPY_ROWS),
}
_PIP_SIZES = {"EURUSD": 0.0001, "TESTGBP": 0.0001, "TESTJPY": 0.01}
_SPECS = {
    "EURUSD": SymbolSpec(**symbol_spec._EURUSD_FALLBACK),
    "TESTGBP": SymbolSpec(
        symbol="TESTGBP", digits=5, point=0.00001, contract_size=CONTRACT,
        volume_min=0.01, volume_step=0.01, volume_max=500.0, stops_level=0, freeze_level=0,
        swap_mode=1, swap_long=-1.0, swap_short=1.0, swap_rollover3days=3,
        tick_value=1.0, tick_size=0.00001, currency_base="EUR", currency_profit="GBP",
        currency_margin="EUR", margin_hedged=0.0,
        # T82: a synthetic symbol has no broker to probe - it must STATE its
        # schedule. FX windows, not always-open: these fixtures pin behaviour
        # measured under the BrokerR FX sessions.
        sessions=symbol_spec.SESSIONS_ROBOFOREX_FX,
    ),
    "TESTJPY": SymbolSpec(
        symbol="TESTJPY", digits=3, point=0.001, contract_size=CONTRACT,
        volume_min=0.01, volume_step=0.01, volume_max=500.0, stops_level=0, freeze_level=0,
        swap_mode=1, swap_long=-1.0, swap_short=1.0, swap_rollover3days=3,
        tick_value=1.0, tick_size=0.001, currency_base="USD", currency_profit="JPY",
        currency_margin="USD", margin_hedged=0.0,
        # T82: a synthetic symbol has no broker to probe - it must STATE its
        # schedule. FX windows, not always-open: these fixtures pin behaviour
        # measured under the BrokerR FX sessions.
        sessions=symbol_spec.SESSIONS_ROBOFOREX_FX,
    ),
}


def _patch_io(monkeypatch):
    """Redirects every disk/MT5 touchpoint build_legs_from_configs uses to
    the synthetic fixtures above - no tick_cache/spec.json files, no MT5
    connection, anywhere in this test module."""
    monkeypatch.setattr(tick_cache, "load_or_fetch_mmap",
                        lambda sym, *a, **k: _TAPES[sym])
    monkeypatch.setattr(tick_cache, "load_or_fetch_rates",
                        lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(tick_cache, "load_pip_size",
                        lambda sym, *a, **k: _PIP_SIZES.get(sym, 0.0001))
    monkeypatch.setattr(symbol_spec, "load", lambda sym, *a, **k: _SPECS[sym])
    monkeypatch.setattr(pbo, "build_schedule_rows", lambda cfg, df, pip_size: [_FIXED_ROW])


def _configs(*symbols) -> dict[str, SupervisorConfig]:
    # vol_candle_max_size=0: disables the EA's oversized-candle pause gate
    # (SupervisorConfig's real default, 15 pips, would otherwise trip on
    # these tapes' deliberately large, fast moves) - same reasoning
    # test_portfolio.py's own engine fixtures disable it for.
    return {s: SupervisorConfig(symbol=s, vol_candle_max_size=0) for s in symbols}


def test_build_legs_shapes_and_wiring(monkeypatch):
    _patch_io(monkeypatch)
    configs = _configs("EURUSD", "TESTGBP", "TESTJPY")

    legs = build_legs_from_configs(configs, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                   leverage=500, grace_period_days=0)

    assert [leg.symbol for leg in legs] == ["EURUSD", "TESTGBP", "TESTJPY"]  # sorted by symbol
    by_symbol = {leg.symbol: leg for leg in legs}

    # USD-profit leg: no conversion feed
    assert by_symbol["EURUSD"].conversion is None
    # direct-quoted (GBP): GBPUSD, not inverted
    assert by_symbol["TESTGBP"].conversion.inverse is False
    assert list(by_symbol["TESTGBP"].conversion.ticks["bid"]) == list(_TAPES["GBPUSD"]["bid"])
    # inverse-quoted (JPY): USDJPY, inverted
    assert by_symbol["TESTJPY"].conversion.inverse is True

    for leg in legs:
        assert isinstance(leg.short_engine, TickGridEngine)
        assert isinstance(leg.long_engine, TickGridEngine)
        assert leg.short_engine.is_buy is False and leg.long_engine.is_buy is True
        # run_portfolio's own contract: delay 0/0, one shared GateTimers per
        # leg, never shared across legs
        for eng in (leg.short_engine, leg.long_engine):
            assert eng.delay_model.min_ms == 0 and eng.delay_model.max_ms == 0
            assert eng.account_leverage == 500
        assert leg.short_engine._gates is leg.long_engine._gates
        # account_guards wired in from cfg.account_guards() (disabled
        # thresholds by default, but a real AccountGuards instance, not None)
        assert leg.account_guards is not None

    gates_seen = {id(leg.short_engine._gates) for leg in legs}
    assert len(gates_seen) == len(legs)  # distinct per leg

    # run_portfolio() must accept these legs without _validate_legs raising
    run_portfolio(legs, deposit=10_000.0)


def test_conversion_profit_uses_the_conversion_pairs_live_verified_rate(monkeypatch):
    """The actual currency-conversion machinery, exercised through a real
    run_portfolio() call - both a DIRECT-quoted (GBP) and an INVERSE-quoted
    (JPY) leg alongside a plain USD leg, cross-checked against the exact
    numbers test_portfolio.py's own unit tests already proved correct for
    ConversionFeed in isolation (both legs here are BUY/long cycles: direct
    -> the conversion pair's ASK, inverse -> its BID - see
    test_portfolio.py::test_conversion_marks_profit_at_the_current_rate's
    docstring for the live MT5 order_calc_profit() verification, 2026-07-16)."""
    _patch_io(monkeypatch)
    configs = _configs("EURUSD", "TESTGBP", "TESTJPY")
    # enable_costs=False: isolates the conversion-rate math from swap/
    # commission (build_legs_from_configs defaults costs ON, unlike this
    # test's hand-computed expected values, which mirror test_portfolio.py's
    # own cost-free ConversionFeed unit tests exactly).
    legs = build_legs_from_configs(configs, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                   grace_period_days=0, enable_costs=False)
    results = run_portfolio(legs, deposit=10_000.0)

    by_symbol = dict(zip((leg.symbol for leg in legs), results))

    eurusd_long = [c for c in by_symbol["EURUSD"][1] if c.closed]
    assert len(eurusd_long) == 1
    assert eurusd_long[0].profit == pytest.approx((1.1025 - 1.10002) * CONTRACT * 0.01, abs=1e-9)

    gbp_long = [c for c in by_symbol["TESTGBP"][1] if c.closed]
    assert len(gbp_long) == 1
    # BUY position, direct feed -> GBPUSD's ASK (1.30002)
    assert gbp_long[0].profit == pytest.approx((0.8525 - 0.85002) * CONTRACT * 1.30002 * 0.01, abs=1e-9)

    jpy_long = [c for c in by_symbol["TESTJPY"][1] if c.closed]
    assert len(jpy_long) == 1
    # BUY position, inverse feed -> USDJPY's BID (152.000)
    assert jpy_long[0].profit == pytest.approx((150.210 - 150.002) * CONTRACT / 152.000 * 0.01, abs=1e-9)


def test_static_mode_never_touches_schedule_or_policy(monkeypatch):
    # task #62/#96 follow-up (2026-07-18): the regression guard against the
    # exact bug this session found - static_mode must be STRUCTURALLY
    # unable to reach policy.py's vol_ratio rescaling, not merely produce
    # numbers that happen to match. Monkeypatch both build_schedule_rows
    # AND policy.build_overrides to raise - if static_mode=True calls
    # EITHER, this test fails loudly instead of silently drifting again.
    import python_bridge.policy as policy

    def _boom(*a, **k):
        raise AssertionError("static_mode=True must never call this")

    monkeypatch.setattr(tick_cache, "load_or_fetch_mmap", lambda sym, *a, **k: _TAPES[sym])
    monkeypatch.setattr(tick_cache, "load_or_fetch_rates", lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(tick_cache, "load_pip_size", lambda sym, *a, **k: _PIP_SIZES.get(sym, 0.0001))
    monkeypatch.setattr(symbol_spec, "load", lambda sym, *a, **k: _SPECS[sym])
    monkeypatch.setattr(pbo, "build_schedule_rows", _boom)
    monkeypatch.setattr(policy, "build_overrides", _boom)

    cfg = SupervisorConfig(symbol="EURUSD", use_adx_gate=False, use_probe=False,
                           vol_candle_max_size=0)
    legs = build_legs_from_configs({"EURUSD": cfg}, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                   leverage=500, grace_period_days=0, static_mode=True)
    leg = legs[0]
    assert leg.short_engine.schedule is None
    assert leg.long_engine.schedule is None
    assert leg.long_engine.settings.grid_step == cfg.grid_step_base_pips_buy
    assert leg.long_engine.settings.take_proffit == cfg.take_proffit_base_pips_buy
    run_portfolio(legs, deposit=10_000.0)  # never touched build_overrides/build_schedule_rows


def test_static_mode_rejects_adx_gate_or_probe(monkeypatch):
    _patch_io(monkeypatch)
    cfg = SupervisorConfig(symbol="EURUSD", use_adx_gate=True, vol_candle_max_size=0)
    with pytest.raises(ValueError, match="static_mode=True requires"):
        build_legs_from_configs({"EURUSD": cfg}, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                grace_period_days=0, static_mode=True)


def test_symbol_key_mismatch_raises(monkeypatch):
    _patch_io(monkeypatch)
    configs = {"WRONG": SupervisorConfig(symbol="EURUSD")}
    with pytest.raises(ValueError, match="must agree"):
        build_legs_from_configs(configs, datetime(2025, 1, 1), datetime(2025, 1, 2))


def test_empty_configs_raises():
    with pytest.raises(ValueError, match="at least one"):
        build_legs_from_configs({}, datetime(2025, 1, 1), datetime(2025, 1, 2))


def test_leg_factory_matches_basket_seismo_signature(monkeypatch):
    """basket_seismo.py's own module docstring names this exact adapter as
    "B1... becomes one possible factory implementation" once it existed -
    verify leg_factory_from_configs() actually plugs into
    basket_leave_one_out() end to end on a real (synthetic) catalog-shaped
    basket, not just that its type signature matches."""
    _patch_io(monkeypatch)
    configs = _configs("EURUSD", "TESTGBP", "TESTJPY")
    factory = leg_factory_from_configs(configs, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                       grace_period_days=0)

    # exclude= must actually drop a leg
    subset = factory({"TESTJPY"})
    assert sorted(leg.symbol for leg in subset) == ["EURUSD", "TESTGBP"]
    # collect_float_curve is forced True regardless of caller kwargs -
    # basket_seismo's joint_hourly_curves() requires it
    assert subset[0].short_engine._collect_float_curve is True

    out = basket_leave_one_out(factory, deposit=10_000.0)
    assert out["symbols"] == ["EURUSD", "TESTGBP", "TESTJPY"]
    assert {r["symbol"] for r in out["removals"]} == {"EURUSD", "TESTGBP", "TESTJPY"}


def test_candle_filter_bars_use_the_configs_own_timeframe(monkeypatch):
    # task #105, 2026-07-19: build_legs_from_configs used a hardcoded
    # tf_minutes=1 for the first-order candle filter, silently filtering a
    # non-M1 OpenFirstOrderTF leg on M1 bars - the same wrong-timeframe
    # class as the VolCandleTF/EURCHF incident. The fixture tape spans 90s,
    # so M1 resampling yields 2 bars and M5 yields 1 - a clean discriminator.
    from python_bridge.addon_grids import candle_bars_from_ticks

    _patch_io(monkeypatch)
    cfg = SupervisorConfig(symbol="EURUSD", vol_candle_max_size=0,
                           candles_for_open_first_order=3,
                           candle_filter_tf_minutes=5)
    legs = build_legs_from_configs({"EURUSD": cfg}, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                   leverage=500, grace_period_days=0)
    bars = legs[0].short_engine.first_order_bars
    assert bars is not None
    expected_m5 = candle_bars_from_ticks(_TAPES["EURUSD"], 5)
    wrong_m1 = candle_bars_from_ticks(_TAPES["EURUSD"], 1)
    assert len(bars) == len(expected_m5)
    assert len(bars) != len(wrong_m1)
    assert list(bars["time"]) == list(expected_m5["time"])
