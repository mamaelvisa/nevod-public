# -*- coding: utf-8 -*-
"""T-458: the watchdog must come back from run_recovery even when a bot it
launched keeps the recovery's output handle open.

2026-09-24 22:58 reboot: live_recovery.ps1 started seven bots and exited at
23:07:58, but the watchdog sat in subprocess.run(capture_output=True) for
eleven hours - the bots had inherited the pipe's write end, EOF never came,
and communicate() after the timeout kill has no timeout of its own. The test
reproduces the mechanism with a child that leaves a sleeping grandchild behind
holding its stdout, proves the OLD call is held for the grandchild's lifetime
(so the test measures the real thing), and that run_recovery is not.
"""
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: the grandchild's lifetime; the old call cannot return before it
HOLD = 6.0
#: the child exits at once but leaves a grandchild holding its stdout
CHILD = ("import subprocess, sys; "
         "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(%s)'], "
         "close_fds=False); print('child done', flush=True)" % HOLD)


def _watchdog():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "live_watchdog_t458", os.path.join(ROOT, "scripts", "live_watchdog.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(sys.platform != "win32", reason="the incident is a Windows handle story")
def test_old_pipe_call_is_held_by_the_grandchild():
    """Control: the pre-T-458 call shape waits for the grandchild, not the child."""
    t0 = time.time()
    subprocess.run([sys.executable, "-c", CHILD], capture_output=True, text=True,
                   timeout=60)
    assert time.time() - t0 >= HOLD - 0.5


@pytest.mark.skipif(sys.platform != "win32", reason="the incident is a Windows handle story")
def test_run_recovery_returns_when_a_grandchild_holds_the_output(tmp_path, monkeypatch):
    wd = _watchdog()
    monkeypatch.setattr(wd, "log", lambda m: None)
    out = tmp_path / "recovery.log"
    t0 = time.time()
    wd.run_recovery(cmd=[sys.executable, "-c", CHILD], timeout=60, out_path=str(out))
    took = time.time() - t0
    assert took < HOLD - 2.0, took
    text = out.read_text(encoding="utf-8", errors="replace")
    assert "run_recovery" in text and "child done" in text, text


@pytest.mark.skipif(sys.platform != "win32", reason="the incident is a Windows handle story")
def test_run_recovery_timeout_kill_does_not_hang(tmp_path, monkeypatch):
    """The second half of the incident: after the timeout kill the old call waited
    again without a timeout. A child that never exits must be cut at the timeout."""
    wd = _watchdog()
    seen = []
    monkeypatch.setattr(wd, "log", seen.append)
    t0 = time.time()
    wd.run_recovery(cmd=[sys.executable, "-c", "import time; time.sleep(60)"],
                    timeout=2.0, out_path=str(tmp_path / "r.log"))
    assert time.time() - t0 < 15.0
    assert seen and "failed" in seen[0], seen
