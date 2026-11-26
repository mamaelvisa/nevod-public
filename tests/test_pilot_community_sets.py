# -*- coding: utf-8 -*-
"""build_supervisor_config_dict (task #105 field audit, 2026-07-19): end-to-
end coverage for the .set -> SupervisorConfig -> EngineSettings pipeline
fields found silently dropped tonight (TradeSell/TradeBuy, GapControl,
MinLeverage, GapMaxStopOrders/GapMinDistanceFromMarket, S_/B_OpenFirstOrder,
S_/B_PauseOnClose, S_/B_CalcLotType) - none of these had ANY test coverage
before, which is exactly how they went unnoticed through the whole GBPJPY
verification effort (every value happened to coincide with the class
default for that one .set)."""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import numpy as np
import pytest

from python_bridge.config import SupervisorConfig
from python_bridge.set_converter import convert, parse_set_file
from pilot_community_sets import build_supervisor_config_dict

# Every field below is set to a value that DIFFERS from both the class
# default AND from what an earlier session's GBPJPY .set happened to use -
# a coincidental match is exactly how these gaps stayed invisible.
FIXTURE = """main_settings_1_43_1010_11_29_22_04_2017=header
TradeSell=false
TradeBuy=true
ReflectSellSettingsToBuy=false
MaxSpread=4
MinLeverage=100
S_GridStep=12
S_MinLot=0.01
S_TakeProffitType=1
S_TakeProffit=14
B_GridStep=16
B_TakeProffit=12
GapControl=0
GapMaxStopOrders=7
GapMinDistanceFromMarket=9
S_OpenFirstOrder=false
B_OpenFirstOrder=true
S_PauseOnClose=45
B_PauseOnClose=0
S_CalcLotType=1
B_CalcLotType=0
CandlesToOpen1Order=0
OpenFirstOrderTF=5
VolCandleTF=15
FinalGridDate=1830124800
"""


def _write(tmp_path, text, encoding="cp1251"):
    p = tmp_path / "fixture.set"
    p.write_bytes(text.encode(encoding))
    return str(p)


def _cfg(tmp_path):
    conv = convert(parse_set_file(_write(tmp_path, FIXTURE)))
    cfg_dict = build_supervisor_config_dict(conv)
    return SupervisorConfig(symbol="GBPJPY", **cfg_dict), conv


def test_trade_sell_buy_reach_the_config_dict(tmp_path):
    cfg, conv = _cfg(tmp_path)
    assert conv.trade_sell is False and conv.trade_buy is True
    assert cfg.trade_sell is False
    assert cfg.trade_buy is True


def test_trade_sell_buy_drive_open_positions_per_side_in_static_mode(tmp_path):
    cfg, _ = _cfg(tmp_path)
    fst = np.datetime64("2025-06-01")
    sell_settings = cfg.static_engine_settings("sell", fst)
    buy_settings = cfg.static_engine_settings("buy", fst)
    assert sell_settings.open_positions is False   # TradeSell=false
    assert buy_settings.open_positions is True     # TradeBuy=true


def test_min_leverage_reaches_the_config_dict_and_engine_settings(tmp_path):
    cfg, _ = _cfg(tmp_path)
    assert cfg.min_leverage == 100
    fst = np.datetime64("2025-06-01")
    assert cfg.static_engine_settings("sell", fst).min_leverage == 100
    assert cfg.base_engine_settings("sell", fst).min_leverage == 100  # NOT static-only, unlike max_spread


def test_gap_control_reaches_the_config_dict_and_engine_settings(tmp_path):
    cfg, _ = _cfg(tmp_path)
    assert cfg.gap_control == "no_gap"  # GapControl=0
    fst = np.datetime64("2025-06-01")
    assert cfg.static_engine_settings("sell", fst).gap_control == "no_gap"


def test_gap_ladder_shape_reaches_the_config_dict_despite_the_name_mismatch(tmp_path):
    # SupervisorConfig names these gap_max_stop_orders/gap_min_distance_
    # from_market - DIFFERENT from EngineSettings' gap_max_order_stop/
    # gap_min_pips_from_market - so this needed an explicit copy, not the
    # generic same-name loop (see pilot_community_sets.py's own comment).
    cfg, _ = _cfg(tmp_path)
    assert cfg.gap_max_stop_orders == 7
    assert cfg.gap_min_distance_from_market == 9
    fst = np.datetime64("2025-06-01")
    engine_settings = cfg.static_engine_settings("sell", fst)
    assert engine_settings.gap_max_order_stop == 7
    assert engine_settings.gap_min_pips_from_market == 9


def test_open_first_order_per_side_reaches_engine_settings(tmp_path):
    cfg, _ = _cfg(tmp_path)
    assert cfg.open_first_order_base_sell is False  # S_OpenFirstOrder=false
    assert cfg.open_first_order_base_buy is True
    fst = np.datetime64("2025-06-01")
    assert cfg.static_engine_settings("sell", fst).open_first_order is False
    assert cfg.static_engine_settings("buy", fst).open_first_order is True


def test_pause_on_close_per_side_reaches_engine_settings(tmp_path):
    cfg, _ = _cfg(tmp_path)
    # T-600 E1: the .set carries MINUTES (defines.mqh:849 multiplies by 60), the config and the engine hold SECONDS
    assert cfg.pause_on_close_base_sell == 45 * 60
    assert cfg.pause_on_close_base_buy == 0
    fst = np.datetime64("2025-06-01")
    assert cfg.static_engine_settings("sell", fst).pause_on_close_in_sec == 45 * 60


def test_mult_type_per_side_reaches_engine_settings(tmp_path):
    cfg, _ = _cfg(tmp_path)
    assert cfg.mult_type_base_sell == "min_order"   # S_CalcLotType=1
    assert cfg.mult_type_base_buy == "last_order"   # B_CalcLotType=0
    fst = np.datetime64("2025-06-01")
    assert cfg.static_engine_settings("sell", fst).mult_type == "min_order"


def test_new_per_side_fields_round_trip_through_tester_inputs_as_valid_mql(tmp_path):
    # per_side_tester_inputs() feeds real MT5 dispatch text - the bool
    # must come out as lowercase "true"/"false" (MQL5 .set syntax), not
    # Python's "True"/"False", and the enum must come out as its real
    # int code, not the python string.
    from python_bridge.config import per_side_tester_inputs
    cfg, _ = _cfg(tmp_path)
    out = per_side_tester_inputs(cfg)
    assert out["S_OpenFirstOrder"] == "false"
    assert out["B_OpenFirstOrder"] == "true"
    assert out["S_CalcLotType"] == 1   # min_order
    assert out["B_CalcLotType"] == 0   # last_order
    assert out["S_PauseOnClose"] == 45   # minutes again on the way out (T-600 E1)


def test_open_first_order_tf_and_vol_candle_tf_reach_the_config_dict(tmp_path):
    cfg, conv = _cfg(tmp_path)
    assert conv.candle_filter_tf_minutes == 5   # OpenFirstOrderTF=5 -> M5
    assert conv.vol_candle_tf_minutes == 15     # VolCandleTF=15 -> M15
    assert cfg.candle_filter_tf_minutes == 5
    assert cfg.vol_candle_tf_minutes == 15
    fst = np.datetime64("2025-06-01")
    assert cfg.static_engine_settings("sell", fst).vol_candle_timeframe_minutes == 15


def test_untouched_config_stays_byte_identical_to_pre_fix_defaults():
    # neutrality invariant: every new field's class default must equal
    # EngineSettings' own shipped default, so a config that never touches
    # them (the vast majority of existing campaigns/tests) is unaffected.
    from python_bridge.engine.settings import EngineSettings
    cfg = SupervisorConfig(symbol="EURUSD")
    defaults = EngineSettings()
    fst = np.datetime64("2025-06-01")
    for side in ("buy", "sell"):
        s = cfg.static_engine_settings(side, fst)
        assert s.open_positions == defaults.open_positions
        assert s.open_first_order == defaults.open_first_order
        assert s.pause_on_close_in_sec == defaults.pause_on_close_in_sec
        assert s.mult_type == defaults.mult_type
        assert s.min_leverage == defaults.min_leverage
        assert s.gap_control == defaults.gap_control
    assert cfg.validate() == []
