# -*- coding: utf-8 -*-
"""T-229 (06.09): a backfill entry launched through detach_run must reach «done»
by itself. The mini's t229_backfill_gbpusd finished 12:57 with code 0 and
stayed «running» for six hours - mark_done existed, nobody called it.
detach_run removes the marker exactly on exit code 0, so a running entry
without a marker is finished; a present marker with a dead process is a
crash and belongs to boot_recovery, not to this registry."""
import importlib.util
import json
import os

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _bf():
    spec = importlib.util.spec_from_file_location("backfill_t", os.path.join(ROOT, "scripts", "backfill.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _registry(tmp_path, entries):
    p = str(tmp_path / "backfill.json")
    bf = _bf()
    bf.save(entries, p)
    return bf, p


def test_running_entry_without_marker_becomes_done(tmp_path):
    bf, p = _registry(tmp_path, [
        {"name": "a", "argv": ["x"], "priority": 0, "state": "running", "detach_name": "a"},
        {"name": "b", "argv": ["y"], "priority": 0, "state": "running", "detach_name": "b"},
        {"name": "c", "argv": ["z"], "priority": 0, "state": "queued"},
    ])
    moved = bf.reconcile(p, marker_exists=lambda n: n == "b")
    assert moved == ["a"]
    st = {e["name"]: e["state"] for e in bf.load(p)}
    assert st == {"a": "done", "b": "running", "c": "queued"}
    assert [e["name"] for e in bf.queued(bf.load(p))] == ["c"]


def test_reconcile_is_idempotent_and_touches_nothing_else(tmp_path):
    bf, p = _registry(tmp_path, [{"name": "a", "argv": ["x"], "priority": 0, "state": "done"}])
    assert bf.reconcile(p, marker_exists=lambda n: False) == []
    assert bf.load(p)[0]["state"] == "done"


def test_watchdog_reconciles_before_it_counts_the_queue():
    src = open(os.path.join(ROOT, "scripts", "farm_load_monitor.py"), encoding="utf-8").read()
    i = src.index("backfill.reconcile(reg)")
    j = src.index("pending = len(backfill.queued(entries))")
    assert i < j


def test_live_drivers_make_work_pending_and_alarms_land_in_the_jsonl(tmp_path, monkeypatch):
    """06.09 22:00: two studies fed the farm at ONE worker and the underload verdict
    stayed silent - "work pending" meant GUI tickets only."""
    spec = importlib.util.spec_from_file_location("flm_t", os.path.join(ROOT, "scripts", "farm_load_monitor.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cmd = ["python -X utf8 scripts/t215_realmoney.py --profile robo --symbols X",
           "python -X utf8 -u scripts/farmnode_watchdog.py", "python gui/server.py"]
    assert m.live_drivers(cmd) == ["t215_realmoney"]
    work, notes = m.local_work_pending(cmd)
    assert work and "driver:t215_realmoney" in notes
    assert m.live_drivers(["python gui/server.py"]) == []
    monkeypatch.setattr(m, "ALARMS_JSONL", str(tmp_path / "farm_alarms.jsonl"))
    m.alarm_record("underload", "НИКТО НЕ ПОДАЁТ", {"workers": 1, "load1": 1.5, "mem_avail_gb": 170, "queued_cfgs": 0})
    rec = json.loads((tmp_path / "farm_alarms.jsonl").read_text(encoding="utf-8").strip())
    assert rec["kind"] == "underload" and rec["workers"] == 1 and "t" in rec


def test_underload_events_fire_once_repeat_on_cooldown_and_recover():
    """Operator 06.09: a monitor without false alarms and without missed problems."""
    spec = importlib.util.spec_from_file_location("flm_ev", os.path.join(ROOT, "scripts", "farm_load_monitor.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    ev = lambda prev, cur, now=0.0, last=0.0: m.underload_event(prev, cur, now, last, strikes_needed=3, cooldown=1200)
    assert ev(0, 1) is None and ev(1, 2) is None            # two quiet polls: preflight, judge - not underload
    assert ev(2, 3) == "underload"                           # the third consecutive poll: exactly once
    assert ev(3, 4, now=100, last=0) is None                 # inside the cooldown: silence
    assert ev(3, 4, now=1300, last=0) == "underload_still"   # reminder after the cooldown
    assert ev(4, 0) == "recovered"                           # back to normal is named
    assert ev(1, 0) is None                                  # a short quiet spell never alarmed: no recovery noise


def test_drivers_at_their_declared_width_are_not_underload():
    spec = importlib.util.spec_from_file_location("flm_w", os.path.join(ROOT, "scripts", "farm_load_monitor.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cmd = ["python scripts/t215_realmoney.py --profile robo --remote-max-workers 2 --parallel-symbols 4",
           "python scripts/kmk_launch.py --host farm --cap-runs 12", "python gui/server.py",
           "python -X utf8 -u scripts/farmnode_watchdog.py --remote-max-workers 99"]
    assert m.driver_widths(cmd) == 14
    assert m.at_declared_width({"workers": 2, "kamikaze": 12}, 14) is True
    assert m.at_declared_width({"workers": 1, "kamikaze": 3}, 14) is False
    assert m.at_declared_width({"workers": 0, "kamikaze": 0}, 0) is False     # no width named: old verdicts
