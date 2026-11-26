"""The EA's compiled input defaults are the ONLY honest baseline for a key
a .set omits (2026-07-20, YEAR_VERIFY triage). Two failure modes this
locks down:
  - MT5 side: the tester panel inherits the previous pass's value for any
    unlisted input (USDCHF_s1 ran a stale S_Grid3=9 -> EA validate reject
    -> 0 trades). Verification passes must emit the FULL surface.
  - python side: convert() used to fall back to its own hardcoded
    defaults, which disagreed with the EA for a whole family of filters
    (CandlesToOpen1Order EA=3/py=0, MaxSpread EA=5/py=off) - 12/39 sets ran
    a different strategy in python than the EA does.
"""
from python_bridge.set_converter import (ea_input_defaults, ea_full_input_defaults_ini,
                                          convert, parse_set_file)


def test_ea_source_defaults_parse_the_known_load_bearing_inputs():
    d = ea_input_defaults()
    assert d["S_Grid3"] == "0"
    assert d["CandlesToOpen1Order"] == "3"      # the candle filter is ON by default
    assert d["MaxSpread"] == "5"
    assert d["VolCandleTF"] == "PERIOD_M1"


def test_full_ini_surface_translates_enums_and_covers_scheduler_families():
    d = ea_full_input_defaults_ini()
    assert d["S_TakeProffitType"] == "1"        # tp_level_without_loss
    assert d["GapControl"] == "2"               # op_stop
    assert d["S_CalcLotType"] == "0"            # calc_lot_type_last_order
    assert d["VolCandleTF"] == "1"              # PERIOD_M1 -> minutes
    # macro-generated scheduler inputs the plain regex can't see
    assert d["NewPositionPause10Start"] == "0"
    assert d["IntraDayStopTrade10EndMinute"] == "0"
    # bridge inputs are dispatched by callers, not part of the EA surface
    assert "SupervisorReplayEnabled" not in d
    # FinalGridDate is caller-supplied per run, never the stale 2020 default
    assert "FinalGridDate" not in d


def test_convert_uses_ea_default_for_omitted_candle_filter_not_python_off():
    # a minimal but real Setka set that omits the candle filter + spread gate
    kv = {"S_MaxOpenOrders": "15", "S_GridStep": "20", "S_Mult": "1.4",
          "S_MultStart": "3", "S_TakeProffit": "14", "S_MinLot": "0.01",
          "B_MaxOpenOrders": "15", "B_GridStep": "20", "B_Mult": "1.4",
          "B_MultStart": "3", "B_TakeProffit": "14", "B_MinLot": "0.01",
          "TradeSell": "true", "TradeBuy": "true"}
    conv = convert(kv, strict=False)
    # candle filter must be the EA default (3), NOT python's old 0 (= off)
    assert conv.short_settings.candles_for_open_first_order == 3
    # max spread gate present at the EA default, not absent
    assert conv.short_settings.max_spread == 5


def test_convert_still_flags_a_genuinely_unknown_key():
    kv = {"S_MaxOpenOrders": "15", "S_GridStep": "20", "S_Mult": "1.4",
          "S_MultStart": "3", "S_TakeProffit": "14", "S_MinLot": "0.01",
          "SomeForkOnlyInput": "42"}
    import pytest
    with pytest.raises(ValueError, match="unknown"):
        convert(kv, strict=True)
