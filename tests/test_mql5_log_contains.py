# -*- coding: utf-8 -*-
"""_mql5_log_contains's `since` filter - real incident, 2026-07-16 (task
#61's live margin-gate probe): the ACK check `_mql5_log_contains(f"applying
seq={seq}")` did a bare whole-file substring search with no time filtering.
A caller that reuses the same seq within one day (the probe script hardcoded
seq=999001 across 3 terminal relaunches) matched its OWN hours-old first
acceptance line every time, so run_backtest_pass believed the freshly
dispatched command had been accepted and skipped straight to polling for a
result file that no live pass was ever going to produce - it hung silently
until timeout_sec. Same gap existed for the SetSettings2/ClickStart failure
checks. Fix: `since` (a time.time()-style timestamp) restricts matches to
log lines whose OWN HH:MM:SS.mmm timestamp is at or after it."""
from datetime import datetime, timedelta

from python_bridge.optimize_supervisor_config import _mql5_log_contains
import python_bridge.optimize_supervisor_config as osc

TODAY_LOG_NAME = datetime.now().strftime("%Y%m%d") + ".log"


def _write_log(tmp_path, lines):
    path = tmp_path / TODAY_LOG_NAME
    path.write_text("\n".join(lines), encoding="utf-16")
    return path


def test_without_since_matches_anywhere_in_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_MT5_LOG_DIR", str(tmp_path))
    _write_log(tmp_path, ["IH\t0\t08:00:00.000\ttester_control (EURUSD,H1)\t[tester_control] applying seq=1"])
    assert _mql5_log_contains("applying seq=1") is True


def test_since_rejects_a_line_stamped_before_the_cutoff(tmp_path, monkeypatch):
    # the exact failure mode: an OLD acceptance line for the same seq,
    # hours before this call's dispatch_time, must NOT count
    monkeypatch.setattr(osc, "_MT5_LOG_DIR", str(tmp_path))
    _write_log(tmp_path, ["IH\t0\t08:00:00.000\ttester_control (EURUSD,H1)\t[tester_control] applying seq=999001"])
    dispatch_time = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
    assert _mql5_log_contains("applying seq=999001", since=dispatch_time) is False


def test_since_accepts_a_line_stamped_at_or_after_the_cutoff(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_MT5_LOG_DIR", str(tmp_path))
    _write_log(tmp_path, ["IH\t0\t14:00:00.500\ttester_control (EURUSD,H1)\t[tester_control] applying seq=999001"])
    dispatch_time = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
    assert _mql5_log_contains("applying seq=999001", since=dispatch_time) is True


def test_since_picks_the_fresh_line_when_both_an_old_and_a_new_one_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_MT5_LOG_DIR", str(tmp_path))
    _write_log(tmp_path, [
        "IH\t0\t08:00:00.000\ttester_control (EURUSD,H1)\t[tester_control] applying seq=999001",
        "IH\t0\t14:00:00.000\ttester_control (EURUSD,H1)\t[tester_control] applying seq=999001",
    ])
    dispatch_time = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
    assert _mql5_log_contains("applying seq=999001", since=dispatch_time) is True


def test_no_log_file_returns_false(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_MT5_LOG_DIR", str(tmp_path))
    assert _mql5_log_contains("applying seq=1", since=datetime.now().timestamp()) is False
