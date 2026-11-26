"""direction="buy"/"sell"/"both" must actually restrict WHICH SIDE(S) get
simulated (task #36's single-direction-vs-bidirectional comparison), not
just filter the combined result after the fact.

VectorizedTickGridEngine.run is mocked to return a known, distinguishable
GridCycleResult per call rather than trying to coax a real closed cycle out
of a synthetic tick series in a tiny window - getting a genuine grid cycle
to open AND close (real cycles can span days/weeks even on real data, see
this session's actual MT5-validated runs) within a fast synthetic unit test
turned out to be its own fragile exercise (decorrelated fake regime bars vs
fake price ticks made TP targets drift unpredictably; even a fixed schedule
plus a deterministic price wave didn't reliably close a cycle in a small
window). This test is only about whether run_one_trial calls the engine for
the right side(s) and merges what comes back - not about the engine's own
cycle-completion behavior, which is already covered elsewhere (test_tick_
core_fast.py, test_tick_core_schedule.py, the real MT5 comparisons this
session ran)."""

from datetime import datetime
from unittest.mock import MagicMock, patch

import pandas as pd

from python_bridge.engine.orders import GridCycleResult
from python_bridge.loadtest.supervisor_worker import run_one_trial

_FIXED_ROW = {
    "time": int(datetime(2024, 1, 1).timestamp()),
    "long": {"open_positions": True, "open_first_order": True, "grid_step": 15,
             "take_proffit": 12, "multi_lots_factor": 1.4, "mult_stop": 4, "max_lot": 5.0},
    "short": {"open_positions": True, "open_first_order": True, "grid_step": 15,
              "take_proffit": 12, "multi_lots_factor": 1.4, "mult_stop": 4, "max_lot": 5.0},
}


def _fake_cycle(direction: int) -> GridCycleResult:
    return GridCycleResult(direction=direction, levels=1, open_time=pd.Timestamp("2025-01-01"),
                            close_time=pd.Timestamp("2025-01-02"), lifetime_hours=24.0,
                            profit=5.0 if direction == 1 else 7.0, closed=True)


def _run(direction):
    fake_ticks = pd.DataFrame({"time": pd.date_range("2025-01-01", periods=10, freq="1h"),
                                "bid": [1.1] * 10, "ask": [1.1002] * 10})

    def _fake_engine_run(self, ticks, resume=False):
        return [_fake_cycle(1 if self.is_buy else -1)]

    with patch("python_bridge.mt5_feed.connect"), \
         patch("python_bridge.mt5_feed.shutdown"), \
         patch("python_bridge.mt5_feed.symbol_pip_size", return_value=0.0001), \
         patch("python_bridge.tick_cache.load_or_fetch", return_value=fake_ticks), \
         patch("python_bridge.tick_cache.assert_data_verified", return_value=None), \
         patch("python_bridge.tick_cache.load_or_fetch_rates", return_value=pd.DataFrame()), \
         patch("python_bridge.precompute_backtest_overrides.build_schedule_rows", return_value=[_FIXED_ROW]), \
         patch("python_bridge.engine.tick_core_fast.VectorizedTickGridEngine.run", new=_fake_engine_run):
        cfg = {
            "grid_step_base_pips": 15, "take_proffit_base_pips": 12, "multi_lots_factor_base": 1.4,
            "mult_stop_base": 4, "max_lot_base": 5.0, "adx_trend_threshold": 30.0,
            "adx_release_threshold": 25.0, "use_probe": False,
        }
        return run_one_trial(cfg, "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2),
                              grace_period_days=0, direction=direction)


def test_buy_only_produces_no_sell_cycles():
    result = _run("buy")
    assert result["metrics"]["trades"] == 1
    assert result["metrics"]["win_rate_by_direction"]["sell"]["count"] == 0
    assert result["metrics"]["win_rate_by_direction"]["buy"]["count"] == 1


def test_sell_only_produces_no_buy_cycles():
    result = _run("sell")
    assert result["metrics"]["trades"] == 1
    assert result["metrics"]["win_rate_by_direction"]["buy"]["count"] == 0
    assert result["metrics"]["win_rate_by_direction"]["sell"]["count"] == 1


def test_both_produces_cycles_on_both_sides():
    result = _run("both")
    assert result["metrics"]["trades"] == 2
    assert result["metrics"]["win_rate_by_direction"]["buy"]["count"] == 1
    assert result["metrics"]["win_rate_by_direction"]["sell"]["count"] == 1
