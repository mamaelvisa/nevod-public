# -*- coding: utf-8 -*-
"""T-235 (07.09.2026): the live watchdog watches EVERY gateway, not the first one.

Until today `cycle()` took the terminal_path of the first enabled bot and broke
out of the loop ("all bots on this box share one gateway"). Since 27.08 the box
hosts two brokers' terminals; the first enabled bot is a BrokerR one, so the
Alfa-Forex terminal that fell in the 05.09 blackout stayed down for 36 hours
while the watchdog reported the Robo gateway healthy."""
import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    spec = importlib.util.spec_from_file_location("live_watchdog_t235", os.path.join(ROOT, "scripts", "live_watchdog.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _manifest(tmp_path, bots):
    """bots: [(name, terminal_path or None, enabled)] -> manifest path; every bot
    gets a state dir with stop.flag so the bot loop of cycle() skips it."""
    entries = []
    for name, term, enabled in bots:
        cfg = tmp_path / f"{name}.json"
        sd = tmp_path / f"state_{name}"
        sd.mkdir()
        (sd / "stop.flag").write_text("test", encoding="utf-8")
        body = {"state_dir": str(sd)}
        if term:
            body["terminal_path"] = term
        cfg.write_text(json.dumps(body), encoding="utf-8")
        entries.append({"name": name, "config": str(cfg), "enabled": enabled})
    mp = tmp_path / "autostart.json"
    mp.write_text("﻿" + json.dumps({"bots": entries}), encoding="utf-8")   # PowerShell BOM, as in life
    return str(mp)


def test_gateway_paths_are_distinct_enabled_in_order(tmp_path):
    m = _load()
    mp = _manifest(tmp_path, [("EURUSD", "robo/terminal64.exe", True),
                              ("ALFA_EURUSD", "alfa/terminal64.exe", True),
                              ("FAM_ROBO_AUDCAD", "robo/terminal64.exe", True),
                              ("OLD", "third/terminal64.exe", False),
                              ("NOTERM", None, True)])
    manifest = json.load(open(mp, encoding="utf-8-sig"))
    assert m.gateway_paths(manifest) == ["robo/terminal64.exe", "alfa/terminal64.exe"]


def test_cycle_ensures_every_gateway_with_its_own_state(tmp_path, monkeypatch):
    m = _load()
    calls = []
    lines = []
    monkeypatch.setattr(m, "ensure_terminal", lambda tp, st: calls.append(tp) or st.__setitem__("seen", tp))
    monkeypatch.setattr(m, "bot_processes", lambda: {})
    monkeypatch.setattr(m, "run_recovery", lambda: None)
    monkeypatch.setattr(m, "log", lambda msg: lines.append(msg))
    mp = _manifest(tmp_path, [("EURUSD", "robo/terminal64.exe", True),
                              ("ALFA_EURUSD", "alfa/terminal64.exe", True),
                              ("FAM_ALFA_AUDCAD", "alfa/terminal64.exe", True)])
    state = {}
    m.cycle(mp, 900.0, 900.0, state, 180.0)
    assert calls == ["robo/terminal64.exe", "alfa/terminal64.exe"], "the second gateway was skipped"
    g = state["_gateway"]
    assert g["robo/terminal64.exe"]["seen"] == "robo/terminal64.exe"
    assert g["alfa/terminal64.exe"]["seen"] == "alfa/terminal64.exe"
    assert any(l.startswith("gateways watched: 2 - ") for l in lines)
    # the line is printed once per change of the set, not every minute
    m.cycle(mp, 900.0, 900.0, state, 180.0)
    assert sum(1 for l in lines if l.startswith("gateways watched:")) == 1
    assert calls == ["robo/terminal64.exe", "alfa/terminal64.exe"] * 2


def _terminal(tmp_path):
    d = tmp_path / "broker"
    d.mkdir()
    exe = d / "terminal64.exe"
    exe.write_text("", encoding="utf-8")
    return str(exe)


def test_dead_terminal_is_raised(tmp_path, monkeypatch):
    m = _load()
    launched = []
    monkeypatch.setattr(m, "terminal_pids", lambda tp: [])
    monkeypatch.setattr(m, "log", lambda msg: None)
    monkeypatch.setattr(m, "speak", lambda msg, **k: None)      # T-483: speak(..., severity=)
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    monkeypatch.setattr(m.subprocess, "Popen", lambda argv, **kw: launched.append(argv))

    class Lock:
        def __init__(self, *a, **k): pass
        def acquire(self): return True
        def release(self): pass
    monkeypatch.setattr(m, "LaunchLock", Lock)
    exe = _terminal(tmp_path)
    st = {}
    m.ensure_terminal(exe, st)                      # first sight: arm the timer
    assert launched == [] and st["term_down_since"] is not None
    st["term_down_since"] -= 30                     # 30 s later
    m.ensure_terminal(exe, st)
    assert launched == [[exe, "/portable"]]


def test_terminal_closed_by_operator_is_left_alone(tmp_path, monkeypatch):
    m = _load()
    launched, lines = [], []
    monkeypatch.setattr(m, "terminal_pids", lambda tp: [])
    monkeypatch.setattr(m, "log", lambda msg: lines.append(msg))
    monkeypatch.setattr(m.subprocess, "Popen", lambda argv, **kw: launched.append(argv))
    exe = _terminal(tmp_path)
    (tmp_path / "broker" / m.TERMINAL_STOP_FLAG).write_text("update", encoding="utf-8")
    st = {}
    for _ in range(3):
        m.ensure_terminal(exe, st)
        st["term_down_since"] = (st.get("term_down_since") or 0) - 100
    assert launched == []
    assert sum(1 for l in lines if "closed by the operator" in l) == 1


def test_live_terminal_stamps_alive_at(monkeypatch, tmp_path):
    m = _load()
    monkeypatch.setattr(m, "terminal_pids", lambda tp: [4242])
    st = {"term_down_since": 1.0, "stop_reported": True}
    m.ensure_terminal(_terminal(tmp_path), st)
    assert st["term_down_since"] is None and st["stop_reported"] is False and st["alive_at"] > 0


def _health():
    spec = importlib.util.spec_from_file_location("health_sweep_t235", os.path.join(ROOT, "scripts", "health_sweep.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_alfa_snapshot_check_reads_marker_and_age(tmp_path, monkeypatch):
    h = _health()
    report = tmp_path / "T161.json"
    marker = tmp_path / "refusal.json"
    monkeypatch.setattr(h, "T161_REPORT", str(report))
    monkeypatch.setattr(h, "T161_REFUSAL", str(marker))
    now = 1_800_000_000.0
    # no report at all -> stale
    keys = [p.key for p in h.check_alfa_snapshot(now)]
    assert keys == ["alfa_snapshot:stale"]
    # fresh report, no marker -> quiet
    report.write_text("{}", encoding="utf-8")
    os.utime(str(report), (now - 3600, now - 3600))
    assert h.check_alfa_snapshot(now) == []
    # refusal marker -> voiced with its reason
    marker.write_text(json.dumps({"t": "2026-09-05 11:00:00", "why": "attach FAILED: (-10005, ...)", "terminal": "x"}), encoding="utf-8")
    probs = h.check_alfa_snapshot(now)
    assert [p.key for p in probs] == ["alfa_snapshot:refusal"] and "attach FAILED" in probs[0].text
    # report older than the threshold -> stale as well
    os.utime(str(report), (now - 40 * 3600, now - 40 * 3600))
    assert [p.key for p in h.check_alfa_snapshot(now)] == ["alfa_snapshot:refusal", "alfa_snapshot:stale"]
