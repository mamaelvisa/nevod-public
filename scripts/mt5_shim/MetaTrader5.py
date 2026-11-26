"""T-514 harness: a MetaTrader5 stand-in that can NEVER attach or launch a terminal, and LOGS who asked.

Put this directory FIRST on PYTHONPATH and every python process that imports MetaTrader5 - pytest itself,
subprocesses a test starts, spawn-started pool children - gets this module instead of the real package
(PYTHONPATH entries precede site-packages, and children inherit the environment). That is the whole
difference from an in-process sys.modules stub, which a child process never sees.

initialize() returns False (so mt5_feed.connect() raises after its retries and nothing is launched),
last_error() answers, shutdown() is a no-op, ALL_CAPS names are 0, every other name is a callable that
returns None. Set MT5_SHIM_LOG=<file> to append one line per call: time, pid, ppid, the pytest test that
was running (PYTEST_CURRENT_TEST, only set in the pytest process itself), the name called, and the last
repo frames of the call stack, so a caller can be named from the log.
"""
import os
import sys
import time
import traceback

_LOG = os.environ.get("MT5_SHIM_LOG")
_REPO_MARKS = ("python_bridge", os.sep + "tests" + os.sep, os.sep + "scripts" + os.sep)


def _note(name):
    if not _LOG:
        return
    try:
        frames = [f for f in traceback.extract_stack()[:-2] if any(m in f.filename for m in _REPO_MARKS)]
        chain = " > ".join("%s:%d %s" % (os.path.basename(f.filename), f.lineno, f.name) for f in frames[-7:])
        argv = " ".join(sys.argv)[:120]
        line = "%s pid=%d ppid=%d test=%s call=%s argv=[%s] stack=%s\n" % (
            time.strftime("%H:%M:%S"), os.getpid(), os.getppid(),
            os.environ.get("PYTEST_CURRENT_TEST", "-"), name, argv, chain)
        with open(_LOG, "a", encoding="utf-8") as fh:
            fh.write(line)
    except Exception:
        pass


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    if name == "initialize":
        def initialize(*a, **k):
            _note("initialize")
            return False
        return initialize
    if name == "last_error":
        return lambda *a, **k: (-1, "MetaTrader5 is a harness stub (T-514 mt5_shim): no terminal is ever attached")
    if name == "shutdown":
        return lambda *a, **k: None
    if name.isupper():
        return 0

    def _call(*a, **k):
        _note(name)
        return None
    return _call
