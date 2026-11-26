import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.standard_format import (
    INFINITE_BALANCE_THRESHOLD,
    STANDARD_DEPOSIT,
    is_standard_complete,
    missing_passes,
    standard_flags,
)


def _config(**overrides):
    base = dict(
        grid_step_base_pips_buy=36, grid_step_base_pips_sell=36,
        take_proffit_base_pips_buy=19, take_proffit_base_pips_sell=19,
    )
    base.update(overrides)
    return base


def _row(cat, run_id):
    df = standard_flags(cat)
    match = df.loc[df["run_id"] == run_id]
    assert not match.empty
    return match.iloc[0].to_dict()


def test_no_test_runs_is_incomplete_and_needs_all_three(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    df = standard_flags(cat)
    # brand-new card has no test_runs rows at all - not present in the aggregate
    assert df.loc[df["run_id"] == run_id].empty
    assert is_standard_complete({}) is False
    todo = missing_passes({})
    assert {p["kind"] for p in todo} == {"infinite_balance", "no_piggy_bank", "piggy_bank"}


def test_all_three_python_passes_marks_complete(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0},
                         deposit=INFINITE_BALANCE_THRESHOLD * 2, ledger_sweep=False)
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0},
                         deposit=STANDARD_DEPOSIT, ledger_sweep=False)
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0},
                         deposit=STANDARD_DEPOSIT, ledger_sweep=True)

    row = _row(cat, run_id)
    assert is_standard_complete(row) is True
    assert missing_passes(row) == []
    # mt5-verified is tracked separately and does not gate completeness
    assert row["has_mt5_verified"] == 0


def test_old_no_deposit_test_run_counts_as_no_piggy_default(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    # pre-feature test_run: no deposit/ledger_sweep at all (old campaigns)
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0})
    row = _row(cat, run_id)
    assert row["has_no_piggy_bank"] == 1
    assert row["has_infinite_balance"] == 0
    assert row["has_piggy_bank"] == 0


def test_mt5_verified_tracked_independently_of_completeness(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, engine="mt5", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0})
    row = _row(cat, run_id)
    assert row["has_mt5_verified"] == 1
    assert is_standard_complete(row) is False  # mt5 alone doesn't satisfy the python-only 3-run check


def test_missing_passes_only_lists_what_is_actually_missing(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0}, deposit=STANDARD_DEPOSIT, ledger_sweep=False)
    row = _row(cat, run_id)
    todo = missing_passes(row)
    assert {p["kind"] for p in todo} == {"infinite_balance", "piggy_bank"}
