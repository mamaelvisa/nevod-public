"""set_converter (task #9): parsing, bs_reflect, the TakeProffit_Level1_5
naming trap, v1.54 renames, guards mapping, unknown-key strictness."""

from datetime import datetime, timedelta, timezone

import pytest

from python_bridge.config import PER_SIDE_STATIC_FIELDS, SupervisorConfig
from python_bridge.set_converter import convert, export_to_set, parse_set_file

FIXTURE = """main_settings_1_43_1010_11_29_22_04_2017=header
TradeSell=true
TradeBuy=true
ReflectSellSettingsToBuy=true
MaxSpread=4
No1Order_ByDrawdownPercent=55
No1Order_ByDrawdownPercent_Off=50
StopTrade_ByDrawdownPercent=65
StopTrade_ByDrawdownPercent_Off=27
CloseAllOrders_ByDrawdownPercent=70.0
CloseAllOrders_ByDrawdown_StopTrade=true
S_GridStep=12
S_MinLot=0.01
S_CurrencyForMinLot=1500
S_Mult=1.5||1.1||0.1||2.0||N
S_TakeProffitType=1
S_TakeProffit=14
S_TakeProffit_Level1_5=11
S_TakeProffit_Level1_5Corr=-1
S_TakeProffit_Level2=9
B_GridStep=16
B_TakeProffit=12
GapControl=2
CandlesToOpen1Order=3
FinalGridDate=1830124800
NotUsedBalance=250
UseBalanceForMM=false
UsedCurrencyPercent=40
"""


def _write(tmp_path, text, encoding="cp1251"):
    p = tmp_path / "fixture.set"
    p.write_bytes(text.encode(encoding))
    return str(p)


def test_full_mapping_with_reflect(tmp_path):
    kv = parse_set_file(_write(tmp_path, FIXTURE))
    conv = convert(kv)
    assert conv.version == "1.43 build 1010"
    s, l = conv.short_settings, conv.long_settings
    # reflect=true: BUY takes S_* - B_GridStep=16 is ignored
    assert s.grid_step == 12 and l.grid_step == 12
    assert l.take_proffit == 14
    # optimizer suffix stripped
    assert s.multi_lots_factor == pytest.approx(1.5)
    # naming trap: Level1_5 -> level2 tier, Level2 -> level3 tier
    assert s.take_proffit_level2 == 11 and s.take_proffit_level2_corr == -1
    assert s.take_proffit_level3 == 9
    assert s.tp_type == "tp_level_without_loss"
    assert s.gap_control == "op_stop" and l.gap_control == "op_stop"
    # v1.54 renames / MM block
    assert s.currency_for_min_lot == 1500
    assert s.not_used_currency == 250 and s.use_balance_for_mm is False
    assert s.used_currency_percent == 40
    # guards
    g = conv.guards
    assert g.no1order_by_drawdown_percent == 55
    assert g.stop_trade_by_drawdown_percent == 65 and g.stop_trade_by_drawdown_percent_off == 27
    assert g.close_all_by_drawdown_percent == 70 and g.close_all_by_drawdown_stop_trade
    # the No-OP _Off input produces a warning, not a failure
    assert any("NO-OP" in w for w in conv.warnings)
    assert str(conv.final_grid_date).startswith("2027-12-30")
    assert conv.unknown == []


def test_no_reflect_takes_b_side(tmp_path):
    text = FIXTURE.replace("ReflectSellSettingsToBuy=true", "ReflectSellSettingsToBuy=false")
    conv = convert(parse_set_file(_write(tmp_path, text)))
    assert conv.short_settings.grid_step == 12
    assert conv.long_settings.grid_step == 16
    assert conv.long_settings.take_proffit == 12


def test_unknown_key_strictness(tmp_path):
    text = FIXTURE + "RSI_Period=14\n"
    kv = parse_set_file(_write(tmp_path, text))
    with pytest.raises(ValueError, match="RSI_Period"):
        convert(kv)
    conv = convert(kv, strict=False)
    assert "RSI_Period" in conv.unknown


def test_utf16_and_cyrillic_c_key(tmp_path):
    text = FIXTURE + "S_MultСorrLevel3=0.02\n"  # Cyrillic С, as defines.mqh spells it
    conv = convert(parse_set_file(_write(tmp_path, text, encoding="utf-16")))
    assert conv.short_settings.multi_lots_level3_corr == pytest.approx(0.02)


# --- P3: export_to_set() round trip -----------------------------------------
#
# "Kitchen sink" config: every value distinct between buy/sell (proves the
# S_/B_ split survives) and distinct from the SupervisorConfig default (a
# bug that quietly falls back to a default would otherwise hide behind a
# coincidental match). Chosen to also satisfy set_converter.sanity_check()
# (max_open_orders/lots/multi_lots_factor/grid_step/take_proffit/mult_stop/
# max_lot bounds) and SupervisorConfig.validate() (tier starts <=
# max_open_orders, mult_stop <= max_open_orders, guard on/off ordering,
# trade_start_day <= trade_end_day) - a config export_to_set has to handle
# should be a REALISTIC one, not just any dict that happens to parse.
def _kitchen_sink_cfg() -> SupervisorConfig:
    return SupervisorConfig(
        symbol="EURUSD", timeframe="H1",
        # dynamic base (set_converter._DYNAMIC_BASE_CFG_PREFIX)
        grid_step_base_pips_buy=22, grid_step_base_pips_sell=30,
        take_proffit_base_pips_buy=15, take_proffit_base_pips_sell=21,
        multi_lots_factor_base_buy=1.42, multi_lots_factor_base_sell=1.28,
        mult_stop_base_buy=7, mult_stop_base_sell=5,
        max_lot_base_buy=12.5, max_lot_base_sell=9.0,
        max_open_orders_base_buy=14, max_open_orders_base_sell=12,
        # per-side static ladder geometry (config.PER_SIDE_STATIC_FIELDS)
        grid_add_pips_base_buy=3, grid_add_pips_base_sell=2,
        grid_level2_start_base_buy=8, grid_level2_start_base_sell=9,
        grid_level2_add_pips_base_buy=5, grid_level2_add_pips_base_sell=4,
        mult_start_base_buy=4, mult_start_base_sell=3,
        multi_lots_level2_start_base_buy=9, multi_lots_level2_start_base_sell=8,
        multi_lots_level2_corr_base_buy=0.03, multi_lots_level2_corr_base_sell=0.02,
        grid_level_base_buy=7, grid_level_base_sell=6,
        grid_level3_base_buy=10, grid_level3_base_sell=11,
        grid_level3_add_pips_base_buy=6, grid_level3_add_pips_base_sell=5,
        grid_stop_base_buy=10, grid_stop_base_sell=8,
        # take_proffit_level2_base/level3_base are each compared directly
        # against take_proffit_level1_base in the real EA (not against
        # each other - see config.py's validate() comment), so both must
        # individually exceed level1 (5/4)
        take_proffit_level1_base_buy=5, take_proffit_level1_base_sell=4,
        take_proffit_level1_corr_base_buy=2, take_proffit_level1_corr_base_sell=1,
        take_proffit_level2_base_buy=7, take_proffit_level2_base_sell=6,
        take_proffit_level2_corr_base_buy=2, take_proffit_level2_corr_base_sell=1,
        take_proffit_level3_base_buy=9, take_proffit_level3_base_sell=8,
        take_proffit_level3_fix_pips_base_buy=6, take_proffit_level3_fix_pips_base_sell=5,
        # multi_lots_level3/mult4 must each exceed the preceding ACTIVE
        # tier (multi_lots_level2_start_base=9/8, itself >0) per the real
        # EA's OnInit chain (logic/defines.mqh) - not just be nonzero
        multi_lots_level3_base_buy=11, multi_lots_level3_base_sell=10,
        multi_lots_level3_corr_base_buy=0.05, multi_lots_level3_corr_base_sell=0.04,
        mult4_base_buy=13, mult4_base_sell=11,
        mult4_add_base_buy=0.02, mult4_add_base_sell=0.01,
        # gap_min_pips_base/gap_min_percent_base are mutually exclusive in
        # the real EA (can't both be nonzero) - buy uses the percent form,
        # sell uses the pips form, still independently round-tripping both
        gap_min_pips_base_buy=0, gap_min_pips_base_sell=11,
        gap_min_percent_base_buy=1, gap_min_percent_base_sell=0,
        gap_lot_koef_base_buy=0.6, gap_lot_koef_base_sell=0.55,
        gap_last_order_koef_base_buy=2.5, gap_last_order_koef_base_sell=2.2,
        currency_for_min_lot_base_buy=1000, currency_for_min_lot_base_sell=0,
        lots_base_buy=0.02, lots_base_sell=0.03,
        tp_type_base_buy="tp_avg", tp_type_base_sell="tp_level_without_loss",
        # T-600 E1: SECONDS here (30 and 15 minutes in the .set), whole minutes by construction
        pause_on_close_base_buy=1800, pause_on_close_base_sell=900,
        # new (2026-07-11) GLOBAL fields
        gap_control="inc_lot",
        gap_max_stop_orders=5,
        gap_min_distance_from_market=6,
        min_time_step=30,
        candles_for_open_first_order=3,
        candles_for_open_first_order_open_close=False,
        candles_for_open_first_order_min_pips=5,
        candles_for_open_first_order_max_pips=25,
        revers_signal_to_open_first_order=False,
        vol_candle_max_size=20,
        vol_stop_trade_timing=90,
        take_profit_control_noloss_fixpips=4,
        close_all_orders_daily_hour=6, close_all_orders_daily_minute=30,
        trade_start_day=1, trade_start_hour=2, trade_start_minute=15,
        trade_end_day=5, trade_end_hour=20, trade_end_minute=45,
        intraday_first_order_window1_start_hour=8, intraday_first_order_window1_start_minute=0,
        intraday_first_order_window1_end_hour=10, intraday_first_order_window1_end_minute=0,
        intraday_stop_trade_window2_start_hour=22, intraday_stop_trade_window2_start_minute=0,
        intraday_stop_trade_window2_end_hour=23, intraday_stop_trade_window2_end_minute=59,
        # AccountGuards
        guard_no1order_by_drawdown_percent=10.0,
        guard_stop_trade_by_drawdown_percent=40.0,
        guard_stop_trade_by_drawdown_percent_off=20.0,
        guard_stop_trade_by_drawdown_money=5000.0,
        guard_stop_trade_by_drawdown_money_off=2000.0,
        guard_close_all_by_profit_percent=50.0,
        guard_close_all_by_profit_money=3000.0,
        guard_close_all_by_drawdown_percent=60.0,
        guard_close_all_by_drawdown_money=8000.0,
        guard_bite_by_drawdown_percent=30.0,
        guard_bite_interval_sec=120,
    )


_DYNAMIC_BASE = {
    "grid_step": "grid_step_base_pips",
    "take_proffit": "take_proffit_base_pips",
    "multi_lots_factor": "multi_lots_factor_base",
    "mult_stop": "mult_stop_base",
    "max_lot": "max_lot_base",
    "max_open_orders": "max_open_orders_base",
}


def test_export_round_trip_is_a_realistic_valid_config():
    """The kitchen-sink fixture itself must be a config a real campaign
    could produce (export_to_set has no obligation to make GARBAGE
    round-trip, only real configs) - guards against the fixture drifting
    into something validate() would reject as the field list grows."""
    assert _kitchen_sink_cfg().validate() == []


def test_export_round_trip_per_side_fields(tmp_path):
    """P3's core correctness test: convert(parse_set_file(export_to_set(cfg)))
    reconstructs every per-side field (dynamic base + PER_SIDE_STATIC_FIELDS)
    exactly, independently on buy and sell - not just "some value survived",
    every single mapped field, both sides."""
    cfg = _kitchen_sink_cfg()
    text = export_to_set(cfg)
    p = tmp_path / "export.set"
    p.write_text(text, encoding="utf-8")
    conv = convert(parse_set_file(str(p)))

    for eng_field, cfg_prefix in _DYNAMIC_BASE.items():
        for side, settings in (("buy", conv.long_settings), ("sell", conv.short_settings)):
            expected = getattr(cfg, f"{cfg_prefix}_{side}")
            actual = getattr(settings, eng_field)
            assert actual == pytest.approx(expected) if isinstance(expected, float) else actual == expected, \
                f"{side} {eng_field}: expected {expected!r}, got {actual!r}"

    for cfg_field, eng_field in PER_SIDE_STATIC_FIELDS.items():
        for side, settings in (("buy", conv.long_settings), ("sell", conv.short_settings)):
            expected = getattr(cfg, f"{cfg_field}_{side}")
            actual = getattr(settings, eng_field)
            assert actual == pytest.approx(expected) if isinstance(expected, float) else actual == expected, \
                f"{side} {cfg_field}/{eng_field}: expected {expected!r}, got {actual!r}"

    # reflect is always exported false - both sides genuinely independent,
    # not one mirroring the other by accident of a shared default
    assert conv.long_settings.grid_step != conv.short_settings.grid_step
    assert conv.trade_buy is True and conv.trade_sell is True


def test_export_round_trip_global_and_guard_fields(tmp_path):
    """Every new (2026-07-11) GLOBAL field + the candle-filter cluster +
    AccountGuards - all shared by both sides (the real EA has one value for
    the whole bot, see config.py's module docstring), so checking either
    side's reconstructed settings is sufficient; checked against BOTH here
    anyway since common-field application to both sides is itself part of
    what's being verified."""
    cfg = _kitchen_sink_cfg()
    text = export_to_set(cfg)
    p = tmp_path / "export.set"
    p.write_text(text, encoding="utf-8")
    conv = convert(parse_set_file(str(p)))

    for settings in (conv.long_settings, conv.short_settings):
        assert settings.gap_control == cfg.gap_control
        assert settings.gap_max_order_stop == cfg.gap_max_stop_orders
        assert settings.gap_min_pips_from_market == cfg.gap_min_distance_from_market
        assert settings.min_time_step == cfg.min_time_step
        assert settings.candles_for_open_first_order == cfg.candles_for_open_first_order
        assert settings.candles_for_open_first_order_open_close == cfg.candles_for_open_first_order_open_close
        assert settings.candles_for_open_first_order_min_pips == cfg.candles_for_open_first_order_min_pips
        assert settings.candles_for_open_first_order_max_pips == cfg.candles_for_open_first_order_max_pips
        assert settings.revers_signal_to_open_first_order == cfg.revers_signal_to_open_first_order
        assert settings.vol_candle_max_size == cfg.vol_candle_max_size
        assert settings.vol_stop_trade_timing == cfg.vol_stop_trade_timing
        assert settings.take_profit_control_noloss_fixpips == cfg.take_profit_control_noloss_fixpips
        assert settings.close_all_orders_daily_time == (cfg.close_all_orders_daily_hour,
                                                          cfg.close_all_orders_daily_minute)
        assert settings.trade_start_day == cfg.trade_start_day
        assert settings.trade_start_hour == cfg.trade_start_hour
        assert settings.trade_start_minute == cfg.trade_start_minute
        assert settings.trade_end_day == cfg.trade_end_day
        assert settings.trade_end_hour == cfg.trade_end_hour
        assert settings.trade_end_minute == cfg.trade_end_minute
        assert (8, 0, 10, 0) in settings.intraday_first_order_windows
        assert (22, 0, 23, 59) in settings.intraday_stop_trade_windows

    g = conv.guards
    assert g.no1order_by_drawdown_percent == pytest.approx(cfg.guard_no1order_by_drawdown_percent)
    assert g.stop_trade_by_drawdown_percent == pytest.approx(cfg.guard_stop_trade_by_drawdown_percent)
    assert g.stop_trade_by_drawdown_percent_off == pytest.approx(cfg.guard_stop_trade_by_drawdown_percent_off)
    assert g.stop_trade_by_drawdown_money == pytest.approx(cfg.guard_stop_trade_by_drawdown_money)
    assert g.stop_trade_by_drawdown_money_off == pytest.approx(cfg.guard_stop_trade_by_drawdown_money_off)
    assert g.close_all_by_profit_percent == pytest.approx(cfg.guard_close_all_by_profit_percent)
    assert g.close_all_by_profit_money == pytest.approx(cfg.guard_close_all_by_profit_money)
    assert g.close_all_by_drawdown_percent == pytest.approx(cfg.guard_close_all_by_drawdown_percent)
    assert g.close_all_by_drawdown_money == pytest.approx(cfg.guard_close_all_by_drawdown_money)
    assert g.bite_by_drawdown_percent == pytest.approx(cfg.guard_bite_by_drawdown_percent)
    assert g.bite_interval_sec == cfg.guard_bite_interval_sec


def test_export_round_trip_default_config_matches_defaults(tmp_path):
    """An untouched SupervisorConfig (every field at its EA-matching
    default) round-trips too - not just the kitchen-sink fixture. Also
    exercises the all-zero intraday-window path (no windows emitted at
    all, since 0/0/0/0 slots are skipped)."""
    cfg = SupervisorConfig(symbol="EURUSD")
    text = export_to_set(cfg)
    p = tmp_path / "export_default.set"
    p.write_text(text, encoding="utf-8")
    conv = convert(parse_set_file(str(p)))

    assert conv.long_settings.grid_step == cfg.grid_step_base_pips_buy
    assert conv.short_settings.grid_step == cfg.grid_step_base_pips_sell
    assert conv.long_settings.intraday_first_order_windows == []
    assert conv.short_settings.intraday_stop_trade_windows == []
    assert conv.guards.bite_interval_sec == cfg.guard_bite_interval_sec
    assert conv.unknown == []


def _minimal_kv_with_final_grid_date(epoch_seconds: int) -> str:
    """A minimal-but-valid Setka .set body (task #9's own known-inputs
    floor) with a single FinalGridDate value under test - see
    docs/TLAP_BACKLOG.md's T01 (the forum's recurring stale-FinalGridDate
    silent trap)."""
    return f"""main_settings_1_43_1010_11_29_22_04_2017=header
TradeSell=true
TradeBuy=true
S_GridStep=12
S_MinLot=0.01
S_Mult=1.5
S_TakeProffit=14
B_GridStep=16
B_TakeProffit=12
FinalGridDate={epoch_seconds}
"""


def test_final_grid_date_in_the_past_warns(tmp_path):
    past = int((datetime.now(timezone.utc) - timedelta(days=30)).timestamp())
    kv = parse_set_file(_write(tmp_path, _minimal_kv_with_final_grid_date(past)))
    conv = convert(kv)
    assert any("is in the past" in w for w in conv.warnings)


def test_final_grid_date_far_in_the_future_is_silent(tmp_path):
    far_future = int((datetime.now(timezone.utc) + timedelta(days=365 * 5)).timestamp())
    kv = parse_set_file(_write(tmp_path, _minimal_kv_with_final_grid_date(far_future)))
    conv = convert(kv)
    assert not any("FinalGridDate" in w for w in conv.warnings)


def test_final_grid_date_within_a_year_warns_going_stale(tmp_path):
    soon = int((datetime.now(timezone.utc) + timedelta(days=90)).timestamp())
    kv = parse_set_file(_write(tmp_path, _minimal_kv_with_final_grid_date(soon)))
    conv = convert(kv)
    assert any("less than 12 months" in w for w in conv.warnings)


def test_final_grid_date_absent_is_silent(tmp_path):
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "")
    kv = parse_set_file(_write(tmp_path, text))
    conv = convert(kv)
    assert not any("FinalGridDate" in w for w in conv.warnings)


def test_half_filled_new_position_pause_warns_and_is_dropped(tmp_path):
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
        + "NewPositionPause1Start=1785578400\n"
    conv = convert(parse_set_file(_write(tmp_path, text)))
    assert any("NewPositionPause1Start/End is only half-filled" in w for w in conv.warnings)
    assert conv.short_settings.new_position_pauses == []


def test_half_filled_trade_pause_warns(tmp_path):
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
        + "TradePause2End=1785585600\n"
    conv = convert(parse_set_file(_write(tmp_path, text)))
    assert any("TradePause2Start/End is only half-filled" in w for w in conv.warnings)


def test_fully_filled_pause_does_not_warn(tmp_path):
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
        + "NewPositionPause1Start=1785578400\nNewPositionPause1End=1785585600\n"
    conv = convert(parse_set_file(_write(tmp_path, text)))
    assert not any("half-filled" in w for w in conv.warnings)


def test_intraday_window_ending_before_it_starts_warns(tmp_path):
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
        + "IntraDay1StartHour=20\nIntraDay1EndHour=5\n"
    conv = convert(parse_set_file(_write(tmp_path, text)))
    assert any("ends before it starts" in w for w in conv.warnings)


def test_intraday_window_starting_at_midnight_does_not_warn(tmp_path):
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
        + "IntraDayStopTrade1StartHour=0\nIntraDayStopTrade1EndHour=8\n"
    conv = convert(parse_set_file(_write(tmp_path, text)))
    assert not any("ends before it starts" in w for w in conv.warnings)


def test_far_pending_orders_delete_zero_and_false_map_to_delete_none(tmp_path):
    for raw in ("0", "false"):
        text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
            + f"FarPendingOrdersDelete={raw}\n"
        conv = convert(parse_set_file(_write(tmp_path, text)))
        assert conv.short_settings.far_pending_orders_delete == "delete_none"
        assert conv.long_settings.far_pending_orders_delete == "delete_none"
        assert not any("FarPendingOrdersDelete" in w for w in conv.warnings)


def test_far_pending_orders_delete_nonzero_maps_with_a_prose_derived_warning(tmp_path):
    expected = {1: "delete_all_always", 2: "delete_far_on_max_open_orders",
                3: "delete_near_on_max_open_orders"}
    for code, mode in expected.items():
        text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
            + f"FarPendingOrdersDelete={code}\n"
        conv = convert(parse_set_file(_write(tmp_path, text)))
        assert conv.short_settings.far_pending_orders_delete == mode
        assert conv.long_settings.far_pending_orders_delete == mode
        assert any("prose-derived" in w for w in conv.warnings)


def test_far_pending_orders_delete_unknown_code_refuses(tmp_path):
    from python_bridge.set_converter import SetValueError
    text = _minimal_kv_with_final_grid_date(0).replace("FinalGridDate=0\n", "") \
        + "FarPendingOrdersDelete=7\n"
    with pytest.raises(SetValueError, match="FarPendingOrdersDelete"):
        convert(parse_set_file(_write(tmp_path, text)))


def test_vol_candle_tf_reaches_per_side_engine_settings():
    # task #105 2026-07-19 (EURCHF 64-vs-38 root cause): VolCandleTF sat in
    # _IGNORED, so the per-side EngineSettings kept the M1 default and every
    # direct-EngineSettings consumer ran the vol filter on the wrong TF.
    from python_bridge.set_converter import convert

    kv = {"S_GridStep": "10", "S_TakeProffit": "20", "VolCandleTF": "5",
          "VolCandleMaxSize": "5"}
    conv = convert(kv, strict=False)
    assert conv.vol_candle_tf_minutes == 5
    assert conv.short_settings.vol_candle_timeframe_minutes == 5
    assert conv.long_settings.vol_candle_timeframe_minutes == 5

    kv_default = {"S_GridStep": "10", "S_TakeProffit": "20"}
    conv_d = convert(kv_default, strict=False)
    assert conv_d.short_settings.vol_candle_timeframe_minutes == 1


def test_unknown_vol_candle_tf_warns():
    from python_bridge.set_converter import convert

    kv = {"S_GridStep": "10", "S_TakeProffit": "20", "VolCandleTF": "1440"}
    conv = convert(kv, strict=False)
    assert conv.short_settings.vol_candle_timeframe_minutes == 1
    assert any("VolCandleTF=1440" in w for w in conv.warnings)
