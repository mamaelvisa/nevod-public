# -*- coding: utf-8 -*-
"""GUI parameter-picker custom bounds (2026-07-25, user chose "A"): the picker's
Старт/Конец must REALLY override AUTHOR_RANGES in the optimizer, not just be
captured for display. field_bounds flows suggest_config -> _suggest_one, and
--field-bounds parses on the CLI side."""
from python_bridge.search_space import _bounds_for, suggest_config
from python_bridge.optimize_supervisor_config_fast import _parse_field_bounds, _parse_field_overrides

_WEEKLY = ("trade_start_day", "trade_end_day", "trade_start_hour",
           "trade_end_hour", "trade_start_minute", "trade_end_minute")

FIELD = "grid_step_base_pips_buy"  # a generic numeric field (goes through _suggest_one)


class _StubTrial:
    """Records the (lo, hi) each field is sampled over."""
    def __init__(self):
        self.ranges = {}

    def suggest_int(self, name, lo, hi):
        self.ranges[name] = (lo, hi)
        return lo

    def suggest_float(self, name, lo, hi):
        self.ranges[name] = (lo, hi)
        return lo

    def suggest_categorical(self, name, choices):
        return choices[0]


def _sample_range(field_bounds):
    t = _StubTrial()
    suggest_config(t, "EURUSD", "H1", False, active_fields=(FIELD,), field_bounds=field_bounds)
    return t.ranges[FIELD]


def test_custom_bounds_override_author_ranges():
    lo, hi = _sample_range({FIELD: (10.0, 40.0)})
    assert (lo, hi) == (10, 40)


def test_default_uses_author_ranges():
    default = _bounds_for(FIELD, "EURUSD")
    lo, hi = _sample_range(None)
    assert (lo, hi) == (int(default[0]) if isinstance(lo, int) else default[0],
                        int(default[1]) if isinstance(hi, int) else default[1])


def test_custom_bounds_actually_differ_from_default():
    # the override must change the sampled interval, not coincidentally equal it
    default = _sample_range(None)
    overridden = _sample_range({FIELD: (default[0] + 1, default[1] - 1)})
    assert overridden != default
    assert overridden == (default[0] + 1, default[1] - 1)


def test_inverted_bound_falls_back_to_default():
    default = _sample_range(None)
    # lo > hi is degenerate -> _suggest_one keeps AUTHOR_RANGES rather than crash
    assert _sample_range({FIELD: (99, 1)}) == default


def test_parse_field_bounds_basic():
    assert _parse_field_bounds("a=10:40,b=0.01:0.05") == {"a": (10.0, 40.0), "b": (0.01, 0.05)}


def test_parse_field_bounds_skips_malformed():
    assert _parse_field_bounds("good=1:2,bad_no_colon=5,alsobad,x=nan_str:2") == {"good": (1.0, 2.0)}


def test_parse_field_bounds_empty():
    assert _parse_field_bounds(None) == {}
    assert _parse_field_bounds("") == {}


# --- field_overrides (baseline "Значение" for NON-optimized fields) ---

def test_override_pins_non_optimized_field():
    # gap_control default is "op_stop"; pin a NON-optimized cfg to "no_gap"
    t = _StubTrial()
    cfg = suggest_config(t, "EURUSD", "H1", False, active_fields=(FIELD,),
                         field_overrides={"gap_control": "no_gap"})
    assert cfg.gap_control == "no_gap"


def test_override_skipped_when_field_is_active():
    # an active (sampled) field ignores the override - the sampled value wins.
    # stub suggest_categorical returns choices[0] == "no_gap"; override "inc_lot"
    t = _StubTrial()
    cfg = suggest_config(t, "EURUSD", "H1", False, active_fields=("gap_control",),
                         field_overrides={"gap_control": "inc_lot"})
    assert cfg.gap_control == "no_gap"


def test_parse_field_overrides_types():
    got = _parse_field_overrides("gap_control=op_stop,revers=false,lvl=3,x=0.5,on=true")
    assert got == {"gap_control": "op_stop", "revers": False, "lvl": 3, "x": 0.5, "on": True}


def test_parse_field_overrides_empty_and_malformed():
    assert _parse_field_overrides(None) == {}
    assert _parse_field_overrides("noeq,=nofield,ok=1") == {"ok": 1}


# --- special-field (coupled) custom bounds ---

def test_probe_field_bounds_honored():
    t = _StubTrial()
    suggest_config(t, "EURUSD", "H1", True, active_fields=("probe_level_threshold",),
                   field_bounds={"probe_level_threshold": (2, 5)})
    assert t.ranges["probe_level_threshold"] == (2, 5)


def test_weekly_start_hour_bound_honored():
    t = _StubTrial()
    suggest_config(t, "EURUSD", "H1", False, active_fields=_WEEKLY,
                   field_bounds={"trade_start_hour": (8, 16)})
    assert t.ranges["trade_start_hour"] == (8, 16)


def test_weekly_end_hour_custom_upper_bound():
    # coupled END field: custom upper honored, lower stays start-relative (0)
    t = _StubTrial()  # suggest_int returns lo -> start_day=start_hour=0, same day
    suggest_config(t, "EURUSD", "H1", False, active_fields=_WEEKLY,
                   field_bounds={"trade_end_hour": (10, 14)})
    assert t.ranges["trade_end_hour"] == (0, 14)  # (start_hour=0, custom_hi=14)


def test_numeric_baseline_override_pins_field():
    # numeric "Значение" for a NON-optimized field (max_spread default 50 -> 10)
    t = _StubTrial()
    cfg = suggest_config(t, "EURUSD", "H1", False, active_fields=(FIELD,),
                         field_overrides={"max_spread": 10})
    assert cfg.max_spread == 10
