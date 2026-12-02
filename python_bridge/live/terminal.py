# -*- coding: utf-8 -*-
"""Terminal supervisor - the fail-safe that keeps the IPC gateway alive.

Found the hard way (2026-08-04): a third-party agent killed the live
terminal at 09:17 and started a fresh one at 18:44. Both bots stayed up,
correctly refused to trade (matrix §F2 WAIT: link down = wait, never
storm) - and waited BLIND for 9.5 hours, because §F2 assumes the link
comes back on the SAME terminal process. A python `MetaTrader5` handle
is bound to the terminal instance it attached to: when that process
dies, no amount of waiting revives the handle, and a brand-new terminal
next door is invisible until somebody calls initialize() again.

So WAIT alone is not a fail-safe. Two distinct failure shapes:

  (a) the terminal PROCESS is alive, our handle is stale (it was
      restarted by someone else) -> re-attach. Attaching never spawns
      anything, so every bot may do it concurrently, no lock needed.

  (b) the terminal PROCESS is gone -> somebody must launch it. Exactly
      ONE bot may do that: two initialize() calls racing to spawn the
      same portable install produce two terminals fighting over the same
      data dir (seen live as the MCP 22346 bind error). A cross-process
      lockfile next to the executable elects the launcher; the others
      simply wait and re-attach once it is up.

NEVER kills a terminal: a hung-looking terminal may be perfectly healthy
for the OTHER bot sharing it (both bots on one terminal is the supported
topology), and killing it would drop that bot's IPC too. This module only
adds processes, never removes them - a genuinely hung terminal escalates
to the operator instead (loud alert), which is the same policy the matrix
uses everywhere a wrong guess costs money.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes

from .preflight import _pid_alive

_TH32CS_SNAPPROCESS = 0x00000002
_MAX_PATH = 260
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * _MAX_PATH)]


def _image_path(pid: int) -> str:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return ""
    try:
        size = wintypes.DWORD(_MAX_PATH * 4)
        buf = ctypes.create_unicode_buffer(size.value)
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value
    finally:
        k.CloseHandle(h)


def terminal_pids(terminal_path: str) -> list[int]:
    """PIDs whose image IS this exact executable. Matching on the process
    NAME alone would be wrong: this box runs several MT5 installs (live,
    tester, the broker's own) and picking the wrong one is the worst-case
    scenario preflight A2 exists to catch."""
    if sys.platform != "win32":            # tests / future linux+wine
        return []
    target = os.path.normcase(os.path.abspath(terminal_path))
    name = os.path.basename(target)
    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap == _INVALID_HANDLE_VALUE:
        return []
    out: list[int] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = k.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if os.path.normcase(entry.szExeFile) == name:
                pid = int(entry.th32ProcessID)
                if os.path.normcase(_image_path(pid)) == target:
                    out.append(pid)
            ok = k.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k.CloseHandle(snap)
    return out


def running_terminal_paths() -> list[str]:
    """Full executable paths of every terminal64.exe currently running.

    Exists so that a PASSIVE probe can attach to a terminal that is
    already up instead of calling the pathless mt5.initialize(), which
    LAUNCHES the registry-default terminal when it finds none attached -
    that is how the gui-server's 15-second status badge kept resurrecting
    the broker's own Alfa-Forex terminal every time the user closed it
    (04.08). A status check must never start a trading terminal."""
    if sys.platform != "win32":
        return []
    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap == _INVALID_HANDLE_VALUE:
        return []
    out: list[str] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = k.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if os.path.normcase(entry.szExeFile) == "terminal64.exe":
                p = _image_path(int(entry.th32ProcessID))
                if p and p not in out:
                    out.append(p)
            ok = k.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k.CloseHandle(snap)
    return out


def live_terminal_paths(manifest_path: str = r"<MT5_LIVE_HOME>\autostart.json") -> set[str]:
    """Terminals reserved by the LIVE flight, normalised for comparison.

    Standing rule of this branch: while a live bot runs, nothing else may
    drive its terminal over the shared python IPC. Callers that only want
    to look at "some" terminal (the GUI badge, broker detection) use this
    to stay off the live one."""
    try:
        import json as _json
        with open(manifest_path, encoding="utf-8") as f:
            manifest = _json.load(f)
    except (OSError, ValueError):
        return set()
    out: set[str] = set()
    for bot in manifest.get("bots", []):
        cfg_path = bot.get("config")
        if not cfg_path:
            continue
        try:
            with open(cfg_path, encoding="utf-8") as f:
                tp = _json.load(f).get("terminal_path")
        except (OSError, ValueError):
            continue
        if tp:
            out.add(os.path.normcase(os.path.abspath(tp)))
    return out


class LaunchLock:
    """N-way election for 'who launches the terminal'. ANY number of bots
    may share one terminal (the topology is per-symbol bots on a single
    gateway), so this must elect exactly one launcher out of N, not
    arbitrate between two: the winner is whoever creates the file with
    O_EXCL, everyone else waits and later re-attaches to what the winner
    started.

    Reclaiming a stale lock (a launcher that died mid-launch must not
    block the remaining N-1 forever) is the one path where a plain
    overwrite would let several bots believe they won at once. So the
    reclaim writes and then READS BACK: only the process whose pid
    survived in the file is the launcher; the rest lose and wait."""

    def __init__(self, path: str, *, stale_after_sec: float = 180.0,
                 owner_id: str | None = None, clock=time.time):
        self.path = str(path)
        self.stale_after = float(stale_after_sec)
        # identity of THIS bot instance. Defaults to the pid, but is kept
        # separate from it on purpose: the pid only answers "is the holder
        # still running", while the owner token answers "is the holder
        # me" - and Windows recycles pids.
        self.owner = str(owner_id if owner_id is not None else os.getpid())
        self._clock = clock
        self.held = False

    def _payload(self) -> str:
        return f"{self.owner} {os.getpid()} {self._clock():.0f}"

    def _read(self) -> tuple[str, int, float]:
        try:
            with open(self.path) as f:
                parts = f.read().split()
            return (parts[0] if parts else "",
                    int(parts[1]) if len(parts) > 1 else 0,
                    float(parts[2]) if len(parts) > 2 else 0.0)
        except (OSError, ValueError, IndexError):
            return "", 0, 0.0

    def acquire(self) -> bool:
        try:
            with open(self.path, "x") as f:
                f.write(self._payload())
            self.held = True
            return True
        except FileExistsError:
            pass
        except OSError:
            return False
        owner, pid, ts = self._read()
        if owner == self.owner:            # re-acquiring our own lock
            self.held = True
            return True
        fresh = (self._clock() - ts) < self.stale_after if ts else False
        if pid and _pid_alive(pid) and fresh:
            return False
        try:
            with open(self.path, "w") as f:
                f.write(self._payload())
        except OSError:
            return False
        # read-back election: with N bots reclaiming the same stale lock,
        # only the last writer standing is the launcher
        winner, _, _ = self._read()
        if winner != self.owner:
            return False
        self.held = True
        return True

    def release(self) -> None:
        if not self.held:
            return
        try:
            os.remove(self.path)
        except OSError:
            pass
        self.held = False


class TerminalSupervisor:
    """Heals the IPC gateway. `heal()` performs at most one step per call
    (the driver calls it from the main loop, so healing never blocks the
    loop for long) and returns a human note, or None when it did nothing.

    Escalation: after `max_attempts` failed steps it returns a note
    starting with "GIVE UP" - the driver turns that into a loud operator
    alert. It never raises: a supervisor that crashes the bot it is
    supposed to protect would be worse than the outage."""

    def __init__(self, mt5, terminal_path: str, *, symbol: str,
                 portable: bool = True, init_kwargs: dict | None = None,
                 lock_path: str | None = None,
                 owner_id: str | None = None,
                 grace_sec: float = 20.0,
                 retry_backoff_sec: float = 15.0,
                 launch_settle_sec: float = 5.0,
                 max_attempts: int = 6,
                 pids_fn=terminal_pids,
                 clock=time.time, sleep=time.sleep):
        self.mt5 = mt5
        self.terminal_path = str(terminal_path)
        self.symbol = symbol
        self.portable = portable
        self.init_kwargs = dict(init_kwargs or {})
        self.lock = LaunchLock(
            lock_path or os.path.join(os.path.dirname(self.terminal_path),
                                      "nevod_terminal_launch.lock"),
            owner_id=owner_id, clock=clock)
        self.grace_sec = float(grace_sec)
        self.retry_backoff_sec = float(retry_backoff_sec)
        self.launch_settle_sec = float(launch_settle_sec)
        self.max_attempts = int(max_attempts)
        self._pids = pids_fn
        self._clock = clock
        self._sleep = sleep
        self.attempts = 0
        self.down_since: float | None = None
        self._next_try = 0.0
        self.gave_up = False

    # -- state -------------------------------------------------------

    def note_ok(self) -> None:
        """IPC answered - forget the outage."""
        self.attempts = 0
        self.down_since = None
        self._next_try = 0.0
        self.gave_up = False

    def note_down(self) -> float:
        """IPC did not answer; returns how long it has been down."""
        now = self._clock()
        if self.down_since is None:
            self.down_since = now
        return now - self.down_since

    # -- healing -----------------------------------------------------

    def _attach(self) -> bool:
        """Re-attach this process's bridge to the terminal. initialize()
        with a path attaches to a running instance and launches one only
        if none is running - the caller decides whether a launch is
        allowed by holding (or not holding) the lock first."""
        try:
            self.mt5.shutdown()
        except Exception:
            pass
        try:
            ok = bool(self.mt5.initialize(self.terminal_path,
                                          portable=self.portable,
                                          **self.init_kwargs))
        except Exception:
            return False
        if not ok:
            return False
        try:
            self.mt5.symbol_select(self.symbol, True)
        except Exception:
            pass
        return self.mt5.terminal_info() is not None

    def heal(self) -> str | None:
        if self.down_since is None or self.gave_up:
            return None
        now = self._clock()
        if now - self.down_since < self.grace_sec or now < self._next_try:
            return None
        self._next_try = now + self.retry_backoff_sec
        self.attempts += 1
        if self.attempts > self.max_attempts:
            self.gave_up = True
            return (f"GIVE UP: terminal unreachable after {self.max_attempts} "
                    f"heal attempts ({self.terminal_path}) - operator needed")

        alive = self._pids(self.terminal_path)
        if alive:
            # shape (a): the process is fine, our handle is stale
            if self._attach():
                note = (f"IPC re-attached to the running terminal "
                        f"(pid {alive[0]}) after "
                        f"{now - self.down_since:.0f}s blind")
                self.note_ok()
                return note
            return (f"re-attach to the running terminal (pid {alive[0]}) "
                    f"failed - attempt {self.attempts}/{self.max_attempts}")

        # shape (b): no terminal at all - exactly one bot out of however
        # many share this gateway may launch it
        if not self.lock.acquire():
            return ("terminal is down; another bot instance won the launch "
                    "election - waiting for it to come up")
        try:
            if not self._attach():
                return (f"terminal launch/attach failed - attempt "
                        f"{self.attempts}/{self.max_attempts}")
            self._sleep(self.launch_settle_sec)
            note = (f"terminal was DEAD - relaunched and attached after "
                    f"{now - self.down_since:.0f}s blind")
            self.note_ok()
            return note
        finally:
            self.lock.release()
