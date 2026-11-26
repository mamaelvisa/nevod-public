# -*- coding: utf-8 -*-
"""T-224 remainder (06.09): the second silent adaptive path. scripts/run_fixed_pass.py
decides static_mode from the card and passed it to the LOCAL run only; the
remote call (ssh_jobs.run_remote_fixed_pass) never sent --static-mode, so the
same card completed on a remote worker ran adaptively while its card said
static. The flag now travels with the pass, and this pins it."""
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import ssh_jobs  # noqa: E402


def _capture(monkeypatch):
    seen = {}
    monkeypatch.setattr(ssh_jobs, "_scp_with_retry", lambda *a, **k: None)

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout='{"metrics": {"net_profit": 1.0}}\n', stderr="")
    monkeypatch.setattr(ssh_jobs.subprocess, "run", fake_run)
    return seen


def _call(static_mode):
    return ssh_jobs.run_remote_fixed_pass(
        "worker@farm", "/home/worker/setka", "python", {"grid_step_base_pips_buy": 20}, "EURCAD",
        "2025-01-01", "2025-02-01", reference_deposit=10000, use_ledger_sweep=True,
        static_mode=static_mode)


@pytest.mark.parametrize("static_mode", [True, False])
def test_static_mode_travels_with_the_remote_fixed_pass(monkeypatch, static_mode):
    seen = _capture(monkeypatch)
    res = _call(static_mode)
    assert res["metrics"]["net_profit"] == 1.0
    remote_command = seen["cmd"][-1]
    assert ("--static-mode" in remote_command) is static_mode
    assert "python_bridge.remote.remote_worker" in remote_command


def test_run_fixed_pass_passes_static_mode_to_the_remote_call():
    src = open(os.path.join(ROOT, "scripts", "run_fixed_pass.py"), encoding="utf-8").read()
    i = src.index("run_remote_fixed_pass(")
    j = src.index("else:", i)
    assert "static_mode=static_mode" in src[i:j], "remote call must carry static_mode (T-224)"
