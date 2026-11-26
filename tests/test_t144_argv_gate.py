# -*- coding: utf-8 -*-
"""T-144: the argv gate against MSYS-mangled remote paths, and the FAILSAFE
voice. The 24.08 incident: a campaign launched from Git Bash had
--remote-repo-path rewritten to C:/Program Files/Git/home/worker/setka, tar
resync failed, and the run degraded to local-only for three hours with one
log line. The gate must refuse such a value at launch; the FAILSAFE branch
must SPEAK, not just print."""
import os
import sys
from unittest import mock

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.optimize_supervisor_config_fast import (  # noqa: E402
    _mangled_remote_path_reason,
    _voice_alert,
)

pytestmark = pytest.mark.guard


def test_sane_farm_path_passes():
    assert _mangled_remote_path_reason("/home/worker/setka") is None


def test_no_remote_is_no_reason():
    assert _mangled_remote_path_reason(None) is None


def test_msys_mangled_path_is_refused():
    # the EXACT shape of the 24.08 incident
    reason = _mangled_remote_path_reason("C:/Program Files/Git/home/worker/setka")
    assert reason is not None and "MSYS" in reason


def test_backslash_and_relative_paths_are_refused():
    assert _mangled_remote_path_reason(r"C:\Git\home\q\setka") is not None
    assert _mangled_remote_path_reason("home/q/setka") is not None


def test_voice_alert_fires_stan_alert_on_windows():
    # since 28.09 (T-483) the alert goes as text to assistant through scripts/stan_alert.py (the voice stays only as
    # that script's own fallback) - the test follows the transport, the "never raises" contract is unchanged
    if os.name != "nt":
        pytest.skip("канал оповещения есть только на Windows")
    with mock.patch("python_bridge.optimize_supervisor_config_fast"
                    ".subprocess.run") as run:
        _voice_alert("проверка")
    assert run.called
    argv = run.call_args[0][0]
    assert any(str(a).endswith("stan_alert.py") for a in argv) and argv[-1] == "проверка"
    assert argv[argv.index("--severity") + 1] == "warn"
    with mock.patch("python_bridge.optimize_supervisor_config_fast"
                    ".subprocess.run") as run:
        _voice_alert("провал", severity="crit")
    assert run.call_args[0][0][run.call_args[0][0].index("--severity") + 1] == "crit"


def test_voice_alert_swallows_failures():
    with mock.patch("python_bridge.optimize_supervisor_config_fast"
                    ".subprocess.run", side_effect=OSError("нет шелла")):
        _voice_alert("проверка")     # must not raise
