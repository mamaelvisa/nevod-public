from python_bridge.optimize_supervisor_config_fast import _is_red_ocean


def test_is_red_ocean_true_for_zero_recovery_factor():
    assert _is_red_ocean({"recovery_factor": 0}) is True


def test_is_red_ocean_true_for_negative_recovery_factor():
    assert _is_red_ocean({"equity_recovery_factor": -1.5}) is True


def test_is_red_ocean_false_for_positive_recovery_factor():
    assert _is_red_ocean({"recovery_factor": 1.2}) is False


def test_is_red_ocean_false_when_recovery_factor_missing():
    assert _is_red_ocean({"pruned_reason": "invalid config"}) is False


def test_is_red_ocean_prefers_equity_recovery_factor_over_plain():
    # same fallback chain as store.py::_sql_summary_fields - equity_* wins
    assert _is_red_ocean({"equity_recovery_factor": -1.0, "recovery_factor": 5.0}) is True
