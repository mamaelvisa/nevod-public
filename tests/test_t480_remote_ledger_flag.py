# -*- coding: utf-8 -*-
"""T-480: the remote fixed pass must receive a BOOLEAN ledger flag.

Found 28.09.2026 by the core-digger reading for the card-metrics dictionary (T-321): run_fixed_pass handed
the mode STRING on to ssh_jobs.run_remote_fixed_pass, which only asks whether it is non-empty - so "none"
reached the farm worker as --use-ledger-sweep, the stop-out was judged in sweep mode, and the card was
labelled "none". The farm worker has no withdraw mode, so withdraw must be refused, not turned into sweep.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class _FakeCatalog:
    def get_document(self, run_id):
        return {"config": {"use_adx_gate": False, "use_probe": False, "vol_ratio_min": 0.5, "vol_ratio_max": 3.0},
                "test_runs": [{"period": ["2024-01-01", "2024-02-01"]}]}


def _run(monkeypatch, mode):
    import run_fixed_pass as RFP
    from python_bridge.remote import ssh_jobs
    seen = {}

    def fake_remote(*args, **kw):
        seen.update(kw)
        return {"metrics": {"net_profit": 0.0, "trades": 0}}
    monkeypatch.setattr(ssh_jobs, "run_remote_fixed_pass", fake_remote)
    monkeypatch.setitem(ssh_jobs.KNOWN_WORKERS, "t480_fake",
                        {"remote_host": "x@y", "remote_repo_path": "/r", "remote_python": "python3"})
    m = RFP.run_fixed_pass(_FakeCatalog(), "rid", "EURUSD", 1000.0, mode, date_from="2024-01-01",
                           date_to="2024-02-01", save=False, host="t480_fake")
    return seen, m


def test_none_reaches_the_farm_as_false(monkeypatch):
    seen, m = _run(monkeypatch, "none")
    assert seen["use_ledger_sweep"] is False
    assert m["ledger_mode"] == "none"


def test_sweep_reaches_the_farm_as_true(monkeypatch):
    seen, m = _run(monkeypatch, "sweep")
    assert seen["use_ledger_sweep"] is True
    assert m["ledger_mode"] == "sweep"


def test_withdraw_is_refused_on_the_farm(monkeypatch):
    with pytest.raises(ValueError):
        _run(monkeypatch, "withdraw")
