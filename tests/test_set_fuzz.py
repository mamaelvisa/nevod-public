# -*- coding: utf-8 -*-
"""Fuzz/«глупые бомбёжки» (user task 2026-07-11): mistyped numerals
(mult "1c"), absurd-but-parseable values (knee 1000), foreign files and
garbage bytes. Contract: the converter refuses LOUDLY with the input
named; the engine never turns garbage into NaN money."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, run_interleaved
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.set_converter import (
    SetSanityError,
    SetValueError,
    convert,
    convert_file,
    parse_set_file,
)

BASE = """main_settings_1_43_1010_11_29_22_04_2017=header
TradeSell=true
TradeBuy=true
ReflectSellSettingsToBuy=true
S_GridStep=12
S_MinLot=0.01
S_Mult=1.5
S_TakeProffit=14
"""


def _write(tmp_path, text, name="fuzz.set", encoding="cp1251"):
    p = tmp_path / name
    p.write_bytes(text.encode(encoding))
    return str(p)


# --- mistyped numerals --------------------------------------------------

def test_mult_with_letter_refused_with_field_name(tmp_path):
    # «мультом 1c» - the EA's own parser would silently read garbage;
    # we must refuse and SAY WHICH input
    path = _write(tmp_path, BASE.replace("S_Mult=1.5", "S_Mult=1c"))
    with pytest.raises(SetValueError, match="S_Mult"):
        convert_file(path)
    # non-strict does NOT rescue a garbage numeral - silently trading the
    # default 1.4 instead of the user's intent is a financial hazard
    with pytest.raises(SetValueError, match="1c"):
        convert_file(path, strict=False)


def test_gridstep_cyrillic_digit_lookalike_refused(tmp_path):
    path = _write(tmp_path, BASE.replace("S_GridStep=12", "S_GridStep=1О"))  # Cyrillic О
    with pytest.raises(SetValueError, match="S_GridStep"):
        convert_file(path)


def test_enum_code_out_of_range_refused(tmp_path):
    path = _write(tmp_path, BASE + "S_TakeProffitType=99\n")
    with pytest.raises(SetValueError, match="S_TakeProffitType"):
        convert_file(path)


def test_non_finite_value_refused(tmp_path):
    path = _write(tmp_path, BASE.replace("S_Mult=1.5", "S_Mult=inf"))
    with pytest.raises(SetValueError, match="S_Mult"):
        convert_file(path)


# --- absurd-but-parseable values (OOS) ----------------------------------

def test_knee_1000_strict_refused_nonstrict_warns(tmp_path):
    # «колено 1000»
    path = _write(tmp_path, BASE + "S_MaxOpenOrders=1000\n")
    with pytest.raises(SetSanityError, match="max_open_orders=1000"):
        convert_file(path)
    conv = convert_file(path, strict=False)
    assert any("max_open_orders=1000" in w for w in conv.warnings)
    assert conv.short_settings.max_open_orders == 1000  # converted as asked


def test_negative_grid_step_refused(tmp_path):
    path = _write(tmp_path, BASE.replace("S_GridStep=12", "S_GridStep=-5"))
    with pytest.raises(SetSanityError, match="grid_step=-5"):
        convert_file(path)


def test_monster_mult_refused_but_library_reality_passes(tmp_path):
    # library reality (scan 2026-07-11): mult up to 37.4, NEGATIVE
    # Level2_AddPips down to -1500, max_lot 1881 - all must convert
    ok = (BASE.replace("S_Mult=1.5", "S_Mult=37.4")
          + "S_GridStep_Level2_AddPips=-1500\nS_MaxLotCoef=1881\n")
    conv = convert_file(_write(tmp_path, ok, name="real.set"))
    assert conv.short_settings.grid_level2_add_pips == -1500
    # a typo-scale multiplier is not a strategy
    bad = _write(tmp_path, BASE.replace("S_Mult=1.5", "S_Mult=1500"), name="bad.set")
    with pytest.raises(SetSanityError, match="multi_lots_factor=1500"):
        convert_file(bad)


# --- foreign files / garbage bytes --------------------------------------

def test_foreign_inp_file_refused(tmp_path):
    # tester_control command files (Inp*) decode fine but are NOT strategy
    # sets - pre-guard converter returned silent DEFAULTS for them
    text = "InpExpertName=(EA) - Setka v1.54-opt.ex5\nInpSymbol=XAUUSD\nInpModel=4\n"
    with pytest.raises(SetValueError, match="not a Setka"):
        convert_file(_write(tmp_path, text))


def test_random_binary_garbage_refused(tmp_path):
    p = tmp_path / "garbage.set"
    p.write_bytes(bytes(range(256)) * 8)
    with pytest.raises((SetValueError, UnicodeDecodeError)):
        convert_file(str(p))


def test_unicode_noise_in_value_refused(tmp_path):
    path = _write(tmp_path, BASE.replace("S_TakeProffit=14", "S_TakeProffit=14☃"),
                  encoding="utf-16")
    with pytest.raises(SetValueError, match="S_TakeProffit"):
        convert_file(path)


# --- engine never mints NaN money from an absurd depth ------------------

def test_engine_knee_1000_no_overflow_and_terminates():
    """Direct EngineSettings with max_open_orders=1000, uncapped mult, on
    a relentless 800-pip plunge: the margin gate + stop-out must bound the
    grid long before float overflow; every reported number stays finite."""
    pip = 0.0001
    settings = EngineSettings(
        lots=0.01, grid_step=5, take_proffit=500, multi_lots_factor=2.0,
        multi_lots_level1=3, multi_lots_level2=0, mult_stop=0,  # doubling, uncapped
        max_lot=0.0, max_open_orders=1000, vol_candle_max_size=0,
        max_spread=50, max_spread_stop_trading_timing=30,
    )
    t0 = pd.Timestamp("2025-01-01 12:00:00")
    rows = [(s, 1.1000 - s * pip, 1.1000 - s * pip + 2 * pip) for s in range(0, 800, 2)]
    ticks = pd.DataFrame([(t0 + pd.Timedelta(seconds=s), b, a) for s, b, a in rows],
                         columns=["time", "bid", "ask"])
    gates = GateTimers()

    def make(is_buy):
        return TickGridEngine(settings, pip_size=pip, contract_size=100_000.0,
                              is_buy=is_buy, shared_gates=gates,
                              delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    se, le = make(False), make(True)
    sc, lc = run_interleaved(se, le, ticks, deposit=10_000.0,
                             stop_out_level_percent=50.0)
    for c in sc + lc:
        assert np.isfinite(c.profit), "engine minted non-finite money"
        assert c.levels <= 1000
    # the plunge must end in a hard bound, not an ever-growing ladder:
    # either the stop-out terminated the test or the margin gate denied adds
    stopped = le.stopped_out_at is not None
    denied = sum(le.gate_denials.values()) > 0
    assert stopped or denied
