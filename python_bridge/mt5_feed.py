from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timezone

import pandas as pd

import MetaTrader5 as mt5


def _as_server_time(dt: datetime) -> datetime:
    """The MetaTrader5 package interprets a NAIVE datetime in the MACHINE's
    local timezone and shifts it before querying - on this UTC+3 box a naive
    15:15 request came back as ticks stamped 12:15 (the "3-hour offset"
    mystery, task #105 UPDATE 13; verified 2026-07-19 by a direct naive-vs-
    aware A/B: naive -> 366 ticks at 12:15-12:18, tzinfo=utc -> the exact
    1170-tick 15:15-15:19 window requested). Attaching tzinfo=utc makes the
    API pass the numbers through UNSHIFTED, i.e. "interpret my values as
    server time" - which is what every caller in this project means (the
    whole tick cache is keyed in server time). Month-scale cache fetches
    survived the old behavior only because their 3h-shifted edges fell into
    weekend closures or grace-day padding; narrow windows were fully off."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

_TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
    "D1": mt5.TIMEFRAME_D1,
}


# Terminal-level "Max bars in chart" setting (Tools > Options > Charts) -
# caps how far back copy_rates_range can serve ANY timeframe (M1/M5/H1/...),
# completely separate from tick history (copy_ticks_range has its own,
# apparently much larger, download capacity - confirmed empirically 2026-07-13
# fetching 4+ years of raw ticks with no equivalent ceiling). Found live: the
# terminal's own default (100_000) silently returns exactly ONE bar - no
# error - for any copy_rates_range request reaching further back than
# ~maxbars/(bars-per-week) allows (measured: ~16 months back for M5 at the
# 100_000 default). Nothing in mt5.initialize()/copy_rates_range surfaces
# this as an error, so a caller doing bar-range history work (schedule-
# building, M1 cross-checks, any future multi-year bar fetch) would get
# silently wrong/truncated results with no exception to catch - exactly the
# kind of failure this project has been burned by with tick data this same
# day. CORRECTED 2026-07-21: the earlier note here claimed this setting
# lives only in the terminal's binary profile and "can only be changed via
# the GUI". It does not - it is `MaxBars=` under `[Charts]` in
# <MT5_TESTER_HOME>\config\common.ini (UTF-16LE + BOM, CRLF). The original check
# missed it because the terminal only WRITES that file on a graceful exit
# (see graceful_close_terminal), so on a box whose terminal had only ever
# been hard-killed the key was simply absent. Editing the ini while the
# terminal is STOPPED is now the reliable repair path - see
# repair_maxbars_ini() below (verified live: 100_000 -> 100_000_000 read
# back by terminal_info().maxbars after relaunch). This threshold is a
# generous floor (2M bars covers years of M1 history) so real production
# settings (raised to 100_000_000 on 2026-07-13) pass with headroom, while
# a terminal that's back at some low factory default gets caught immediately
# instead of silently corrupting the next multi-year bar fetch.
_MIN_SAFE_MAXBARS = 2_000_000


def _check_maxbars() -> None:
    info = mt5.terminal_info()
    if info is not None and info.maxbars < _MIN_SAFE_MAXBARS:
        print(f"[mt5_feed] WARNING: terminal maxbars={info.maxbars} is below the safe floor "
              f"({_MIN_SAFE_MAXBARS}) - copy_rates_range will silently return just ONE bar (no "
              f"error) for any historical range past roughly maxbars/(bars-per-week) back. Raise "
              f"it in the terminal: Tools > Options > Charts > Max bars in chart.", flush=True)


_COMMON_INI = r"<MT5_TESTER_HOME>\config\common.ini"
_TARGET_MAXBARS = 100_000_000


def repair_maxbars_ini(path: str = _COMMON_INI, target: int = _TARGET_MAXBARS) -> bool:
    """Raises `[Charts] MaxBars` in the terminal's common.ini to `target`.

    Turns the 2026-07-21 manual recovery into code (standing principle:
    manual work becomes code). After a power loss the terminal came back
    with maxbars=100_000 - the factory default - and every campaign start
    printed the _check_maxbars warning; the fix by hand was: graceful-close
    the terminal, edit the ini, relaunch, confirm via terminal_info().

    The terminal MUST be stopped: MT5 holds this config in memory and
    rewrites common.ini on its own (graceful) exit, so an edit made while
    it runs is silently overwritten at shutdown. Raises RuntimeError rather
    than pretending to succeed in that case.

    Returns True if the file was changed, False if it was already >= target
    (idempotent - safe to call on every boot). The file is UTF-16LE with a
    BOM and CRLF line ends; it is rewritten in exactly that encoding,
    because MT5 will not parse it otherwise."""
    import re

    if _terminal_pids():
        raise RuntimeError(
            "terminal64 is running - close it first (graceful_close_terminal), "
            "otherwise MT5 overwrites common.ini with its in-memory config on exit")

    enc = "utf-16-le"
    with open(path, "rb") as f:
        raw = f.read()
    bom = raw[:2] == b"\xff\xfe"
    text = raw[2:].decode(enc) if bom else raw.decode(enc)

    # Match the DIGITS only, never the line terminator: `\s*$` would eat the
    # CR of the file's CRLF ($ matches before \n in MULTILINE), and the
    # rewrite would silently downgrade that one line to a bare LF in a file
    # MT5 parses. Slicing on the digit span leaves \r\n untouched.
    m = re.search(r"^MaxBars=(\d+)", text, re.MULTILINE)
    if m is None:
        raise RuntimeError(f"no MaxBars= key in {path} - refusing to guess where to add it")
    if int(m.group(1)) >= target:
        return False

    text = text[:m.start()] + f"MaxBars={target}" + text[m.end():]
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "wb") as f:
        if bom:
            f.write(b"\xff\xfe")
        f.write(text.encode(enc))
    os.replace(tmp, path)
    return True


def _ensure_connected() -> None:
    """Auto-connect for the fetch entry points (2026-07-19): the old
    contract - "caller must have called connect() first" - was documented
    but bit twice in one day (a scratch script and the year-campaign
    fetcher both died with an opaque 'No IPC connection' after 30 useless
    retries). terminal_info() is a cheap liveness probe: None means no IPC
    session exists yet, so establish one; anything else means connect()
    would be a no-op anyway. Callers that manage the connection lifecycle
    explicitly (connect()/shutdown() pairs) are unaffected."""
    if mt5.terminal_info() is None:
        connect()


def connect(retries: int = 5, retry_delay_sec: float = 2.0) -> None:
    # The IPC channel to the terminal is known to hiccup transiently
    # (observed in practice: a brief IPC timeout right as an unrelated
    # second terminal process was starting/stopping elsewhere on the same
    # machine) - worth a few retries before treating it as a real failure.
    last_error = None

    for attempt in range(retries):
        # PIN the attach to the Tester terminal (2026-08-04): a bare
        # initialize() binds to ANY running terminal64 - with the live
        # bots' <MT5_LIVE_HOME> (and a stray broker install) running, a feed
        # attach could hijack the LIVE terminal's session. This module
        # manages <MT5_TESTER_HOME> exclusively (_TERMINAL_EXE below), so the
        # attach must name it; portable=True matches its /portable data dir.
        if mt5.initialize(path=_TERMINAL_EXE, portable=True):
            _check_maxbars()
            return

        last_error = mt5.last_error()

        if attempt < retries - 1:
            time.sleep(retry_delay_sec)

    raise RuntimeError(f"MetaTrader5.initialize() failed after {retries} attempts: {last_error}")


def shutdown() -> None:
    mt5.shutdown()


# Terminal-PROCESS restart utility (2026-07-13). NOT part of the tick-
# thinning fix in the end - a real full rebuild came back thinned even
# with a process restart before EVERY chunk, which is what led to finding
# the ACTUAL cause (a stale on-disk .tkc cache file - see
# _delete_stale_tick_cache_files() and fetch_ticks_range's docstring).
# Kept as a general-purpose utility: matches the existing manual recovery
# procedure for a wedged terminal ([[setka_tester_control_recovery]] - a
# silently-detached tester_control EA needs exactly this kill+relaunch
# sequence) and is useful for the "terminal is otherwise stuck" case.
_TERMINAL_EXE = r"<MT5_TESTER_HOME>\terminal64.exe"
_TERMINAL_CONFIG = r"<MT5_TESTER_HOME>\config\startup_tester_control.ini"
_TERMINAL_WORKDIR = r"<MT5_TESTER_HOME>"
_TERMINAL_KILL_SETTLE_SEC = 3.0
# 90s was enough for a quiet box; on a loaded one (live terminals + a fetch
# already running) launch->login->connect stretches to minutes and the cure
# aborted a 1h refetch at 2024-06 (2026-08-04). See the boot-recovery note:
# a second attach during login survives but takes minutes.
_TERMINAL_READY_TIMEOUT_SEC = 300.0
_TERMINAL_READY_POLL_SEC = 2.0


_TERMINAL_MAIN_WINDOW_CLASS = "MetaQuotes::MetaTrader::5.00"
_WM_CLOSE = 0x0010


def _terminal_pids() -> set[int]:
    # BYTES + tolerant decode, not text=True (core #108 UPDATE 41): under a
    # non-console parent (detached Start-Process, Git Bash) the default
    # text-mode decode of tasklist's OEM-codepage output raises inside
    # subprocess's reader thread and out.stdout comes back None - every
    # caller then dies on .splitlines() (this killed two probe dispatches
    # before the pass even started). The fields we parse are pure ASCII.
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq terminal64.exe",
                          "/FO", "CSV", "/NH"], capture_output=True)
    stdout = (out.stdout or b"").decode("ascii", errors="replace")
    pids = set()
    for line in stdout.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower().startswith("terminal64"):
            try:
                pids.add(int(parts[1]))
            except ValueError:
                pass
    return pids & _our_terminal_pids(pids)


def _our_terminal_pids(pids: set[int]) -> set[int]:
    """Restrict a terminal64 PID set to the TESTER install this module owns.

    2026-08-04 incident: a wedged-downloader cure ran taskkill /F /IM
    terminal64.exe and took down C:\\MT5Live too - the LIVE bots lost their
    terminal mid-session (they survived in WAIT, but a research refetch must
    never touch the money path). Every teardown here now filters by
    ExecutablePath, so other installs (MT5Live, a broker's own terminal) are
    invisible to this module.
    """
    if not pids:
        return set()
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='terminal64.exe'\" | "
          "ForEach-Object { \"$($_.ProcessId) $($_.ExecutablePath)\" }")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                          "-Command", ps], capture_output=True)
    text = (out.stdout or b"").decode("utf-8", errors="replace")
    ours = set()
    want = os.path.dirname(_TERMINAL_EXE).lower()
    for line in text.splitlines():
        bits = line.strip().split(None, 1)
        if len(bits) == 2 and bits[0].isdigit():
            if os.path.dirname(bits[1]).lower() == want:
                ours.add(int(bits[0]))
    # If the probe yields nothing (PowerShell blocked, odd environment) be
    # CONSERVATIVE: touch nothing rather than risk the live terminal.
    return ours


def graceful_close_terminal(timeout_sec: float = 30.0) -> bool:
    """Closes terminal64 the way the GUI's File->Exit does - posts WM_CLOSE
    to the MAIN window and waits for the process to exit. This is the ONLY
    path on which MT5 PERSISTS ITS CONFIG (window layout, the active
    Strategy-Tester view, Max bars in chart). Root-caused 2026-07-19 from
    the user's report: a maximized terminal came up on the main/welcome
    view instead of the Tester and couldn't start a pass, AND the maxbars
    warning kept returning every launch - both because every teardown here
    used taskkill /F, a hard kill that never triggers MT5's on-exit save,
    so the profile was frozen at whatever was saved once after install.
    Returns True if the process exited cleanly within timeout_sec; False
    means the caller should fall back to a force kill (a wedged terminal
    may ignore WM_CLOSE)."""
    import ctypes
    import ctypes.wintypes as wt
    pids = _terminal_pids()
    if not pids:
        return True
    try:
        mt5.shutdown()  # drop our IPC session so it isn't what holds it open
    except Exception:
        pass
    user32 = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(256)

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _lp):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            user32.GetClassNameW(hwnd, buf, 256)
            # the top-level main window carries MT5's own window class;
            # WM_CLOSE there is exactly what File->Exit sends (config saved)
            if buf.value == _TERMINAL_MAIN_WINDOW_CLASS:
                user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        return True

    user32.EnumWindows(_cb, 0)
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if not _terminal_pids():
            return True
        time.sleep(0.5)
    return not _terminal_pids()


def tester_single_testing_ready() -> bool | None:
    """True when the Strategy Tester is in SINGLE-TESTING mode with its
    Start button reachable - the state tester_control needs to dispatch a
    pass (the user's 2026-07-19 bug: after a config-losing hard kill the
    terminal came up on the 'Обзор' view where the Start button doesn't
    exist and passes can't start). Resolves the SAME control chain
    tester_control's MTtester.mqh::GetHandle uses, INCLUDING its build>5000
    quirk (it skips control 0xE81E on modern builds - verified against this
    build 5833; probing with 0xE81E gives a false negative). None when no
    terminal window is found."""
    import ctypes
    import ctypes.wintypes as wt
    pids = _terminal_pids()
    if not pids:
        return None
    user32 = ctypes.windll.user32
    cls = ctypes.create_unicode_buffer(256)
    roots: list = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _lp):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            user32.GetClassNameW(hwnd, cls, 256)
            if cls.value == _TERMINAL_MAIN_WINDOW_CLASS:
                roots.append(hwnd)
        return True

    user32.EnumWindows(_cb, 0)
    if not roots:
        return None
    root = roots[0]
    # try BOTH chains - build>5000 skips 0xE81E (the modern one, this build
    # 5833), older builds keep it. If EITHER resolves, single-testing's Start
    # button exists. Reading the build to pick one needs an mt5 session that
    # may not be up; trying both is session-free and equally correct.
    for chain in ((0x804E, 0x2712, 0x4196), (0xE81E, 0x804E, 0x2712, 0x4196)):
        h = root
        for cid in chain:
            h = user32.GetDlgItem(h, cid)
            if not h:
                break
        if h:
            return True
    return False


def terminal_connected() -> bool | None:
    """True/False = the persistent terminal IS / IS NOT connected to the
    broker; None when no terminal/session is reachable. run_backtest_pass's
    pass-start guard uses this to tell a transient BrokerR-ECN disconnect
    (ACK accepted but the pass never starts - wait the reconnect out) from a
    genuinely wedged tester panel (restart). terminal_info().connected is the
    live link state - distinct from tester_single_testing_ready(), which only
    checks the Start button's existence and stays True while disconnected."""
    try:
        if not mt5.initialize():
            return None
        ti = mt5.terminal_info()
    except Exception:
        return None
    return bool(ti.connected) if ti is not None else None


def _tester_pass_active(window_sec: float = 180.0) -> bool:
    """True when the Strategy Tester looks BUSY (its journal was written to
    within window_sec) - the guard that keeps the automatic wedge-cure
    terminal restart (fetch_ticks_range) from killing a live pass. The
    Tester-journal-mtime signal is the same one the pass watchdog uses
    ([[nevod-pass-start-verification]]); terminal64 CPU% is explicitly NOT a
    reliable busy signal. Unreadable logs -> False (an idle-looking tester
    never blocks the cure; a genuinely active pass writes constantly)."""
    try:
        logs = os.path.join(_TERMINAL_WORKDIR, "Tester", "logs")
        newest = max((os.path.getmtime(os.path.join(logs, n))
                      for n in os.listdir(logs) if n.endswith(".log")), default=0.0)
        return (time.time() - newest) < window_sec
    except OSError:
        return False


def restart_terminal_process(ready_timeout_sec: float = _TERMINAL_READY_TIMEOUT_SEC,
                              graceful: bool = True) -> None:
    """Restarts terminal64 (/portable + the tester_control startup config,
    working directory C:\\MT5Tester - see [[nevod_project]]/
    [[setka_mt5_portable_mode]]: without /portable or this exact working
    directory it silently uses the wrong, empty data folder), then polls
    until it's back up, logged in, and connected. Raises RuntimeError if it
    doesn't return within ready_timeout_sec - a caller mid-fetch should
    treat that as a hard failure, not retry blindly against a stuck
    terminal.

    graceful=True (default, 2026-07-19): tries graceful_close_terminal()
    FIRST so MT5 saves its config (layout/tester-view/maxbars persist -
    the user-reported maximize-on-wrong-window + returning-maxbars-warning
    fix). Falls back to taskkill /F only if WM_CLOSE doesn't take (a
    genuinely wedged terminal). graceful=False forces the old hard kill -
    kept for the true-wedge recovery path where saving config is pointless
    or the terminal won't respond to WM_CLOSE anyway."""
    closed = graceful_close_terminal() if graceful else False
    if not closed:
        try:
            mt5.shutdown()
        except Exception:
            pass
        # /IM would kill EVERY terminal64 on the box (it took down the live
        # bots' <MT5_LIVE_HOME> on 2026-08-04) - kill only OUR tester PIDs
        for pid in _terminal_pids():
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           capture_output=True)
    time.sleep(_TERMINAL_KILL_SETTLE_SEC)  # let the process fully exit before relaunching
    subprocess.Popen([_TERMINAL_EXE, "/portable", f"/config:{_TERMINAL_CONFIG}"],
                      cwd=_TERMINAL_WORKDIR)

    deadline = time.time() + ready_timeout_sec
    while time.time() < deadline:
        if mt5.initialize() and mt5.account_info() is not None:
            _check_maxbars()
            return
        time.sleep(_TERMINAL_READY_POLL_SEC)
    raise RuntimeError(f"terminal64.exe did not come back up, log in, and connect within "
                        f"{ready_timeout_sec:.0f}s of being restarted")


def ensure_maxbars(target: int = _TARGET_MAXBARS,
                    ready_timeout_sec: float = _TERMINAL_READY_TIMEOUT_SEC) -> bool:
    """Guarantees the terminal's Max-bars-in-chart is above the safe floor,
    restarting it if that is what it takes. Returns True if anything was
    changed.

    The whole 2026-07-21 manual sequence in one call, so it can run
    unattended from boot_recovery instead of being noticed by a human
    reading a warning line in a campaign log (that warning had been
    printing on every start since the blackout, and nothing acted on it).

    Terminal down -> just repairs the ini and returns; it is the caller's
    business whether a terminal should be running at all. Terminal up and
    already fine -> no-op. Terminal up and BELOW the floor -> graceful
    close (so MT5 doesn't overwrite our edit at exit), repair, relaunch,
    and verify by reading maxbars back from the live terminal - a repair
    that didn't take is raised, never reported as success."""
    if not _terminal_pids():
        return repair_maxbars_ini(target=target)

    _ensure_connected()
    info = mt5.terminal_info()
    if info is not None and info.maxbars >= _MIN_SAFE_MAXBARS:
        return False

    if not graceful_close_terminal():
        raise RuntimeError("terminal64 ignored WM_CLOSE - refusing to hard-kill it here, "
                           "because a forced exit is exactly what loses the config we are "
                           "about to write (see graceful_close_terminal)")
    repair_maxbars_ini(target=target)
    restart_terminal_process(ready_timeout_sec=ready_timeout_sec)

    info = mt5.terminal_info()
    if info is None or info.maxbars < _MIN_SAFE_MAXBARS:
        raise RuntimeError(f"maxbars is still {getattr(info, 'maxbars', None)} after the ini "
                           f"repair and restart - the terminal is not reading "
                           f"{_COMMON_INI}, fall back to the GUI (Options > Charts)")
    return True


# ACTUAL root cause of the 2026-07-13 tick-thinning incident (see
# fetch_ticks_range's docstring for the full chronology of dead ends before
# this was found): the terminal keeps its OWN on-disk tick cache, one file
# per calendar month, at
# {data_path}\bases\{account server}\ticks\{symbol}\{YYYYMM}.tkc - found by
# directly inspecting <MT5_TESTER_HOME>\bases\BrokerR-ECN\ticks\EURUSD\*.tkc.
# The Aug-Dec 2025 files were frozen at a stale, INCOMPLETE state (mtime
# 2026-01-09, weeks before this incident) and copy_ticks_range() was
# simply serving that stale local file's contents - confirmed by deleting
# them and re-fetching: the identical range immediately came back at full,
# correct density, in the SAME already-running terminal process, no
# restart of any kind needed. Every process-restart/IPC-reconnect/soak-wait
# mitigation tried before this was solving the wrong layer - none of them
# touch this on-disk file at all, which is exactly why none of them ever
# worked on the real multi-chunk rebuild. Deleting the file before every
# fetch is cheap (a file delete, not a process restart) and forces a
# genuine fresh download from the broker every time - always correct at
# the cost of never getting a free "already on disk" fetch, which is the
# right tradeoff here since this function is only ever called from
# tick_cache.py's cache-MISS path in the first place (a caller who already
# determined THIS exact window was never fetched before by OUR OWN cache -
# paying for a real download is expected, not wasted work).
def terminal_tick_cache_dir(symbol: str) -> str | None:
    """{data_path}\\bases\\{account server}\\ticks\\{symbol}\\ - the
    terminal's OWN on-disk tick cache directory for this symbol (see
    _delete_stale_tick_cache_files' docstring for how this path was found).
    None if not connected. Public (not the leading-underscore local helper
    _delete_stale_tick_cache_files uses) because scripts/
    _fetch_symbol_ticks_once.py's caller needs it too, to watch the
    *.tkc month-files GROW as a real, external progress signal for a
    fetch in progress (2026-07-15, user request: "монитор увеличения
    тикового файла, если не растёт - едем дальше" - growth-based give-up
    instead of a blind fixed timeout)."""
    info = mt5.terminal_info()
    acc = mt5.account_info()
    if info is None or acc is None:
        return None
    return os.path.join(info.data_path, "bases", acc.server, "ticks", symbol)


def _tick_cache_month_files(symbol: str, date_from: datetime, date_to: datetime) -> list[str]:
    ticks_dir = terminal_tick_cache_dir(symbol)
    if ticks_dir is None:
        return []
    paths = []
    year, month = date_from.year, date_from.month
    while (year, month) <= (date_to.year, date_to.month):
        paths.append(os.path.join(ticks_dir, f"{year:04d}{month:02d}.tkc"))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return paths


_TKC_FRESH_SEC = 24 * 3600.0


def _delete_stale_tick_cache_files(symbol: str, date_from: datetime, date_to: datetime) -> None:
    """Only deletes month files older than _TKC_FRESH_SEC (2026-07-19): the
    staleness incident this delete exists for involved files frozen for
    WEEKS - a file the terminal wrote within the last day cannot be that.
    Unconditional deletion turned every repeated fetch attempt of the same
    window into a cold broker re-download, and after several such cycles
    in a row the terminal stopped re-downloading the range altogether
    (instant empty responses; the AUDUSD-2024 campaign loop) - the delete
    itself became the availability problem it was guarding against."""
    now = time.time()
    for path in _tick_cache_month_files(symbol, date_from, date_to):
        try:
            if now - os.path.getmtime(path) < _TKC_FRESH_SEC:
                continue
            os.remove(path)
        except OSError:
            pass  # doesn't exist yet, or already deleted - fine either way


# How many extra stability rounds a still-progressing download may buy. Each
# round is a full _fetch_stable_ticks budget, so this is a ceiling on a
# pathological case, not an expected cost: a healthy download stabilizes and
# breaks out on its first or second round.
_TKC_PROGRESS_MAX_ROUNDS = 6


def _tkc_fingerprint(symbol: str, date_from: datetime, date_to: datetime) -> tuple:
    """(name, size, mtime) of the terminal's own monthly tick files for this
    range. Comparing two fingerprints answers the only question that matters
    when a fetch times out: is the terminal still PUTTING BYTES ON DISK, or
    has it stalled? Missing files simply do not appear - their later
    appearance is itself progress."""
    out = []
    for path in _tick_cache_month_files(symbol, date_from, date_to):
        try:
            st = os.stat(path)
        except OSError:
            continue
        out.append((os.path.basename(path), st.st_size, st.st_mtime))
    return tuple(sorted(out))


def _ticks_df(ticks) -> pd.DataFrame:
    """Structured tick array -> DataFrame whose "time" carries the TRUE
    MILLISECOND timestamps (time_msc), not the second-floored "time" field
    (task #32, 2026-07-26, user decision). The terminal serves time_msc for
    free and the tester's own .tkc bases are ms - second-flooring was
    throwing real tick timing away and left the cache MIXED-resolution
    (2022 cross backfills = ms via an out-of-repo path, everything fetched
    through here = s), which is what blew up the old exact-timestamp
    reconcile on AUDCAD. Fallback to the seconds field only if a broker
    build ever omits time_msc."""
    df = pd.DataFrame(ticks)
    if "time_msc" in df.columns:
        df["time"] = pd.to_datetime(df["time_msc"], unit="ms")
    else:
        df["time"] = pd.to_datetime(df["time"], unit="s")
    # slim to the canonical cache schema right here, PER CHUNK: the raw
    # 8-column tick struct held across a 4-year chunked fetch is what
    # MemoryError'd the 110M-tick EURUSD re-download (01:38 27.07) even on
    # an 80GB box - last/volume/flags/volume_real are dead weight nothing
    # downstream reads (the parquet cache stores time/bid/ask only)
    return df[["time", "bid", "ask"]]


def fetch_rates(symbol: str, timeframe: str, bars: int) -> pd.DataFrame:
    tf = _TIMEFRAMES[timeframe]
    rates = mt5.copy_rates_from_pos(symbol, tf, 0, bars)

    if rates is None or len(rates) == 0:
        raise RuntimeError(f"copy_rates_from_pos({symbol}, {timeframe}) failed: {mt5.last_error()}")

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    return df


def fetch_rates_range(symbol: str, timeframe: str, date_from: datetime, date_to: datetime,
                      retries: int = 5) -> pd.DataFrame:
    """Like fetch_rates, but for an explicit historical range, used by the
    backtest precompute script. "time" is left as raw epoch seconds (not
    converted to a Timestamp) — it gets written straight into the replay
    schedule and must match exactly what TimeCurrent() replays during a
    backtest, with no timezone round-trip in between.

    Ретраит транзиентные отказы IPC: параллельный старт нескольких кампаний
    ронял copy_rates_range с 'Terminal: Call failed' (прожиг 2026-07-09,
    GBPUSD умер на representative_price) — символ выбирается заново и запрос
    повторяется с нарастающей паузой."""
    tf = _TIMEFRAMES[timeframe]
    _ensure_connected()
    date_from, date_to = _as_server_time(date_from), _as_server_time(date_to)
    last_error = None
    for attempt in range(retries):
        rates = mt5.copy_rates_range(symbol, tf, date_from, date_to)
        if rates is not None and len(rates) > 0:
            return pd.DataFrame(rates)
        last_error = mt5.last_error()
        if attempt < retries - 1:
            mt5.symbol_select(symbol, True)
            time.sleep(2.0 * (attempt + 1))

    raise RuntimeError(f"copy_rates_range({symbol}, {timeframe}) failed after {retries} attempts: {last_error}")


# 3, не 12 (ревью 2026-07-10): 12-месячный чанк калиброван на EURUSD, а
# XAUUSD-плотность роняет САМ ТЕРМИНАЛ ('Terminal: Out of memory') уже на
# 12 месяцах - проверено при закачке окна бенчмарка. 3 месяца безопасны
# для всех виденных тикеров; для редких лент это лишь больше вызовов.
_TICK_FETCH_CHUNK_MONTHS = 3

# Two-stage stability check (2026-07-13, see fetch_ticks_range's docstring
# for the live evidence this is based on). Stage 1 is fast/cheap and
# catches a result that's still visibly climbing call-to-call. Stage 2 is
# slow and catches a result that LOOKS settled over stage-1's short
# spacing but is actually an incomplete plateau of the terminal's own
# background history download, which was observed to take several minutes
# to resolve, not seconds.
#
# _FAST_MAX_ATTEMPTS bumped 10 -> 30 the same day: once
# _delete_stale_tick_cache_files() started forcing a GENUINE fresh
# broker-side download on every single chunk (not just the previously-
# thinned months), a real cold 3-month EURUSD chunk stayed at ZERO ticks
# for longer than 10*15s=150s before the broker delivered anything at all
# (confirmed live: the real rebuild's very first, coldest chunk raised
# "failed" at exactly this point) - 150s was tuned back when a cold-start
# only needed one or two retries (a WARM terminal that already had SOME
# local history for the symbol, just not this exact stale range); forcing
# a true from-scratch download changes that baseline.
_FAST_POLL_SEC = 15.0
_FAST_MAX_ATTEMPTS = 30
_SOAK_SEC = 180.0
_MAX_SOAK_ROUNDS = 4  # bounds worst case at _MAX_SOAK_ROUNDS * ~(_SOAK_SEC + fast-loop time)


def _copy_ticks_stable_once(symbol: str, date_from: datetime, date_to: datetime,
                            progress_cb=None) -> int:
    """Stage 1: polls copy_ticks_range until two consecutive reads
    _FAST_POLL_SEC apart agree (or _FAST_MAX_ATTEMPTS is exhausted).
    Returns the agreed-upon tick array, raising RuntimeError if it never
    even reaches this cheap bar.

    progress_cb (2026-07-25) makes even a SINGLE-chunk fetch (a short tail
    top_up - the common "обновить" case) show live movement: each poll emits
    the attempt number and the current tick count, so a running download's
    count climbs and a genuinely-stuck one shows attempts advancing while the
    count stays 0 - both distinguishable from a frozen status string."""
    ticks = None
    prev_len = None
    stable_count = 0
    date_from, date_to = _as_server_time(date_from), _as_server_time(date_to)
    for attempt in range(_FAST_MAX_ATTEMPTS):
        if attempt:
            time.sleep(_FAST_POLL_SEC)
        ticks = mt5.copy_ticks_range(symbol, date_from, date_to, mt5.COPY_TICKS_ALL)
        cur_len = len(ticks) if ticks is not None else 0
        if progress_cb is not None:
            progress_cb(f"докачка: опрос терминала {attempt + 1}/{_FAST_MAX_ATTEMPTS}, "
                        f"{cur_len:,} тиков" + ("" if cur_len else " (данные ещё не пришли)"))
        if cur_len == 0:
            prev_len = None
            stable_count = 0
            continue
        if prev_len is not None and cur_len == prev_len:
            stable_count += 1
            if stable_count >= 1:  # two consecutive identical non-zero reads
                break
        else:
            stable_count = 0
        prev_len = cur_len
    if ticks is None or len(ticks) == 0:
        raise RuntimeError(f"copy_ticks_range({symbol}) failed: {mt5.last_error()}")
    if stable_count < 1:
        raise RuntimeError(
            f"copy_ticks_range({symbol}, {date_from}, {date_to}) never stabilized after "
            f"{_FAST_MAX_ATTEMPTS} attempts (last count {len(ticks)}) - terminal may still be "
            f"downloading history for this range; retry later rather than trust a possibly-"
            f"partial result"
        )
    return ticks


def _fetch_stable_ticks(symbol: str, date_from: datetime, date_to: datetime, progress_cb=None):
    """Stage 1 + stage 2: a fast-stable read is provisional until it also
    survives one _SOAK_SEC wait-and-reread. If the soak read disagrees,
    THAT becomes the new provisional value and the whole check repeats
    (the terminal was still catching up) - up to _MAX_SOAK_ROUNDS times."""
    date_from, date_to = _as_server_time(date_from), _as_server_time(date_to)
    ticks = _copy_ticks_stable_once(symbol, date_from, date_to, progress_cb=progress_cb)
    for soak in range(_MAX_SOAK_ROUNDS):
        if progress_cb is not None:
            progress_cb(f"докачка: контрольная выдержка {soak + 1}/{_MAX_SOAK_ROUNDS} "
                        f"({_SOAK_SEC:.0f}с), {len(ticks):,} тиков")
        time.sleep(_SOAK_SEC)
        soak_ticks = mt5.copy_ticks_range(symbol, date_from, date_to, mt5.COPY_TICKS_ALL)
        soak_len = len(soak_ticks) if soak_ticks is not None else 0
        if soak_len == len(ticks):
            return ticks
        # grew (or, less likely, shrank/errored) during the soak - the
        # fast-stable count was a plateau, not the real answer; re-run the
        # fast check from here so a still-actively-growing read doesn't
        # get accepted just because it happened to match the soak read.
        ticks = _copy_ticks_stable_once(symbol, date_from, date_to, progress_cb=progress_cb)
    raise RuntimeError(
        f"copy_ticks_range({symbol}, {date_from}, {date_to}) kept changing across "
        f"{_MAX_SOAK_ROUNDS} soak rounds ({_SOAK_SEC:.0f}s apart) - terminal's background "
        f"history download is unusually slow for this range; retry later"
    )


def fetch_ticks_range(symbol: str, date_from: datetime, date_to: datetime,
                       chunk_months: int = _TICK_FETCH_CHUNK_MONTHS,
                       progress_cb=None) -> pd.DataFrame:
    """Real tick data (bid/ask/time_msc) for a historical range, via
    mt5.copy_ticks_range. Needed for the engine's TICK-mode (op_stop gap
    handling, the adversarial stress battery, walk-forward runs).

    Confirmed empirically (2026-07-06, benchmark_memory_scaling.py): a
    single copy_ticks_range call for a 36-month EURUSD window makes the MT5
    TERMINAL ITSELF fail with "Terminal: Out of memory" - a failure inside
    MT5's own tick-retrieval machinery, unrelated to how much RAM the
    calling Python process has free. 24 months succeeded (55M ticks); 36
    months did not - so requests longer than chunk_months are split into
    consecutive sub-ranges, each fetched separately and concatenated here,
    keeping every individual copy_ticks_range call well under the point
    where the terminal itself falls over, regardless of how long a window
    the caller actually wants.

    Real bug found and fixed 2026-07-13 (long chase, ROOT CAUSE at the very
    end - see docs/ARCHITECTURE.md §5.9 for the full chronology): a "cold"
    range appeared to return a NON-EMPTY but INCOMPLETE result, with a
    systematic ~2x thinning spread across whole months, invisible to
    detect_gaps (ticks are still arriving continuously, just at roughly
    half the true density) - reproduced on the real 2022-06..today rebuild
    FIVE times running, surviving every session/process-level mitigation
    tried in between (two-stage stability polling with a long soak wait,
    per-chunk mt5.shutdown()+connect() IPC reconnects, a single upfront
    terminal64.exe process restart, then restarting the actual PROCESS
    before EVERY chunk) - all of that chasing was solving the wrong layer.

    ACTUAL root cause, found by inspecting the terminal's OWN on-disk tick
    cache directly: {data_path}\\bases\\{server}\\ticks\\{symbol}\\
    {YYYYMM}.tkc, one file per calendar month. The affected months' files
    were frozen at a stale, incomplete state from a much earlier session -
    copy_ticks_range() was simply serving that stale local file's bytes,
    never re-validating or re-downloading from the broker, regardless of
    which process/session asked for it. Confirmed by direct experiment:
    deleting the stale .tkc file(s) and re-fetching in the SAME already-
    running terminal (no restart of any kind) immediately returned full,
    correct density. See _delete_stale_tick_cache_files(), called below
    before every atomic fetch - this makes every fetch_ticks_range() call
    a genuine fresh download from the broker, which is the correct
    tradeoff here (this function is only ever reached from tick_cache.py's
    cache-MISS path - the caller already determined this window was never
    cached by OUR OWN layer, so paying for a real download is expected,
    not wasted work). The two-stage stability check below is KEPT - a
    forced-fresh download can still race a genuinely slow broker-side
    catch-up, a real, separate, always-possible failure mode - but no
    terminal restart of any kind is needed anymore. Every catalog
    test_run computed against a cache file fetched before THIS
    (cache-file-deletion) fix should be treated as suspect for any
    calendar range this thinning could have touched."""
    from dateutil.relativedelta import relativedelta

    _ensure_connected()
    if date_to - date_from <= pd.Timedelta(days=chunk_months * 31):
        _delete_stale_tick_cache_files(symbol, date_from, date_to)
        try:
            ticks = _fetch_stable_ticks(symbol, date_from, date_to, progress_cb=progress_cb)
        except RuntimeError as e:
            # Failure triage (2026-07-26): a RuntimeError here is one of TWO
            # very different things, each with its own cure.
            #
            # (a) DEAD IPC: the MetaTrader5 IPC is PER-PROCESS state - one
            # thread calling shutdown() (or a transient terminal hiccup)
            # kills it for every other in-flight fetch in the process, and
            # each then died instantly with (-10004, 'No IPC connection') +
            # a red cross, 11 pairs at once (the GUI incident).
            # _ensure_connected can't catch it (the session died AFTER
            # entry). One forced reinitialize + a single retry heals it.
            if "-10004" in str(e) or "No IPC" in str(e):
                print(f"[mt5_feed] {symbol}: IPC connection died mid-fetch ({e}) - "
                      f"forcing reconnect and retrying once", flush=True)
                try:
                    mt5.shutdown()
                except Exception:  # noqa: BLE001
                    pass
                connect()
                try:
                    ticks = _fetch_stable_ticks(symbol, date_from, date_to, progress_cb=progress_cb)
                    df = _ticks_df(ticks)
                    from python_bridge import tick_cache as _tc
                    _tc.record_density(symbol, df["time"].values, date_from, date_to,
                                       source="fetch_ticks_range")
                    return df
                except RuntimeError as e2:
                    # 2026-07-27 (the 2022-backfill queue burn): "-10004" is NOT
                    # a reliable dead-IPC diagnosis - _copy_ticks_stable_once
                    # attaches whatever mt5.last_error() happens to hold when a
                    # COLD range polls empty for the whole fast budget, so a
                    # serving-wedged terminal (data on disk, copy returns
                    # nothing) lands here too. A single blind retry then burned
                    # 15 min per symbol and killed the task (GBPUSD 16:57,
                    # USDCAD 17:12). Reconnect didn't cure it -> treat it as
                    # the cold/wedged class: fall THROUGH to the patient
                    # tkc-fingerprint loop below, which owns the documented
                    # wedge cure (terminal restart).
                    print(f"[mt5_feed] {symbol}: reconnect+retry did not cure it ({e2}) - "
                          f"falling through to the cold-download/wedge path", flush=True)
                    e = e2
            # (b) cold download slower than the stability budget - the
            # pre-existing retry-without-tkc-reset path below.
            # Cold-download slower than the stability budget (2026-07-19:
            # a congested day kept a 3-month chunk at ZERO ticks past the
            # full 450s fast loop twice in a row). One more full round
            # WITHOUT re-deleting the .tkc files - they were wiped seconds
            # ago, so the staleness concern the delete exists for cannot
            # apply, and the retry rides the download already in flight
            # instead of restarting it from byte zero.
            print(f"[mt5_feed] fetch of {symbol} {date_from}..{date_to} did not stabilize "
                  f"({e}); retrying WITHOUT the tkc reset (download keeps its progress)",
                  flush=True)
            # 2026-07-21: one extra round used to be the whole budget, and
            # AUDUSD proved it too short - the pipeline red-crossed the pair
            # on copy_ticks_range "(1, 'Success')" (= data not there YET)
            # while the terminal's own .tkc files kept growing for another
            # five minutes afterwards. Giving up while bytes are still
            # arriving is never right, so the budget now follows the
            # DOWNLOAD rather than a fixed count: keep going as long as the
            # on-disk tick base changes between attempts, with a hard cap so
            # a genuinely wedged terminal still fails instead of hanging.
            ticks = None
            wedge_restart_done = False
            fp = _tkc_fingerprint(symbol, date_from, date_to)
            for attempt in range(_TKC_PROGRESS_MAX_ROUNDS):
                if progress_cb is not None:
                    progress_cb(f"докачка: холодная загрузка, раунд {attempt + 1}/"
                                f"{_TKC_PROGRESS_MAX_ROUNDS} (терминал качает историю)")
                try:
                    ticks = _fetch_stable_ticks(symbol, date_from, date_to, progress_cb=progress_cb)
                    break
                except RuntimeError as retry_err:
                    new_fp = _tkc_fingerprint(symbol, date_from, date_to)
                    if new_fp == fp:
                        # NOTHING arrived across a whole round - the History
                        # Center downloader is WEDGED (documented failure:
                        # "instant-empty responses after sustained sequential
                        # downloading; the cure is a terminal restart" -
                        # observed live 2026-07-26: 21/30 polls, 0 ticks, tkc
                        # bytes frozen, zero traffic). Apply the documented
                        # cure AUTOMATICALLY, once per fetch, and only while
                        # no Tester pass is running (a restart would kill it).
                        if not wedge_restart_done and not _tester_pass_active():
                            wedge_restart_done = True
                            print(f"[mt5_feed] {symbol}: downloader WEDGED (tkc frozen) - "
                                  f"restarting the terminal (documented cure) and retrying",
                                  flush=True)
                            if progress_cb is not None:
                                progress_cb("докачка: даунлоадер терминала заклинил - "
                                            "перезапускаю терминал (штатное лечение)")
                            restart_terminal_process(graceful=False)
                            fp = _tkc_fingerprint(symbol, date_from, date_to)
                            continue
                        raise      # nothing arrived and no cure left - a real failure
                    print(f"[mt5_feed] {symbol}: still downloading (tick base changed on "
                          f"round {attempt + 1}) - waiting rather than failing: {retry_err}",
                          flush=True)
                    fp = new_fp
            if ticks is None:
                raise RuntimeError(
                    f"fetch of {symbol} {date_from}..{date_to} kept downloading for "
                    f"{_TKC_PROGRESS_MAX_ROUNDS} rounds without ever stabilizing")
        df = _ticks_df(ticks)
        # DENSITY REGISTRY (2026-07-26): every genuine fresh download flows
        # through this atomic branch (the chunked path recurses into it), so
        # this is THE chokepoint to record the broker's true per-full-month
        # tick counts. The registry is what lets assert_data_verified refuse
        # §5.9-thinned windows that gap detection cannot see. record_density
        # never raises (a registry hiccup must not break a download).
        from python_bridge import tick_cache as _tc
        _tc.record_density(symbol, df["time"].values, date_from, date_to,
                           source="fetch_ticks_range")
        return df

    chunks = []
    chunk_start = date_from
    # total chunk count for a live "chunk i/N" progress line (2026-07-25,
    # user: a long download must SHOW it is actually moving, not just sit on
    # one static status string)
    _n_chunks = 0
    _cs = date_from
    while _cs < date_to:
        _cs = min(_cs + relativedelta(months=chunk_months), date_to)
        _n_chunks += 1
    _i = 0
    _acc = 0
    while chunk_start < date_to:
        chunk_end = min(chunk_start + relativedelta(months=chunk_months), date_to)
        _i += 1
        # progress is emitted AFTER the chunk lands, reporting the chunk's OWN
        # tick count + the running total (2026-07-25 fix): the old pre-fetch
        # callback showed the PREVIOUS chunks' accumulator against THIS chunk's
        # range, so chunk 1 always read "0 тиков" (nothing fetched yet) and the
        # final chunk's ticks were never reported at all - a phantom-gap /
        # undercount that made a healthy download look broken. A "загрузка..."
        # line still fires up front so a long cold chunk visibly moves.
        if progress_cb is not None:
            progress_cb(f"докачка: чанк {_i}/{_n_chunks} "
                        f"({chunk_start.date()}..{chunk_end.date()}) - загрузка...")
        # progress_cb MUST reach the atomic per-chunk fetch (2026-07-27): the
        # recursion used to drop it, so a multi-hour backfill emitted exactly
        # ONE "чанк 1/N - загрузка..." line and then went silent for the whole
        # chunk - no GUI movement, no cooperative Stop between polls, and the
        # tick manager's 10-min heartbeat TTL declared the op orphaned
        # ("операция прервана без завершения") while it was alive and working.
        _chunk_cb = None
        if progress_cb is not None:
            def _chunk_cb(msg, _i=_i, _n=_n_chunks):
                pref = "докачка: "
                body = msg[len(pref):] if msg.startswith(pref) else msg
                progress_cb(f"докачка: чанк {_i}/{_n}: {body}")
        df = fetch_ticks_range(symbol, chunk_start, chunk_end, chunk_months,
                               progress_cb=_chunk_cb)
        if chunk_end < date_to:
            # copy_ticks_range включает ОБЕ границы: тик ровно на chunk_end
            # продублировался бы первым тиком следующего чанка (ревью
            # 2026-07-10; на реальных лентах не встречалось - страховка)
            df = df[df["time"] < chunk_end]
        chunks.append(df)
        _acc += len(df)
        if progress_cb is not None:
            progress_cb(f"докачка: чанк {_i}/{_n_chunks} "
                        f"({chunk_start.date()}..{chunk_end.date()}) готов: "
                        f"{len(df):,} тиков, всего {_acc:,}")
        chunk_start = chunk_end

    return pd.concat(chunks, ignore_index=True)


def representative_price(symbol: str, date_from: datetime, date_to: datetime) -> float:
    """Mean D1 close over the range - a cheap, single-number stand-in for
    "what did this symbol roughly cost" used by margin_check.py's pre-flight
    sizing check. Not meant to track intra-range price movement, just to
    avoid hardcoding a stale price constant."""
    df = fetch_rates_range(symbol, "D1", date_from, date_to)
    return float(df["close"].mean())


def symbol_pip_size(symbol: str) -> float:
    """Mirrors layer_account::bit_multiplier() on the MQL side: 3/5-digit
    quotes use fractional pips, so a pip is 10 points instead of 1."""
    info = mt5.symbol_info(symbol)

    if info is None:
        raise RuntimeError(f"symbol_info({symbol}) failed: {mt5.last_error()}")

    bit_multiplier = 10 if info.digits in (3, 5) else 1
    return info.point * bit_multiplier


def account_snapshot() -> tuple[float, int]:
    """(balance, leverage) of the CONNECTED account - feeds the live
    supervisor's startup margin pre-flight (supervisor.py)."""
    info = mt5.account_info()

    if info is None:
        raise RuntimeError(f"account_info() failed: {mt5.last_error()}")

    return float(info.balance), int(info.leverage)


def current_price(symbol: str) -> float:
    """Current mid price - the live counterpart of representative_price()
    for margin_check pre-flights that concern the account as it is NOW."""
    mt5.symbol_select(symbol, True)
    tick = mt5.symbol_info_tick(symbol)

    if tick is None:
        raise RuntimeError(f"symbol_info_tick({symbol}) failed: {mt5.last_error()}")

    return (tick.bid + tick.ask) / 2.0
