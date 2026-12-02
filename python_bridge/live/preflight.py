"""Fail-loud pre-flight + connection watchdog for the LIVE session.

Two generations live here:

- run_preflight (2026-07-19, triage-era): the original 5-check subset,
  kept for compatibility.
- run_full_preflight (§9.6): the user-approved 14-check suite from
  docs/LIVE_EVENT_MATRIX.md §A. Checks A1-A13 run here; A14 (full
  reconciliation / grid adoption) is executed by the driver as part of
  its startup sequence and appended to the same report. Every check
  yields a Finding with the matrix verdict (FATAL / FREEZE / WAIT / WARN
  / RESOLVE) so the caller can show the operator the FULL problem list
  at once and apply policy per class. Rerun after every reconnect
  (matrix §A header).

MT5 access is injected as a parameter (any object with the used
attributes) - production passes the MetaTrader5 module, tests pass a
stub; the module itself never imports MetaTrader5 (FARMNODE-importable)."""

from __future__ import annotations

import ctypes
import os
import sys
import time
from dataclasses import dataclass, field

# ACCOUNT_MARGIN_MODE values (MQL5 ENUM_ACCOUNT_MARGIN_MODE)
MARGIN_MODE_RETAIL_NETTING = 0
MARGIN_MODE_EXCHANGE = 1
MARGIN_MODE_RETAIL_HEDGING = 2

# SYMBOL_TRADE_MODE values (ENUM_SYMBOL_TRADE_MODE)
TRADE_MODE_DISABLED = 0
TRADE_MODE_LONGONLY = 1
TRADE_MODE_SHORTONLY = 2
TRADE_MODE_CLOSEONLY = 3
TRADE_MODE_FULL = 4


@dataclass
class PreflightReport:
    ok: bool
    blocking: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def run_preflight(mt5, symbol: str) -> PreflightReport:
    """The triage's fatal/config class, checked BEFORE the first order
    instead of discovered as runtime retcodes:

    - account margin mode MUST be RETAIL_HEDGING (a netting/FIFO account
      breaks the grid concept outright - TRADE_RETCODE_FIFO_CLOSE/
      HEDGE_PROHIBITED would fire on the second order);
    - terminal AND account algo-trading enabled (else every send dies
      with CLIENT/SERVER_DISABLES_AT);
    - symbol trade mode FULL (LONGONLY/SHORTONLY/CLOSEONLY starve one or
      both grid sides - the EA tolerates it by silently not trading that
      side, which for a supervisor is an operator decision, not a
      default);
    - stops_level/freeze_level == 0 (every rejection-model verification
      was done in that regime - ENGINE_PARITY task #107; nonzero is
      unverified territory, warned, not blocking);
    - trade allowed for the account/terminal connection is live."""
    blocking: list[str] = []
    warnings: list[str] = []

    term = mt5.terminal_info()
    acc = mt5.account_info()
    if term is None or acc is None:
        return PreflightReport(False, ["terminal_info()/account_info() unavailable - no IPC connection"])

    if not getattr(term, "connected", False):
        blocking.append("terminal is not connected to the trade server")
    if not getattr(term, "trade_allowed", False):
        blocking.append("algo trading disabled in the TERMINAL (AutoTrading button / options)")
    if not getattr(acc, "trade_allowed", False):
        blocking.append("trading disabled for the ACCOUNT (server side)")
    if not getattr(acc, "trade_expert", True):
        blocking.append("expert advisors disabled for the ACCOUNT (server side)")

    margin_mode = getattr(acc, "margin_mode", None)
    if margin_mode != MARGIN_MODE_RETAIL_HEDGING:
        blocking.append(
            f"account margin mode is {margin_mode!r}, need RETAIL_HEDGING({MARGIN_MODE_RETAIL_HEDGING + 0}) "
            f"- a netting/FIFO account structurally breaks the grid (FIFO_CLOSE/HEDGE_PROHIBITED)")

    sym = mt5.symbol_info(symbol)
    if sym is None:
        blocking.append(f"symbol_info({symbol!r}) unavailable - not selected/not offered by broker")
    else:
        mode = getattr(sym, "trade_mode", None)
        if mode != TRADE_MODE_FULL:
            blocking.append(f"{symbol} trade mode is {mode!r}, need FULL({TRADE_MODE_FULL}) "
                            f"- restricted modes starve one or both grid sides")
        stops = getattr(sym, "trade_stops_level", getattr(sym, "stops_level", 0)) or 0
        freeze = getattr(sym, "trade_freeze_level", getattr(sym, "freeze_level", 0)) or 0
        if stops or freeze:
            warnings.append(
                f"{symbol} stops_level={stops}/freeze_level={freeze}: distance-based rejections "
                f"are UNVERIFIED territory (every model verified at 0/0 - ENGINE_PARITY #107)")

    return PreflightReport(not blocking, blocking, warnings)


@dataclass
class ConnectionWatchdog:
    """TERMINAL_CONNECTED poller. poll() returns the current state and
    tracks the disconnect span; the caller decides the reaction (the
    triage: pause new opens while disconnected, alert past alert_after_sec
    - the real EA has NO such handling at all, this is supervisor-level
    armor)."""

    alert_after_sec: float = 60.0
    _down_since: float | None = None

    def poll(self, mt5, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        term = mt5.terminal_info()
        connected = bool(term is not None and getattr(term, "connected", False))
        if connected:
            self._down_since = None
            return {"connected": True, "down_for_sec": 0.0, "alert": False}
        if self._down_since is None:
            self._down_since = now
        down_for = now - self._down_since
        return {"connected": False, "down_for_sec": down_for,
                "alert": down_for >= self.alert_after_sec}


# ===========================================================================
# §9.6: the full matrix-§A suite
# ===========================================================================

@dataclass
class LiveConfig:
    """Everything the live driver needs to know that is NOT engine strategy
    state. expected_spec pins the symbol spec the sets were backtested
    against (A10 digest); max_grid_lot is the deepest planned rung's lot
    (A10 volume-cap check)."""
    symbol: str
    magic: int
    login: int
    account_currency: str = "USD"
    leverage: int = 500
    deviation_points: int = 20
    market_filling: int | None = None      # None = auto from symbol_info
    pending_filling: int = 2               # ORDER_FILLING_RETURN
    poll_interval_sec: float = 0.5
    history_slack_sec: float = 5 * 3600.0
    resolve_price_tol: float = 0.0050
    expected_spec: dict | None = None      # digits/point/contract_size/volume_min/step/max
    max_grid_lot: float | None = None
    # Operator-signed A9 bypass (25.08.2026, Alfa shadow-data decision): a
    # written reason turns the nonzero stops_level/freeze_level FATAL into a
    # loud WARN. The engine still models ONLY the 0/0 regime (#105/#107) -
    # this ack is legitimate solely for bots that place NO broker-side
    # TP/SL lines (market-order closes, as this driver does); if the shadow
    # proves out, the honest fix is the engine extension, not this flag.
    ack_stops_level: str | None = None
    clock_skew_warn_sec: float = 4 * 3600 + 300   # includes the server-TZ offset
    clock_skew_freeze_sec: float = 12 * 3600.0
    margin_warn_level: float = 300.0
    wal_path: str = "live_wal.jsonl"
    snapshot_path: str = "live_snapshot.pkl"
    lock_path: str = "live_bot.lock"
    snapshot_every_sec: float = 30.0
    heartbeat_every_sec: float = 300.0     # session-log pulse (0 = every loop)
    balance_jump_alert: float = 1.0        # unexplained balance move, account currency
    # T-175: how old the FIRST tick may be before the driver refuses to seed
    # its cursor from it. A freshly added symbol answers symbol_info_tick with
    # a stale tick, and seeding there replays history as live.
    first_tick_max_age_sec: float = 60.0
    # T-529 (03.10.2026): a batch whose NEWEST tick is older than first_tick_max_age_sec but not older than this is a
    # feed LAG (02.10 22:26: the Alfa terminal handed seven bots packs 60-62 s behind and two of them died FATAL on a
    # margin of 2 s and 0 s), not history: it is dropped whole (not stepped, not taped), loudly and rate-limited, and the
    # bot waits for fresh ticks. Older than this stays FATAL (T-175: the 27.08 batch was two years old, the 30.08 seed
    # 31 hours). 300 s is tick_resync_gap_sec, the longest blind window the driver already treats as a short blip.
    # 0 restores the pre-T-529 behaviour (any batch older than the ceiling is FATAL).
    stale_batch_grace_sec: float = 300.0
    stop_flag_every_ticks: int = 2000      # T-175: checked mid-batch too
    informer_path: str | None = None       # NevodInformer bridge file (MQL5\Files)
    # terminal fail-safe (2026-08-04): the bot heals its own IPC gateway
    terminal_path: str | None = None
    terminal_portable: bool = True
    terminal_init_kwargs: dict | None = None   # login/password/server, if any
    terminal_heal_grace_sec: float = 20.0      # IPC down this long -> heal
    terminal_heal_max_attempts: int = 6
    # after a blind window longer than this, resume from the CURRENT tick
    # instead of replaying the gap: a tick that already passed cannot be
    # traded, and replaying it would fire adds/closes at today's price
    tick_resync_gap_sec: float = 300.0
    # T-570: how many days the finished days of the tick tape (tape/ticks_YYYYMMDD.bin[.gz], rotated by day by the driver) are kept; None keeps them all (the behaviour before
    # the rotation). The newest two files are never removed. On a VPS a few days: the laboratory pulls the finished days before they go (T-550).
    tape_retention_days: float | None = None


# Finding verdicts (matrix vocabulary; RESOLVE = A12's "resolve WAL first")
FATAL = "FATAL"
FREEZE = "FREEZE"
WAIT = "WAIT"
WARN = "WARN"
RESOLVE = "RESOLVE"

# symbol_info().filling_mode bitmask / order type_filling values
_SYMBOL_FILLING_FOK = 1
_SYMBOL_FILLING_IOC = 2
_FILLING_FOK = 0
_FILLING_IOC = 1
_FILLING_RETURN = 2


@dataclass
class Finding:
    check: str      # "A2"
    verdict: str    # FATAL / FREEZE / WAIT / WARN / RESOLVE
    message: str


@dataclass
class FullPreflightReport:
    findings: list[Finding] = field(default_factory=list)

    def of(self, verdict: str) -> list[Finding]:
        return [f for f in self.findings if f.verdict == verdict]

    @property
    def ok(self) -> bool:
        """True when trading may START (WARNs allowed; RESOLVE means the
        caller must run WAL resolution before anything else - not a
        blocker by itself, the driver owns that step)."""
        return not any(f.verdict in (FATAL, FREEZE, WAIT) for f in self.findings)


def _pid_alive(pid: int) -> bool:
    """Never use os.kill(pid, 0) on Windows - it TERMINATES the target."""
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        k = ctypes.windll.kernel32
        h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            if not k.GetExitCodeProcess(h, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


# --- pid-reuse-proof holder identity (T-197, 2026-09-05) ---------------------
# A bare pid is not an identity. A bot.lock that survived a reboot names a pid
# the OS has since handed to somebody else, and `_pid_alive` then answers "the
# holder lives" about a process that has nothing to do with us. Two independent
# fingerprints close that: the holder's process START TIME (a pid reused after
# a reboot always started later than the lock was written) and the BOOT TIME
# stamped into the lock (a lock written before the current boot cannot have a
# live holder at all - that one works even on a legacy bare-pid lock, via its
# mtime).
_START_TIME_TOL = 2.0      # s: create_time resolution differs across APIs
_BOOT_TIME_TOL = 60.0      # s: boot_time() drifts with clock synchronisation


def _psutil():
    """psutil when present, else None. The module must stay importable on the
    farm box, so nothing here may hard-depend on it (§ FARMNODE-importable)."""
    try:
        import psutil
        return psutil
    except Exception:                                            # noqa: BLE001
        return None


def _boot_time() -> float:
    """Epoch seconds of the last OS boot; 0.0 when it cannot be told."""
    ps = _psutil()
    if ps is not None:
        try:
            return float(ps.boot_time())
        except Exception:                                        # noqa: BLE001
            pass
    if sys.platform == "win32":
        try:
            k = ctypes.windll.kernel32
            k.GetTickCount64.restype = ctypes.c_ulonglong
            return time.time() - float(k.GetTickCount64()) / 1000.0
        except Exception:                                        # noqa: BLE001
            return 0.0
    try:
        with open("/proc/stat") as f:
            for line in f:
                if line.startswith("btime "):
                    return float(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0.0


def _proc_start_time(pid: int) -> float | None:
    """Epoch seconds at which THIS pid's current process started, or None."""
    ps = _psutil()
    if ps is not None:
        try:
            return float(ps.Process(int(pid)).create_time())
        except Exception:                                        # noqa: BLE001
            return None
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        k = ctypes.windll.kernel32
        h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return None
        try:
            class _FILETIME(ctypes.Structure):
                _fields_ = [("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32)]
            created, exited, kern, user = (_FILETIME() for _ in range(4))
            if not k.GetProcessTimes(h, ctypes.byref(created), ctypes.byref(exited),
                                     ctypes.byref(kern), ctypes.byref(user)):
                return None
            ticks = (created.hi << 32) | created.lo   # 100ns units since 1601
            return ticks / 1e7 - 11644473600.0
        except Exception:                                        # noqa: BLE001
            return None
        finally:
            k.CloseHandle(h)
    try:
        with open(f"/proc/{int(pid)}/stat") as f:
            fields = f.read().rsplit(") ", 1)[-1].split()
        return _boot_time() + float(fields[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return None


def _proc_name(pid: int) -> str:
    ps = _psutil()
    if ps is None:
        return ""
    try:
        return str(ps.Process(int(pid)).name())
    except Exception:                                            # noqa: BLE001
        return ""


def _own_name() -> str:
    return _proc_name(os.getpid()) or os.path.basename(sys.executable)


@dataclass
class LockOwner:
    """What a lock file says about who holds it."""
    pid: int = 0
    start: float | None = None    # holder's process start time as recorded
    boot: float | None = None     # boot time at the moment the lock was written
    name: str = ""                # holder's executable name as recorded
    mtime: float | None = None    # lock file mtime (the legacy-format fallback)

    def alive(self) -> bool:
        """True only when the pid is live AND is still the SAME process that
        wrote the lock. Bare pid existence is not enough - see the block
        comment above."""
        if not self.pid or not _pid_alive(self.pid):
            return False
        boot = _boot_time()
        if boot:
            if self.boot is not None:
                if abs(self.boot - boot) > _BOOT_TIME_TOL:
                    return False          # lock written under a previous boot
            elif self.mtime is not None and self.mtime < boot - _BOOT_TIME_TOL:
                return False              # legacy lock, but older than the boot
        if self.start is not None:
            cur = _proc_start_time(self.pid)
            if cur is not None and abs(cur - self.start) > _START_TIME_TOL:
                return False              # pid reused by a younger process
        if self.name:
            cur_name = _proc_name(self.pid)
            if cur_name and cur_name.lower() != self.name.lower():
                return False              # pid reused by something else entirely
        return True


LOCK_ACQUIRED = "acquired"   # we own it now
LOCK_LIVE = "live"           # a LIVE instance owns it - yield, do not alarm
LOCK_STUCK = "stuck"         # holder is dead and the lock will not come off


class LiveHandover(RuntimeError):
    """NOT an error: a live instance of this same bot already owns the lock,
    so this duplicate steps aside. Raised instead of LiveFatal so a boot-time
    double start (T-197) reads as INFO/WARN and never as "human restart
    required" - the flight is healthy, there is simply one bot too many."""

    def __init__(self, pid: int, path: str):
        super().__init__(f"live instance pid {pid} holds {path}")
        self.pid = int(pid)
        self.path = str(path)


class SingleInstanceLock:
    """Policy S1: pid lockfile. A second bot on the same account+magic must
    not start; a stale lock (dead holder) is reclaimed silently - reboot
    recovery (F1) must not need a human.

    `acquire_status()` distinguishes the two failures that used to look the
    same and be reported the same way (a FATAL demanding a human):

      LOCK_LIVE  - the holder is alive and trading. The loser of a boot-time
                   race yields quietly; nothing is wrong with the flight.
      LOCK_STUCK - the holder is DEAD and the lock cannot be rewritten
                   (permissions, a read-only or full volume). THAT is the
                   only case a human has to come and look at."""

    def __init__(self, path: str, *, clock=time.time):
        self.path = str(path)
        self.held = False
        self.holder: LockOwner | None = None
        self.status = ""
        self.error = ""
        self._clock = clock

    @property
    def holder_pid(self) -> int:
        return self.holder.pid if self.holder else 0

    def _payload(self) -> str:
        return "%d %.3f %.3f %s" % (os.getpid(),
                                    _proc_start_time(os.getpid()) or 0.0,
                                    _boot_time(), _own_name())

    def read_owner(self) -> LockOwner:
        """Parse the lock file. Accepts BOTH the current 4-field payload and
        the legacy bare-pid file (a lock written by a bot that is still
        running from before this change must keep working)."""
        try:
            with open(self.path) as f:
                parts = f.read().strip().split(None, 3)
        except OSError:
            return LockOwner()
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            mtime = None
        if not parts:
            return LockOwner(mtime=mtime)
        try:
            pid = int(parts[0])
        except ValueError:
            return LockOwner(mtime=mtime)

        def _num(idx: int) -> float | None:
            if len(parts) <= idx:
                return None
            try:
                val = float(parts[idx])
            except ValueError:
                return None
            return val if val > 0 else None

        return LockOwner(pid=pid, start=_num(1), boot=_num(2),
                         name=parts[3] if len(parts) > 3 else "", mtime=mtime)

    def holder_age(self) -> float | None:
        """Seconds since the lock file was last written, or None."""
        owner = self.holder or self.read_owner()
        if owner.mtime is None:
            return None
        return max(0.0, self._clock() - owner.mtime)

    def acquire_status(self) -> str:
        if self.held:
            self.status = LOCK_ACQUIRED
            return self.status
        try:
            with open(self.path, "x") as f:
                f.write(self._payload())
            self.held = True
            self.holder = None
            self.status = LOCK_ACQUIRED
            return self.status
        except FileExistsError:
            pass
        except OSError as e:
            self.error = str(e)
            self.status = LOCK_STUCK
            return self.status

        owner = self.read_owner()
        self.holder = owner
        if owner.pid and owner.pid != os.getpid() and owner.alive():
            self.status = LOCK_LIVE
            return self.status
        # stale (dead holder, a pid reused after a reboot, or our own) - reclaim
        return self._reclaim(owner)

    # a live reclaim holds its claim for one read and one write; a claim that
    # outlives this wait belongs to a starter that died inside that window
    RECLAIM_WAIT_SEC = 2.0

    def _reclaim(self, stale: LockOwner) -> str:
        """30.09 review (P14): the reclaim used to be read-owner then
        open("w"). Two starters racing at boot against the pre-reboot bot's
        lock (T-197's exact scenario: the lock IS stale for both) both
        rewrote it and both got LOCK_ACQUIRED - two bots on one book.

        Now the rewrite is serialized by an exclusive create (O_EXCL) of a
        claim file named after the stale lock as it was judged (pid + mtime),
        so exactly one starter wins it, and the winner re-checks under the
        claim that the lock is still that stale one before rewriting it. The
        lock is rewritten in place, as before (never removed: a remove would
        race the other starter's create, and Windows refuses to remove a file
        another starter is reading). The loser does not re-judge staleness
        from a view that is already out of date: once the lock has changed
        hands it yields to the new owner as LOCK_LIVE."""
        claim = "%s.reclaim-%d-%.6f" % (self.path, stale.pid, stale.mtime or 0.0)
        deadline = time.monotonic() + self.RECLAIM_WAIT_SEC
        last_err = ""
        while True:
            try:
                fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                fd = None
            except OSError as e:     # e.g. the winner's claim mid-delete (Windows)
                fd, last_err = None, str(e)
            if fd is not None:
                try:
                    cur = self.read_owner()
                    if cur != stale:             # someone else got there first
                        self.holder = cur
                        self.status = LOCK_LIVE
                        return self.status
                    with open(self.path, "w") as f:
                        f.write(self._payload())
                except OSError as e:
                    self.error = str(e)
                    self.status = LOCK_STUCK
                    return self.status
                finally:
                    os.close(fd)
                    try:
                        os.remove(claim)
                    except OSError:
                        pass
                self.held = True
                self.status = LOCK_ACQUIRED
                return self.status
            cur = self.read_owner()
            if cur != stale:                     # the claim holder rewrote it
                self.holder = cur
                self.status = LOCK_LIVE
                return self.status
            if time.monotonic() >= deadline:
                self.error = last_err or (
                    f"reclaim of a stale lock never finished: {claim} was left "
                    f"by a starter that died mid-reclaim - delete it if no "
                    f"other bot is starting")
                self.status = LOCK_STUCK
                return self.status
            time.sleep(0.01)

    def acquire(self) -> bool:
        return self.acquire_status() == LOCK_ACQUIRED

    def release(self) -> None:
        if not self.held:
            return
        try:
            os.remove(self.path)
        except OSError:
            pass
        self.held = False


def run_full_preflight(mt5, cfg: LiveConfig, *,
                       wal_unresolved: int = 0,
                       lock: SingleInstanceLock | None = None,
                       clock=time.time) -> FullPreflightReport:
    """Matrix §A checks A1-A13. A11 uses `lock` if given (the driver holds
    it for the session); A12 takes the pre-scanned unresolved-intent count;
    A14 (reconciliation/adoption) is the driver's own startup step."""
    R = FullPreflightReport()
    add = lambda check, verdict, msg: R.findings.append(Finding(check, verdict, msg))

    term = mt5.terminal_info()
    acc = mt5.account_info()

    # A1 - IPC + trade-server link
    if term is None or acc is None:
        add("A1", WAIT, "terminal_info()/account_info() unavailable - no IPC connection")
        return R  # nothing else is checkable without the terminal
    if not getattr(term, "connected", False):
        add("A1", WAIT, "terminal is not connected to the trade server")

    # A2 - correct account: wrong account is the worst-case scenario
    login = int(getattr(acc, "login", 0) or 0)
    if login != cfg.login:
        add("A2", FATAL, f"terminal is logged into account {login}, config says {cfg.login}")

    # A3 - hedging margin mode
    if getattr(acc, "margin_mode", None) != MARGIN_MODE_RETAIL_HEDGING:
        add("A3", FATAL,
            f"account margin mode {getattr(acc, 'margin_mode', None)!r} is not "
            f"RETAIL_HEDGING({MARGIN_MODE_RETAIL_HEDGING}) - netting/FIFO breaks the grid")

    # A4 - account-side algo permission
    if not getattr(acc, "trade_allowed", False):
        add("A4", FREEZE, "trading disabled for the ACCOUNT (server side)")
    if not getattr(acc, "trade_expert", True):
        add("A4", FREEZE, "expert advisors disabled for the ACCOUNT (server side)")

    # A5 - terminal AutoTrading button
    if not getattr(term, "trade_allowed", False):
        add("A5", FREEZE, "algo trading disabled in the TERMINAL (AutoTrading button)")

    # A6 - currency + leverage match the config the sets were built for
    cur = str(getattr(acc, "currency", ""))
    lev = int(getattr(acc, "leverage", 0) or 0)
    if cur != cfg.account_currency:
        add("A6", FATAL, f"account currency {cur!r} != config {cfg.account_currency!r}")
    if lev != cfg.leverage:
        add("A6", FATAL, f"account leverage 1:{lev} != config 1:{cfg.leverage}")

    # A7 - symbol exists, visible, fully tradeable
    sym = mt5.symbol_info(cfg.symbol)
    if sym is None:
        add("A7", FATAL, f"symbol_info({cfg.symbol!r}) unavailable - not offered by broker")
        return R
    if not getattr(sym, "visible", True):
        add("A7", FATAL, f"{cfg.symbol} is not visible in Market Watch (symbol_select needed)")
    mode = getattr(sym, "trade_mode", None)
    if mode != TRADE_MODE_FULL:
        add("A7", FATAL, f"{cfg.symbol} trade mode {mode!r} != FULL({TRADE_MODE_FULL})")

    # A8 - fill policy supported (prevents 10030 forever)
    mask = int(getattr(sym, "filling_mode", 0) or 0)
    if cfg.market_filling is not None:
        supported = ((cfg.market_filling == _FILLING_FOK and mask & _SYMBOL_FILLING_FOK)
                     or (cfg.market_filling == _FILLING_IOC and mask & _SYMBOL_FILLING_IOC)
                     or cfg.market_filling == _FILLING_RETURN)
        if not supported:
            add("A8", FATAL, f"configured type_filling {cfg.market_filling} not in "
                             f"{cfg.symbol} filling_mode mask {mask}")
    elif not (mask & (_SYMBOL_FILLING_FOK | _SYMBOL_FILLING_IOC)):
        add("A8", WARN, f"{cfg.symbol} filling_mode mask {mask}: neither FOK nor IOC "
                        f"advertised - auto-choice falls back to RETURN, verify on demo")

    # A9 - stops_level/freeze_level: the engine hardcodes the verified
    # "both 0" reference-broker regime (contract §8) - nonzero is refused,
    # not warned: no silent fantasy about unmodeled distance rejections
    stops = getattr(sym, "trade_stops_level", getattr(sym, "stops_level", None))
    freeze_lvl = getattr(sym, "trade_freeze_level", getattr(sym, "freeze_level", None))
    if stops is None or freeze_lvl is None:
        add("A9", FATAL, f"{cfg.symbol} stops_level/freeze_level unreadable")
    elif stops or freeze_lvl:
        if cfg.ack_stops_level:
            # bypass is NEVER silent: the mark rides every startup log
            add("A9", WARN,
                f"{cfg.symbol} stops_level={stops}/freeze_level={freeze_lvl}: "
                f"ОБХОД ГЕЙТА по решению оператора ({cfg.ack_stops_level}) - "
                f"движок моделирует только режим 0/0 (#105/#107), обход "
                f"законен лишь для бота без брокерских TP/SL-линий; "
                f"расширение движка не сделано")
        else:
            add("A9", FATAL,
                f"{cfg.symbol} stops_level={stops}/freeze_level={freeze_lvl}: engine models "
                f"the 0/0 regime only (task #105/#107) - live here needs an engine extension")

    # A10 - symbol spec digest vs the spec the sets were backtested on
    if cfg.expected_spec:
        for key, want in cfg.expected_spec.items():
            got = getattr(sym, key, None)
            same = (got is not None
                    and (abs(float(got) - float(want)) < 1e-12
                         if isinstance(want, (int, float)) else got == want))
            if not same:
                add("A10", FREEZE, f"{cfg.symbol} spec drift: {key}={got!r}, "
                                   f"backtested with {want!r}")
    else:
        add("A10", WARN, "expected_spec not pinned in config - spec drift undetectable")
    vol_max = float(getattr(sym, "volume_max", 0.0) or 0.0)
    vol_step = float(getattr(sym, "volume_step", 0.0) or 0.0)
    if cfg.max_grid_lot is not None:
        if vol_max and cfg.max_grid_lot > vol_max:
            add("A10", FREEZE, f"deepest planned rung {cfg.max_grid_lot} lots exceeds "
                               f"volume_max {vol_max}")
        if vol_step and abs((cfg.max_grid_lot / vol_step)
                            - round(cfg.max_grid_lot / vol_step)) > 1e-6:
            add("A10", FATAL, f"max_grid_lot {cfg.max_grid_lot} is not a multiple of "
                              f"volume_step {vol_step} - config bug")

    # A11 - single instance (S1). The driver takes the lock itself, BEFORE
    # preflight, and yields quietly on LOCK_LIVE (T-197), so this path is only
    # reached by a caller that skipped that step; the two failures are still
    # named apart so the message says which one it is.
    if lock is not None and not lock.held:
        st = lock.acquire_status()
        if st == LOCK_LIVE:
            add("A11", FATAL, f"another live bot instance (pid {lock.holder_pid}) "
                              f"holds {lock.path}")
        elif st != LOCK_ACQUIRED:
            add("A11", FATAL, f"{lock.path} is held by a DEAD process and cannot "
                              f"be reclaimed: {lock.error or 'write refused'}")

    # A12 - unresolved WAL in-flight records
    if wal_unresolved:
        add("A12", RESOLVE, f"{wal_unresolved} unresolved WAL intent(s) - "
                            f"resolve per §G BEFORE anything else")

    # A13 - clock sanity (tick timestamps run in server TZ: the threshold
    # deliberately swallows a 2-3h offset). A HUGE skew is indistinguishable
    # from a closed market at startup (the last tick is Friday's all
    # weekend) - so this check never freezes: it warns, and §D's staleness
    # monitoring owns the in-session case (found by the first real demo
    # preflight, run on a Saturday).
    tick = mt5.symbol_info_tick(cfg.symbol)
    tick_t = float(getattr(tick, "time", 0) or 0) if tick is not None else 0.0
    if tick_t:
        skew = abs(clock() - tick_t)
        if skew >= cfg.clock_skew_freeze_sec:
            add("A13", WARN, f"last tick is {skew:.0f}s old - closed market or a "
                             f"dead feed; trading waits for fresh ticks anyway")
        elif skew >= cfg.clock_skew_warn_sec:
            add("A13", WARN, f"local-vs-tick clock skew {skew:.0f}s (server TZ offset "
                             f"included) - watch for staleness")
    else:
        add("A13", WARN, "no tick available for clock-skew check (market closed?)")

    return R
