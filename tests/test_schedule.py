import pandas as pd
import pytest

from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings


def _base():
    return EngineSettings(grid_step=250, take_proffit=180, mult_stop=6, multi_lots_factor=1.35, max_lot=8.0)


def _row(time, long_overrides, short_overrides=None):
    return {"time": int(time), "long": long_overrides, "short": short_overrides or long_overrides}


def test_before_first_row_returns_untouched_base():
    base = _base()
    sched = SettingsSchedule(base, [_row(1000, {"grid_step": 50})], side="long")
    assert sched.settings_at_time(pd.Timestamp(500, unit="s")) is base


def test_at_and_after_first_row_applies_override():
    base = _base()
    sched = SettingsSchedule(base, [_row(1000, {"grid_step": 50, "take_proffit": 30})], side="long")
    s = sched.settings_at_time(pd.Timestamp(1000, unit="s"))
    assert s.grid_step == 50
    assert s.take_proffit == 30
    s_later = sched.settings_at_time(pd.Timestamp(5000, unit="s"))
    assert s_later.grid_step == 50  # persists after the last row


def test_out_of_range_override_rejected_keeping_current_value():
    """bridge_apply.mqh:86-90 semantics (core #108 UPDATE 34): an override
    outside the SUP range is log_rejected and the CURRENT value keeps - the
    EA never clamps. The old clamp model rewrote a .set-native MaxLotCoef=100
    to 50 in transit, halving deep-martingale lots vs the real tester."""
    base = _base()
    sched = SettingsSchedule(base, [_row(1000, {"grid_step": 99999})], side="long")
    s = sched.settings_at_time(pd.Timestamp(1000, unit="s"))
    assert s.grid_step == base.grid_step  # rejected -> keeps, not clamped


def test_out_of_range_max_lot_keeps_native_base_value():
    """The NZDCAD_s0 shape: base carries the .set's own MaxLotCoef (100,
    above the bridge's 50 ceiling), a schedule row re-sends the same 100 -
    the row value is rejected and the NATIVE 100 must survive, exactly what
    the live EA runs with (defines.mqh puts no upper bound on the input)."""
    from dataclasses import replace as _r
    base = _r(_base(), max_lot=100.0)
    sched = SettingsSchedule(base, [_row(1000, {"max_lot": 100.0, "grid_step": 50})], side="long")
    s = sched.settings_at_time(pd.Timestamp(1000, unit="s"))
    assert s.max_lot == 100.0
    assert s.grid_step == 50  # in-range field in the same row still lands


def test_partial_update_leaves_absent_fields_untouched_across_rows():
    """Mirrors bridge_apply.mqh: a field absent from a row is left as
    whatever the PREVIOUS row set it to, not reset to base_settings - the
    real-world case is a trending kill-switch row that only sends
    open_positions/open_first_order, omitting grid_step entirely."""
    base = _base()
    rows = [
        _row(1000, {"grid_step": 300, "take_proffit": 200, "open_positions": True, "open_first_order": True}),
        _row(2000, {"open_positions": True, "open_first_order": False}),  # trending kill-switch, no grid_step
    ]
    sched = SettingsSchedule(base, rows, side="long")
    s = sched.settings_at_time(pd.Timestamp(2000, unit="s"))
    assert s.open_first_order is False
    assert s.grid_step == 300  # NOT reset to base's 250 - carried over from row 1
    assert s.take_proffit == 200


def test_index_for_time_matches_settings_at_time():
    base = _base()
    rows = [_row(1000, {"grid_step": 50}), _row(2000, {"grid_step": 70})]
    sched = SettingsSchedule(base, rows, side="long")
    assert sched.index_for_time(pd.Timestamp(1500, unit="s")) == 0
    assert sched.index_for_time(pd.Timestamp(2500, unit="s")) == 1
    assert sched.index_for_time(pd.Timestamp(500, unit="s")) == -1


def test_long_and_short_sides_can_diverge():
    base = _base()
    rows = [_row(1000, {"grid_step": 50}, {"grid_step": 70})]
    long_sched = SettingsSchedule(base, rows, side="long")
    short_sched = SettingsSchedule(base, rows, side="short")
    assert long_sched.settings_at_time(pd.Timestamp(1000, unit="s")).grid_step == 50
    assert short_sched.settings_at_time(pd.Timestamp(1000, unit="s")).grid_step == 70


def test_load_from_jsonl_file(tmp_path):
    path = tmp_path / "schedule.jsonl"
    import json
    with open(path, "w") as f:
        f.write(json.dumps(_row(1000, {"grid_step": 42})) + "\n")
        f.write(json.dumps(_row(2000, {"grid_step": 84})) + "\n")

    base = _base()
    sched = SettingsSchedule.load(str(path), base, side="long")
    assert sched.settings_at_time(pd.Timestamp(1500, unit="s")).grid_step == 42
    assert sched.settings_at_time(pd.Timestamp(2500, unit="s")).grid_step == 84


def test_empty_rows_raises():
    with pytest.raises(ValueError):
        SettingsSchedule(_base(), [], side="long")
