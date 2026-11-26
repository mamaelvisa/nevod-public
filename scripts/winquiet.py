# -*- coding: utf-8 -*-
"""Keep children of console-less scripts from flashing console windows.

WHY (2026-08-17, operator: volleys of cmd/PS windows every few minutes,
stealing focus). The scheduler runs health_sweep.py and disk_janitor.py
under pythonw.exe, which has no console BY DESIGN - that is what keeps the
task launch itself invisible (run_hidden.vbs is the same idea for .ps1
tasks, added 16.08). But a console-subsystem CHILD of a console-less
parent is handed a fresh VISIBLE console by Windows: every ssh, git and
powershell the sweeps spawn became a window on the desktop. The 16.08
pass cured the launch flash and left the children uncured.

WHAT. Importing this module patches subprocess.Popen for the whole
process: any child spawned without an explicit console-mode flag gets
CREATE_NO_WINDOW. Such a child still OWNS a console - an invisible one -
and grandchildren (the ssh inside farm_check.py) inherit it, so one
import at the entry point covers the entire process tree. GUI programs
ignore the flag, so nothing here can hide a window somebody wants shown.

WHEN NOT. The patch is skipped when the current process HAS a console
(manual `python -X utf8 scripts/health_sweep.py` from a terminal):
children then inherit that console and never flash, and printing behaves
exactly as before. Callers passing CREATE_NEW_CONSOLE or DETACHED_PROCESS
explicitly asked for something else and are respected.
"""
from __future__ import annotations

import os
import subprocess
import sys

_FLAG = "_winquiet_installed"


def _console_absent() -> bool:
    if os.name != "nt":
        return False
    import ctypes
    return ctypes.windll.kernel32.GetConsoleWindow() == 0


def python_exe() -> str:
    """Console-subsystem python for spawning child SCRIPTS.

    Measured 2026-08-17 (window watcher, first pass): the sweep itself went
    quiet, but ssh windows kept flashing - they were GRANDchildren, spawned
    by a farm_check.py that health_sweep had started with sys.executable,
    i.e. under pythonw. A pythonw child is console-less like its parent,
    the Popen patch means nothing to a GUI-subsystem executable, and every
    console grandchild below it opens a fresh visible window. A python.exe
    child under the patch owns an INVISIBLE console instead, and the whole
    subtree below it inherits that.
    """
    d, b = os.path.split(sys.executable)
    if b.lower() == "pythonw.exe":
        cand = os.path.join(d, "python.exe")
        if os.path.exists(cand):
            return cand
    return sys.executable


def install() -> None:
    """Patch subprocess.Popen once; a no-op with a console or off Windows."""
    if getattr(subprocess, _FLAG, False) or not _console_absent():
        return
    respected = (subprocess.CREATE_NEW_CONSOLE
                 | subprocess.CREATE_NO_WINDOW
                 | subprocess.DETACHED_PROCESS)
    orig_init = subprocess.Popen.__init__

    def quiet_init(self, *args, **kwargs):
        flags = kwargs.get("creationflags", 0)
        if not flags & respected:
            kwargs["creationflags"] = flags | subprocess.CREATE_NO_WINDOW
        orig_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = quiet_init
    setattr(subprocess, _FLAG, True)


install()
