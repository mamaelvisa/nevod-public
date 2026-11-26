# -*- coding: utf-8 -*-
"""T-197: the boot-time double start must not look like a catastrophe.

THE EVENT THESE TESTS FREEZE. Two autostart paths call scripts/live_recovery.ps1
at logon - NevodBootRecovery (boot_recovery.ps1) and NevodLiveWatchdog
(live_watchdog.py -> run_recovery). On 2026-09-02 11:00 and 2026-09-05 07:32
both decided ALFA_EURUSD was down and started it twice. The winner was healthy
and trading; the LOSER wrote into the winner's own alerts.log:

    2026-09-02 11:01:50 [FATAL] FATAL: FATAL on startup: retcode 0 another
    instance holds C:\\MT5Live\\bot_state_alfa\\bot.lock (S1) - trading stopped,
    human restart required

Nothing needed a human. A false FATAL is worse than no alarm - it is what
teaches the operator to sleep through the real one.

Four states are separated here, and the fake process table is what makes them
testable without a reboot:

  live holder            -> the duplicate yields with a WARN, exit code 0
  dead holder, removable -> takeover, silent (reboot recovery needs no human)
  dead holder, stuck     -> FATAL, and ONLY here
  reused pid             -> a pid that a reboot handed to somebody else is
                            DEAD, however loudly the pid table says otherwise
"""

import builtins
import json
import os

import pytest

from conftest import requires_windows  # noqa: E402

from python_bridge.live import preflight as pf
from python_bridge.live.alerts import Alerter
from python_bridge.live.driver import LiveDriver
from python_bridge.live.engine_live import LiveTickGridEngine
from python_bridge.live.mt5_broker import MT5Broker
from python_bridge.live.preflight import (
    LOCK_ACQUIRED, LOCK_LIVE, LOCK_STUCK, LiveConfig, SingleInstanceLock)
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers
from python_bridge.live.wal import WriteAheadLog
from mt5_stub import StubMT5

pytestmark = pytest.mark.guard

T_EPOCH = 1735732800.0            # 2025-01-01 12:00 UTC, Wednesday
BOOT_NOW = 1_700_000_000.0        # "the machine booted here"


# ------------------------------------------------------------ fake process ---

class FakeTable:
    """A process table you can state outright: pid -> (start_time, name).

    Everything the holder check consults goes through it, so "the pid exists
    but is a DIFFERENT process now" is one line in a test instead of a reboot."""

    def __init__(self, rows=None, boot=BOOT_NOW):
        self.rows = dict(rows or {})
        self.boot = boot

    def install(self, monkeypatch, own_start=BOOT_NOW + 10.0):
        self.rows.setdefault(os.getpid(), (own_start, "python.exe"))
        monkeypatch.setattr(pf, "_boot_time", lambda: self.boot)
        monkeypatch.setattr(pf, "_pid_alive", lambda pid: int(pid) in self.rows)
        monkeypatch.setattr(pf, "_proc_start_time",
                            lambda pid: self.rows.get(int(pid), (None, ""))[0])
        monkeypatch.setattr(pf, "_proc_name",
                            lambda pid: self.rows.get(int(pid), (None, ""))[1])
        return self


def _write_lock(path, pid, start=None, boot=None, name=None, mtime=None):
    """Write a lock file. With only `pid` it is the LEGACY bare-pid format -
    locks written before T-197 must keep being understood."""
    parts = [str(pid)]
    if start is not None:
        parts += ["%.3f" % start, "%.3f" % (boot if boot is not None else 0.0),
                  name or "python.exe"]
    with open(path, "w") as f:
        f.write(" ".join(parts))
    if mtime is not None:
        os.utime(path, (mtime, mtime))


# ------------------------------------------------------------- driver rig ---

def _settings():
    return EngineSettings(
        lots=0.01, grid_step=10, take_proffit=15, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
        mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
        max_spread=30, max_spread_stop_trading_timing=30, gap_control="no_gap")


def _rig(tmp_path):
    stub = StubMT5()
    cfg = LiveConfig(
        symbol="EURUSD", magic=7, login=111,
        wal_path=str(tmp_path / "wal.jsonl"),
        snapshot_path=str(tmp_path / "snap.pkl"),
        lock_path=str(tmp_path / "bot.lock"),
        snapshot_every_sec=0.0, poll_interval_sec=0.0)
    wal = WriteAheadLog(cfg.wal_path, clock=lambda: T_EPOCH)
    broker = MT5Broker(stub, wal, symbol=cfg.symbol, magic=cfg.magic,
                       sleep=lambda s: None, clock=lambda: T_EPOCH)
    gates = GateTimers()

    def mk(is_buy):
        return LiveTickGridEngine(
            broker, _settings(), pip_size=0.0001, contract_size=100_000.0,
            is_buy=is_buy, shared_gates=gates,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    alerter = Alerter(echo=None, clock=lambda: T_EPOCH)
    driver = LiveDriver(stub, cfg, mk(False), mk(True), broker, alerter=alerter,
                        sleep=lambda s: None, clock=lambda: T_EPOCH)
    return driver, alerter


def _levels(alerter, level):
    return [m for _, lv, m in alerter.history if lv == level]


# ------------------------------------------------------------------ tests ---

def test_live_holder_makes_the_duplicate_yield_with_warn(tmp_path, monkeypatch):
    """The 02.09/05.09 event itself: the loser must WARN and leave."""
    FakeTable({4242: (BOOT_NOW + 5.0, "python.exe")}).install(monkeypatch)
    driver, alerter = _rig(tmp_path)
    _write_lock(driver.cfg.lock_path, 4242, start=BOOT_NOW + 5.0, boot=BOOT_NOW)

    assert driver.run() == "yielded"

    warns = _levels(alerter, "warn")
    assert any("уступаю живому pid 4242" in m for m in warns), warns
    assert not _levels(alerter, "fatal")
    # the exact string that used to wake the operator for nothing
    assert not any("human restart required" in m for _, _, m in alerter.history)
    # and the winner's lock is still the winner's
    assert open(driver.cfg.lock_path).read().split()[0] == "4242"


def test_yielding_duplicate_does_not_touch_the_winner_snapshot(tmp_path, monkeypatch):
    """The loser's book is EMPTY (startup died on its first statement), so the
    old path's `finally: save_live_snapshot(...)` overwrote the winner's live
    book with a flat one every boot. Short window, real loss."""
    FakeTable({4242: (BOOT_NOW + 5.0, "python.exe")}).install(monkeypatch)
    driver, _ = _rig(tmp_path)
    _write_lock(driver.cfg.lock_path, 4242, start=BOOT_NOW + 5.0, boot=BOOT_NOW)
    with open(driver.cfg.snapshot_path, "wb") as f:
        f.write(b"the winner's book")

    assert driver.run() == "yielded"
    assert open(driver.cfg.snapshot_path, "rb").read() == b"the winner's book"


def test_dead_holder_is_taken_over_silently(tmp_path, monkeypatch):
    """Reboot recovery (F1) must not need a human: a lock whose holder died is
    reclaimed without a word."""
    FakeTable().install(monkeypatch)                    # 4242 is NOT in the table
    driver, alerter = _rig(tmp_path)
    _write_lock(driver.cfg.lock_path, 4242, start=BOOT_NOW - 9999.0, boot=BOOT_NOW)

    driver.startup()
    assert driver.state == "running"
    assert driver.lock.held
    assert int(open(driver.cfg.lock_path).read().split()[0]) == os.getpid()
    assert not _levels(alerter, "fatal")


def test_dead_holder_whose_lock_will_not_come_off_is_FATAL(tmp_path, monkeypatch):
    """The ONE case that still deserves 'human restart required': the holder is
    gone and the lock cannot be rewritten (read-only volume, ACL, full disk)."""
    FakeTable().install(monkeypatch)
    driver, alerter = _rig(tmp_path)
    lock_path = driver.cfg.lock_path
    _write_lock(lock_path, 4242, start=BOOT_NOW - 9999.0, boot=BOOT_NOW)

    real_open = builtins.open

    def refuse_write(path, mode="r", *a, **kw):
        if str(path) == str(lock_path) and ("w" in mode or "a" in mode):
            raise PermissionError(13, "read-only volume")
        return real_open(path, mode, *a, **kw)

    monkeypatch.setattr(builtins, "open", refuse_write)
    state = driver.run()
    monkeypatch.undo()

    assert state == "fatal"
    fatals = _levels(alerter, "fatal")
    assert fatals and "human restart required" in fatals[0]
    assert "DEAD" in fatals[0], fatals


def test_pid_reused_after_a_reboot_is_not_a_live_holder(tmp_path, monkeypatch):
    """The second face of the race. pid 4242 IS alive - it is simply not our
    bot any more: it started AFTER the lock was written, under a later boot."""
    lock_path = str(tmp_path / "bot.lock")
    # the lock remembers the pre-reboot process; the table shows a stranger
    _write_lock(lock_path, 4242, start=1000.0, boot=900.0, name="python.exe")
    FakeTable({4242: (BOOT_NOW + 30.0, "python.exe")}).install(monkeypatch)

    lock = SingleInstanceLock(lock_path)
    owner = lock.read_owner()
    assert owner.pid == 4242
    assert pf._pid_alive(4242) is True          # the naive check would say LIVE
    assert owner.alive() is False               # ...the fingerprint says DEAD
    assert lock.acquire_status() == LOCK_ACQUIRED


def test_legacy_bare_pid_lock_older_than_the_boot_is_dead(tmp_path, monkeypatch):
    """A lock written before this change carries no fingerprint at all. Its
    MTIME still answers: a file written before the current boot cannot have a
    live holder, whoever owns that pid now."""
    lock_path = str(tmp_path / "bot.lock")
    _write_lock(lock_path, 4242, mtime=BOOT_NOW - 3600.0)     # legacy format
    FakeTable({4242: (BOOT_NOW + 30.0, "python.exe")}).install(monkeypatch)

    lock = SingleInstanceLock(lock_path)
    assert lock.read_owner().alive() is False
    assert lock.acquire_status() == LOCK_ACQUIRED

    # ...and a legacy lock written AFTER the boot is still honoured
    _write_lock(lock_path, 4242, mtime=BOOT_NOW + 60.0)
    other = SingleInstanceLock(lock_path)
    assert other.read_owner().alive() is True
    assert other.acquire_status() == LOCK_LIVE
    assert other.holder_pid == 4242


def test_stuck_status_is_distinct_from_live(tmp_path, monkeypatch):
    """Three outcomes, three names - the whole point of the change."""
    FakeTable({4242: (BOOT_NOW + 5.0, "python.exe")}).install(monkeypatch)
    p = str(tmp_path / "bot.lock")
    _write_lock(p, 4242, start=BOOT_NOW + 5.0, boot=BOOT_NOW)
    assert SingleInstanceLock(p).acquire_status() == LOCK_LIVE

    _write_lock(p, 4242, start=BOOT_NOW - 9999.0, boot=BOOT_NOW)   # dead holder
    real_open = builtins.open
    monkeypatch.setattr(builtins, "open", lambda path, mode="r", *a, **kw: (
        (_ for _ in ()).throw(PermissionError(13, "read-only"))
        if str(path) == p and "w" in mode else real_open(path, mode, *a, **kw)))
    assert SingleInstanceLock(p).acquire_status() == LOCK_STUCK


# ----------------------------------------------------------- the watchdog ---

def _watchdog():
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "live_watchdog_t197", os.path.join(root, "scripts", "live_watchdog.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_watchdog_yields_to_a_live_or_fresh_lock(tmp_path, monkeypatch):
    wd = _watchdog()
    FakeTable({4242: (BOOT_NOW + 5.0, "python.exe")}).install(monkeypatch)
    state_dir = str(tmp_path)

    # (a) a live holder - the process scan simply missed it
    _write_lock(os.path.join(state_dir, "bot.lock"), 4242,
                start=BOOT_NOW + 5.0, boot=BOOT_NOW)
    assert "живой pid 4242" in wd.yield_reason(state_dir, 180.0)

    # (b) a dead holder, but the lock was written seconds ago: a start is in
    #     flight (the other autostart path is mid-launch)
    _write_lock(os.path.join(state_dir, "bot.lock"), 4243,
                start=BOOT_NOW - 9999.0, boot=BOOT_NOW)
    assert "моложе" in wd.yield_reason(state_dir, 180.0)

    # (c) a dead holder and an old lock: nothing is coming, restart it
    os.utime(os.path.join(state_dir, "bot.lock"),
             (BOOT_NOW - 5000.0, BOOT_NOW - 5000.0))
    monkeypatch.setattr(wd.time, "time", lambda: BOOT_NOW + 1.0)
    assert wd.yield_reason(state_dir, 180.0) == ""

    # (d) no lock at all
    os.remove(os.path.join(state_dir, "bot.lock"))
    assert wd.yield_reason(state_dir, 180.0) == ""


@requires_windows("subprocess creationflags (live_watchdog.collect_fills)")
def test_watchdog_cycle_does_not_call_recovery_while_a_start_is_in_flight(
        tmp_path, monkeypatch):
    """The instrument, not just the predicate: a full cycle with the bot absent
    from the process table must NOT fire live_recovery.ps1 while bot.lock is
    fresh - that call is what produced the second bot."""
    wd = _watchdog()
    FakeTable().install(monkeypatch)
    state_dir = tmp_path / "bot_state"
    state_dir.mkdir()
    cfg_path = tmp_path / "live_x.json"
    cfg_path.write_text(json.dumps({"state_dir": str(state_dir)}), encoding="utf-8")
    manifest = tmp_path / "autostart.json"
    manifest.write_text(json.dumps(
        {"bots": [{"name": "X", "config": str(cfg_path), "enabled": True}]}),
        encoding="utf-8")

    calls = []
    monkeypatch.setattr(wd, "bot_processes", dict)          # nothing running
    monkeypatch.setattr(wd, "run_recovery", lambda: calls.append(1))
    monkeypatch.setattr(wd, "save_state", lambda st: None)
    monkeypatch.setattr(wd, "speak", lambda m: None)
    monkeypatch.setattr(wd, "log", lambda m: None)

    # a lock written right now = another path is bringing the bot up
    _write_lock(str(state_dir / "bot.lock"), 4243,
                start=BOOT_NOW - 9999.0, boot=BOOT_NOW)
    wd.cycle(str(manifest), 900.0, 900.0, {}, 180.0)
    assert calls == []

    # ...the same cycle with a stale lock DOES restart it (the guard must not
    # be a mute button)
    os.utime(str(state_dir / "bot.lock"), (BOOT_NOW - 5000.0, BOOT_NOW - 5000.0))
    monkeypatch.setattr(wd.time, "time", lambda: BOOT_NOW + 1.0)
    wd.cycle(str(manifest), 900.0, 900.0, {}, 180.0)
    assert calls == [1]
