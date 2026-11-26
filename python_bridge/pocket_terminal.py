"""Bundled "pocket" portable MT5 terminal (ROADMAP.md W6, user idea
2026-07-13/14): a project-local terminal64.exe the GUI can launch from
File -> "Подключить встроенный MetaTrader 5" when NOTHING is currently
reachable via the MetaTrader5 Python package, instead of depending on an
operator-managed installation elsewhere (this project's existing
C:\\MT5Tester, which stays the dedicated Strategy-Tester-pass terminal -
see optimize_supervisor_config.py's _show_terminal_window()/
_hide_terminal_window() for that separate, W6a flow).

Why a real file copy, not a shared exe + redirected data path: MT5's
/portable switch ties TERMINAL_DATA_PATH to the folder the exe itself
lives in (confirmed against MetaTrader5 Help's own "Platform Start"
page, 2026-07-14 - there is no separate "/datapath" switch) - so the
only way to get a genuinely isolated, project-local login/settings/
history state (not colliding with C:\\MT5Tester's own) is a physically
separate terminal64.exe. mt5_pocket/ is .gitignore'd (111MB binary +
whatever data folder MT5 grows under it - not code, not committed, same
treatment as tick_cache/).

connect()-style status checks here are terminal-agnostic on purpose:
mt5.initialize() with no path argument attaches to WHATEVER terminal
the MetaTrader5 Python package's IPC discovery finds running (see
mt5_feed.py's connect() docstring) - pocket, C:\\MT5Tester, or any other
instance a user might have open. That's exactly why "only if not logged
in" is the right gate for the File-menu action: launching a second,
redundant terminal when one is already reachable would just be
confusing, not useful.
"""
from __future__ import annotations

import os
import subprocess

import MetaTrader5 as mt5

_POCKET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mt5_pocket")
_POCKET_EXE = os.path.join(_POCKET_DIR, "terminal64.exe")

# Same floor as mt5_feed.py's _check_maxbars() - kept as a separate literal
# (not imported) since this module must not require mt5_feed's own shared-
# terminal assumptions (its module-level `import MetaTrader5 as mt5` is the
# only thing actually shared here).
_MIN_SAFE_MAXBARS = 2_000_000

_TRADE_MODE_NAMES = {0: "demo", 1: "contest", 2: "real"}


def _attachable_terminal() -> str | None:
    """A running terminal this process may attach to, or None. Prefers the
    pocket terminal, then any other running instance; never returns one
    the live flight owns."""
    try:
        from .live.terminal import live_terminal_paths, running_terminal_paths
    except ImportError:
        return None
    reserved = live_terminal_paths()
    running = [p for p in running_terminal_paths()
               if os.path.normcase(os.path.abspath(p)) not in reserved]
    if not running:
        return None
    pocket = os.path.normcase(os.path.abspath(_POCKET_EXE))
    for p in running:
        if os.path.normcase(os.path.abspath(p)) == pocket:
            return p
    return running[0]


def is_provisioned() -> bool:
    """Has mt5_pocket/terminal64.exe actually been copied into place yet -
    the GUI needs this to explain a launch failure precisely ("not
    installed" vs. "already connected") rather than a generic error."""
    return os.path.isfile(_POCKET_EXE)


def connection_status() -> dict:
    """Fresh, short-lived connection probe (initialize then shutdown, same
    convention as gui/server.py's /api/mt5/detect) - NOT whether the
    POCKET terminal specifically is reachable, but whether ANY terminal
    is (see module docstring). Always returns a dict, never raises -
    every field is None when not connected, so the caller can render a
    single "MT5 подключен"/badge state without a try/except of its own.

    is_demo=False (a REAL-money account) is flagged explicitly - "детект
    демо/реал" per the user's "настоятельно рекомендуется использовать
    только демо-счёт" request, checked structurally (ACCOUNT_TRADE_MODE),
    not just shown as static advisory text."""
    status = {
        "connected": False, "broker": None, "trade_mode": None, "is_demo": None,
        "maxbars": None, "maxbars_ok": None, "pocket_provisioned": is_provisioned(),
        "algo_trading_ok": None, "dlls_allowed_ok": None,
    }
    # Piggyback on an already-live in-process session FIRST (2026-07-27):
    # mt5.shutdown() tears down the PROCESS-GLOBAL IPC, and this probe is
    # polled every ~15s by the GUI status badge - inside the gui-server it
    # was killing the tickman queue's in-flight copy_ticks_range mid-
    # download (every 2022 backfill died with -10004 once its own retry
    # budget ran out; terminal restarts didn't help because the terminal
    # was never the problem). Open - and close - a session of our OWN only
    # when nothing in this process is connected.
    own_session = False
    acc = mt5.account_info()
    if acc is None:
        # NEVER the pathless mt5.initialize() here (04.08): with nothing
        # attached it LAUNCHES the registry-default terminal, so this
        # 15-second status badge kept resurrecting the broker's own
        # Alfa-Forex terminal every time the user closed it. A passive
        # probe attaches to a terminal that is ALREADY running, or
        # reports "not connected" - it never starts one. Terminals
        # reserved by the live flight are skipped outright: while a live
        # bot trades, nothing else may drive its gateway.
        path = _attachable_terminal()
        if path is None or not mt5.initialize(path):
            return status
        own_session = True
        acc = mt5.account_info()
    try:
        if acc is None:
            return status
        status["connected"] = True
        status["broker"] = f"{acc.company} ({acc.server})"
        status["trade_mode"] = _TRADE_MODE_NAMES.get(acc.trade_mode, str(acc.trade_mode))
        status["is_demo"] = acc.trade_mode == 0
        info = mt5.terminal_info()
        if info is not None:
            status["maxbars"] = info.maxbars
            status["maxbars_ok"] = info.maxbars >= _MIN_SAFE_MAXBARS
            # 2026-07-14 (W6 "extend to whatever else turns out to matter" -
            # ROADMAP.md): the other two GUI-only terminal toggles
            # tester_control (tools/tester_control/tester_control.mq5,
            # MTtester.mqh) actually needs to function at all - it's an EA
            # (needs the "Algo Trading" button ON, terminal_info().
            # trade_allowed) that drives the Tester panel via WinAPI calls
            # (needs "Allow DLL imports" ON, terminal_info().dlls_allowed).
            # Both are real MetaTrader5-package TerminalInfo fields, not
            # inferred - checked live against this exact terminal before
            # being added here.
            status["algo_trading_ok"] = bool(info.trade_allowed)
            status["dlls_allowed_ok"] = bool(info.dlls_allowed)
        return status
    finally:
        if own_session:
            mt5.shutdown()


def launch_pocket_terminal() -> dict:
    """Starts mt5_pocket/terminal64.exe in portable mode and returns
    immediately - does NOT poll/wait for a login the way mt5_feed.py's
    restart_terminal_process() does, because that function relaunches an
    ALREADY-configured auto-login terminal, while a fresh/first-run
    pocket terminal has nobody logged in yet and needs the user to do it
    by hand in the window that just opened (demo account recommended -
    see this function's caller for the exact user-facing wording).

    Raises RuntimeError (never silently no-ops) if something is already
    reachable (see connection_status() - launching a second, redundant
    terminal would just be confusing) or if mt5_pocket/terminal64.exe
    hasn't been provisioned."""
    if connection_status()["connected"]:
        raise RuntimeError("MT5 уже подключен — карманный терминал не нужен")
    if not is_provisioned():
        raise RuntimeError(f"карманный терминал не установлен: {_POCKET_EXE} не найден")
    subprocess.Popen([_POCKET_EXE, "/portable"], cwd=_POCKET_DIR)
    return {"launched": True, "exe": _POCKET_EXE}
