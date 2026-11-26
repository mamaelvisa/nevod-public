# -*- coding: utf-8 -*-
"""Close the project's pocket MT5 terminal when nothing needs it.

User directive 2026-08-08: "сделай так, чтобы терминал, относящийся к
проекту ('карманный') не стоял открытым, если он не используется для нужд
проекта - тики, например, или прогон", followed by "закрытие должно быть
адресным" - other terminals must survive untouched.

WHY THIS IS SAFE. mt5_feed initialises with an explicit path
(`mt5.initialize(path=_TERMINAL_EXE, portable=True)`), and the
MetaTrader5 package launches the terminal itself when it is not already
running. So closing an idle pocket terminal costs the next tick job a few
seconds of startup and nothing else.

WHY IT IS ALSO A FIX, not just tidiness. mt5_feed's own comment says a bare
`initialize()` "binds to ANY running terminal64", and two call sites still
use the bare form. A pocket terminal left open is therefore a live chance
of some other code binding to the wrong terminal - the -10004 class of
incident, where a stray session on a shared IPC took the queue down.

TARGETING. Only processes whose executable path equals POCKET_EXE exactly
are ever touched. Everything else - the live bot's C:\\MT5Live, the
Program Files installation, a terminal the user opened by hand - is out of
reach by construction, not by a blacklist that has to be kept current.
Measured on 2026-08-08 there were 16 metatester64 agents belonging to the
Program Files install alone; a name-based reaper would have eaten them.

IN USE means any one of:
  * the terminal's journal was written within --idle-min minutes (a tick
    download writes journal lines continuously);
  * a tester agent from THIS installation is running (a pass is on);
  * one of our MT5-touching scripts is alive (see MT5_CLIENTS);
  * a lease file is fresh - the deliberate "hold it open" switch for code
    that will need the terminal shortly.

Closing is graceful (CloseMainWindow), never a kill: the terminal has to
flush its own tick base, and a hard kill mid-write is how a tick base gets
corrupted. If it does not exit within --close-wait it is left alone and
reported, because a terminal that refuses to close is news, not garbage.

    python -X utf8 scripts/mt5_idle_reaper.py              # show only
    python -X utf8 scripts/mt5_idle_reaper.py --apply      # actually close
    python -X utf8 scripts/mt5_idle_reaper.py --hold 30    # keep it 30 min
"""
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The one terminal this tool may ever close. Exact path match, nothing else.
POCKET_DIR = r"<MT5_TESTER_HOME>"
POCKET_EXE = os.path.join(POCKET_DIR, "terminal64.exe")

# Journals that prove the terminal is doing something.
JOURNAL_DIRS = (os.path.join(POCKET_DIR, "logs"),
                os.path.join(POCKET_DIR, "Tester", "logs"))

# Our own scripts that talk to MT5. A running one means hands off, even if
# the journal happens to be quiet between two fetches.
#
# THE LIST FALLS BEHIND THE TOOLS, AND THAT IS ITS FAILURE MODE (2026-08-13).
# A 28-symbol session probe (T82) ran for twenty minutes while this reaper
# closed the terminal out from under it: `probe_symbol_sessions` was not
# here, so "no clients" read as "idle" and the graceful close won. Note
# "tester_control" in the list is a decoy - it is an EA INSIDE the terminal,
# never a python process, so it can never match; a terminal serving
# verification passes is invisible to this rule by construction. Until that
# is fixed properly (recognise a terminal started with the tester_control
# config), any script that dispatches a tester pass MUST either appear here
# or take a lease (--hold).
MT5_CLIENTS = ("tick_doctor", "mt5_feed", "tick_maintenance", "backfill_history",
               "patch_tick_gaps", "tester_control", "symbols", "run_fixed_pass",
               "verify_engine_determinism", "mt5_verify",
               # dispatchers of real tester passes, added 2026-08-13
               "probe_symbol_sessions", "verify_catalog_run", "warm_terminal_bases",
               "probe_mt5_costs", "probe_swap_rates", "probe_tick_census",
               "dispatch_candle_probe", "dispatch_flea_probe", "verify_set")

LEASE = os.path.join(ROOT, "logs", "mt5_lease")

# T-051 (operator decision 24.08, variant "а"): a terminal raised BY HAND to
# be looked at is out of the reaper's reach for as long as this marker file
# exists - no expiry, removed by the human (scripts/show_terminal.ps1
# -Release). Distinct from the timed LEASE on purpose: the lease serves
# code that needs the terminal SOON, the marker serves a person watching
# the window, and a person's attention has no timeout the machine may set.
# Before this marker existed the request "дать мне видеть терминал" was
# silently unfulfillable: six hand-raised terminals were closed in one
# evening (14.08), 138 closes in the reaper's log total.
MANUAL_HOLD = os.path.join(POCKET_DIR, "MANUAL_HOLD")


def manual_hold_active() -> bool:
    return os.path.exists(MANUAL_HOLD)
LOG = os.path.join(ROOT, "logs", "mt5_idle_reaper.log")

IDLE_MIN_DEFAULT = 20.0
CLOSE_WAIT_SEC = 45.0


def _log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with io.open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _same_path(a: str | None, b: str) -> bool:
    if not a:
        return False
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except Exception:                                        # noqa: BLE001
        return False


def pocket_terminals() -> list[dict]:
    """Every running terminal64 whose exe IS the pocket one - and only those."""
    try:
        import psutil
    except ImportError:
        _log("psutil отсутствует - определить процессы нельзя, ничего не делаю")
        return []
    out = []
    for p in psutil.process_iter(["pid", "name", "exe", "create_time"]):
        try:
            info = p.info
            if (info.get("name") or "").lower() != "terminal64.exe":
                continue
            if not _same_path(info.get("exe"), POCKET_EXE):
                continue
            out.append({"pid": info["pid"], "exe": info.get("exe"),
                        "age_min": max(0.0, time.time() - (info.get("create_time") or 0.0)) / 60.0})
        except Exception:                                    # noqa: BLE001
            continue
    return out


def other_terminals() -> list[dict]:
    """Terminals we must NOT touch - reported so the report proves it."""
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter(["pid", "name", "exe"]):
        try:
            info = p.info
            if (info.get("name") or "").lower() != "terminal64.exe":
                continue
            if _same_path(info.get("exe"), POCKET_EXE):
                continue
            out.append({"pid": info["pid"], "exe": info.get("exe") or "?"})
        except Exception:                                    # noqa: BLE001
            continue
    return out


def pocket_agents_running() -> int:
    """Tester agents belonging to THIS installation only.

    On 2026-08-08 sixteen metatester64 processes were alive - every one of
    them from the Program Files install, idle since the previous day. They
    say nothing about the pocket terminal, and a name-based check would
    have read them as "a pass is running" forever.
    """
    try:
        import psutil
    except ImportError:
        return 0
    n = 0
    for p in psutil.process_iter(["name", "exe"]):
        try:
            if (p.info.get("name") or "").lower() != "metatester64.exe":
                continue
            exe = p.info.get("exe") or ""
            if os.path.normcase(exe).startswith(os.path.normcase(POCKET_DIR + os.sep)):
                n += 1
        except Exception:                                    # noqa: BLE001
            continue
    return n


def journal_quiet_min() -> float | None:
    """Minutes since the newest journal write, or None if there is none."""
    newest = 0.0
    for d in JOURNAL_DIRS:
        try:
            for name in os.listdir(d):
                if not name.lower().endswith(".log"):
                    continue
                try:
                    newest = max(newest, os.path.getmtime(os.path.join(d, name)))
                except OSError:
                    continue
        except OSError:
            continue
    if not newest:
        return None
    return max(0.0, time.time() - newest) / 60.0


def live_mt5_clients() -> list[str]:
    try:
        import psutil
    except ImportError:
        return []
    me = os.getpid()
    hits = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            info = p.info
            if info["pid"] == me or "python" not in (info.get("name") or "").lower():
                continue
            cmd = " ".join(info.get("cmdline") or [])
            for tok in cmd.split():
                base = tok.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
                if base.endswith(".py") and base[:-3] in MT5_CLIENTS:
                    hits.append(base[:-3])
                    break
        except Exception:                                    # noqa: BLE001
            continue
    return sorted(set(hits))


def lease_minutes_left() -> float:
    """A deliberate hold. Positive means someone asked to keep it open."""
    try:
        with io.open(LEASE, encoding="utf-8") as f:
            until = float(f.read().strip())
    except (OSError, ValueError):
        return 0.0
    return max(0.0, (until - time.time()) / 60.0)


def blocking_reasons(quiet_min: float | None, agents: int, clients: list[str],
                     lease_min: float, idle_min: float,
                     manual_hold: bool = False) -> list[str]:
    """Why the terminal may NOT be closed. Empty list means it is idle.

    Pure on purpose: the targeting promise ("other terminals must not be
    killed") and the in-use rules are the whole safety story here, and a
    safety story that is only argued in prose is not verified. Everything
    that decides lives here and is tested.
    """
    out = []
    if quiet_min is None:
        out.append("журнала нет - судить не по чему")
    elif quiet_min < idle_min:
        out.append(f"журнал писан {quiet_min:.0f} мин назад (порог {idle_min:.0f})")
    if agents:
        out.append(f"идёт прогон: агентов этой установки {agents}")
    if clients:
        out.append(f"работают клиенты MT5: {', '.join(clients)}")
    if lease_min > 0:
        out.append(f"аренда ещё {lease_min:.0f} мин")
    if manual_hold:
        out.append("ручной подъём (маркер MANUAL_HOLD; снять - "
                   "scripts/show_terminal.ps1 -Release)")
    return out


def close_gracefully(pid: int, wait_sec: float) -> bool:
    """CloseMainWindow, then verify. Never TerminateProcess.

    A hard kill while the terminal is writing its tick base is exactly how
    that base gets corrupted, and the tick base is shared with real MT5
    tester passes.
    """
    ps = (f"$p = Get-Process -Id {pid} -ErrorAction SilentlyContinue; "
          f"if ($p) {{ $null = $p.CloseMainWindow() }}")
    try:
        subprocess.run(["powershell", "-NonInteractive", "-NoProfile",
                        "-Command", ps], capture_output=True, timeout=30)
    except Exception as e:                                   # noqa: BLE001
        _log(f"не удалось послать закрытие PID {pid}: {e!r}")
        return False
    try:
        import psutil
        try:
            psutil.Process(pid).wait(timeout=wait_sec)
            return True
        except psutil.NoSuchProcess:
            return True
        except psutil.TimeoutExpired:
            return False
    except ImportError:
        time.sleep(wait_sec)
        return not pocket_terminals()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="actually close; without it only reports")
    ap.add_argument("--idle-min", type=float, default=IDLE_MIN_DEFAULT,
                    help="journal must be quiet this long")
    ap.add_argument("--close-wait", type=float, default=CLOSE_WAIT_SEC)
    ap.add_argument("--hold", type=float, default=None, metavar="MIN",
                    help="take a lease for MIN minutes and exit - the "
                         "deliberate way to keep the terminal open")
    a = ap.parse_args()

    if a.hold is not None:
        os.makedirs(os.path.dirname(LEASE), exist_ok=True)
        with io.open(LEASE, "w", encoding="utf-8") as f:
            f.write(str(time.time() + a.hold * 60.0))
        _log(f"аренда терминала взята на {a.hold:.0f} мин")
        return 0

    mine = pocket_terminals()
    others = other_terminals()
    for o in others:
        print(f"  НЕ ТРОГАЮ: PID {o['pid']}  {o['exe']}")
    if not mine:
        print("карманный терминал не запущен - делать нечего")
        return 0

    quiet = journal_quiet_min()
    agents = pocket_agents_running()
    clients = live_mt5_clients()
    lease = lease_minutes_left()

    reasons = blocking_reasons(quiet, agents, clients, lease, a.idle_min,
                               manual_hold=manual_hold_active())

    for t in mine:
        print(f"  карманный: PID {t['pid']} открыт {t['age_min']:.0f} мин  {t['exe']}")
    if reasons:
        print("ИСПОЛЬЗУЕТСЯ, закрывать нельзя:")
        for r in reasons:
            print(f"   - {r}")
        return 0

    print(f"ПРОСТАИВАЕТ: журнал молчит {quiet:.0f} мин, прогонов нет, "
          f"клиентов нет, аренды нет")
    if not a.apply:
        print("Повторить с --apply, чтобы закрыть.")
        return 0

    for t in mine:
        ok = close_gracefully(t["pid"], a.close_wait)
        if ok:
            _log(f"карманный терминал закрыт (PID {t['pid']}, простаивал "
                 f"{quiet:.0f} мин); поднимется сам при следующей нужде в тиках")
        else:
            _log(f"карманный терминал НЕ закрылся за {a.close_wait:.0f} с "
                 f"(PID {t['pid']}) - оставляю жить, убивать его нельзя: "
                 f"он пишет тиковую базу")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
