# -*- coding: utf-8 -*-
"""Ask the KERNEL to kill this process when its parent dies, then exec.

WHY (2026-08-08 audit). The worker already carries an orphan self-check via
NEVOD_PARENT_PID, and batch_runner's own comment admits its hole:

    "their parent-liveness check does not fire during a 10-30min engine
     pass"                                    (batch_runner.py:451)

A poll only fires where the code looks. Nine workers survived a killed
campaign on 2026-08-08 for exactly that reason - every one of them was in
the middle of an engine pass, holding the farm's I/O at 85% for nobody,
and they had to be removed by hand over ssh.

PR_SET_PDEATHSIG has no such hole: it is the kernel's promise, delivered
the instant the parent dies, no matter what the child is doing. It also
survives SIGKILL of the parent, which is precisely the case that defeats
every finally-block and atexit hook batch_runner has.

This runs as a thin shim: set the flag, then execv the real command, so
the resulting process's argv is the worker's own. Nothing downstream that
matches on the command line - the farm probe, fleet_heal, batch_runner's
own `pkill -f "remote_worker .*<ns>"` - sees any difference.

Deliberately NOT done with subprocess's preexec_fn: that runs between
fork and exec in a process that has a thread pool, where the CPython docs
warn it is unsafe. A shim after exec has no fork-safety problem at all.

    python3 -m python_bridge.remote._pdeath <cmd> [args...]

Linux-only. On anything else it just execs, so callers need no branch.
"""
import os
import signal
import sys

PR_SET_PDEATHSIG = 1


def _arm() -> None:
    """Best effort: a failure here must not stop the job from running."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(
            PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
    except Exception:                                        # noqa: BLE001
        return

    # THE RACE. Between fork and this line the parent can already be gone,
    # and PDEATHSIG only fires on a death that happens AFTER it is armed -
    # so the very orphan we are trying to prevent would slip through. Check
    # once, by hand, against the pid the parent told us it had.
    want = os.environ.get("NEVOD_PARENT_PID")
    if want and want.isdigit() and os.getppid() != int(want):
        os._exit(0)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("_pdeath: нечего запускать")
    _arm()
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
