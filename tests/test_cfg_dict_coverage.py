# -*- coding: utf-8 -*-
"""Coverage guard for scripts/pilot_community_sets.build_supervisor_config_dict.

That builder is a hand-maintained ALLOWLIST: any implemented+parsed EA
feature it forgets to copy is SILENTLY dropped to SupervisorConfig's
default. This class of bug has recurred (trade_end_hour #62; max_spread/
gap_control #105; the whole AccountGuards block + CloseAllOrders_EveryDay +
intraday windows, 2026-07-20) - each found by luck against real MT5 months
later. This test converts a .set exercising those features, builds the cfg
exactly as the worker does, rebuilds a SupervisorConfig from it, and asserts
every value survives the round trip - so the NEXT dropped field fails HERE,
loudly, at commit time.
"""
import dataclasses
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.set_converter import convert  # noqa: E402
from pilot_community_sets import build_supervisor_config_dict  # noqa: E402

# EngineSettings fields with no SupervisorConfig home - documented gaps,
# excused so this test guards the carries that DO work. Empty since task #12
# gave trade_pauses/new_position_pauses SupervisorConfig fields (they are
# list-typed, so the value-based backstop below skips them regardless -
# covered explicitly by test_pauses_round_trip).
EXCUSED_NO_SUPERVISOR_FIELD: set = set()


def _rich_kv():
    """A .set touching every family that has been (or could be) silently
    dropped: per-side geometry, all account guards, daily-close, both
    intraday window families, and the specific globals of #62/#105."""
    return {
        # per-side grid/tp/lot geometry
        "S_Grid1": "22", "B_Grid1": "22", "S_TakeProffit": "31", "B_TakeProffit": "31",
        "S_Multi_Lots_Factor": "1.6", "B_Multi_Lots_Factor": "1.6",
        "S_MaxOpenOrders": "12", "B_MaxOpenOrders": "12",
        # account guards - every family
        "CloseAllOrders_ByDrawdownMoney": "2500", "CloseAllOrders_ByDrawdown_StopTrade": "true",
        "CloseAllOrders_ByProfitMoney": "1500",
        "StopTrade_ByDrawdownPercent": "40", "StopTrade_ByDrawdownPercent_Off": "35",
        "No1Order_ByDrawdownPercent": "30",
        "BiteOrder_ByDrawdownPercent": "25", "BiteOrder_IntervalSec": "120",
        # daily close + both intraday window families
        "CloseAllOrders_EveryDay_Hour": "22", "CloseAllOrders_EveryDay_Minute": "30",
        "IntraDay1StartHour": "8", "IntraDay1StartMinute": "0",
        "IntraDay1EndHour": "10", "IntraDay1EndMinute": "0",
        "IntraDayStopTrade1StartHour": "14", "IntraDayStopTrade1StartMinute": "0",
        "IntraDayStopTrade1EndHour": "16", "IntraDayStopTrade1EndMinute": "0",
        # absolute-datetime pause intervals (epoch seconds in the .set):
        # 2024-07-05..2024-07-10 and 2024-08-01..2024-08-03
        "NewPositionPause1Start": "1720137600", "NewPositionPause1End": "1720569600",
        "TradePause1Start": "1722470400", "TradePause1End": "1722643200",
        # previously-dropped globals (regression locks for #62/#105)
        "TradeEndHour": "23", "MaxSpread": "40", "VolCandleMaxSize": "18", "GapControl": "1",
    }


def _rebuild_cfg():
    conv = convert(_rich_kv(), strict=False)
    cfg_dict = build_supervisor_config_dict(conv)
    field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    sc = SupervisorConfig(symbol="EURUSD",
                          **{k: v for k, v in cfg_dict.items() if k in field_names})
    return conv, cfg_dict, sc


def test_account_guards_round_trip():
    """Every AccountGuards field (money/percent CloseAll, StopTrade, No1Order,
    BiteOrder, and the StopTrade companion) must survive conv -> cfg ->
    SupervisorConfig. Caught the 2026-07-20 whole-block drop."""
    conv, _, sc = _rebuild_cfg()
    assert sc.account_guards() == conv.guards, (
        "AccountGuards lost in build_supervisor_config_dict: "
        f"{sc.account_guards()} != {conv.guards}")


def test_daily_close_round_trip():
    conv, _, sc = _rebuild_cfg()
    assert conv.long_settings.close_all_orders_daily_time == (22, 30)
    assert (sc.close_all_orders_daily_hour, sc.close_all_orders_daily_minute) == (22, 30)


def test_intraday_windows_round_trip():
    conv, _, sc = _rebuild_cfg()
    assert sc.intraday_first_order_windows() == conv.long_settings.intraday_first_order_windows
    assert sc.intraday_stop_trade_windows() == conv.long_settings.intraday_stop_trade_windows
    assert sc.intraday_first_order_windows()  # non-empty (the input set one)
    assert sc.intraday_stop_trade_windows()


def test_pauses_round_trip():
    """TradePause/NewPositionPause absolute-datetime intervals (task #12):
    conv holds np.datetime64 pairs, cfg carries ISO strings (JSON-safe),
    SupervisorConfig -> global_static_overrides -> EngineSettings. Compare
    normalized through pd.Timestamp (the same normalization the engine's
    gating.is_within_any_pause applies), so the string vs datetime64 form
    doesn't matter - only the instants do."""
    conv, cfg_dict, sc = _rebuild_cfg()

    def _norm(pauses):
        return [(pd.Timestamp(s), pd.Timestamp(e)) for s, e in pauses]

    assert conv.long_settings.new_position_pauses  # the .set set one
    assert conv.long_settings.trade_pauses
    assert _norm(sc.new_position_pauses) == _norm(conv.long_settings.new_position_pauses)
    assert _norm(sc.trade_pauses) == _norm(conv.long_settings.trade_pauses)
    # JSON-safe: the campaign json.dumps a cfg with no datetime encoder
    import json
    json.dumps(cfg_dict)


def test_previously_dropped_globals_locked():
    """#62 (trade_end_hour) and #105 (max_spread/gap_control) regression locks."""
    conv, _, sc = _rebuild_cfg()
    assert sc.trade_end_hour == conv.long_settings.trade_end_hour == 23
    assert sc.max_spread == conv.long_settings.max_spread == 40
    assert sc.vol_candle_max_size == conv.long_settings.vol_candle_max_size == 18


def test_no_new_silent_drops_in_engine_settings():
    """Data-driven backstop: for every EngineSettings scalar field the
    converter set to a non-default from _rich_kv(), SOME cfg value must carry
    it (by value), unless it's an EXCUSED no-home field. This catches a drop
    in a field this test didn't think to assert explicitly."""
    conv, cfg_dict, _ = _rebuild_cfg()
    default_ls = type(conv.long_settings)()
    cfg_values = set()
    for v in cfg_dict.values():
        try:
            cfg_values.add(float(v))
        except (TypeError, ValueError):
            pass
    missing = []
    for f in dataclasses.fields(conv.long_settings):
        if f.name in EXCUSED_NO_SUPERVISOR_FIELD:
            continue
        val = getattr(conv.long_settings, f.name)
        default = getattr(default_ls, f.name)
        if val == default or not isinstance(val, (int, float)) or isinstance(val, bool):
            continue
        if float(val) not in cfg_values:
            missing.append((f.name, val))
    assert not missing, (
        "EngineSettings fields set by the .set but not carried into cfg "
        f"(silent drop): {missing}")
