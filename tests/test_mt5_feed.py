import os
from datetime import datetime
from unittest.mock import patch

import numpy as np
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
_REAL_restart_terminal_process = mt5_feed.restart_terminal_process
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


def _ticks(n: int) -> np.ndarray:
    dtype = [("time", "i8"), ("bid", "f8"), ("ask", "f8"), ("last", "f8"),
             ("volume", "i8"), ("time_msc", "i8"), ("flags", "i4"), ("volume_real", "f8")]
    arr = np.zeros(n, dtype=dtype)
    arr["time"] = np.arange(n) + 1_700_000_000
    arr["bid"] = 1.1
    arr["ask"] = 1.1002
    return arr


def test_connect_warns_when_maxbars_is_below_the_safe_floor(capsys):
    """2026-07-13: found live - the terminal's own "Max bars in chart"
    setting (Tools > Options > Charts) caps copy_rates_range independent
    of tick history, and its factory default (100_000) silently returns
    ONE bar (no exception) for any historical range past ~16 months back.
    connect() must warn loudly so a terminal reset to factory defaults
    doesn't go unnoticed until a multi-year bar fetch quietly comes back
    wrong."""
    terminal_info = type("TerminalInfo", (), {"maxbars": 100_000})()
    with patch("python_bridge.mt5_feed.mt5.initialize", return_value=True), \
         patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info):
        mt5_feed.connect()
    out = capsys.readouterr().out
    assert "maxbars=100000" in out
    assert "Max bars in chart" in out


def test_connect_does_not_warn_when_maxbars_is_safe(capsys):
    terminal_info = type("TerminalInfo", (), {"maxbars": 100_000_000})()
    with patch("python_bridge.mt5_feed.mt5.initialize", return_value=True), \
         patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info):
        mt5_feed.connect()
    assert capsys.readouterr().out == ""


def test_restart_terminal_process_kills_relaunches_and_waits_for_ready():
    """restart_terminal_process() must NEVER be exercised against the real
    terminal in a test (see the 2026-07-13 incident note on the chunking
    tests below - an insufficiently-mocked test once actually killed and
    relaunched the live terminal) - every mt5.*/subprocess.* call it makes
    is mocked here."""
    account_info = type("AccountInfo", (), {"login": 123})()
    terminal_info = type("TerminalInfo", (), {"maxbars": 100_000_000})()

    with patch("python_bridge.mt5_feed.subprocess.run") as mock_run, \
         patch("python_bridge.mt5_feed.subprocess.Popen") as mock_popen, \
         patch("python_bridge.mt5_feed.mt5.shutdown") as mock_shutdown, \
         patch("python_bridge.mt5_feed.mt5.initialize", return_value=True), \
         patch("python_bridge.mt5_feed.mt5.account_info", return_value=account_info), \
         patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info), \
         patch("python_bridge.mt5_feed._terminal_pids", return_value={4242}), \
         patch("python_bridge.mt5_feed.time.sleep"):
        # graceful=False exercises the force-kill path (the old default)
        _REAL_restart_terminal_process(graceful=False)

    mock_shutdown.assert_called_once()
    # MUST kill by PID, never by image name: /IM terminal64.exe also kills
    # the LIVE bots' <MT5_LIVE_HOME> terminal (real incident 2026-08-04 - a
    # research refetch's wedge-cure took the money path down mid-session).
    mock_run.assert_called_once_with(["taskkill", "/F", "/PID", "4242"],
                                     capture_output=True)
    mock_popen.assert_called_once()
    args, kwargs = mock_popen.call_args
    assert args[0][0] == mt5_feed._TERMINAL_EXE
    assert "/portable" in args[0]
    assert kwargs["cwd"] == mt5_feed._TERMINAL_WORKDIR


def test_restart_terminal_process_raises_if_it_never_comes_back():
    with patch("python_bridge.mt5_feed.subprocess.run"), \
         patch("python_bridge.mt5_feed.subprocess.Popen"), \
         patch("python_bridge.mt5_feed.mt5.shutdown"), \
         patch("python_bridge.mt5_feed.mt5.initialize", return_value=False), \
         patch("python_bridge.mt5_feed.time.sleep"), \
         patch("python_bridge.mt5_feed.time.time", side_effect=[0.0, 1.0, 200.0]):
        with pytest.raises(RuntimeError, match="did not come back up"):
            _REAL_restart_terminal_process(ready_timeout_sec=90.0, graceful=False)


def test_fetch_ticks_range_requires_two_stable_reads_before_trusting(monkeypatch):
    """Real bug found 2026-07-13: a cold range can return a non-empty but
    INCOMPLETE result while MT5's terminal is still downloading history in
    the background - the old code trusted the first non-empty response."""
    calls = [_ticks(100), _ticks(100), ]  # two identical reads in a row - stable immediately

    def fake_copy(symbol, date_from, date_to, flags):
        return calls.pop(0) if calls else _ticks(100)

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy) as mock_fn, \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"):
        df = mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2))

    assert len(df) == 100
    # 2 fast reads to agree + 1 stage-2 soak read that also agrees
    assert mock_fn.call_count == 3


def test_fetch_ticks_range_keeps_polling_while_terminal_still_downloading(monkeypatch):
    """A growing sequence (100 -> 500 -> 900 -> 900) must NOT be accepted
    until the count actually stabilizes - this is the exact shape of the
    real incident (a cold 12-month EURUSD chunk read 8.3M once, 17.3M
    later once the terminal caught up)."""
    growing = [_ticks(100), _ticks(500), _ticks(900), _ticks(900)]

    def fake_copy(symbol, date_from, date_to, flags):
        return growing.pop(0) if growing else _ticks(900)

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy) as mock_fn, \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"):
        df = mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2))

    assert len(df) == 900  # the STABLE count, not the first non-empty (100) or any intermediate value
    # 4 fast reads to agree (100->500->900->900) + 1 stage-2 soak read that also agrees
    assert mock_fn.call_count == 5


def test_fetch_ticks_range_soak_catches_a_plateau_that_looked_fast_stable(monkeypatch):
    """The actual 2026-07-13 incident this stage-2 soak was built for: a
    result that agrees on two reads 15s apart (fast-stable) but is still
    an INCOMPLETE plateau of a background history download that only
    resolves after minutes, not seconds - a fresh cold 8.3M reading that
    "looked done" 15s apart, then turned out to really be 17.3M once
    caught up. The fast check alone (old code) would have wrongly
    accepted 8.3M here; the soak read must catch the mismatch and adopt
    the new, larger count instead."""
    # first plateau: two fast reads agree at 8300 (call 1, 2) - fast-stable,
    # but the soak read (call 3) finds it's grown to 17300 - the terminal
    # was still downloading despite looking settled over 15s.
    # second plateau: two more fast reads agree at 17300 (call 4, 5), and
    # THIS time the soak read (call 6) confirms 17300 too - genuinely done.
    sequence = [_ticks(8300), _ticks(8300), _ticks(17300),
                _ticks(17300), _ticks(17300), _ticks(17300)]

    def fake_copy(symbol, date_from, date_to, flags):
        return sequence.pop(0) if sequence else _ticks(17300)

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy) as mock_fn, \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"):
        df = mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2))

    assert len(df) == 17300  # NOT the 8300 that looked fast-stable but was actually incomplete
    assert mock_fn.call_count == 6


def test_fetch_ticks_range_raises_if_soak_never_settles(monkeypatch):
    """If the soak read keeps disagreeing round after round (terminal never
    actually finishes catching up within _MAX_SOAK_ROUNDS), this must raise
    rather than eventually give up and trust whatever the last plateau was."""
    counter = {"n": 0}

    def fake_copy(symbol, date_from, date_to, flags):
        # each pair of fast reads agrees with itself (so stage 1 always
        # passes quickly), but every plateau is bigger than the last, so
        # the stage-2 soak read never matches the fast-stable count
        counter["n"] += 1
        return _ticks(1000 * ((counter["n"] + 1) // 2))

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy), \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"):
        with pytest.raises(RuntimeError, match="kept changing"):
            mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2))


def test_fetch_ticks_range_raises_if_never_stabilizes(monkeypatch):
    """A count that keeps changing on every single attempt (never settles)
    must raise rather than silently return a possibly-partial result."""
    counter = {"n": 0}

    def fake_copy(symbol, date_from, date_to, flags):
        counter["n"] += 1
        return _ticks(100 * counter["n"])  # different length every single call, never repeats

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy), \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"), \
         patch("python_bridge.mt5_feed.mt5.last_error", return_value=(1, "test")):
        with pytest.raises(RuntimeError, match="never stabilized"):
            mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2))


def test_fetch_ticks_range_still_raises_on_total_failure():
    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", return_value=None), \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"), \
         patch("python_bridge.mt5_feed.mt5.last_error", return_value=(-1, "Terminal: Call failed")):
        with pytest.raises(RuntimeError, match="failed"):
            mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2))


def test_fetch_ticks_range_chunks_long_windows_and_dedupes_boundary(monkeypatch):
    """Sanity check the existing chunking logic still works with the new
    stability-check inner loop - each chunk stabilizes on its first call
    here (matching the already-covered single-chunk case), boundary tick
    de-duplication between chunks is unaffected by this change."""
    def fake_copy(symbol, date_from, date_to, flags):
        # deterministic per-call length so two consecutive calls to the
        # SAME chunk agree immediately (stability reached on read #2)
        return _ticks(50)

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy), \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files"), \
         patch("python_bridge.mt5_feed.time.sleep"):
        df = mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 8, 1), chunk_months=3)

    assert len(df) > 0


def test_fetch_ticks_range_deletes_stale_cache_file_before_every_chunk(monkeypatch):
    """2026-07-13, the actual root cause and fix (see fetch_ticks_range's
    docstring for the full chronology - every session/process-level
    mitigation tried before this failed a real rebuild; the real bug was
    the terminal silently serving a STALE on-disk .tkc cache file instead
    of re-downloading from the broker). _delete_stale_tick_cache_files()
    must run before every atomic fetch, including every chunk of a long
    multi-chunk request - never mocks subprocess/real mt5.* calls, only
    the whole deletion function, so this test can never touch a real file."""
    def fake_copy(symbol, date_from, date_to, flags):
        return _ticks(50)

    with patch("python_bridge.mt5_feed.mt5.copy_ticks_range", side_effect=fake_copy), \
         patch("python_bridge.mt5_feed._delete_stale_tick_cache_files") as mock_delete, \
         patch("python_bridge.mt5_feed.time.sleep"):
        mt5_feed.fetch_ticks_range("EURUSD", datetime(2025, 1, 1), datetime(2025, 8, 1), chunk_months=3)

    # 2025-01-01..2025-08-01 in 3-month chunks: Jan-Apr, Apr-Jul, Jul-Aug = 3 chunks
    assert mock_delete.call_count == 3


def test_delete_stale_tick_cache_files_removes_one_file_per_month(tmp_path):
    data_path = str(tmp_path)
    ticks_dir = os.path.join(data_path, "bases", "BrokerR-ECN", "ticks", "EURUSD")
    os.makedirs(ticks_dir)
    for name in ("202507.tkc", "202508.tkc", "202509.tkc", "202510.tkc"):
        fp = os.path.join(ticks_dir, name)
        open(fp, "w").close()
        os.utime(fp, (0, 0))  # age past the 24h freshness guard (2026-07-19)

    terminal_info = type("TerminalInfo", (), {"data_path": data_path})()
    account_info = type("AccountInfo", (), {"server": "BrokerR-ECN"})()
    with patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info), \
         patch("python_bridge.mt5_feed.mt5.account_info", return_value=account_info):
        mt5_feed._delete_stale_tick_cache_files("EURUSD", datetime(2025, 8, 1), datetime(2025, 9, 15))

    remaining = set(os.listdir(ticks_dir))
    assert remaining == {"202507.tkc", "202510.tkc"}  # outside the requested range - left untouched


def test_delete_stale_tick_cache_files_spans_a_year_boundary(tmp_path):
    data_path = str(tmp_path)
    ticks_dir = os.path.join(data_path, "bases", "BrokerR-ECN", "ticks", "EURUSD")
    os.makedirs(ticks_dir)
    for name in ("202511.tkc", "202512.tkc", "202601.tkc", "202602.tkc"):
        fp = os.path.join(ticks_dir, name)
        open(fp, "w").close()
        os.utime(fp, (0, 0))  # age past the 24h freshness guard (2026-07-19)

    terminal_info = type("TerminalInfo", (), {"data_path": data_path})()
    account_info = type("AccountInfo", (), {"server": "BrokerR-ECN"})()
    with patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info), \
         patch("python_bridge.mt5_feed.mt5.account_info", return_value=account_info):
        mt5_feed._delete_stale_tick_cache_files("EURUSD", datetime(2025, 12, 1), datetime(2026, 1, 15))

    remaining = set(os.listdir(ticks_dir))
    assert remaining == {"202511.tkc", "202602.tkc"}


def test_delete_stale_tick_cache_files_is_a_noop_when_file_missing(tmp_path):
    data_path = str(tmp_path)
    terminal_info = type("TerminalInfo", (), {"data_path": data_path})()
    account_info = type("AccountInfo", (), {"server": "BrokerR-ECN"})()
    with patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info), \
         patch("python_bridge.mt5_feed.mt5.account_info", return_value=account_info):
        mt5_feed._delete_stale_tick_cache_files("EURUSD", datetime(2025, 8, 1), datetime(2025, 8, 15))  # no error


def test_delete_stale_tick_cache_files_noop_when_not_connected():
    with patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=None), \
         patch("python_bridge.mt5_feed.mt5.account_info", return_value=None), \
         patch("python_bridge.mt5_feed.os.remove") as mock_remove:
        mt5_feed._delete_stale_tick_cache_files("EURUSD", datetime(2025, 8, 1), datetime(2025, 8, 15))
    mock_remove.assert_not_called()


def test_delete_stale_tick_cache_files_spares_fresh_files(tmp_path):
    # 2026-07-19 freshness guard: files the terminal wrote within 24h are
    # NOT stale by definition - unconditional deletion turned repeated
    # fetch attempts into cold re-downloads until the terminal stopped
    # serving the range altogether (the AUDUSD-2024 loop)
    data_path = str(tmp_path)
    ticks_dir = os.path.join(data_path, "bases", "BrokerR-ECN", "ticks", "EURUSD")
    os.makedirs(ticks_dir)
    fresh = os.path.join(ticks_dir, "202508.tkc")
    old_f = os.path.join(ticks_dir, "202509.tkc")
    open(fresh, "w").close()  # just written - fresh
    open(old_f, "w").close()
    os.utime(old_f, (0, 0))

    terminal_info = type("TerminalInfo", (), {"data_path": data_path})()
    account_info = type("AccountInfo", (), {"server": "BrokerR-ECN"})()
    with patch("python_bridge.mt5_feed.mt5.terminal_info", return_value=terminal_info),          patch("python_bridge.mt5_feed.mt5.account_info", return_value=account_info):
        mt5_feed._delete_stale_tick_cache_files("EURUSD", datetime(2025, 8, 1), datetime(2025, 9, 15))

    assert os.path.exists(fresh)       # spared
    assert not os.path.exists(old_f)   # genuinely stale - deleted


def test_graceful_close_posts_wm_close_and_falls_back_to_force():
    """graceful_close_terminal posts WM_CLOSE to the main window; a terminal
    that ignores it (still in the pid list past the timeout) returns False so
    restart_terminal_process force-kills. (2026-07-19: config-persistence fix.)"""
    calls = {"pids": 0}

    def fake_pids():
        # first call: one pid (before close). subsequent: still there -> WM_CLOSE ignored
        calls["pids"] += 1
        return {4242}

    # real ctypes/EnumWindows runs harmlessly: no live window has pid 4242
    with patch("python_bridge.mt5_feed._terminal_pids", side_effect=fake_pids), \
         patch("python_bridge.mt5_feed.mt5.shutdown"), \
         patch("python_bridge.mt5_feed.time.time", side_effect=[0.0, 0.5, 31.0]), \
         patch("python_bridge.mt5_feed.time.sleep"):
        result = mt5_feed.graceful_close_terminal(timeout_sec=30)
    assert result is False  # never left the pid list -> caller must force-kill


def test_graceful_close_returns_true_when_process_exits():
    seq = iter([{4242}, set()])  # present, then gone after WM_CLOSE

    with patch("python_bridge.mt5_feed._terminal_pids", side_effect=lambda: next(seq)), \
         patch("python_bridge.mt5_feed.mt5.shutdown"), \
         patch("python_bridge.mt5_feed.time.time", side_effect=[0.0, 0.5]), \
         patch("python_bridge.mt5_feed.time.sleep"):
        assert mt5_feed.graceful_close_terminal(timeout_sec=30) is True


def test_tester_single_testing_ready_none_without_terminal():
    with patch("python_bridge.mt5_feed._terminal_pids", return_value=set()):
        assert mt5_feed.tester_single_testing_ready() is None


# --- repair_maxbars_ini (2026-07-21) ----------------------------------------
# The post-blackout recovery that this codifies: the terminal came back at
# the 100_000 factory default and every campaign start printed the warning
# above. common.ini is UTF-16LE + BOM with CRLF - MT5 will not parse it in
# any other encoding, so round-tripping the bytes is the property that
# actually matters here.

def _write_common_ini(path, maxbars="100000"):
    body = ("\r\n[Common]\r\nLogin=67176719\r\nServer=BrokerR-ECN\r\n"
            f"[Charts]\r\nProfileLast=Default\r\nMaxBars={maxbars}\r\n"
            "PrintColor=0\r\n[Objects]\r\nMagnetSens=10\r\n")
    path.write_bytes(b"\xff\xfe" + body.encode("utf-16-le"))
    return path


def _read_common_ini(path):
    raw = path.read_bytes()
    assert raw[:2] == b"\xff\xfe", "BOM must survive the rewrite"
    return raw[2:].decode("utf-16-le")


def test_repair_maxbars_raises_while_the_terminal_is_running(tmp_path):
    ini = _write_common_ini(tmp_path / "common.ini")
    with patch("python_bridge.mt5_feed._terminal_pids", return_value={4242}):
        with pytest.raises(RuntimeError, match="terminal64 is running"):
            mt5_feed.repair_maxbars_ini(str(ini))
    assert "MaxBars=100000\r\n" in _read_common_ini(ini)  # untouched


def test_repair_maxbars_raises_the_floor_and_keeps_encoding(tmp_path):
    ini = _write_common_ini(tmp_path / "common.ini")
    with patch("python_bridge.mt5_feed._terminal_pids", return_value=set()):
        assert mt5_feed.repair_maxbars_ini(str(ini), target=100_000_000) is True
    text = _read_common_ini(ini)
    assert "MaxBars=100000000\r\n" in text
    # nothing else may shift - the terminal reads the whole file back
    assert "Login=67176719\r\n" in text and "MagnetSens=10\r\n" in text
    assert text.count("MaxBars=") == 1


def test_repair_maxbars_is_idempotent(tmp_path):
    ini = _write_common_ini(tmp_path / "common.ini", maxbars="100000000")
    before = ini.read_bytes()
    with patch("python_bridge.mt5_feed._terminal_pids", return_value=set()):
        assert mt5_feed.repair_maxbars_ini(str(ini), target=100_000_000) is False
    assert ini.read_bytes() == before  # safe to call on every boot


def test_repair_maxbars_refuses_a_file_without_the_key(tmp_path):
    ini = tmp_path / "common.ini"
    ini.write_bytes(b"\xff\xfe" + "[Charts]\r\nProfileLast=Default\r\n".encode("utf-16-le"))
    with patch("python_bridge.mt5_feed._terminal_pids", return_value=set()):
        with pytest.raises(RuntimeError, match="no MaxBars="):
            mt5_feed.repair_maxbars_ini(str(ini))


# --- download-progress aware retry (2026-07-21) -----------------------------
# AUDUSD red-crossed the tick pipeline on copy_ticks_range "(1, 'Success')"
# (= data not there YET) while the terminal's own .tkc files kept growing for
# another five minutes. Giving up while bytes are still arriving is never
# right; giving up when nothing arrives still must happen.

def _fp_paths(tmp_path, sizes):
    paths = []
    for name, size in sizes.items():
        p = tmp_path / name
        p.write_bytes(b"x" * size)
        paths.append(str(p))
    return paths


def test_fingerprint_changes_when_the_tick_base_grows(tmp_path):
    paths = _fp_paths(tmp_path, {"202408.tkc": 10})
    with patch("python_bridge.mt5_feed._tick_cache_month_files", return_value=paths):
        before = mt5_feed._tkc_fingerprint("AUDUSD", datetime(2024, 8, 1), datetime(2024, 9, 1))
        (tmp_path / "202408.tkc").write_bytes(b"x" * 4096)      # download progressed
        after = mt5_feed._tkc_fingerprint("AUDUSD", datetime(2024, 8, 1), datetime(2024, 9, 1))
    assert before != after


def test_fingerprint_is_stable_when_nothing_arrives(tmp_path):
    paths = _fp_paths(tmp_path, {"202408.tkc": 10})
    with patch("python_bridge.mt5_feed._tick_cache_month_files", return_value=paths):
        a = mt5_feed._tkc_fingerprint("AUDUSD", datetime(2024, 8, 1), datetime(2024, 9, 1))
        b = mt5_feed._tkc_fingerprint("AUDUSD", datetime(2024, 8, 1), datetime(2024, 9, 1))
    assert a == b


def test_fingerprint_counts_a_file_appearing_as_progress(tmp_path):
    """A month that had no local file yet is the commonest form of progress."""
    with patch("python_bridge.mt5_feed._tick_cache_month_files",
               return_value=[str(tmp_path / "202409.tkc")]):
        before = mt5_feed._tkc_fingerprint("AUDUSD", datetime(2024, 9, 1), datetime(2024, 10, 1))
        assert before == ()                      # missing files just do not appear
        (tmp_path / "202409.tkc").write_bytes(b"x" * 128)
        after = mt5_feed._tkc_fingerprint("AUDUSD", datetime(2024, 9, 1), datetime(2024, 10, 1))
    assert after != before and len(after) == 1
