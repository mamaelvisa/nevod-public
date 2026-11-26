# -*- coding: utf-8 -*-
"""T-041: the five PRIMARY per-side inputs must reach a real MT5 pass, and
python's own fallback must be the SAME number.

THE INCIDENT THESE TESTS ENCODE (measured 2026-08-15 off a real agent log).
GridStep/TakeProffit/Mult/MultStop/MaxLotCoef were never emitted into a
[TesterInputs] blob, on the reasoning that they are "dynamic" - re-derived
every bar by policy.build_overrides() and delivered in schedule rows. But a
schedule row is not always in effect: the run's first tick always trades base
settings, and bridge_replay applies ONLY the row its cursor lands on, so a
trending kill-switch row (which omits all five) leaves them at whatever the EA
had. python modelled that "whatever" as the EA's shipped defaults. The tester
does not do that - it keeps the PREVIOUS PASS's panel values. The XAUUSD
storm-window pass of 2026-08-14 19:53 therefore ran a 144/237-step gold config
on EURUSD campaign-v5 leftovers (GridStep=22, TakeProffit=21/22, Mult=1.50/
1.43, MultStop=0, MaxLotCoef=0.00) for the first 97 hours of its window, while
python ran the same stretch on 16/14/1.4. Both sides were off-config, and off
DIFFERENTLY, which is what made the -73 469 "engine gap" of T-016 unreadable.

Each test below fails if that state of affairs comes back.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import (  # noqa: E402
    SupervisorConfig,
    _DYNAMIC_BASE_EA_INPUTS,
    per_side_tester_inputs,
)
from python_bridge.set_converter import ea_input_defaults  # noqa: E402

# EngineSettings field <-> SupervisorConfig base-field prefix, for the five.
_ENGINE_FIELD = {
    "grid_step_base_pips": "grid_step",
    "take_proffit_base_pips": "take_proffit",
    "multi_lots_factor_base": "multi_lots_factor",
    "mult_stop_base": "mult_stop",
    "max_lot_base": "max_lot",
}


def _cfg() -> SupervisorConfig:
    """A config whose five primaries all differ from the EA's shipped
    defaults (16/14/1.4/0/0.0) AND differ between buy and sell - so a test
    that passes here cannot be passing vacuously. Numbers are the real
    XAUUSD card 73730c78, the one the incident was measured on."""
    return SupervisorConfig(
        symbol="XAUUSD", timeframe="H1",
        grid_step_base_pips_buy=144, grid_step_base_pips_sell=237,
        take_proffit_base_pips_buy=58, take_proffit_base_pips_sell=41,
        multi_lots_factor_base_buy=1.3630275072846538,
        multi_lots_factor_base_sell=1.9090049740272064,
        mult_stop_base_buy=5, mult_stop_base_sell=4,
        max_lot_base_buy=3.29, max_lot_base_sell=4.07,
    )


def test_the_fixture_is_not_vacuous():
    """Guard on the guard: if the fixture ever drifted to the EA's shipped
    defaults, every assertion below would pass while proving nothing - the
    exact failure mode CLAUDE.md's mini-run rule exists for."""
    shipped = ea_input_defaults()
    cfg = _cfg()
    for cfg_field, ea_name in _DYNAMIC_BASE_EA_INPUTS.items():
        for side, prefix in (("buy", "B_"), ("sell", "S_")):
            got = float(getattr(cfg, f"{cfg_field}_{side}"))
            assert got != float(shipped[f"{prefix}{ea_name}"]), (
                f"fixture {cfg_field}_{side} equals the EA's shipped default - "
                f"this test can no longer tell an emitted value from an inherited one")


@pytest.mark.parametrize("cfg_field,ea_name", sorted(_DYNAMIC_BASE_EA_INPUTS.items()))
def test_primary_input_is_emitted_per_side(cfg_field, ea_name):
    cfg = _cfg()
    emitted = per_side_tester_inputs(cfg)
    for side, prefix in (("buy", "B_"), ("sell", "S_")):
        key = f"{prefix}{ea_name}"
        assert key in emitted, (
            f"{key} is not emitted - a real pass would inherit whatever the "
            f"already-open Tester Settings tab holds from the PREVIOUS pass")
        assert emitted[key] == getattr(cfg, f"{cfg_field}_{side}")


def test_max_open_orders_is_not_duplicated():
    """S_/B_MaxOpenOrders is emitted by run_backtest_pass from its own
    max_open_orders argument. A second copy here would put a duplicate key in
    the blob, and which one wins is not something this project should be
    guessing about."""
    emitted = per_side_tester_inputs(_cfg())
    assert not [k for k in emitted if k.endswith("MaxOpenOrders")]


def test_python_fallback_equals_what_is_sent_to_mt5():
    """THE assertion. base_engine_settings() is what the python engine trades
    when no schedule row is in effect; per_side_tester_inputs() is what the EA
    holds in the same moment. If these two ever disagree again, every py-vs-MT5
    comparison silently compares two different configs."""
    cfg = _cfg()
    emitted = per_side_tester_inputs(cfg)
    fst = np.datetime64("2026-01-20")
    for side, prefix in (("buy", "B_"), ("sell", "S_")):
        base = cfg.base_engine_settings(side, fst)
        for cfg_field, ea_name in _DYNAMIC_BASE_EA_INPUTS.items():
            sent = emitted[f"{prefix}{ea_name}"]
            held = getattr(base, _ENGINE_FIELD[cfg_field])
            assert held == pytest.approx(sent), (
                f"{side}: python falls back to {_ENGINE_FIELD[cfg_field]}={held} "
                f"while MT5 is sent {prefix}{ea_name}={sent}")


def test_blob_carries_each_primary_exactly_once():
    """The emission has to survive _build_settings_blob, and it must not
    collide with the lines that function writes by hand."""
    from datetime import datetime

    from python_bridge.optimize_supervisor_config import _build_settings_blob

    cfg = _cfg()
    blob = _build_settings_blob(
        "release5", "XAUUSD", "H1", datetime(2026, 1, 1), datetime(2026, 2, 10),
        "sched.jsonl", 1_000_000.0, "USD", 500, 4, 50, "2026.01.20", 0, 0, 0.0,
        per_side_inputs=per_side_tester_inputs(cfg),
        max_open_orders=(cfg.max_open_orders_base_buy, cfg.max_open_orders_base_sell),
    )
    body = blob.split("[TesterInputs]", 1)[1]
    keys = [ln.split("=", 1)[0] for ln in body.splitlines() if "=" in ln]

    dupes = sorted({k for k in keys if keys.count(k) > 1})
    assert not dupes, f"duplicate [TesterInputs] keys: {dupes}"


def test_armed_guards_do_not_double_up_their_inputs():
    """Дубли ловились слабо, и это стоило находки (T-071, 15.08). Тест выше
    собирал блоб БЕЗ global_inputs, а именно оттуда приходит вторая копия: со
    взведёнными гардами тело несло `StopTrade_ByDrawdownPercent=0` И
    `=40.0`, и так же для трёх соседей. Какое значение возьмёт панель тестера,
    этот проект никогда не проверял - то есть проход шёл с гардом, про который
    нельзя сказать, включён он или выключен.

    Здесь гарды ВЗВЕДЕНЫ и global_inputs передан - иначе тест снова пройдёт
    мимо предмета."""
    from datetime import datetime

    from python_bridge.config import candle_filter_tester_inputs, global_tester_inputs
    from python_bridge.optimize_supervisor_config import _build_settings_blob

    cfg = _cfg()
    cfg.guard_stop_trade_by_drawdown_percent = 40.0
    cfg.guard_stop_trade_by_drawdown_percent_off = 37.0
    cfg.guard_no1order_by_drawdown_percent = 25.0
    cfg.guard_close_all_by_drawdown_percent = 60.0
    blob = _build_settings_blob(
        "release5", "XAUUSD", "H1", datetime(2026, 1, 1), datetime(2026, 2, 10),
        "sched.jsonl", 1_000_000.0, "USD", 500, 4, 50, "2026.01.20", 0, 0, 0.0,
        per_side_inputs=per_side_tester_inputs(cfg),
        max_open_orders=(cfg.max_open_orders_base_buy, cfg.max_open_orders_base_sell),
        global_inputs={**candle_filter_tester_inputs(cfg), **global_tester_inputs(cfg)},
    )
    body = blob.split("[TesterInputs]", 1)[1]
    lines = [ln for ln in body.splitlines() if "=" in ln]
    keys = [ln.split("=", 1)[0] for ln in lines]
    assert not sorted({k for k in keys if keys.count(k) > 1})

    def _val(key):
        return [ln.split("=", 1)[1] for ln in lines if ln.split("=", 1)[0] == key][0]

    # значение КОНФИГА побеждает аргумент функции, а не наоборот
    assert float(_val("StopTrade_ByDrawdownPercent")) == 40.0
    assert float(_val("No1Order_ByDrawdownPercent")) == 25.0
    assert float(_val("CloseAllOrders_ByDrawdownPercent")) == 60.0
    assert float(_val("StopTrade_ByDrawdownPercent_Off")) == 37.0
    # и производный флаг считается от РАЗРЕШЁННОГО процента: раньше он брался
    # из аргумента (0) и уезжал false, пока гард говорил 60 - молчаливое
    # противоречие внутри одного блоба
    assert _val("CloseAllOrders_ByDrawdown_StopTrade") == "true"

    for ea_name in _DYNAMIC_BASE_EA_INPUTS.values():
        for prefix in ("B_", "S_"):
            assert f"{prefix}{ea_name}" in keys, f"{prefix}{ea_name} missing from the blob"
    for prefix in ("B_", "S_"):
        assert f"{prefix}MaxOpenOrders" in keys
