"""T-600 E1 (18.10.2026): PauseOnClose is MINUTES in the EA and SECONDS in the clone; the converter now says so on both edges.

THE HOLE. logic/defines.mqh:849 builds `pause_on_close_in_sec = 60 * bs(PauseOnClose)`: the .set input is in minutes. `EngineSettings.pause_on_close_in_sec` (gating.is_close_pause_elapsed, the
interleaved drivers) is in seconds. The converter copied the number as it stood, so a community set's PauseOnClose=15 paused the clone for 15 s where the EA pauses 15 min - 60 times too short,
for 19 of the 2708 sets of the library (no live bot and no champion carries a nonzero value, which is why nothing looked wrong). The export wrote the engine's seconds back as if they were minutes.

THE FIX. set_converter.convert multiplies by 60 (`_EA_UNIT_TO_ENGINE`), config.per_side_tester_inputs divides by 60 and REFUSES a value that is not whole minutes (the EA input is an int number of
minutes; rounding would emit a different pause than the one the clone ran).
"""
import glob
import os

import numpy as np
import pytest

from python_bridge.config import SupervisorConfig, per_side_tester_inputs
from python_bridge.engine.gating import is_close_pause_elapsed
from python_bridge.set_converter import convert, convert_file, export_to_set, parse_set_file

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_1_import_turns_minutes_into_seconds_per_side():
    conv = convert({"S_PauseOnClose": "15", "B_PauseOnClose": "30"})
    assert conv.short_settings.pause_on_close_in_sec == 15 * 60
    assert conv.long_settings.pause_on_close_in_sec == 30 * 60
    assert isinstance(conv.short_settings.pause_on_close_in_sec, int)


def test_2_zero_and_absent_stay_zero():
    for kv in ({"S_GridStep": "12"}, {"S_GridStep": "12", "S_PauseOnClose": "0", "B_PauseOnClose": "0"}):
        conv = convert(kv)
        assert conv.short_settings.pause_on_close_in_sec == 0 and conv.long_settings.pause_on_close_in_sec == 0


def test_3_reflect_does_not_mirror_the_pause_and_each_side_is_scaled_on_its_own_value():
    """PauseOnClose is one of the three inputs the EA reads with the non-reflecting bs() (defines.mqh:849): BUY keeps its own B_ value under ReflectSellSettingsToBuy."""
    conv = convert({"ReflectSellSettingsToBuy": "true", "S_PauseOnClose": "15", "B_PauseOnClose": "30"})
    assert (conv.short_settings.pause_on_close_in_sec, conv.long_settings.pause_on_close_in_sec) == (900, 1800)


def test_4_the_engine_gate_waits_the_minutes_the_set_declared():
    """The number the gate sees is what matters: PauseOnClose=1 (minute) holds the first order 59 s after a close and releases it at 60 s; the unfixed copy released it after 1 s."""
    conv = convert({"S_PauseOnClose": "1"})
    t0 = np.datetime64("2025-01-01T00:00:00", "ns")
    assert not is_close_pause_elapsed(conv.short_settings, t0, t0 + np.timedelta64(59_000, "ms"))
    assert is_close_pause_elapsed(conv.short_settings, t0, t0 + np.timedelta64(60_000, "ms"))


def test_5_export_turns_seconds_back_into_minutes_and_round_trips(tmp_path):
    cfg = SupervisorConfig(symbol="EURUSD", pause_on_close_base_buy=1800, pause_on_close_base_sell=900)
    out = per_side_tester_inputs(cfg)
    assert (out["B_PauseOnClose"], out["S_PauseOnClose"]) == (30, 15)
    text = export_to_set(cfg)
    assert "B_PauseOnClose=30\n" in text and "S_PauseOnClose=15\n" in text
    p = tmp_path / "export.set"
    p.write_text(text, encoding="utf-8")
    conv = convert(parse_set_file(str(p)))
    assert (conv.long_settings.pause_on_close_in_sec, conv.short_settings.pause_on_close_in_sec) == (1800, 900)


def test_6_export_refuses_a_pause_that_is_not_whole_minutes():
    """45 s cannot be an EA input (an int number of minutes); rounding it would emit a pause the clone never ran."""
    cfg = SupervisorConfig(symbol="EURUSD", pause_on_close_base_sell=45)
    for fn in (per_side_tester_inputs, export_to_set):
        with pytest.raises(ValueError, match="whole number of minutes"):
            fn(cfg)


def test_7_default_config_still_exports_and_parses_a_zero_pause(tmp_path):
    cfg = SupervisorConfig(symbol="EURUSD")
    text = export_to_set(cfg)
    assert "S_PauseOnClose=0\n" in text and "B_PauseOnClose=0\n" in text
    p = tmp_path / "export.set"
    p.write_text(text, encoding="utf-8")
    conv = convert(parse_set_file(str(p)))
    assert conv.short_settings.pause_on_close_in_sec == 0 and conv.long_settings.pause_on_close_in_sec == 0


def test_8_a_real_library_set_carries_its_minutes_into_the_engine():
    """64868 (Zver83 NZDCAD 1.43) declares PauseOnClose=5 on both sides: five minutes, 300 s."""
    found = glob.glob(os.path.join(ROOT, "sets_tlap_2738", "64868_*.set"))
    if not found:
        pytest.skip("the community set library is not in this checkout")
    conv = convert_file(found[0], strict=False)
    assert conv.short_settings.pause_on_close_in_sec == 300 and conv.long_settings.pause_on_close_in_sec == 300
