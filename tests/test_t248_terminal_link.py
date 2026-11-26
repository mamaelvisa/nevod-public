# -*- coding: utf-8 -*-
"""T-248 (07.09.2026): the live watchdog judges the LINK of every terminal,
not only the process.

07.09 two of three terminals ran without a window (raised by boot_recovery
after the 06.09 blackout) and the operator read them as down; the link was
alive, but the only way to know was a hand probe through the MetaTrader5
API. The mirror case is worse: a hidden terminal with a modal dialog in
front of it (password change, expired demo, an update) keeps its pid and
its bot.lock, and nothing trades. What is pinned here:

  * the probe is READ-ONLY (initialize -> terminal_info + tick -> shutdown;
    never login(), never an order) and turns every failure into an `error`
    entry instead of an exception;
  * tick age is measured against a LEARNED server offset (MT5 stamps ticks
    in server time; a naive difference reads +3 h on a live feed);
  * the probe runs in a child process with a hard timeout, and a probe
    that raises does not stop the sweep;
  * health_sweep's check: norm, connected=False, stale tick on a weekday,
    stale tick on the weekend (norm), stale/missing file (a problem of its
    own, not silence), one key per terminal.
"""
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import health_sweep as hs                                     # noqa: E402


def _load_watchdog():
    spec = importlib.util.spec_from_file_location(
        "live_watchdog_t248", os.path.join(ROOT, "scripts", "live_watchdog.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


NOW = 1_800_000_000.0          # any epoch; the probe only needs differences
OFFSET = 3 * 3600              # EET summer, what the live brokers run


class _Tick:
    def __init__(self, t, msc):
        self.time, self.time_msc = t, msc


class _TI:
    def __init__(self, connected=True, trade_allowed=True):
        self.connected, self.trade_allowed = connected, trade_allowed


class FakeMT5:
    """The slice of the MetaTrader5 module the probe may touch. Any other
    attribute (order_send, login, ...) raises, so a probe that stops being
    read-only turns into an `error` entry the tests see."""

    def __init__(self, ok=True, ti=None, ticks=(), raise_in=None):
        self.ok, self.ti, self.ticks, self.raise_in = ok, ti or _TI(), list(ticks), raise_in
        self.calls, self.init_kwargs = [], None

    def initialize(self, **kw):
        self.calls.append("initialize")
        self.init_kwargs = kw
        return self.ok

    def shutdown(self):
        self.calls.append("shutdown")

    def terminal_info(self):
        self.calls.append("terminal_info")
        if self.raise_in == "terminal_info":
            raise RuntimeError("boom")
        return self.ti

    def symbol_info_tick(self, symbol):
        self.calls.append("symbol_info_tick")
        return self.ticks.pop(0) if self.ticks else None

    def symbol_select(self, symbol, on):
        self.calls.append("symbol_select")
        return True

    def last_error(self):
        return (-1, "fake")

    def __getattr__(self, name):
        raise AssertionError(f"probe touched mt5.{name} - not read-only")


def _clock(*values):
    it = iter(values)
    last = [values[-1]]

    def f():
        try:
            last[0] = next(it)
        except StopIteration:
            pass
        return last[0]
    return f


# ------------------------------------------------------------- probe_terminal
def test_live_tick_learns_the_offset_and_reads_both_flags():
    m = _load_watchdog()
    mt5 = FakeMT5(ticks=[_Tick(NOW + OFFSET, 1), _Tick(NOW + OFFSET + 1, 2)])
    e = m.probe_terminal(mt5, r"C:\X\terminal64.exe", "EURUSD",
                         clock=_clock(NOW, NOW + 2), sleep=lambda s: None)
    assert e["error"] is None
    assert e["connected"] is True and e["trade_allowed"] is True
    assert e["tick_live"] is True
    assert e["server_offset_sec"] == OFFSET and e["offset_source"] == "learned"
    assert e["tick_age_sec"] == 1                   # NOW+2 - (tick NOW+OFFSET+1 - OFFSET)
    assert mt5.init_kwargs["path"] == r"C:\X\terminal64.exe"
    assert mt5.init_kwargs["timeout"] == m.LINK_INIT_TIMEOUT_MS
    assert mt5.calls[0] == "initialize" and mt5.calls[-1] == "shutdown"
    assert mt5.calls.count("initialize") == 1 and mt5.calls.count("shutdown") == 1


def test_a_static_tick_is_aged_with_the_known_offset():
    m = _load_watchdog()
    tick = _Tick(NOW + OFFSET - 600, 7)             # ten minutes old in server time
    mt5 = FakeMT5(ticks=[tick, tick])
    e = m.probe_terminal(mt5, "p", "EURUSD", known_offset=OFFSET,
                         clock=_clock(NOW, NOW + 2), sleep=lambda s: None)
    assert e["tick_live"] is False
    assert e["offset_source"] == "kept" and e["server_offset_sec"] == OFFSET
    assert e["tick_age_sec"] == 602


def test_a_static_tick_without_a_learned_offset_uses_the_default_and_says_so():
    m = _load_watchdog()
    tick = _Tick(NOW + OFFSET, 7)
    mt5 = FakeMT5(ticks=[tick, tick])
    e = m.probe_terminal(mt5, "p", "EURUSD", clock=_clock(NOW, NOW + 2),
                         sleep=lambda s: None)
    assert e["offset_source"] == "default"
    assert e["server_offset_sec"] == m.DEFAULT_SERVER_OFFSET_S


def test_initialize_failure_is_an_error_entry_not_an_exception():
    m = _load_watchdog()
    mt5 = FakeMT5(ok=False)
    e = m.probe_terminal(mt5, r"C:\nope\terminal64.exe", "EURUSD",
                         clock=_clock(NOW), sleep=lambda s: None)
    assert "initialize failed" in e["error"]
    assert e["connected"] is None and e["tick_age_sec"] is None


def test_an_exception_inside_the_api_is_captured_and_shutdown_still_runs():
    m = _load_watchdog()
    mt5 = FakeMT5(raise_in="terminal_info")
    e = m.probe_terminal(mt5, "p", "EURUSD", clock=_clock(NOW), sleep=lambda s: None)
    assert "boom" in e["error"]
    assert mt5.calls[-1] == "shutdown", "the attach must be released even on a raise"


def test_a_symbol_missing_from_market_watch_is_selected_then_reported():
    m = _load_watchdog()
    mt5 = FakeMT5(ticks=[None, None])
    e = m.probe_terminal(mt5, "p", "EURCADrfd", clock=_clock(NOW), sleep=lambda s: None)
    assert "symbol_select" in mt5.calls
    assert "no tick for EURCADrfd" in e["error"]
    assert e["connected"] is True                   # the flags were read before the tick


def test_flags_false_are_reported_as_read():
    m = _load_watchdog()
    tick = _Tick(NOW + OFFSET, 1)
    mt5 = FakeMT5(ti=_TI(connected=False, trade_allowed=False), ticks=[tick, tick])
    e = m.probe_terminal(mt5, "p", "EURUSD", clock=_clock(NOW, NOW + 2), sleep=lambda s: None)
    assert e["connected"] is False and e["trade_allowed"] is False and e["error"] is None


# ------------------------------------------------------- child / run_probe
def test_parse_probe_output_takes_the_last_json_line_and_tolerates_garbage():
    m = _load_watchdog()
    e = m.parse_probe_output('some warning\n{"connected": true, "ts": 1, "trade_allowed": true}\n',
                             0, "", "p", "S")
    assert e["connected"] is True and e["path"] == "p" and e["error"] is None
    bad = m.parse_probe_output("", 1, "Traceback\nImportError: no MetaTrader5", "p", "S")
    assert "unreadable" in bad["error"] and "ImportError" in bad["error"]


def test_run_probe_has_a_hard_timeout_and_reports_it(monkeypatch):
    m = _load_watchdog()
    seen = {}

    def fake_run(argv, **kw):
        seen.update(kw)
        seen["argv"] = argv
        raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
    monkeypatch.setattr(m.subprocess, "run", fake_run)
    e = m.run_probe(r"C:\X\terminal64.exe", "EURUSD")
    assert seen["timeout"] == m.LINK_PROBE_TIMEOUT_S
    assert "--probe-one" in seen["argv"] and "EURUSD" in seen["argv"]
    assert "timeout" in e["error"]


# ------------------------------------------------------------ link_sweep
def _manifest(tmp_path, bots):
    """bots: [(name, terminal_path, symbol, enabled)] -> manifest dict."""
    entries = []
    for name, term, sym, enabled in bots:
        cfg = tmp_path / f"{name}.json"
        cfg.write_text(json.dumps({"terminal_path": term, "symbol": sym,
                                   "state_dir": str(tmp_path)}), encoding="utf-8")
        entries.append({"name": name, "config": str(cfg), "enabled": enabled})
    return {"bots": entries}


@pytest.fixture()
def wd(tmp_path, monkeypatch):
    m = _load_watchdog()
    lines = []
    monkeypatch.setattr(m, "LINK_JSON", str(tmp_path / "terminal_link.json"))
    monkeypatch.setattr(m, "log", lambda msg: lines.append(msg))
    m._lines = lines
    return m


def test_bot_symbols_takes_the_first_enabled_bot_per_gateway(wd, tmp_path):
    man = _manifest(tmp_path, [("EURUSD", "robo.exe", "EURUSD", True),
                               ("OLD", "old.exe", "XAUUSD", False),
                               ("ALFA", "alfa.exe", "EURUSDrfd", True),
                               ("ROBO2", "robo.exe", "AUDCAD", True)])
    assert wd.bot_symbols(man) == {"robo.exe": {"symbol": "EURUSD", "portable": True},
                                   "alfa.exe": {"symbol": "EURUSDrfd", "portable": True}}


def test_a_raising_probe_becomes_an_error_entry_and_the_sweep_goes_on(wd, tmp_path, monkeypatch):
    man = _manifest(tmp_path, [("A", r"C:\A\terminal64.exe", "EURUSD", True),
                               ("B", r"C:\B\terminal64.exe", "EURUSDrfd", True)])
    monkeypatch.setattr(wd, "terminal_pids", lambda tp: [1])

    def fake_probe(path, symbol, known=None, portable=True):
        if "A" in path:
            raise RuntimeError("kaboom")
        return {"path": path, "symbol": symbol, "ts": NOW, "connected": True,
                "trade_allowed": True, "tick_age_sec": 3, "error": None}
    monkeypatch.setattr(wd, "run_probe", fake_probe)
    entries = wd.link_sweep(man, {}, force=True)
    assert set(entries) == {r"C:\A\terminal64.exe", r"C:\B\terminal64.exe"}
    assert "kaboom" in entries[r"C:\A\terminal64.exe"]["error"]
    assert entries[r"C:\B\terminal64.exe"]["connected"] is True
    on_disk = json.load(open(wd.LINK_JSON, encoding="utf-8"))
    assert set(on_disk) == set(entries)
    assert sum(1 for ln in wd._lines if ln.startswith("link ")) == 2
    assert any("ОТКАЗ" in ln and "kaboom" in ln for ln in wd._lines)


def test_no_process_means_no_attach_at_all(wd, tmp_path, monkeypatch):
    """initialize(path=...) LAUNCHES a terminal that is not running; raising a
    terminal is ensure_terminal's decision (stop flag, launch lock), never
    the probe's."""
    man = _manifest(tmp_path, [("A", r"C:\nope\terminal64.exe", "EURUSD", True)])
    monkeypatch.setattr(wd, "terminal_pids", lambda tp: [])
    monkeypatch.setattr(wd, "run_probe",
                        lambda *a, **k: pytest.fail("attached to a terminal without a process"))
    entries = wd.link_sweep(man, {}, force=True)
    assert "not running" in entries[r"C:\nope\terminal64.exe"]["error"]


def test_the_sweep_is_throttled_and_force_overrides(wd, tmp_path, monkeypatch):
    man = _manifest(tmp_path, [("A", "a.exe", "EURUSD", True)])
    monkeypatch.setattr(wd, "terminal_pids", lambda tp: [])
    state = {"_link": {"last": wd.time.time()}}
    assert wd.link_sweep(man, state) is None
    assert wd.link_sweep(man, state, force=True) is not None
    state = {}
    assert wd.link_sweep(man, state) is not None          # first ever: due
    assert wd.link_sweep(man, state) is None              # a second later: not


def test_extra_paths_are_probed_with_the_extra_symbol(wd, tmp_path, monkeypatch):
    man = _manifest(tmp_path, [("A", "a.exe", "EURUSD", True)])
    monkeypatch.setattr(wd, "terminal_pids", lambda tp: [])
    entries = wd.link_sweep(man, {}, extra=[r"<MT5_CENT_HOME>\terminal64.exe"],
                            extra_symbol="GBPUSD", force=True)
    assert entries[r"<MT5_CENT_HOME>\terminal64.exe"]["symbol"] == "GBPUSD"
    assert entries["a.exe"]["symbol"] == "EURUSD"


def test_a_learned_offset_is_carried_into_the_next_probe(wd, tmp_path, monkeypatch):
    man = _manifest(tmp_path, [("A", "a.exe", "EURUSD", True)])
    monkeypatch.setattr(wd, "terminal_pids", lambda tp: [1])
    seen = []

    def fake_probe(path, symbol, known=None, portable=True):
        seen.append(known)
        return {"path": path, "symbol": symbol, "ts": NOW, "connected": True,
                "trade_allowed": True, "tick_age_sec": 0, "error": None,
                "server_offset_sec": OFFSET, "offset_source": "learned"}
    monkeypatch.setattr(wd, "run_probe", fake_probe)
    wd.link_sweep(man, {}, force=True)
    wd.link_sweep(man, {}, force=True)
    assert seen == [None, OFFSET]


def test_the_probe_is_wired_into_main_and_has_its_cli_mode():
    src = open(os.path.join(ROOT, "scripts", "live_watchdog.py"), encoding="utf-8").read()
    body = src.split("def main(", 1)[1]
    assert "link_sweep_due(" in body, "the probe is written, but the watchdog loop does not call it"
    assert "--probe-terminals" in body and "--probe-one" in body


# ------------------------------------------------- health_sweep: the verdict
WED = dt.datetime(2026, 9, 9, 12, 0, tzinfo=dt.timezone.utc).timestamp()      # Wednesday noon UTC
SAT = dt.datetime(2026, 9, 12, 12, 0, tzinfo=dt.timezone.utc).timestamp()     # Saturday noon UTC


def _entry(path, ts, **over):
    e = {"path": path, "symbol": "EURUSD", "ts": ts, "connected": True,
         "trade_allowed": True, "tick_age_sec": 5, "error": None}
    e.update(over)
    return e


def _write(tmp_path, entries):
    p = tmp_path / "terminal_link.json"
    p.write_text(json.dumps({e["path"]: e for e in entries}), encoding="utf-8")
    return str(p)


@pytest.fixture()
def quiet(monkeypatch):
    monkeypatch.setattr(hs, "log", lambda *a, **k: None)


def test_healthy_file_is_silent(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", WED - 60),
                          _entry(r"C:\Program Files\MetaTrader 5 Alfa-Forex\terminal64.exe", WED - 60)])
    assert hs.check_terminal_link(now=WED, path=p) == []


def test_connected_false_is_a_problem_keyed_by_the_terminal_dir(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", WED - 60, connected=False)])
    found = hs.check_terminal_link(now=WED, path=p)
    assert [x.key for x in found] == ["terminal_link:MT5Live"]
    assert "НЕТ СВЯЗИ" in found[0].text and "MT5Live" in found[0].voice


def test_trade_allowed_false_is_a_problem(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", WED - 60, trade_allowed=False)])
    found = hs.check_terminal_link(now=WED, path=p)
    assert len(found) == 1 and "ТОРГОВЛЯ ЗАПРЕЩЕНА" in found[0].text


def test_a_probe_error_is_a_problem(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"C:\nope\terminal64.exe", WED - 60, connected=None,
                                 error="terminal process is not running - not attaching")])
    found = hs.check_terminal_link(now=WED, path=p)
    assert [x.key for x in found] == ["terminal_link:nope"]
    assert "ОТКАЗ ПРОБЫ" in found[0].text


def test_a_stale_tick_on_a_weekday_is_a_problem(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", WED - 60, tick_age_sec=3600)])
    found = hs.check_terminal_link(now=WED, path=p)
    assert len(found) == 1 and "ТИК ПРОТУХ" in found[0].text


def test_a_stale_tick_on_the_weekend_is_normal(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", SAT - 60, tick_age_sec=40 * 3600)])
    assert hs.check_terminal_link(now=SAT, path=p) == []


def test_connected_false_on_the_weekend_still_cries(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", SAT - 60, connected=False,
                                 tick_age_sec=40 * 3600)])
    found = hs.check_terminal_link(now=SAT, path=p)
    assert len(found) == 1 and "НЕТ СВЯЗИ" in found[0].text and "ТИК ПРОТУХ" not in found[0].text


def test_a_stale_file_is_the_probe_not_running_and_its_entries_are_not_judged(tmp_path, quiet):
    old = WED - 2 * 3600
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", old, connected=False)])
    found = hs.check_terminal_link(now=WED, path=p)
    assert [x.key for x in found] == ["terminal_link:probe_stale"]
    assert "НЕ ОБНОВЛЯЕТСЯ" in found[0].text


def test_a_missing_file_is_the_same_class_not_silence(tmp_path, quiet):
    found = hs.check_terminal_link(now=WED, path=str(tmp_path / "absent.json"))
    assert [x.key for x in found] == ["terminal_link:probe_stale"]
    assert "NevodLiveWatchdog" in found[0].text


def test_two_dead_terminals_do_not_share_a_key(tmp_path, quiet):
    p = _write(tmp_path, [_entry(r"<MT5_LIVE_HOME>\terminal64.exe", WED - 60, connected=False),
                          _entry(r"<MT5_CENT_HOME>\terminal64.exe", WED - 60, connected=False)])
    keys = sorted(x.key for x in hs.check_terminal_link(now=WED, path=p))
    assert keys == ["terminal_link:MT5Cent", "terminal_link:MT5Live"]


@pytest.mark.parametrize("when, expected", [
    ((2026, 9, 11, 20, 59), True),       # Friday before 21:00 UTC
    ((2026, 9, 11, 21, 0), False),       # Friday 21:00 UTC: closed
    ((2026, 9, 12, 3, 0), False),        # Saturday
    ((2026, 9, 13, 20, 59), False),      # Sunday before 21:00 UTC
    ((2026, 9, 13, 21, 0), True),        # Sunday 21:00 UTC: open
    ((2026, 9, 14, 0, 30), True),        # Monday night
])
def test_market_calendar(when, expected):
    ts = dt.datetime(*when, tzinfo=dt.timezone.utc).timestamp()
    assert hs.market_is_open(ts) is expected


def test_the_check_is_wired_into_the_sweep():
    src = open(hs.__file__, encoding="utf-8").read()
    body = src.split("def main(", 1)[1]
    assert "check_terminal_link" in body, "the check is written, but the sweep does not call it"
