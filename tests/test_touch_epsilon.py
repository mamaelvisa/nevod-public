# -*- coding: utf-8 -*-
"""Per-set touch_epsilon (core #108, made per-config 2026-07-25). The
exact-touch ADD-gate tie-break must be a SCOPED per-set switch (default OFF)
that cannot leak across a sweep the way the old NEVOD_TOUCH_EPS env global
did - see settings.EngineSettings.touch_epsilon + TickGridEngine._add_step."""
import dataclasses

import numpy as np

from python_bridge.config import SupervisorConfig
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

PIP, POINT = 0.0001, 0.00001


def _engine(touch: bool) -> TickGridEngine:
    return TickGridEngine(EngineSettings(touch_epsilon=touch), pip_size=PIP,
                          contract_size=100000.0, is_buy=True, point_size=POINT)


def test_default_off_add_step_unchanged():
    assert EngineSettings().touch_epsilon is False
    step = 0.0030
    assert _engine(False)._add_step(step) == step


def test_per_set_on_shifts_by_half_point():
    step = 0.0030
    assert _engine(True)._add_step(step) == step - POINT * 0.5


def test_config_field_flows_into_engine_settings():
    cfg_off = SupervisorConfig(symbol="EURUSD")
    cfg_on = SupervisorConfig(symbol="EURUSD", touch_epsilon=True)
    assert cfg_off.touch_epsilon is False
    assert cfg_off.global_static_overrides()["touch_epsilon"] is False
    assert cfg_on.global_static_overrides()["touch_epsilon"] is True
    fst = np.datetime64("2025-06-01")
    assert cfg_off.base_engine_settings("buy", fst).touch_epsilon is False
    assert cfg_on.base_engine_settings("buy", fst).touch_epsilon is True
    # static leg inherits it from base (static_fields does not override it)
    assert cfg_on.static_engine_settings("buy", fst).touch_epsilon is True


def test_survives_worker_cfg_dict_field_filter():
    # the worker rebuilds SupervisorConfig via dataclasses.fields filtering
    # (supervisor_worker.py:187) - touch_epsilon must be a recognized field
    # so a job JSON carrying it is not silently dropped (guard-drop class)
    field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    assert "touch_epsilon" in field_names
    cfg_dict = {"touch_epsilon": True}
    cfg = SupervisorConfig(symbol="EURUSD",
                           **{k: v for k, v in cfg_dict.items() if k in field_names})
    assert cfg.touch_epsilon is True


def test_one_set_does_not_leak_to_another():
    # the whole point: two configs in one sweep carry independent values
    a = SupervisorConfig(symbol="GBPCAD", touch_epsilon=True)
    b = SupervisorConfig(symbol="EURUSD")
    assert a.base_engine_settings("buy", np.datetime64("2025-06-01")).touch_epsilon is True
    assert b.base_engine_settings("buy", np.datetime64("2025-06-01")).touch_epsilon is False
