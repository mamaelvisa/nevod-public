import os
import sys

import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.standard_format import INFINITE_BALANCE_THRESHOLD, STANDARD_DEPOSIT

SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS_DIR)

import complete_card as CC  # noqa: E402


def _config():
    return dict(grid_step_base_pips_buy=36, grid_step_base_pips_sell=36)


def test_complete_card_runs_only_missing_passes_then_promotes(tmp_path, monkeypatch):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(), visibility="personal")
    # already has the no-piggy-bank pass - only 2 should be run
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0}, deposit=STANDARD_DEPOSIT, ledger_sweep=False)

    calls = []

    def fake_run_fixed_pass(catalog, rid, symbol, deposit, ledger_sweep, **kw):
        calls.append((rid, deposit, ledger_sweep))
        catalog.add_test_result(rid, engine="python", period=("2025-01-01", "2025-06-01"),
                                 metrics={"recovery_factor": 1.0}, deposit=deposit, ledger_sweep=ledger_sweep)
        return {"recovery_factor": 1.0}

    monkeypatch.setattr(CC, "run_fixed_pass", fake_run_fixed_pass)

    todo = CC.complete_card(cat, run_id, "EURUSD")

    assert {c[1:] for c in calls} == {(INFINITE_BALANCE_THRESHOLD * 2, False), (STANDARD_DEPOSIT, True)}
    assert {p["kind"] for p in todo} == {"infinite_balance", "piggy_bank"}
    assert cat.get_document(run_id)["visibility"] == "catalog"


def test_complete_card_already_complete_runs_nothing_but_still_promotes(tmp_path, monkeypatch):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(), visibility="personal")
    for deposit, sweep in ((INFINITE_BALANCE_THRESHOLD * 2, False), (STANDARD_DEPOSIT, False), (STANDARD_DEPOSIT, True)):
        cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                             metrics={"recovery_factor": 1.0}, deposit=deposit, ledger_sweep=sweep)

    calls = []
    monkeypatch.setattr(CC, "run_fixed_pass", lambda *a, **kw: calls.append(a))

    todo = CC.complete_card(cat, run_id, "EURUSD")

    assert calls == []
    assert todo == []
    assert cat.get_document(run_id)["visibility"] == "catalog"
