# -*- coding: utf-8 -*-
"""force_max_spread (2026-07-25, user "всегда max spread"): a python-only
worst-case execution stress. Per tick, effective_spread = max(real, max_spread):
a tick whose real spread is <= the MaxSpread ceiling is raised to EXACTLY the
ceiling (never catch the lucky tight spread), a tick wider than the ceiling is
left untouched (the max_spread gate still blocks it). Mirrors touch_epsilon's
per-set, default-OFF wiring. See EngineSettings.force_max_spread +
TickGridEngine._prepare_run."""
import dataclasses

import numpy as np
import pandas as pd

from python_bridge.config import SupervisorConfig
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP, POINT = 0.0001, 0.00001  # 5-digit: bit_mult = 10, so 1 pip = 10 points
MAX_SPREAD_PIPS = 3           # ceiling; 3 pips = 30 points
MID = 1.10000
SPREADS_PIPS = [1, 2, 3, 4, 6]  # real per-tick spreads around a fixed mid


def _ticks() -> pd.DataFrame:
    times = np.arange("2025-01-06T00:00:00", "2025-01-06T00:00:05",
                      dtype="datetime64[s]").astype("datetime64[ns]")
    bids, asks = [], []
    for sp in SPREADS_PIPS:
        half = sp * PIP / 2.0
        bids.append(MID - half)
        asks.append(MID + half)
    return pd.DataFrame({"time": times, "bid": bids, "ask": asks})


def _settings(force: bool) -> EngineSettings:
    # vol_candle_max_size=0 keeps _prepare_run off the bar-range path so the
    # test isolates the spread clamp.
    return EngineSettings(force_max_spread=force, max_spread=MAX_SPREAD_PIPS,
                          vol_candle_max_size=0)


def _engine(cls, force: bool):
    return cls(_settings(force), pip_size=PIP, contract_size=100000.0,
               is_buy=True, point_size=POINT)


def test_default_off():
    assert EngineSettings().force_max_spread is False


def test_slow_engine_clamps_up_only():
    eng = _engine(TickGridEngine, force=True)
    eng._prepare_run(_ticks())
    # real points: [10,20,30,40,60] -> clamped: [30,30,30,40,60]
    np.testing.assert_array_equal(eng._rt_spread_points, [30, 30, 30, 40, 60])
    # mid preserved everywhere (symmetric widening)
    mids = (eng._rt_bids + eng._rt_asks) / 2.0
    np.testing.assert_allclose(mids, MID, atol=1e-12)
    # a raised tick pays exactly the ceiling; a wide tick is byte-untouched
    assert round((eng._rt_asks[0] - eng._rt_bids[0]) / PIP, 6) == MAX_SPREAD_PIPS
    raw = _ticks()
    assert eng._rt_asks[4] == raw["ask"].iloc[4] and eng._rt_bids[4] == raw["bid"].iloc[4]


def test_slow_engine_off_is_untouched():
    eng = _engine(TickGridEngine, force=False)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [10, 20, 30, 40, 60])
    raw = _ticks()
    np.testing.assert_array_equal(eng._rt_bids, raw["bid"].to_numpy())
    np.testing.assert_array_equal(eng._rt_asks, raw["ask"].to_numpy())


def test_fast_engine_clamps_identically():
    eng = _engine(VectorizedTickGridEngine, force=True)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [30, 30, 30, 40, 60])


def test_no_op_when_max_spread_zero():
    eng = VectorizedTickGridEngine(
        EngineSettings(force_max_spread=True, max_spread=0, vol_candle_max_size=0),
        pip_size=PIP, contract_size=100000.0, is_buy=True, point_size=POINT)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [10, 20, 30, 40, 60])


def test_spread_pad_adds_pips():
    # +2 pips on top of real spreads [1,2,3,4,6] -> [3,4,5,6,8] pips
    eng = TickGridEngine(EngineSettings(spread_pad_pips=2, max_spread=0, vol_candle_max_size=0),
                         pip_size=PIP, contract_size=100000.0, is_buy=True, point_size=POINT)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [30, 40, 50, 60, 80])
    mids = (eng._rt_bids + eng._rt_asks) / 2.0
    np.testing.assert_allclose(mids, MID, atol=1e-12)  # mid preserved


def test_spread_pad_default_off():
    assert EngineSettings().spread_pad_pips == 0.0
    eng = TickGridEngine(EngineSettings(spread_pad_pips=0.0, max_spread=0, vol_candle_max_size=0),
                         pip_size=PIP, contract_size=100000.0, is_buy=True, point_size=POINT)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [10, 20, 30, 40, 60])


def test_spread_pad_composes_with_force_max():
    # pad +2 then clamp UP to max_spread=5: max(real+2, 5) over [1,2,3,4,6]
    eng = TickGridEngine(EngineSettings(spread_pad_pips=2, force_max_spread=True, max_spread=5,
                                        vol_candle_max_size=0),
                         pip_size=PIP, contract_size=100000.0, is_buy=True, point_size=POINT)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [50, 50, 50, 60, 80])


def test_fast_engine_spread_pad_identical():
    eng = VectorizedTickGridEngine(EngineSettings(spread_pad_pips=2, max_spread=0, vol_candle_max_size=0),
                                   pip_size=PIP, contract_size=100000.0, is_buy=True, point_size=POINT)
    eng._prepare_run(_ticks())
    np.testing.assert_array_equal(eng._rt_spread_points, [30, 40, 50, 60, 80])


def test_config_field_flows_into_engine_settings():
    cfg_off = SupervisorConfig(symbol="EURUSD")
    cfg_on = SupervisorConfig(symbol="EURUSD", force_max_spread=True)
    assert cfg_off.force_max_spread is False
    assert cfg_off.global_static_overrides()["force_max_spread"] is False
    assert cfg_on.global_static_overrides()["force_max_spread"] is True
    fst = np.datetime64("2025-06-01")
    assert cfg_off.base_engine_settings("buy", fst).force_max_spread is False
    assert cfg_on.base_engine_settings("buy", fst).force_max_spread is True
    # static leg inherits it from base (static_fields does not override it)
    assert cfg_on.static_engine_settings("buy", fst).force_max_spread is True


def test_survives_worker_cfg_dict_field_filter():
    field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    assert "force_max_spread" in field_names
    cfg = SupervisorConfig(symbol="EURUSD",
                           **{k: v for k, v in {"force_max_spread": True}.items()
                              if k in field_names})
    assert cfg.force_max_spread is True
