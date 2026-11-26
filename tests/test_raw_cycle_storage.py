"""Task #1 from the 2026-07-07 task list: raw cycles must survive from the
engine's own simulation through run_one_trial's return payload into the
catalog document, unconstrained by any stop-out truncation applied to the
metrics - see supervisor_worker.py's raw_cycles/cycle_to_dict usage and
catalog/store.py's schema docstring."""

from datetime import datetime
from unittest.mock import patch

import pandas as pd

from python_bridge.catalog import RunCatalog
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
    return GridCycleResult(direction=direction, levels=2, open_time=pd.Timestamp("2025-01-01"),
                            close_time=pd.Timestamp("2025-01-02"), lifetime_hours=24.0,
                            profit=5.0 if direction == 1 else 7.0, closed=True)


def _run_with_mocks():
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
        return run_one_trial(cfg, "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), grace_period_days=0)


def test_run_one_trial_returns_raw_cycles():
    result = _run_with_mocks()

    assert "cycles" in result
    assert len(result["cycles"]) == 2  # one buy, one sell - both sides simulated by default
    directions = {c["direction"] for c in result["cycles"]}
    assert directions == {1, -1}
    for c in result["cycles"]:
        assert isinstance(c["open_time"], str)  # JSON-safe, not a raw Timestamp/datetime64
        assert c["closed"] is True


def test_catalog_persists_cycles_alongside_aggregate_metrics(tmp_path):
    result = _run_with_mocks()

    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", {
        "grid_step_base_pips": 15, "take_proffit_base_pips": 12, "multi_lots_factor_base": 1.4,
        "mult_stop_base": 4, "max_lot_base": 5.0, "adx_trend_threshold": 30.0, "adx_release_threshold": 25.0,
    })

    metrics = dict(result["metrics"])
    metrics["cycles"] = result["cycles"]
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-01-02"), metrics=metrics)

    doc = cat.get_document(run_id)
    stored = doc["test_runs"][0]["cycles"]
    assert stored == result["cycles"]
    # the SQL summary row must stay unaffected by the extra bulky field -
    # cycles is JSON-only, never meant to become its own SQL column.
    df = cat.all_test_runs()
    assert "cycles" not in df.columns
