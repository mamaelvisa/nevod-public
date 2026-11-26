# -*- coding: utf-8 -*-
"""Pass-start verification (2026-07-21): run_backtest_pass must tell a real
Strategy Tester start from a bare ACK.

Root cause it guards: tester_control's 'applying seq=N' ACK only means the
command was READ and Start was clicked - NOT that a pass ran. On a transient
broker disconnect (BrokerR-ECN dropped ~07:55 that day) Start is accepted
but nothing runs, and the old blind result-wait then hung the full
timeout_sec (~90 min). _tester_pass_started() reads the Tester JOURNAL for the
real 'SYMBOL,TF (server): testing of Experts\\...' start line, time-filtered by
dispatch so a PRIOR same-symbol pass can't false-positive.
"""
import io
import os
from datetime import datetime, timedelta

import pytest

import python_bridge.optimize_supervisor_config as osc


def _write_log(path: str, lines: list[str]) -> None:
    with io.open(path, "w", encoding="utf-16") as f:
        f.write("\n".join(lines))


def _stamp(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S.%f")[:-3]


def _start_line(stamp: str, symbol: str, tf: str) -> str:
    return (f"CD\t0\t{stamp}\tTester\t{symbol},{tf} (BrokerR-ECN): "
            f"testing of Experts\\release5.ex5 from 2024.07.01 00:00 to 2025.07.06 00:00")


@pytest.fixture
def tester_log(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_TESTER_LOG_DIR", str(tmp_path))
    return os.path.join(str(tmp_path), datetime.now().strftime("%Y%m%d") + ".log")


def test_start_after_dispatch_detected(tester_log):
    now = datetime.now()
    since = now.timestamp() - 5
    _write_log(tester_log, [
        _start_line(_stamp(now.replace(hour=1, minute=0, second=0)), "CHFJPY", "H1"),  # old
        _start_line(_stamp(now), "CHFJPY", "H1"),                                       # fresh
    ])
    assert osc._tester_pass_started("CHFJPY", "H1", since) is True


def test_only_old_start_is_not_this_pass(tester_log):
    """A prior same-symbol pass's start line (before dispatch) must not count.

    Tester-journal stamps are TIME-OF-DAY only; _tester_pass_started glues
    today's date onto them (sound in production - the journal rotates per
    day, so a today-file can only hold stamps <= now). The old fixture
    stamped `replace(hour=1)` = "01:00 TODAY", which between midnight and
    01:00 is a FUTURE time no real today-file could contain - the test
    failed nightly in that window (caught for real ~00:30 2026-07-24).
    Realistic old line: 10s before `since`, clamped to stay inside today."""
    now = datetime.now()
    since = now.timestamp() - 5
    old = now - timedelta(seconds=15)
    if old.date() != now.date():          # suite running within 15s of midnight
        old = now.replace(hour=0, minute=0, second=0, microsecond=0)
    _write_log(tester_log, [
        _start_line(_stamp(old), "CHFJPY", "H1"),
    ])
    assert osc._tester_pass_started("CHFJPY", "H1", since) is False


def test_other_symbol_start_ignored(tester_log):
    now = datetime.now()
    since = now.timestamp() - 5
    _write_log(tester_log, [_start_line(_stamp(now), "EURUSD", "H1")])
    assert osc._tester_pass_started("CHFJPY", "H1", since) is False


def test_other_timeframe_start_ignored(tester_log):
    now = datetime.now()
    since = now.timestamp() - 5
    _write_log(tester_log, [_start_line(_stamp(now), "CHFJPY", "M5")])
    assert osc._tester_pass_started("CHFJPY", "H1", since) is False


def test_trade_line_is_not_a_start(tester_log):
    """A per-trade 'Core NN' line mentioning the symbol is not a start."""
    now = datetime.now()
    since = now.timestamp() - 5
    _write_log(tester_log, [
        f"CD\t0\t{_stamp(now)}\tCore 01\t2024.12.24 06:15   market buy 0.03 CHFJPY,H1",
    ])
    assert osc._tester_pass_started("CHFJPY", "H1", since) is False


def test_missing_log_is_false(tester_log):
    assert not os.path.exists(tester_log)
    assert osc._tester_pass_started("CHFJPY", "H1", datetime.now().timestamp()) is False
