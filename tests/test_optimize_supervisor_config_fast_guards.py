# -*- coding: utf-8 -*-
"""2026-07-12: AccountGuards fields are validated and (in the SLOW real-MT5
optimizer) actually enforced, but the FAST Python engine
(supervisor_worker.py/remote_worker.py) never runs run_interleaved - the
only path that computes the combined cross-side floating P&L a guard
needs - so a guard trip in real MT5 would never be reproduced here. Before
this fix, sampling a guard_* field in a fast campaign would silently
optimize against an objective that can never see a guard fire, while a
later real-MT5 verification pass on the same config DOES enforce it - a
divergence that would look like a core-fidelity bug. optimize() now
raises immediately (before any I/O - mt5_feed/tick_cache/scratch_dir are
all untouched) rather than silently accepting it."""
from datetime import datetime

import pytest

from python_bridge.optimize_supervisor_config_fast import optimize


def test_optimize_rejects_a_guard_field_in_active_fields():
    with pytest.raises(ValueError, match="AccountGuards"):
        optimize("EURUSD", datetime(2025, 1, 1), datetime(2025, 2, 1), 1, "unused_catalog_dir",
                 active_fields=("guard_close_all_by_drawdown_percent", "mult_start_base_buy"))


def test_optimize_rejects_every_guard_field_individually():
    from python_bridge.config import TUNABLE_FIELDS

    guard_fields = [f for f in TUNABLE_FIELDS if f.startswith("guard_")]
    assert guard_fields, "sanity: TUNABLE_FIELDS should still carry guard_* fields"
    for field in guard_fields:
        with pytest.raises(ValueError, match="AccountGuards"):
            optimize("EURUSD", datetime(2025, 1, 1), datetime(2025, 2, 1), 1, "unused_catalog_dir",
                     active_fields=(field,))


def test_optimize_guard_check_names_every_offending_field_at_once():
    with pytest.raises(ValueError) as exc_info:
        optimize("EURUSD", datetime(2025, 1, 1), datetime(2025, 2, 1), 1, "unused_catalog_dir",
                 active_fields=("guard_bite_interval_sec", "guard_close_all_by_profit_money"))
    msg = str(exc_info.value)
    assert "guard_bite_interval_sec" in msg
    assert "guard_close_all_by_profit_money" in msg
