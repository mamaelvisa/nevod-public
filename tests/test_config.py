import json

import pytest

from python_bridge.config import (
    AUTHOR_RANGES,
    SEARCH_BANDS,
    SupervisorConfig,
    candle_filter_tester_inputs,
    global_tester_inputs,
    search_band,
)
from python_bridge.engine.settings import SUP_MAX_LOTS, SUP_MAX_MAX_LOT_COEF


def _valid_kwargs(**overrides):
    base = dict(
        symbol="EURUSD",
        grid_step_base_pips_buy=250, grid_step_base_pips_sell=250,
        take_proffit_base_pips_buy=180, take_proffit_base_pips_sell=180,
        multi_lots_factor_base_buy=1.35, multi_lots_factor_base_sell=1.35,
        mult_stop_base_buy=6, mult_stop_base_sell=6,
        max_lot_base_buy=8.0, max_lot_base_sell=8.0,
        adx_trend_threshold=30.0,
        adx_release_threshold=25.0,
    )
    base.update(overrides)
    return base


def test_default_config_is_valid():
    assert SupervisorConfig(symbol="EURUSD").validate() == []


def test_rejects_non_positive_grid_step():
    problems = SupervisorConfig(**_valid_kwargs(grid_step_base_pips_buy=0)).validate()
    assert any("grid_step_base_pips_buy" in p for p in problems)


def test_rejects_non_positive_take_proffit():
    problems = SupervisorConfig(**_valid_kwargs(take_proffit_base_pips_sell=-5)).validate()
    assert any("take_proffit_base_pips_sell" in p for p in problems)


def test_rejects_non_positive_multi_lots_factor():
    problems = SupervisorConfig(**_valid_kwargs(multi_lots_factor_base_buy=0.0)).validate()
    assert any("multi_lots_factor_base_buy" in p for p in problems)


def test_rejects_negative_mult_stop():
    problems = SupervisorConfig(**_valid_kwargs(mult_stop_base_sell=-1)).validate()
    assert any("mult_stop_base_sell" in p for p in problems)


def test_rejects_mult_stop_past_max_open_orders():
    """Mirrors the native EA's own valid_inte(S_MultStop, S_MultStop >= 0
    && S_MultStop <= S_MaxOpenOrders) - a mult_stop THAT SIDE's grid can
    never physically reach."""
    problems = SupervisorConfig(**_valid_kwargs(mult_stop_base_buy=20)).validate()
    assert any("mult_stop_base_buy" in p and "max_open_orders" in p for p in problems)


def test_rejects_negative_max_lot():
    problems = SupervisorConfig(**_valid_kwargs(max_lot_base_sell=-1.0)).validate()
    assert any("max_lot_base_sell" in p for p in problems)


def test_accepts_zero_max_lot_as_uncapped():
    problems = SupervisorConfig(**_valid_kwargs(max_lot_base_buy=0.0, max_lot_base_sell=0.0)).validate()
    assert problems == []


def test_rejects_release_threshold_not_below_trend_threshold():
    problems = SupervisorConfig(**_valid_kwargs(adx_trend_threshold=25.0, adx_release_threshold=25.0)).validate()
    assert any("adx_release_threshold" in p for p in problems)

    problems = SupervisorConfig(**_valid_kwargs(adx_trend_threshold=25.0, adx_release_threshold=30.0)).validate()
    assert any("adx_release_threshold" in p for p in problems)


def test_probe_fields_only_validated_when_use_probe_enabled():
    # bad probe fields, but use_probe=False - should be ignored
    problems = SupervisorConfig(
        **_valid_kwargs(use_probe=False, probe_level_threshold=0, probe_cut_multiplier=5.0)
    ).validate()
    assert problems == []


def test_rejects_bad_probe_level_threshold_when_probe_enabled():
    problems = SupervisorConfig(**_valid_kwargs(use_probe=True, probe_level_threshold=0)).validate()
    assert any("probe_level_threshold" in p for p in problems)


def test_rejects_probe_cut_multiplier_outside_zero_one_range():
    problems = SupervisorConfig(**_valid_kwargs(use_probe=True, probe_cut_multiplier=1.5)).validate()
    assert any("probe_cut_multiplier" in p for p in problems)

    problems = SupervisorConfig(**_valid_kwargs(use_probe=True, probe_cut_multiplier=0.0)).validate()
    assert any("probe_cut_multiplier" in p for p in problems)


def test_search_band_fx_default_covers_majors_and_jpy():
    # JPY 3-digit pairs deliberately land on the FX band: the project pip
    # convention (point*10 on 3/5-digit symbols) already normalizes them -
    # the EA author's own usdjpy/eurjpy sets use the same 12-20 pip values
    # as his eurusd/eurcad sets.
    for sym in ("EURUSD", "USDJPY", "EURJPY", "GBPJPY", "eurgbp", "AUDNZD"):
        assert search_band(sym) is SEARCH_BANDS["FX"]


def test_search_band_gold_matches_with_broker_suffixes():
    for sym in ("XAUUSD", "xauusd", "XAUUSD.m", "XAUUSDb"):
        assert search_band(sym) is SEARCH_BANDS["XAUUSD"]


def test_defaults_are_pip_scale_inside_the_fx_band():
    # the 2026-07-10 unit fix: 250/180 were EA POINTS pasted into
    # pip-denominated fields. The hardcoded defaults (and the probe's fixed
    # yardstick) must sit inside the FX search band, or "run on defaults"
    # means a config no campaign could ever have produced. Checked on BOTH
    # sides since the 2026-07-11 buy/sell split.
    cfg = SupervisorConfig(symbol="EURUSD")
    step_lo, step_hi = SEARCH_BANDS["FX"]["grid_step_base_pips"]
    tp_lo, tp_hi = SEARCH_BANDS["FX"]["take_proffit_base_pips"]
    for side in ("buy", "sell"):
        assert step_lo <= getattr(cfg, f"grid_step_base_pips_{side}") <= step_hi
        assert tp_lo <= getattr(cfg, f"take_proffit_base_pips_{side}") <= tp_hi
    assert step_lo <= cfg.probe_grid_step_pips <= step_hi
    assert tp_lo <= cfg.probe_take_profit_pips <= tp_hi


def test_load_best_raises_loudly_without_learned_config(tmp_path, monkeypatch):
    # until 2026-07-10 a missing setka_best_config_<symbol>.json silently
    # fell back to hardcoded defaults - a typo'd symbol traded parameters
    # nobody chose. Now it's an error naming the path and the way out.
    from python_bridge import write_command

    monkeypatch.setattr(write_command, "common_files_dir", lambda: str(tmp_path))
    with pytest.raises(FileNotFoundError, match="no learned config.*--no-learned-config"):
        SupervisorConfig.load_best("XAUUSD.m")


def test_load_best_still_loads_an_existing_learned_config(tmp_path, monkeypatch):
    from python_bridge import write_command

    monkeypatch.setattr(write_command, "common_files_dir", lambda: str(tmp_path))
    (tmp_path / "setka_best_config_EURUSD.json").write_text(
        json.dumps({"params": {"grid_step_base_pips_buy": 33, "take_proffit_base_pips_sell": 11}})
    )
    cfg = SupervisorConfig.load_best("EURUSD")
    assert cfg.grid_step_base_pips_buy == 33
    assert cfg.take_proffit_base_pips_sell == 11


def test_search_bands_stay_inside_bridge_clamps():
    # values outside grid_step/take_proffit min/max would be clamped by
    # policy.build_overrides before ever reaching the EA - a band edge
    # outside them would make optuna search regions that all collapse to
    # the same clamped value
    cfg = SupervisorConfig(symbol="X")
    for band in SEARCH_BANDS.values():
        step_lo, step_hi = band["grid_step_base_pips"]
        tp_lo, tp_hi = band["take_proffit_base_pips"]
        assert cfg.grid_step_min_pips <= step_lo < step_hi <= cfg.grid_step_max_pips
        assert cfg.take_proffit_min_pips <= tp_lo < tp_hi <= cfg.take_proffit_max_pips


def test_author_ranges_for_lot_fields_stay_inside_the_engine_safety_ceilings():
    # 2026-07-15 (STATE.md's "DEFAULT_ACTIVE_FIELDS margin-prunes ~100%"
    # finding): AUTHOR_RANGES used to sample MaxLotCoef/MinLot values 20-
    # 3000x wider than engine/settings.py's own downstream clamps
    # (SUP_MAX_MAX_LOT_COEF/SUP_MAX_LOTS) - a bare campaign (no --tune)
    # sampling DEFAULT_ACTIVE_FIELDS spent nearly its whole budget on
    # values margin_check.check_both_sides() was always going to reject.
    # This locks the fix in place - a future AUTHOR_RANGES edit that
    # widens either range back past the engine ceiling should fail loudly
    # here instead of silently reintroducing the near-total-pruning bug.
    max_lot_lo, max_lot_hi = AUTHOR_RANGES["MaxLotCoef"]
    assert max_lot_hi <= SUP_MAX_MAX_LOT_COEF

    min_lot_lo, min_lot_hi = AUTHOR_RANGES["MinLot"]
    assert min_lot_hi <= SUP_MAX_LOTS


# --- MT5 [TesterInputs] emission for the new GLOBAL fields (2026-07-11) ----

def test_candle_filter_tester_inputs_always_emits_all_five_unconditionally():
    # 0/disabled is the untouched default AND the value emitted here - still
    # unconditional (the safety-belt reasoning: an already-open Tester
    # Settings tab can carry a stale nonzero value from a prior pass)
    out = candle_filter_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert out == {
        "CandlesToOpen1Order": 0,
        "CandlesToOpen1Order_OpenClose": "true",
        "CandlesToOpen1Order_MinPips": 4,
        "CandlesToOpen1Order_MaxPips": 20,
        "ReversSignalToOpen1Order": "true",
    }


def test_candle_filter_tester_inputs_reflects_a_tuned_filter():
    cfg = SupervisorConfig(symbol="EURUSD", candles_for_open_first_order=3,
                           candles_for_open_first_order_open_close=False)
    out = candle_filter_tester_inputs(cfg)
    assert out["CandlesToOpen1Order"] == 3
    assert out["CandlesToOpen1Order_OpenClose"] == "false"


def test_global_tester_inputs_always_explicit_even_when_untouched():
    """2026-07-11 incident: a diff-based version of this function left
    fields unset when a trial didn't touch them, and the already-open
    Tester Settings tab supplied a stale value from an EARLIER, unrelated
    test - one combination silently failed the EA's own OnInit
    consistency check, running the whole pass to zero trades with no
    error. Every field is unconditional now - an untouched config still
    emits its own (EA-matching) default for every one of them, so the
    Settings tab never gets a chance to leak anything in."""
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert out["GapControl"] == 2  # "op_stop", the EA default
    assert out["VolCandleMaxSize"] == 15
    assert out["CloseAllOrders_EveryDay_Hour"] == 0
    assert out["IntraDay1StartHour"] == 0
    assert out["IntraDayStopTrade2EndMinute"] == 0
    assert out["BiteOrder_IntervalSec"] == 90
    assert len(out) > 30  # every field present, not just the touched ones


def test_global_tester_inputs_sends_vol_candle_tf_as_enum_timeframes():
    """T-110 (2026-08-18): VolCandleTF was NEVER sent, so the tester ran
    whatever the previous pass left on the panel. The 08-18 EURUSD control
    inherited VolCandleTF=30, measured the vol filter on an M30 candle
    (240..283 points against the 150-point cap), took a 21-minute pause
    python never took, and the displaced reopen became a 15-knee hang worth
    -999.36. The unit trap is the second half of the defect: the config
    stores MINUTES, the EA input is ENUM_TIMEFRAMES, and they are equal
    only up to M30 - a plain copy would send 60 where PERIOD_H1=16385
    belongs. An unmappable minute count must refuse loudly."""
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert out["VolCandleTF"] == 1  # M1, the default, always explicit
    cfg = SupervisorConfig(symbol="EURUSD")
    cfg.vol_candle_tf_minutes = 30
    assert global_tester_inputs(cfg)["VolCandleTF"] == 30
    cfg.vol_candle_tf_minutes = 60
    assert global_tester_inputs(cfg)["VolCandleTF"] == 16385  # PERIOD_H1
    cfg.vol_candle_tf_minutes = 7
    with pytest.raises(ValueError):
        global_tester_inputs(cfg)


def test_global_tester_inputs_emits_gap_control_as_the_real_enum_code():
    cfg = SupervisorConfig(symbol="EURUSD", gap_control="no_gap")
    assert global_tester_inputs(cfg)["GapControl"] == 0
    cfg = SupervisorConfig(symbol="EURUSD", gap_control="inc_lot")
    assert global_tester_inputs(cfg)["GapControl"] == 1


def test_global_tester_inputs_emits_close_all_daily_as_a_pair():
    cfg = SupervisorConfig(symbol="EURUSD", close_all_orders_daily_hour=21, close_all_orders_daily_minute=30)
    out = global_tester_inputs(cfg)
    assert out["CloseAllOrders_EveryDay_Hour"] == 21
    assert out["CloseAllOrders_EveryDay_Minute"] == 30


def test_global_tester_inputs_emits_intraday_window_with_real_ea_field_names():
    cfg = SupervisorConfig(symbol="EURUSD", intraday_first_order_window1_start_hour=8,
                           intraday_first_order_window1_end_hour=17)
    out = global_tester_inputs(cfg)
    assert out["IntraDay1StartHour"] == 8
    assert out["IntraDay1EndHour"] == 17
    assert out["IntraDay2StartHour"] == 0  # untouched slot is still present, at 0/disabled


def test_global_tester_inputs_covers_all_ten_intraday_window_slots():
    # 2026-07-12: expanded from 2 slots to all 10 the EA actually declares
    # (defines.mqh's input_intraday(1)..(10)/input_stoptrade(1)..(10)).
    cfg = SupervisorConfig(symbol="EURUSD", intraday_first_order_window10_start_hour=3,
                           intraday_stop_trade_window7_end_minute=45)
    out = global_tester_inputs(cfg)
    assert out["IntraDay10StartHour"] == 3
    assert out["IntraDayStopTrade7EndMinute"] == 45
    for n in range(1, 11):
        assert f"IntraDay{n}StartHour" in out
        assert f"IntraDayStopTrade{n}StartHour" in out


def test_intraday_windows_methods_pick_up_slots_past_2():
    cfg = SupervisorConfig(symbol="EURUSD", intraday_first_order_window10_start_hour=3,
                           intraday_first_order_window10_end_hour=4)
    assert (3, 0, 4, 0) in cfg.intraday_first_order_windows()

    cfg = SupervisorConfig(symbol="EURUSD", intraday_stop_trade_window9_start_hour=5,
                           intraday_stop_trade_window9_end_hour=6)
    assert (5, 0, 6, 0) in cfg.intraday_stop_trade_windows()


def test_validate_range_checks_reach_slots_past_2():
    problems = SupervisorConfig(symbol="EURUSD", intraday_first_order_window10_start_hour=24).validate()
    assert any("intraday_first_order_window10_start_hour" in p for p in problems)

    problems = SupervisorConfig(symbol="EURUSD", intraday_stop_trade_window5_end_minute=60).validate()
    assert any("intraday_stop_trade_window5_end_minute" in p for p in problems)


def test_global_tester_inputs_emits_guards():
    cfg = SupervisorConfig(symbol="EURUSD", guard_close_all_by_drawdown_percent=40.0,
                           guard_bite_interval_sec=120)
    out = global_tester_inputs(cfg)
    assert out["CloseAllOrders_ByDrawdownPercent"] == 40.0
    assert out["BiteOrder_IntervalSec"] == 120


def test_global_tester_inputs_emits_gap_ladder_shape_and_weekly_window():
    # 2026-07-11 identity-audit follow-up: the engine already implemented
    # GapMaxStopOrders/GapMinDistanceFromMarket and the weekly trade window
    # correctly at the EA's shipped defaults - they just weren't reachable
    # from SupervisorConfig, nor force-emitted (same stale-Settings-tab
    # risk class as everything else in this function).
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert out["GapMaxStopOrders"] == 3
    assert out["GapMinDistanceFromMarket"] == 4
    assert out["TradeStartDay"] == 0
    assert out["TradeStartHour"] == 0
    assert out["TradeStartMinute"] == 0
    assert out["TradeEndDay"] == 6
    assert out["TradeEndHour"] == 12
    assert out["TradeEndMinute"] == 0


def test_validate_rejects_a_reversed_weekly_trade_window():
    problems = SupervisorConfig(symbol="EURUSD", trade_start_day=6, trade_end_day=0).validate()
    assert any("trade_start_day" in p and "trade_end_day" in p for p in problems)


def test_global_tester_inputs_emits_min_time_step():
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert out["MinTimeStep"] == 0
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD", min_time_step=45))
    assert out["MinTimeStep"] == 45


def test_validate_rejects_negative_min_time_step():
    problems = SupervisorConfig(symbol="EURUSD", min_time_step=-1).validate()
    assert any("min_time_step" in p for p in problems)


def test_validate_rejects_out_of_range_gap_ladder_and_weekly_window_fields():
    problems = SupervisorConfig(symbol="EURUSD", gap_max_stop_orders=-1).validate()
    assert any("gap_max_stop_orders" in p for p in problems)

    problems = SupervisorConfig(symbol="EURUSD", trade_start_hour=24).validate()
    assert any("trade_start_hour" in p for p in problems)

    problems = SupervisorConfig(symbol="EURUSD", trade_end_minute=60).validate()
    assert any("trade_end_minute" in p for p in problems)

    problems = SupervisorConfig(symbol="EURUSD", trade_start_day=7).validate()
    assert any("trade_start_day" in p for p in problems)


def test_per_side_tester_inputs_converts_tp_type_to_the_real_int_enum_code():
    # TakeProffitType is an MT5 int enum (0=tp_avg, 1=tp_level_without_loss)
    # - the SupervisorConfig field is the human-readable string; emitting
    # the string verbatim into [TesterInputs] would be silently wrong.
    from python_bridge.config import per_side_tester_inputs

    cfg = SupervisorConfig(symbol="EURUSD", tp_type_base_buy="tp_avg", tp_type_base_sell="tp_level_without_loss")
    out = per_side_tester_inputs(cfg)
    assert out["B_TakeProffitType"] == 0
    assert out["S_TakeProffitType"] == 1

# --------------------------------------------------------------------------
# T-111: перепись панельных входов. Три инцидента одного класса за месяц
# (ReflectSellSettingsToBuy 07-11, MaxSpreadStopTradingTimining T-071,
# VolCandleTF T-110) доказали: вход, который мы не шлём, тестер берёт из
# панели, где стоит значение ПРОШЛОГО прохода. Эти тесты держат инвариант
# "каждое поле панели либо шлётся, либо названо заголовком группы".
# --------------------------------------------------------------------------

_PANEL_DUMP = "scripts/_verify_9e0776c0_agentlog.log"  # July dump, in git
_GROUP_HEADER_SUFFIX = "_1_43_1065_23_34_12_04_2017"


def _panel_input_names():
    import os, re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    raw = open(os.path.join(root, _PANEL_DUMP), "rb").read()
    names = set()
    for line in raw.decode("utf-16", errors="replace").splitlines():
        m = re.search(r"Tester	  (\w+)=", line)
        if m:
            names.add(m.group(1))
    return names


def _sent_input_names(cfg):
    """Имена, которые реально уезжают в [TesterInputs] - через НАСТОЯЩИЙ
    сборщик блоба, а не через копию его жёсткого списка в тесте."""
    import re
    from datetime import datetime
    from python_bridge.config import (candle_filter_tester_inputs,
                                      global_tester_inputs,
                                      per_side_tester_inputs)
    from python_bridge.optimize_supervisor_config import _build_settings_blob
    blob = _build_settings_blob(
        "release5", cfg.symbol, "H1",
        datetime(2025, 1, 1), datetime(2025, 6, 1),
        "census.jsonl", 10000.0, "USD", 500, 4,
        max_spread=50, final_grid_date="1748736000",
        stop_trade_by_drawdown_percent=0,
        no1_order_by_drawdown_percent=0,
        close_all_orders_by_drawdown_percent=0.0,
        per_side_inputs=per_side_tester_inputs(cfg),
        global_inputs={**candle_filter_tester_inputs(cfg),
                       **global_tester_inputs(cfg)},
    )
    tail = blob.split("[TesterInputs]", 1)[1]
    return set(re.findall(r"^(\w+)=", tail, re.M))


def test_every_panel_input_is_sent_or_named():
    """Каждый из 268 входов панели советника либо отправляется явно, либо
    является заголовком группы (sinput-разделитель с версионным суффиксом).
    Новое поле панели или выпавшее из отправки старое роняет этот тест,
    и решение по нему записывается в config._T111_FIXED_EA_INPUTS."""
    panel = _panel_input_names()
    assert len(panel) >= 260, "дамп панели не распарсился - не тот файл?"
    sent = _sent_input_names(SupervisorConfig(symbol="EURUSD"))
    missing = sorted(n for n in panel - sent
                     if not n.endswith(_GROUP_HEADER_SUFFIX))
    assert missing == [], (
        f"поля панели, которые не шлёт никто (унаследуются от прошлого "
        f"прохода): {missing}")


def test_census_test_can_fail():
    """Прибор обязан уметь провалиться: убираем одно поле из отправки и
    требуем, чтобы перепись это увидела."""
    panel = _panel_input_names()
    sent = _sent_input_names(SupervisorConfig(symbol="EURUSD"))
    crippled = sent - {"VolCandleTF"}
    missing = [n for n in panel - crippled
               if not n.endswith(_GROUP_HEADER_SUFFIX)]
    assert missing == ["VolCandleTF"]


def test_global_tester_inputs_sends_open_first_order_tf_as_enum_timeframes():
    """T-111: буквально тот же класс, что VolCandleTF (T-110) - таймфрейм
    ПЕРВОГО свечного фильтра, минуты конфига против ENUM_TIMEFRAMES входа."""
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert out["OpenFirstOrderTF"] == 1          # M1, the engine's own frame
    out = global_tester_inputs(
        SupervisorConfig(symbol="EURUSD", candle_filter_tf_minutes=60))
    assert out["OpenFirstOrderTF"] == 16385      # PERIOD_H1, не 60
    import pytest as _pytest
    with _pytest.raises(ValueError, match="OpenFirstOrderTF"):
        global_tester_inputs(
            SupervisorConfig(symbol="EURUSD", candle_filter_tf_minutes=7))


def test_global_tester_inputs_sends_trade_side_switches_from_config():
    out = global_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert (out["TradeBuy"], out["TradeSell"]) == ("true", "true")
    out = global_tester_inputs(
        SupervisorConfig(symbol="EURUSD", trade_sell=False))
    assert (out["TradeBuy"], out["TradeSell"]) == ("true", "false")

