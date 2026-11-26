# -*- coding: utf-8 -*-
"""Dead-IPC self-heal in fetch_ticks_range (2026-07-26 GUI incident): a
(-10004, 'No IPC connection') failure mid-fetch forces ONE reconnect and a
single retry instead of an instant red cross; a non-IPC RuntimeError still
takes the pre-existing cold-download path untouched."""
from __future__ import annotations

from datetime import datetime

import pytest

from python_bridge import mt5_feed


# --- HERMETIC STAND (T-503 item 3, rv-tests-3 B7/B8, 30.09) ------------------
# With a terminal attached, the cold/wedge path of fetch_ticks_range reached the
# REAL restart_terminal_process from a test body: tasklist, taskkill /F /PID and
# a terminal64 relaunch (the 2026-07-13 and 2026-08-04 incidents again). Every
# test in this module now runs against a fake MetaTrader5 whose every call is a
# guard, with the process launchers filtered; a test that wants a primitive
# patches it itself (its own patch() wins over the fixture for its body). A
# guard that fires fails the test even when the code under test swallows it.
_DENIED_EXES = {"taskkill", "tasklist", "powershell", "pwsh", "cmd", "terminal64", "terminal", "metaeditor64"}


class _TerminalReached(AssertionError):
    """A test body reached a real terminal or process primitive."""


def _denied(argv) -> bool:
    items = [str(x) for x in (argv if isinstance(argv, (list, tuple)) else [argv])]
    head = items[0].replace("\\", "/").rsplit("/", 1)[-1].lower() if items else ""
    head = head[:-4] if head.endswith(".exe") else head
    low = [x.lower() for x in items]
    return head in _DENIED_EXES or any("\\mt5" in x or "/mt5" in x or "terminal64" in x for x in low)


class _FakeMT5:
    """Stands in for mt5_feed.mt5: constants are 0, reads answer 'no terminal', everything else is a guard."""
    def __init__(self, hits):
        self._hits = hits
        self.terminal_info = lambda *a, **k: None
        self.account_info = lambda *a, **k: None
        self.last_error = lambda *a, **k: (0, "fake MetaTrader5 (hermetic test)")
        self.shutdown = lambda *a, **k: None

    def __getattr__(self, name):
        if name.isupper():
            return 0
        if name.startswith("__"):
            raise AttributeError(name)
        hits = self._hits

        def _guard(*a, **k):
            hits.append("mt5.%s" % name)
            raise _TerminalReached("test reached MetaTrader5.%s - patch it in the test" % name)
        return _guard


@pytest.fixture(autouse=True)
def _hermetic_terminal(monkeypatch):
    hits = []

    def guard(name):
        def _g(*a, **k):
            hits.append(name)
            raise _TerminalReached("test reached the real %s - patch it in the test" % name)
        return _g

    def filtered(real, name):
        def _f(*a, **k):
            argv = a[0] if a else k.get("args")
            if _denied(argv):
                hits.append("%s %s" % (name, argv))
                raise _TerminalReached("test tried to start %r - patch subprocess in the test" % (argv,))
            return real(*a, **k)
        return _f
    monkeypatch.setattr(mt5_feed, "mt5", _FakeMT5(hits))
    monkeypatch.setattr(mt5_feed, "_ensure_connected", lambda: None)
    monkeypatch.setattr(mt5_feed, "_tester_pass_active", lambda *a, **k: True)   # the wedge cure never fires
    # (_tkc_fingerprint and the tick-cache helpers need no patch: they reach the terminal only through
    # mt5.terminal_info/account_info, which the fake answers with None = "no terminal", i.e. no files)
    monkeypatch.setattr(mt5_feed, "restart_terminal_process", guard("restart_terminal_process"))
    monkeypatch.setattr(mt5_feed.subprocess, "run", filtered(mt5_feed.subprocess.run, "subprocess.run"))
    monkeypatch.setattr(mt5_feed.subprocess, "Popen", filtered(mt5_feed.subprocess.Popen, "subprocess.Popen"))
    yield hits
    assert not hits, "a test reached a real terminal/process primitive: %s" % hits


def test_hermetic_guard_blocks_every_terminal_entry(_hermetic_terminal):
    """The guard itself: each way into a real terminal or process is refused AND recorded, even where the code
    under test swallows the error (terminal_connected catches Exception)."""
    hits = _hermetic_terminal
    for call in (lambda: mt5_feed.mt5.initialize(),
                 lambda: mt5_feed.mt5.copy_ticks_range("EURUSD", 0, 0, 0),
                 lambda: mt5_feed.connect(retries=1),
                 lambda: mt5_feed.restart_terminal_process(graceful=False),
                 lambda: mt5_feed._terminal_pids(),
                 lambda: mt5_feed.subprocess.run(["taskkill", "/F", "/PID", "1"]),
                 lambda: mt5_feed.subprocess.Popen([mt5_feed._TERMINAL_EXE, "/portable"])):
        with pytest.raises(_TerminalReached):
            call()
    assert mt5_feed.terminal_connected() is None            # swallowed inside ...
    assert hits[-1] == "mt5.initialize"                     # ... but still recorded
    assert len(hits) == 8, hits
    hits.clear()                                            # deliberate hits: do not fail the teardown


def _synthetic_ticks():
    # what _fetch_stable_ticks returns: a records-like structure pandas can
    # frame; 'time' in epoch seconds (fetch converts via unit='s')
    return [{"time": 1748822400 + i, "bid": 1.1 + i * 1e-5, "ask": 1.10002 + i * 1e-5}
            for i in range(50)]


def test_ipc_death_heals_with_one_reconnect(monkeypatch, tmp_path):
    calls = {"fetch": 0, "shutdown": 0, "connect": 0}

    def fake_fetch(symbol, date_from, date_to, progress_cb=None):
        calls["fetch"] += 1
        if calls["fetch"] == 1:
            raise RuntimeError("copy_ticks_range(EURXXX) failed: (-10004, 'No IPC connection')")
        return _synthetic_ticks()

    monkeypatch.setattr(mt5_feed, "_ensure_connected", lambda: None)
    monkeypatch.setattr(mt5_feed, "_delete_stale_tick_cache_files", lambda *a, **k: None)
    monkeypatch.setattr(mt5_feed, "_fetch_stable_ticks", fake_fetch)
    monkeypatch.setattr(mt5_feed, "connect", lambda *a, **k: calls.__setitem__("connect", calls["connect"] + 1))
    monkeypatch.setattr(mt5_feed.mt5, "shutdown",
                        lambda: calls.__setitem__("shutdown", calls["shutdown"] + 1))
    # density recording writes into the default cache dir - point it at tmp
    from python_bridge import tick_cache
    monkeypatch.setattr(tick_cache, "_DEFAULT_CACHE_DIR", str(tmp_path))

    df = mt5_feed.fetch_ticks_range("EURXXX", datetime(2025, 6, 2), datetime(2025, 6, 3))
    assert len(df) == 50
    assert calls == {"fetch": 2, "shutdown": 1, "connect": 1}


def test_non_ipc_error_still_takes_cold_download_path(monkeypatch):
    calls = {"fetch": 0, "connect": 0}

    def fake_fetch(symbol, date_from, date_to, progress_cb=None):
        calls["fetch"] += 1
        raise RuntimeError("never stabilized after 9 attempts")

    monkeypatch.setattr(mt5_feed, "_ensure_connected", lambda: None)
    monkeypatch.setattr(mt5_feed, "_delete_stale_tick_cache_files", lambda *a, **k: None)
    monkeypatch.setattr(mt5_feed, "_fetch_stable_ticks", fake_fetch)
    monkeypatch.setattr(mt5_feed, "connect", lambda *a, **k: calls.__setitem__("connect", calls["connect"] + 1))
    # tkc fingerprint never changes -> the cold path re-raises on its first
    # retry round (nothing arriving = a real failure), with NO reconnect
    monkeypatch.setattr(mt5_feed, "_tkc_fingerprint", lambda *a, **k: "static")
    with pytest.raises(RuntimeError, match="stabilized"):
        mt5_feed.fetch_ticks_range("EURXXX", datetime(2025, 6, 2), datetime(2025, 6, 3))
    assert calls["connect"] == 0  # IPC heal must NOT fire for a non-IPC error

def test_wedge_cure_restarts_the_terminal_once_when_the_tester_is_idle(monkeypatch):
    """rv-tests-3 B7: the cold path's documented wedge cure, asserted instead of hit for real - with the Tester
    idle and nothing arriving, restart_terminal_process(graceful=False) is called exactly ONCE, then the fetch
    fails for real (no second cure), and the IPC heal still does not fire."""
    calls = {"connect": 0, "restart": []}

    def fake_fetch(symbol, date_from, date_to, progress_cb=None):
        raise RuntimeError("never stabilized after 9 attempts")

    monkeypatch.setattr(mt5_feed, "_delete_stale_tick_cache_files", lambda *a, **k: None)
    monkeypatch.setattr(mt5_feed, "_fetch_stable_ticks", fake_fetch)
    monkeypatch.setattr(mt5_feed, "connect", lambda *a, **k: calls.__setitem__("connect", calls["connect"] + 1))
    monkeypatch.setattr(mt5_feed, "_tkc_fingerprint", lambda *a, **k: "static")
    monkeypatch.setattr(mt5_feed, "_tester_pass_active", lambda *a, **k: False)
    monkeypatch.setattr(mt5_feed, "restart_terminal_process", lambda **k: calls["restart"].append(k))
    with pytest.raises(RuntimeError, match="stabilized"):
        mt5_feed.fetch_ticks_range("EURXXX", datetime(2025, 6, 2), datetime(2025, 6, 3))
    assert calls["restart"] == [{"graceful": False}]
    assert calls["connect"] == 0
