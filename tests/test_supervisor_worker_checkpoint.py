"""run_one_trial's resume_from_checkpoints/save_checkpoint_paths wiring
(2026-07-13, user idea - "чекпоинты по карточкам"): a full end-to-end
check at the level a real card extension would actually use, on top of
the lower-level engine.checkpoint.py tests (test_engine_checkpoint.py)
and the original in-process proof (test_engine_state_resume_probe.py).
Real VectorizedTickGridEngine.run() - NOT mocked, unlike test_supervisor_
worker_direction.py's engine-agnostic direction test - since the whole
point here is that a REAL mid-cycle grid state survives the checkpoint
round-trip through run_one_trial's own construction/dispatch code, not
just through checkpoint.py's save/load functions directly."""
import os
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from unittest.mock import patch

from python_bridge.loadtest.supervisor_worker import run_one_trial

_FIXED_ROW = {
    "time": int(datetime(2025, 1, 1).timestamp()),
    "long": {"open_positions": True, "open_first_order": True, "grid_step": 30,
              "take_proffit": 20, "multi_lots_factor": 1.4, "mult_stop": 0, "max_lot": 0.0},
    "short": {},
}


def _random_walk_ticks(n, seed, start=1.1000, vol=0.00008, freq="500ms"):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    times = pd.date_range("2025-01-01", periods=n, freq=freq)
    return pd.DataFrame({"time": times, "bid": mid - spread / 2, "ask": mid + spread / 2})


_CFG = {
    "grid_step_base_pips": 30, "take_proffit_base_pips": 20, "multi_lots_factor_base": 1.4,
    "mult_stop_base": 0, "max_lot_base": 0.0, "adx_trend_threshold": 30.0,
    "adx_release_threshold": 25.0, "use_probe": False,
}


def _run(ticks, date_from, date_to, **kwargs):
    with patch("python_bridge.mt5_feed.connect"), \
         patch("python_bridge.mt5_feed.shutdown"), \
         patch("python_bridge.mt5_feed.symbol_pip_size", return_value=0.0001), \
         patch("python_bridge.tick_cache.load_or_fetch", return_value=ticks), \
         patch("python_bridge.tick_cache.assert_data_verified", return_value=None), \
         patch("python_bridge.tick_cache.load_or_fetch_rates", return_value=pd.DataFrame()), \
         patch("python_bridge.precompute_backtest_overrides.build_schedule_rows", return_value=[_FIXED_ROW]):
        return run_one_trial(_CFG, "EURUSD", date_from, date_to, direction="buy",
                              grace_period_days=0, **kwargs)


def test_checkpointed_extension_reproduces_a_continuous_run(tmp_path):
    # 2026-07-13: was xfail - VectorizedTickGridEngine._sync_schedule()
    # used to treat the FIRST tick of every run() call as a genuine
    # EA-attach moment (settings_for_index(-1), native input defaults),
    # even on a checkpoint-resumed call, spuriously perturbing schedule
    # state at a resume boundary that doesn't land exactly on a row's own
    # timestamp. Fixed by run()'s new resume=True parameter (threaded
    # through by run_one_trial whenever resume_from_checkpoints applies -
    # see supervisor_worker.py) which skips the fresh-start schedule reset
    # and lets _sync_schedule() honor the checkpoint-restored settings
    # instead of overwriting them - see tick_core_fast.py's run()/
    # _sync_schedule() and engine/checkpoint.py's module docstring.
    ticks = _random_walk_ticks(n=6000, seed=0, vol=0.00008)  # seed known (from the engine resume-probe
    # tests) to produce a real multi-level TP close within a 6000-tick window at these grid settings
    split = 2400
    date_from = datetime(2025, 1, 1)
    split_time = ticks["time"].iloc[split]
    date_to = ticks["time"].iloc[-1] + pd.Timedelta(seconds=1)

    baseline = _run(ticks, date_from, date_to)
    assert any(c["closed"] and c["close_reason"] == "tp" for c in baseline["cycles"]), (
        "fixture assumption broke - this scenario no longer produces a real TP close"
    )

    checkpoint_path = os.path.join(str(tmp_path), "long.pkl")
    part1_ticks = ticks.iloc[:split].reset_index(drop=True)
    part1 = _run(part1_ticks, date_from, split_time,
                 save_checkpoint_paths={"long": checkpoint_path})
    assert os.path.exists(checkpoint_path)
    assert not any(c["closed"] for c in part1["cycles"]), (
        "fixture assumption broke - the cycle should still be open at the split"
    )

    part2_ticks = ticks.iloc[split:].reset_index(drop=True)
    part2 = _run(part2_ticks, split_time, date_to,
                 resume_from_checkpoints={"long": checkpoint_path})

    combined_cycles = part2["cycles"]  # part1 had nothing closed - only part2's cycles matter
    assert len(combined_cycles) == len(baseline["cycles"])
    for i, (b, c) in enumerate(zip(baseline["cycles"], combined_cycles)):
        assert b["closed"] == c["closed"] and b["close_reason"] == c["close_reason"], f"cycle {i}: close mismatch"
        assert b["profit"] == pytest.approx(c["profit"], abs=1e-6), f"cycle {i}: profit mismatch"
