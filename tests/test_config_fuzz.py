# -*- coding: utf-8 -*-
"""Fuzz-testing request (2026-07-11): SupervisorConfig is a plain dataclass -
Python does NOT enforce its own type hints at construction or on attribute
assignment, so e.g. SupervisorConfig(mult_start_base_buy=1.486) was accepted
silently even though the real EA field it feeds (S_MultStart, logic/
defines.mqh) is declared `int` and simply cannot hold a fraction. Two
distinct failure modes existed before config._type_problems()/validate()'s
rebind fix:
  1. garbage silently accepted (wrong decimal granularity, wrong enum
     string, a bool where a number was expected, ...)
  2. garbage NOT accepted, but validate() itself CRASHED trying to do
     arithmetic (`<= 0`, `> max_open`, ...) on a string/None/NaN instead of
     returning a problem message like its own docstring promises.

Every case below must land in a THIRD state: validate() returns without
raising, and the garbage field's own problem is in the list."""
import math

import pytest

from python_bridge.config import SupervisorConfig
import dataclasses


GARBAGE_VALUES = (
    1.486,                  # fraction on what may be an int-only EA field
    "мусор",                # Cyrillic garbage
    "漢字",                  # CJK garbage
    "1,056668",             # RU decimal-comma typo, still a string either way
    True,                   # bool where a number is expected
    False,
    None,
    float("nan"),
    float("inf"),
    float("-inf"),
    10 ** 12,                # absurdly large integer
    -10 ** 12,               # absurdly large negative
    [],                      # wrong container type entirely
    {},
)


def test_default_config_has_no_type_problems():
    assert SupervisorConfig(symbol="EURUSD").validate() == []


@pytest.mark.parametrize("value", GARBAGE_VALUES, ids=repr)
def test_mult_start_int_field_rejects_all_garbage_except_whole_floats(value):
    # S_MultStart/B_MultStart (logic/defines.mqh) is `int` - the user's own
    # example ("мульт 1.486 невозможен").
    cfg = SupervisorConfig(symbol="EURUSD", mult_start_base_buy=value)
    problems = cfg.validate()  # must not raise
    is_whole_float = isinstance(value, float) and not isinstance(value, bool) \
        and math.isfinite(value) and value.is_integer()
    if is_whole_float:
        assert not any("mult_start_base_buy" in p for p in problems)
    else:
        assert any("mult_start_base_buy" in p for p in problems), (value, problems)


def test_whole_number_float_on_an_int_field_is_accepted_not_fuzz():
    # 3.0 is a harmless equivalent of 3 (e.g. round-tripped through JSON
    # arithmetic) - the ask is about real fractions, not this.
    cfg = SupervisorConfig(symbol="EURUSD", mult_start_base_buy=3.0)
    assert cfg.validate() == []


def test_fraction_on_a_genuine_double_ea_field_is_valid_not_fuzz():
    # multi_lots_factor_base_{buy,sell} is the live override of S_Mult/
    # B_Mult (logic/defines.mqh: `INPUT double S_Mult = 1.4`) - a REAL
    # continuous EA field. The same 1.486 that must be rejected on
    # mult_start_base_buy (an int field) must be ACCEPTED here - the fix
    # discriminates by the EA's own declared type, not just "reject all
    # decimals".
    cfg = SupervisorConfig(symbol="EURUSD", multi_lots_factor_base_buy=1.486)
    assert cfg.validate() == []


@pytest.mark.parametrize("value", GARBAGE_VALUES, ids=repr)
def test_every_int_field_rejects_non_whole_garbage_without_crashing(value):
    is_whole_float = isinstance(value, float) and not isinstance(value, bool) \
        and math.isfinite(value) and value.is_integer()
    if is_whole_float:
        pytest.skip("not fuzz for an int field")
    if isinstance(value, int) and not isinstance(value, bool):
        # a real (if absurdly large) int is not a TYPE problem - whether a
        # given field also has an upper-bound RANGE check is a separate,
        # per-field question (not every housekeeping field like `bars` or
        # `adx_period` claims one; max_open_orders_base_* does, see
        # test_absurdly_large_max_open_orders_is_caught_by_the_existing_
        # range_check below) - out of scope for this type-only assertion.
        pytest.skip("magnitude is a range question, not a type question")
    for f in dataclasses.fields(SupervisorConfig):
        if f.type != "int":
            continue
        cfg = SupervisorConfig(symbol="EURUSD", **{f.name: value})
        problems = cfg.validate()  # must not raise
        assert any(f.name in p for p in problems), (f.name, value, problems)


@pytest.mark.parametrize("value", ["мусор", "漢字", True, False, None, [], {}, 1, 1.0])
def test_every_float_field_rejects_non_numeric_garbage_without_crashing(value):
    for f in dataclasses.fields(SupervisorConfig):
        if f.type != "float":
            continue
        cfg = SupervisorConfig(symbol="EURUSD", **{f.name: value})
        problems = cfg.validate()  # must not raise
        is_numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
        if is_numeric:
            assert not any(f"{f.name} must be a real number" in p for p in problems)
        else:
            assert any(f.name in p for p in problems), (f.name, value, problems)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_every_float_field_rejects_non_finite_values(value):
    for f in dataclasses.fields(SupervisorConfig):
        if f.type != "float":
            continue
        cfg = SupervisorConfig(symbol="EURUSD", **{f.name: value})
        problems = cfg.validate()
        assert any(f.name in p for p in problems), (f.name, value, problems)


@pytest.mark.parametrize("value", ["мусор", "漢字", 1, 1.0, None, [], {}])
def test_every_bool_field_rejects_non_bool_garbage_without_crashing(value):
    for f in dataclasses.fields(SupervisorConfig):
        if f.type != "bool":
            continue
        cfg = SupervisorConfig(symbol="EURUSD", **{f.name: value})
        problems = cfg.validate()  # must not raise
        assert any(f.name in p for p in problems), (f.name, value, problems)


def test_gap_control_enum_rejects_garbage_and_reports_valid_choices():
    cfg = SupervisorConfig(symbol="EURUSD", gap_control="мусор")
    problems = cfg.validate()
    assert any("gap_control" in p and "op_stop" in p for p in problems)


def test_tp_type_enum_rejects_garbage_on_either_side():
    cfg = SupervisorConfig(symbol="EURUSD", tp_type_base_buy="漢字")
    assert any("tp_type_base_buy" in p for p in cfg.validate())
    cfg = SupervisorConfig(symbol="EURUSD", tp_type_base_sell="not_a_real_mode")
    assert any("tp_type_base_sell" in p for p in cfg.validate())


def test_absurdly_large_max_open_orders_is_caught_by_the_existing_range_check():
    # not a type problem (it IS a real int) - the pre-existing native
    # ceiling (margin_check.NATIVE_MAX_OPEN_ORDERS) must still catch it.
    cfg = SupervisorConfig(symbol="EURUSD", max_open_orders_base_buy=10 ** 9)
    assert any("max_open_orders_base_buy" in p for p in cfg.validate())


def test_str_field_rejects_non_string_garbage():
    cfg = SupervisorConfig(symbol="EURUSD", tp_type_base_buy=1.486)
    assert any("tp_type_base_buy" in p for p in cfg.validate())


def test_optional_str_field_accepts_none_and_rejects_other_garbage():
    cfg = SupervisorConfig(symbol="EURUSD", command_file_name=None)
    assert not any("command_file_name" in p for p in cfg.validate())
    cfg = SupervisorConfig(symbol="EURUSD", command_file_name=1.486)
    assert any("command_file_name" in p for p in cfg.validate())


def test_validate_never_raises_on_the_full_garbage_matrix():
    """Broadest possible net: every (field, garbage) combination across the
    whole dataclass must return a list, never raise - this is the actual
    "бомбёжка" the user asked for, not just the type-annotated subset
    above."""
    for f in dataclasses.fields(SupervisorConfig):
        for value in GARBAGE_VALUES:
            kwargs = {"symbol": "EURUSD", f.name: value}  # f.name may BE "symbol" - overwrite, don't duplicate
            cfg = SupervisorConfig(**kwargs)
            problems = cfg.validate()
            assert isinstance(problems, list)


def test_negative_step_and_mult_corrections_are_valid_per_vendor_table():
    # v1.54 vendor param table: grid_*_add_pips / multi_lots_level*_corr /
    # mult4_add "может быть =0, >0 и даже <0" - a negative correction slows
    # the ladder, a real community-set value (AUDCHF MultCorrLevel3=-0.05).
    # validate() rejecting them (2026-07-19) failed real sets in the year
    # campaign; the optimizer's own no-negative constraint lives in
    # search_space, not validate().
    from python_bridge.config import SupervisorConfig
    # int pip fields take negative WHOLE numbers; float mult-corr fields
    # take negative fractions (the AUDCHF MultCorrLevel3=-0.05 real case)
    int_fields = ("grid_add_pips_base", "grid_level2_add_pips_base",
                  "grid_level3_add_pips_base")
    float_fields = ("multi_lots_level2_corr_base", "multi_lots_level3_corr_base",
                    "mult4_add_base")
    for field in int_fields:
        for side in ("buy", "sell"):
            cfg = SupervisorConfig(symbol="EURUSD", **{f"{field}_{side}": -5})
            assert not any(field in p for p in cfg.validate()), (field, side)
    for field in float_fields:
        for side in ("buy", "sell"):
            cfg = SupervisorConfig(symbol="EURUSD", **{f"{field}_{side}": -0.05})
            assert not any(field in p for p in cfg.validate()), (field, side)
    # gap distances stay non-negative
    cfg = SupervisorConfig(symbol="EURUSD", gap_min_pips_base_buy=-5)
    assert any("gap_min_pips" in p for p in cfg.validate())
