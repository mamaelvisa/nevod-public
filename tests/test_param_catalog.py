# -*- coding: utf-8 -*-
"""search_space.py::param_catalog() - the MT5-style optimization parameter
picker's data source (2026-07-12, GUI request). Real values, not mocks:
covers every field TUNABLE_FIELDS actually has."""
from __future__ import annotations

from python_bridge.config import SupervisorConfig, TUNABLE_FIELDS
from python_bridge.search_space import (
    _ARCHIVED_FIELDS, param_catalog, setka_incompatibility_reasons)


def test_covers_every_tunable_field_exactly_once():
    # param_catalog() sorts by real Setka .set-file order (2026-07-12), not
    # TUNABLE_FIELDS' own declaration order - checks set equality, not
    # sequence equality (a separate test below covers the real ordering).
    # ADX fields were ARCHIVED from the picker/optimization (task #20,
    # 2026-07-24) - the engine gate config field still EXISTS, it is just no
    # longer offered for tuning - so the picker covers TUNABLE_FIELDS minus
    # the archived set, and archived fields must be absent entirely.
    rows = param_catalog("EURUSD")
    fields = [r["field"] for r in rows]
    assert sorted(fields) == sorted(set(TUNABLE_FIELDS) - set(_ARCHIVED_FIELDS))
    assert len(fields) == len(set(fields))
    assert not (set(fields) & set(_ARCHIVED_FIELDS))


def test_every_field_has_bounds_or_choices():
    rows = param_catalog("EURUSD")
    unresolved = [r["field"] for r in rows if r["lo"] is None and r["choices"] is None]
    assert unresolved == []


def test_numeric_field_reports_real_bounds_and_current_value():
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    row = rows["grid_step_base_pips_buy"]
    assert row["type"] == "int"
    assert row["choices"] is None
    assert row["lo"] < row["hi"]
    assert row["lo"] <= row["current"] <= row["hi"]
    assert row["ea_name"] == "GridStep"


def test_boolean_field_reports_choices_not_bounds():
    # use_adx_gate was archived from the picker (task #20) - use another real
    # boolean tunable to prove bool fields report choices, not bounds.
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    row = rows["revers_signal_to_open_first_order"]
    assert row["type"] == "bool"
    assert row["choices"] == [True, False]
    assert row["lo"] is None and row["hi"] is None


def test_enum_field_reports_real_choice_set():
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    row = rows["tp_type_base_buy"]
    assert row["choices"] == ["tp_avg", "tp_level_without_loss"]
    assert row["current"] in row["choices"]


def test_special_cased_probe_fields_have_documented_bounds():
    # ADX bounds used to be asserted here too; ADX is archived from the picker
    # (task #20), so only the probe fields remain special-cased.
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    assert "adx_trend_threshold" not in rows
    assert rows["probe_level_threshold"]["lo"] == 1
    assert rows["probe_level_threshold"]["hi"] == 8


def test_symbol_changes_bounds_for_search_band_fields():
    eur = {r["field"]: r for r in param_catalog("EURUSD")}
    xau = {r["field"]: r for r in param_catalog("XAUUSD")}
    # grid_step_base_pips is one of the 4 SEARCH_BANDS-segmented fields -
    # its bounds are expected to differ by symbol (pip scale differs wildly
    # between EURUSD and XAUUSD) - confirms param_catalog() actually
    # threads `symbol` through to _bounds_for(), not just accepting and
    # ignoring the argument.
    assert eur["grid_step_base_pips_buy"]["lo"] != xau["grid_step_base_pips_buy"]["lo"] \
        or eur["grid_step_base_pips_buy"]["hi"] != xau["grid_step_base_pips_buy"]["hi"]


def test_baseline_overrides_current_value():
    from python_bridge.config import SupervisorConfig
    custom = SupervisorConfig(symbol="EURUSD", timeframe="H1")
    custom.grid_step_base_pips_buy = 999
    rows = {r["field"]: r for r in param_catalog("EURUSD", baseline=custom)}
    assert rows["grid_step_base_pips_buy"]["current"] == 999


def test_setka_name_has_real_side_prefix():
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    assert rows["grid_step_base_pips_sell"]["setka_name"] == "S_GridStep"
    assert rows["grid_step_base_pips_buy"]["setka_name"] == "B_GridStep"
    # global (non-per-side) field - no S_/B_ prefix
    assert rows["gap_control"]["setka_name"] == "GapControl"


def test_nevod_only_fields_have_no_setka_name_and_own_category():
    from python_bridge.search_space import NEVOD_ONLY_CATEGORY
    # ADX fields (also Nevod-only) are archived from the picker (task #20) -
    # the probe fields are the Nevod-only survivors still offered for tuning.
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    for f in ("probe_level_threshold", "probe_cut_multiplier"):
        assert rows[f]["setka_name"] is None
        assert rows[f]["category"] == NEVOD_ONLY_CATEGORY


def test_rows_are_sorted_sell_before_buy_within_a_category():
    rows = param_catalog("EURUSD")
    idx = {r["field"]: i for i, r in enumerate(rows)}
    assert idx["grid_step_base_pips_sell"] < idx["grid_step_base_pips_buy"]


def test_rows_are_grouped_into_contiguous_categories():
    # once a category ends it must never reappear later - proves the sort
    # is a stable single pass through _SETKA_ORDER, not just "close enough".
    rows = param_catalog("EURUSD")
    seen = []
    for r in rows:
        if not seen or seen[-1] != r["category"]:
            assert r["category"] not in seen, f"category {r['category']!r} reappeared non-contiguously"
            seen.append(r["category"])


def test_guards_category_ordered_before_grid_category():
    rows = param_catalog("EURUSD")
    idx = {r["field"]: i for i, r in enumerate(rows)}
    assert idx["guard_no1order_by_drawdown_percent"] < idx["grid_step_base_pips_buy"]


def test_intraday_window_fields_resolve_real_setka_names_and_order():
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    assert rows["intraday_first_order_window1_start_hour"]["setka_name"] == "IntraDay1StartHour"
    assert rows["intraday_stop_trade_window10_end_minute"]["setka_name"] == "IntraDayStopTrade10EndMinute"
    idx = {r["field"]: i for i, r in enumerate(param_catalog("EURUSD"))}
    assert idx["intraday_first_order_window1_start_hour"] < idx["intraday_stop_trade_window1_start_hour"]


def test_setka_incompatibility_default_config_flags_adx_gate_and_vol_ratio():
    # use_adx_gate defaults to True AND vol_ratio_min/max default to
    # 0.5/3.0 (config.py) - the common case is genuinely incompatible on
    # BOTH axes, not a rare edge case (task #62/#96 follow-up, 2026-07-18:
    # vol_ratio's own default range is exactly this kind of "common case").
    cfg = SupervisorConfig(symbol="EURUSD", timeframe="H1")
    reasons = setka_incompatibility_reasons(cfg)
    assert len(reasons) == 2
    assert any("ADX" in r for r in reasons)
    assert any("vol_ratio" in r for r in reasons)


def test_setka_incompatibility_clears_when_adx_gate_off_and_vol_ratio_pinned():
    cfg = SupervisorConfig(symbol="EURUSD", timeframe="H1")
    cfg.use_adx_gate = False
    cfg.vol_ratio_min = 1.0
    cfg.vol_ratio_max = 1.0
    assert setka_incompatibility_reasons(cfg) == []


def test_setka_incompatibility_flags_vol_ratio_alone():
    # ADX gate off + probe off but vol_ratio left at its default (unpinned)
    # range - task #62/#96 follow-up: this is the exact combination that
    # let a GBPJPY card look "MT5-compatible" under the old two-field
    # check while diverging from real MT5 by -95%.
    cfg = SupervisorConfig(symbol="EURUSD", timeframe="H1")
    cfg.use_adx_gate = False
    reasons = setka_incompatibility_reasons(cfg)
    assert len(reasons) == 1
    assert "vol_ratio" in reasons[0]


def test_setka_incompatibility_flags_probe_mode():
    cfg = SupervisorConfig(symbol="EURUSD", timeframe="H1")
    cfg.use_adx_gate = False
    cfg.use_probe = True
    cfg.vol_ratio_min = 1.0
    cfg.vol_ratio_max = 1.0
    reasons = setka_incompatibility_reasons(cfg)
    assert len(reasons) == 1
    assert "робн" in reasons[0]  # "Пробный" - avoids fragile exact-string match on encoding-sensitive Cyrillic
