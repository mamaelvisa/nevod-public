"""Operator alerts for the live driver.

Levels: info < warn < alarm < freeze < fatal. Everything is appended to a
plain text log; alarm/freeze/fatal additionally fire the AUDIBLE channel (the box's
scripts/alert_user.ps1 - wav chime + Russian TTS; console beep does not
work on this machine). The audible runner is injectable and best-effort:
an alert failure must never take the trading loop down with it.

"alarm" (29.09.2026, review rows 13/14): an event the operator must HEAR
that stops nothing - a server STOP-OUT (SO1: the engine continues) and a
margin level below the warn threshold. It is throttled per message head
(the text before the first ':'), apart from freeze/fatal, so a margin alarm
cannot swallow the stop-out that follows it seconds later."""

from __future__ import annotations

import subprocess
import time


AUDIBLE_LEVELS = ("alarm", "freeze", "fatal")


def powershell_runner(script_path: str):
    """Production audible channel: launch alert_user.ps1 detached."""
    def run(message: str) -> None:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", script_path, "-Message", message],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return run


class Alerter:
    # T-569 (07.10.2026): the history is the in-memory twin of the text log and nobody reads it in production (the tests read its recent end), but it grew
    # with every heartbeat and every refused send, about 50 MB a year a bot by the audit's estimate, and without a bound in a refusal storm (a retired live
    # bot logged 68 269 alerts in one day of a connection outage).  Trimmed in blocks so that it stays a plain list (the tests slice it).
    HISTORY_MAX = 5000
    HISTORY_TRIM = 1000

    def __init__(self, log_path: str | None = None, runner=None,
                 echo=print, clock=time.time,
                 min_audible_gap_sec: float = 60.0):
        self.log_path = log_path
        self.runner = runner
        self.echo = echo
        self.clock = clock
        self.min_audible_gap = min_audible_gap_sec
        self._last_audible = 0.0
        self._last_alarm: dict[str, float] = {}
        self.history: list[tuple[float, str, str]] = []

    def alert(self, level: str, message: str) -> None:
        ts = self.clock()
        self.history.append((ts, level, message))
        if len(self.history) > self.HISTORY_MAX + self.HISTORY_TRIM:
            del self.history[:self.HISTORY_TRIM]
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))} " \
               f"[{level.upper()}] {message}"
        try:
            if self.echo is not None:
                self.echo(line)
            if self.log_path:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            if self.runner is not None and level == "alarm":
                head = message.split(":", 1)[0]
                if ts - self._last_alarm.get(head, 0.0) >= self.min_audible_gap:
                    self._last_alarm[head] = ts
                    self.runner(message)
            elif (self.runner is not None and level in AUDIBLE_LEVELS
                    and ts - self._last_audible >= self.min_audible_gap):
                self._last_audible = ts
                self.runner(message)
        except Exception:
            pass  # alerts are armor, never the failure themselves
