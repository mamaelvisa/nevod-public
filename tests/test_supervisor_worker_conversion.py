# -*- coding: utf-8 -*-
"""Cross-currency contract_size/swap_rate_at wiring (task #106, 2026-07-18) -
the regression guard for the staleness bug found in the flea-catching
campaign's USDCAD thread: run_one_trial() used to price EVERY cycle of a
cross-currency symbol (profit currency != USD, e.g. USDCAD/GBPJPY/AUDNZD) at
SymbolSpec.usd_per_unit_per_lot - a tick_value/tick_size snapshot taken
WHENEVER the spec cache was last fetched, unrelated to the backtest window
(confirmed years-stale in practice). See engine/costs.py's
cross_currency_contract_rate_at() docstring for the fix and CORE_LOG.md for
the full real-MT5 evidence.

This test verifies the WIRING, not the engine's trading behavior (already
covered by test_costs.py's own unit tests for cross_currency_contract_rate_at
and by test_portfolio.py's already-passing conversion tests for the twin
mechanism in run_portfolio()): a cross-currency symbol's engine must receive
a contract_size derived from the CONVERSION PAIR'S OWN historical ticks (not
spec.usd_per_unit_per_lot), and a non-None _swap_rate_at callback - while a
USD-profit symbol (EURUSD) stays byte-identical to before this fix (no
conversion fetch, no swap_rate_at)."""

from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

from python_bridge.engine.orders import GridCycleResult
from python_bridge.loadtest.supervisor_worker import run_one_trial
from python_bridge.symbol_spec import SESSIONS_ROBOFOREX_FX, SymbolSpec

# A USDCAD-like spec: profit currency CAD (inverse-quoted -> conversion pair
# is USDCAD itself, per basket_builder._INVERSE_QUOTED), contract 100000 USD/
# lot. tick_value/tick_size chosen so usd_per_unit_per_lot (the STALE
# fetch-time snapshot this fix replaces) is deliberately far from the
# window's own conversion rate below (1.3500-ish) - if the fix regressed to
# the old snapshot, the assertions below would catch it.
_USDCAD_SPEC = SymbolSpec(
    symbol="USDCAD", digits=5, point=0.00001, contract_size=100000.0,
    volume_min=0.01, volume_step=0.01, volume_max=500.0,
    stops_level=0, freeze_level=0,
    swap_mode=1, swap_long=-5.0, swap_short=1.0, swap_rollover3days=3,
    tick_value=7.4, tick_size=0.0001,  # usd_per_unit_per_lot = 74000.0 (stale)
    currency_base="USD", currency_profit="CAD", currency_margin="USD",
    # T82: a synthetic spec must STATE its schedule - the engine no longer
    # guesses one. FX windows, matching what this fixture always behaved as.
    sessions=SESSIONS_ROBOFOREX_FX,
    fetched_at="2026-07-10T00:00:00+00:00",
)

_CONV_RATE = 1.3500  # the window's OWN USDCAD rate - far from 74000/100000=0.74


def _fake_cycle(direction: int) -> GridCycleResult:
    return GridCycleResult(direction=direction, levels=1, open_time=pd.Timestamp("2025-01-01"),
                            close_time=pd.Timestamp("2025-01-02"), lifetime_hours=24.0,
                            profit=5.0, closed=True)


_captured_engines = []


def _capturing_engine_run(self, ticks, resume=False):
    _captured_engines.append(self)
    return [_fake_cycle(1 if self.is_buy else -1)]


def _load_or_fetch_mmap(symbol, date_from, date_to, **kwargs):
    if symbol == "USDCAD":
        return pd.DataFrame({
            "time": pd.date_range("2025-01-01", periods=5, freq="1D"),
            "bid": [_CONV_RATE] * 5,
            "ask": [_CONV_RATE + 0.0002] * 5,
        })
    return pd.DataFrame({"time": pd.date_range("2025-01-01", periods=10, freq="1h"),
                          "bid": [1.1] * 10, "ask": [1.1002] * 10})


def _run(symbol, spec, static_mode=True):
    _captured_engines.clear()
    cfg = {
        "grid_step_base_pips_buy": 15, "grid_step_base_pips_sell": 15,
        "take_proffit_base_pips_buy": 12, "take_proffit_base_pips_sell": 12,
        "multi_lots_factor_base_buy": 1.4, "multi_lots_factor_base_sell": 1.4,
        "mult_stop_base_buy": 4, "mult_stop_base_sell": 4,
        "max_lot_base_buy": 5.0, "max_lot_base_sell": 5.0,
        "use_adx_gate": False, "use_probe": False,
    }
    with patch("python_bridge.mt5_feed.connect"), \
         patch("python_bridge.mt5_feed.shutdown"), \
         patch("python_bridge.mt5_feed.symbol_pip_size", return_value=0.0001), \
         patch("python_bridge.tick_cache.load_or_fetch_mmap", side_effect=_load_or_fetch_mmap), \
         patch("python_bridge.tick_cache.load_or_fetch_rates", return_value=pd.DataFrame()), \
         patch("python_bridge.tick_cache.save_pip_size"), \
         patch("python_bridge.tick_cache.assert_data_verified", return_value=[]), \
         patch("python_bridge.tick_cache.window_checksum", return_value=None), \
         patch("python_bridge.symbol_spec.load", return_value=spec), \
         patch("python_bridge.engine.tick_core_fast.VectorizedTickGridEngine.run",
               new=_capturing_engine_run):
        return run_one_trial(cfg, symbol, datetime(2025, 1, 1), datetime(2025, 1, 2),
                              grace_period_days=0, static_mode=static_mode)


def test_cross_currency_symbol_prices_contract_size_from_conversion_ticks_not_stale_spec():
    _run("USDCAD", _USDCAD_SPEC)
    assert len(_captured_engines) == 2
    stale_snapshot = _USDCAD_SPEC.usd_per_unit_per_lot  # 74000.0 - the pre-fix value
    for eng in _captured_engines:
        # BUY (is_buy) picks the inverse feed's BID, SELL picks its ASK
        # (cross_currency_contract_rate_at's documented rule) - either way
        # the result must come from the window's OWN ~1.35 rate, not the
        # spec's stale 0.74-scale snapshot.
        assert eng.contract_size != pytest.approx(stale_snapshot)
        assert eng.contract_size == pytest.approx(
            (1.0 / (_CONV_RATE if eng.is_buy else _CONV_RATE + 0.0002)) * 100000.0
        )
        assert eng._swap_rate_at is not None


def test_usd_profit_symbol_is_unaffected_by_this_fix():
    from python_bridge.symbol_spec import _EURUSD_FALLBACK
    eurusd_spec = SymbolSpec(**_EURUSD_FALLBACK)
    _run("EURUSD", eurusd_spec)
    assert len(_captured_engines) == 2
    for eng in _captured_engines:
        assert eng.contract_size == pytest.approx(eurusd_spec.usd_per_unit_per_lot)
        assert eng._swap_rate_at is None
