# -*- coding: utf-8 -*-
"""Regression test for the 2026-07-15 incident: `farmnode_watchdog.py`'s
`_daemon_log_path()` used to pick the first EXISTING candidate in a fixed
priority list, not the one actually being written to. A dead daemon's
stale log (frozen mtime from the moment it was killed) permanently
shadowed a freshly-restarted daemon's live log whenever the stale file
happened to sit earlier in DAEMON_LOG_CANDIDATES - the watchdog kept
re-alerting about an already-fixed-and-restarted wedge forever, because
it never even looked at the live file. Fixed to pick by freshness
(newest mtime) instead.
"""
import importlib.util
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    "farmnode_watchdog", os.path.join(ROOT, "scripts", "farmnode_watchdog.py")
)
farmnode_watchdog = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(farmnode_watchdog)


def test_daemon_log_path_prefers_the_freshest_candidate(tmp_path, monkeypatch):
    stale = tmp_path / "manager_daemon_stdout2.log"
    live = tmp_path / "manager_daemon.log"
    stale.write_text("[manager] step error: TransitionError(...)\n")
    live.write_text("[manager] daemon up, queue=...\n")

    # stale is EARLIER in priority order but must lose to live on freshness
    monkeypatch.setattr(farmnode_watchdog, "DAEMON_LOG_CANDIDATES", [str(stale), str(live)])
    now = time.time()
    os.utime(stale, (now - 3600, now - 3600))  # frozen an hour ago (dead process)
    os.utime(live, (now, now))                 # just written (live process)

    assert farmnode_watchdog._daemon_log_path() == str(live)


def test_daemon_log_path_none_when_nothing_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(
        farmnode_watchdog, "DAEMON_LOG_CANDIDATES",
        [str(tmp_path / "a.log"), str(tmp_path / "b.log")],
    )
    assert farmnode_watchdog._daemon_log_path() is None


def test_daemon_log_path_single_candidate(tmp_path, monkeypatch):
    only = tmp_path / "manager_daemon.log"
    only.write_text("[manager] daemon up\n")
    monkeypatch.setattr(farmnode_watchdog, "DAEMON_LOG_CANDIDATES", [str(only)])
    assert farmnode_watchdog._daemon_log_path() == str(only)
