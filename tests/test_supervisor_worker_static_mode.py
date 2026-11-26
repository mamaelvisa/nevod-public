# -*- coding: utf-8 -*-
"""static_mode=True (task #62/#96 follow-up, 2026-07-18) - the regression
guard against the exact bug this session found: a static-mode trial must
be STRUCTURALLY unable to reach policy.py's vol_ratio rescaling, not just
produce numbers that happen to match it. build_schedule_rows/policy.
build_overrides are mocked to raise - if run_one_trial(static_mode=True)
calls either, the test fails loudly instead of silently drifting again.
Same mocking technique as test_supervisor_worker_direction.py."""

from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

from python_bridge.engine.orders import GridCycleResult
from python_bridge.loadtest.supervisor_worker import run_one_trial


def _fake_cycle(direction: int) -> GridCycleResult:
    return GridCycleResult(direction=direction, levels=1, open_time=pd.Timestamp("2025-01-01"),
                            close_time=pd.Timestamp("2025-01-02"), lifetime_hours=24.0,
                            profit=5.0, closed=True)


def _boom(*a, **k):
    raise AssertionError("static_mode=True must never call this")


_captured_engines = []


def _capturing_engine_run(self, ticks, resume=False):
    _captured_engines.append(self)
    return [_fake_cycle(1 if self.is_buy else -1)]


def _run(cfg_extra=None, static_mode=True):
    _captured_engines.clear()
    fake_ticks = pd.DataFrame({"time": pd.date_range("2025-01-01", periods=10, freq="1h"),
                                "bid": [1.1] * 10, "ask": [1.1002] * 10})
    cfg = {
        "grid_step_base_pips_buy": 15, "grid_step_base_pips_sell": 15,
        "take_proffit_base_pips_buy": 12, "take_proffit_base_pips_sell": 12,
        "multi_lots_factor_base_buy": 1.4, "multi_lots_factor_base_sell": 1.4,
        "mult_stop_base_buy": 4, "mult_stop_base_sell": 4,
        "max_lot_base_buy": 5.0, "max_lot_base_sell": 5.0,
        "use_adx_gate": False, "use_probe": False,
    }
    if cfg_extra:
        cfg.update(cfg_extra)

    with patch("python_bridge.mt5_feed.connect"), \
         patch("python_bridge.mt5_feed.shutdown"), \
         patch("python_bridge.mt5_feed.symbol_pip_size", return_value=0.0001), \
         patch("python_bridge.tick_cache.load_or_fetch_mmap", return_value=fake_ticks), \
         patch("python_bridge.tick_cache.load_or_fetch_rates", return_value=pd.DataFrame()), \
         patch("python_bridge.tick_cache.save_pip_size"), \
         patch("python_bridge.tick_cache.assert_data_verified", return_value=[]), \
         patch("python_bridge.tick_cache.window_checksum", return_value=None), \
         patch("python_bridge.precompute_backtest_overrides.build_schedule_rows", _boom), \
         patch("python_bridge.policy.build_overrides", _boom), \
         patch("python_bridge.engine.tick_core_fast.VectorizedTickGridEngine.run",
               new=_capturing_engine_run):
        return run_one_trial(cfg, "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2),
                              grace_period_days=0, static_mode=static_mode)


def test_static_mode_never_touches_schedule_or_policy():
    result = _run()
    assert result["metrics"]["trades"] == 2  # buy + sell, both faked
    for eng in _captured_engines:
        assert eng.schedule is None
        assert eng.settings.grid_step == 15
        assert eng.settings.take_proffit == 12


def test_static_mode_rejects_adx_gate():
    with pytest.raises(ValueError, match="static_mode=True requires"):
        _run(cfg_extra={"use_adx_gate": True})


def test_static_mode_rejects_probe():
    with pytest.raises(ValueError, match="static_mode=True requires"):
        _run(cfg_extra={"use_probe": True})
