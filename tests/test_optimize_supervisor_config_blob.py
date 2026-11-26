# -*- coding: utf-8 -*-
"""_build_settings_blob() regression from a REAL 2026-07-11 incident: a
verification pass for a genuinely asymmetric buy/sell config ran to ZERO
trades on real MT5 with no error. Root cause, found by reading the Tester
Agent's own log (C:\\MT5Tester\\Tester\\Agent-*\\logs\\<date>.log, NOT the
terminal's regular Experts log): the already-open Tester Settings tab had
ReflectSellSettingsToBuy=true left over from an EARLIER, unrelated .set-file
test, silently inherited (the blob never set it at all) - the BUY side just
mirrored S_* instead of running its own independent geometry. Separately,
S_MultLevel2 was ALSO a stale leftover (4, not the EA default 11 and not
anything this project's config touched) - combined with this pass's
S_MultStart=5, it violated defines.mqh's own OnInit consistency check
("S_MultLevel2 = 0 or (S_MultStart>0 and S_MultLevel2>S_MultStart and
S_MultLevel2<=S_MaxOpenOrders)"), and the whole pass silently ran to
completion with 0 trades instead of erroring.

Fix: ReflectSellSettingsToBuy=false is now ALWAYS explicit in the blob, and
config.per_side_tester_inputs()/global_tester_inputs() emit EVERY field
unconditionally (not diff-based) - see those functions' own docstrings."""
from datetime import datetime

from python_bridge.config import SupervisorConfig, global_tester_inputs, per_side_tester_inputs
from python_bridge.optimize_supervisor_config import _build_settings_blob


def test_reflect_sell_settings_to_buy_is_always_explicitly_false():
    blob = _build_settings_blob(
        "release5", "EURUSD", "H1", datetime(2025, 1, 1), datetime(2025, 6, 1),
        "setka_replay_EURUSD.jsonl", 10000.0, "USD", 500, 4, 50, "2025.06.01",
        0, 0, 0.0,
    )
    assert "ReflectSellSettingsToBuy=false\n" in blob


def test_reflect_sell_settings_to_buy_absent_from_raw_tester_inputs_path():
    """raw_tester_inputs (task #10, verbatim .set verification) must NOT
    get this line forced in - it runs a real .set file's own inputs
    exactly as saved, reflect included, bypassing supervisor replay
    entirely."""
    blob = _build_settings_blob(
        "release5", "EURUSD", "H1", datetime(2025, 1, 1), datetime(2025, 6, 1),
        "unused.jsonl", 10000.0, "USD", 500, 4, 50, "2025.06.01",
        0, 0, 0.0, raw_tester_inputs="ReflectSellSettingsToBuy=true\nS_GridStep=16\n",
    )
    assert blob.count("ReflectSellSettingsToBuy") == 1  # only the raw block's own line


def test_asymmetric_config_blob_carries_every_static_field_for_both_sides():
    """A genuinely asymmetric config (buy != sell on a field the incident
    config also touched) must show up in the blob with real distinct
    values on both sides, not silently rely on Settings-tab state."""
    cfg = SupervisorConfig(symbol="EURUSD", mult_start_base_buy=3, mult_start_base_sell=5,
                           grid_add_pips_base_sell=5)
    per_side = per_side_tester_inputs(cfg)
    blob = _build_settings_blob(
        "release5", "EURUSD", "H1", datetime(2025, 1, 1), datetime(2025, 6, 1),
        "setka_replay_EURUSD.jsonl", 10000.0, "USD", 500, 4, 50, "2025.06.01",
        0, 0, 0.0, per_side_inputs=per_side, global_inputs=global_tester_inputs(cfg),
    )
    assert "B_MultStart=3\n" in blob
    assert "S_MultStart=5\n" in blob
    assert "S_GridStep_AddPips=5\n" in blob
    # every static per-side field is present, not just the touched ones -
    # the whole point of the fix (no gap for the Settings tab to fill)
    assert "B_MultLevel2=" in blob
    assert "S_MultLevel2=" in blob
