# -*- coding: utf-8 -*-
"""T-558: the command line of scripts/run_fixed_pass.py must PASS its --grace-period-days to the run.

Found 06.10.2026 while tracing why the cards of EURCAD and EURUSD carry a tape 13 days longer than their nominal period: main() parsed `--grace-period-days` (default 21) but never forwarded it, so a
caller who typed `--grace-period-days 0` silently got 21.  Nothing here runs an engine: the run function and the catalog are replaced.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import run_fixed_pass as RFP  # noqa: E402


class _Catalog:
    closed = 0

    def __init__(self, path):
        self.path = path

    def close(self):
        _Catalog.closed += 1


def _run_main(monkeypatch, argv):
    seen = {}

    def fake(catalog, run_id, symbol, deposit, mode, **kw):
        seen.update(run_id=run_id, symbol=symbol, deposit=deposit, mode=mode, kw=kw)
        return {"net_profit": 1.0, "equity_recovery_factor": 2.0}

    monkeypatch.setattr(RFP, "run_fixed_pass", fake)
    monkeypatch.setattr(RFP, "RunCatalog", _Catalog)
    monkeypatch.setattr(sys, "argv", ["run_fixed_pass.py", "RID"] + argv)
    RFP.main()
    return seen


def test_grace_period_days_reaches_the_run(monkeypatch):
    seen = _run_main(monkeypatch, ["--no-save", "--grace-period-days", "0"])
    assert seen["kw"]["grace_period_days"] == 0


def test_a_nonzero_grace_period_reaches_the_run(monkeypatch):
    seen = _run_main(monkeypatch, ["--no-save", "--grace-period-days", "7"])
    assert seen["kw"]["grace_period_days"] == 7


def test_the_default_grace_period_is_21(monkeypatch):
    seen = _run_main(monkeypatch, ["--no-save"])
    assert seen["kw"]["grace_period_days"] == 21


def test_the_other_arguments_still_arrive(monkeypatch):
    _Catalog.closed = 0
    seen = _run_main(monkeypatch, ["--no-save", "--symbol", "EURCAD", "--deposit", "5000", "--ledger-mode", "withdraw", "--date-from", "2022-06-01", "--date-to", "2026-07-15"])
    assert (seen["run_id"], seen["symbol"], seen["deposit"], seen["mode"]) == ("RID", "EURCAD", 5000.0, "withdraw")
    assert seen["kw"]["date_from"] == "2022-06-01" and seen["kw"]["date_to"] == "2026-07-15" and seen["kw"]["save"] is False
    assert _Catalog.closed == 1


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
