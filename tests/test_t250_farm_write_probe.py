# -*- coding: utf-8 -*-
"""T-250: the farm's disks went read-only and every green probe stayed green.

07.09.2026: the Smart Array P420i reset its logical volume five times from
21:32; ext4 remounted / at 23:11 and /data at 23:27 read-only. ssh answered,
the code digest matched, the orphan probe was clean, and the farm watchdog
blamed swap - while all sixteen campaign tickets died with EROFS. These tests
pin BOTH halves of the fix: farm_check writes a probe file and reports it, and
the health sweep reads those very lines (before this, it kept only the orphan
lines out of the same output - the tool would have existed and nobody would
have called it).
"""
import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


farm_check = _load("farm_check")
health_sweep = _load("health_sweep")

#: what the farm answered on the night of the incident, verbatim
PROBE_BROKEN = (
    "/home/worker/setka/logs RO ая система доступна только для чтения\n"
    "/home/worker/setka/tick_cache RO ая система доступна только для чтения\n"
    "/tmp RO ая система доступна только для чтения\n"
    "on / type ext4 (rw,relatime,stripe=32,emergency_ro)\n"
    "on /data type ext4 (rw,relatime,stripe=32,emergency_ro)\n"
)
PROBE_HEALTHY = ("/home/worker/setka/logs rw\n"
                 "/home/worker/setka/tick_cache rw\n"
                 "/tmp rw\n")


def test_write_probe_reports_every_read_only_mount(monkeypatch):
    monkeypatch.setattr(farm_check, "_ssh", lambda *a, **k: PROBE_BROKEN)
    problems = farm_check.check_writable("worker@farm", "/home/worker/setka")
    assert len(problems) == 5, problems
    assert sum(1 for p in problems if "READ-ONLY" in p) == 3          # three probe files
    assert sum(1 for p in problems if "АВАРИЙНОМ RO" in p) == 2       # two mounts
    assert any("tick_cache" in p for p in problems)


def test_write_probe_is_silent_on_a_healthy_farm(monkeypatch):
    monkeypatch.setattr(farm_check, "_ssh", lambda *a, **k: PROBE_HEALTHY)
    assert farm_check.check_writable("worker@farm", "/home/worker/setka") == []


def test_probe_writes_and_removes_a_file_not_just_reads():
    """The whole point: a probe that only READS cannot tell a read-only mount
    from a healthy one - `ls` and `df` both worked all night."""
    body = farm_check._WRITE_PROBE
    assert ": > " in body and "rm -f" in body, body
    assert "emergency_ro" in body


def test_health_sweep_sees_the_read_only_lines():
    found = health_sweep.check_farm_readonly(
        "ФЕРМА НЕ ГОДНА:\n"
        "  * ДИСК ФЕРМЫ READ-ONLY: /home/worker/setka/logs RO ... - ни сайдкаров\n"
        "  * ФС ФЕРМЫ В АВАРИЙНОМ RO: on /data type ext4 (rw,relatime,emergency_ro)\n")
    assert len(found) == 1
    assert found[0].key == "farm_readonly"
    assert "СЧЁТ НЕВОЗМОЖЕН" in found[0].text and "T-250" in found[0].text
    assert "только для чтения" in found[0].voice


def test_health_sweep_silent_when_the_farm_is_fine():
    assert health_sweep.check_farm_readonly("ферма годна: код abc совпадает (500 файлов)") == []


def test_orphan_check_and_read_only_check_share_one_farm_login(monkeypatch):
    """Two subprocesses would double the ssh cost and could disagree."""
    calls = []

    def fake_sh(argv, timeout):
        calls.append(argv)
        return 1, "ФЕРМА НЕ ГОДНА:\n  * ДИСК ФЕРМЫ READ-ONLY: /tmp RO нет записи\n"

    monkeypatch.setattr(health_sweep, "_sh", fake_sh)
    monkeypatch.setattr(health_sweep, "_FARM_OUT", {})
    assert health_sweep.check_orphans(False) == []            # no orphan lines in that output
    assert len(health_sweep.check_farm_readonly()) == 1
    assert len(calls) == 1, calls


def test_the_read_only_check_is_registered_in_the_sweep():
    """A check the sweep does not call is the same failure as no check."""
    src = open(os.path.join(ROOT, "scripts", "health_sweep.py"), encoding="utf-8").read()
    assert '("ферма только для чтения", check_farm_readonly)' in src


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
