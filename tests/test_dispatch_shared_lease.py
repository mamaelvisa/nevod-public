# -*- coding: utf-8 -*-
"""Аренды пула обновляются ОДНИМ соединением на хост, а не по одному на подачу.

ИНЦИДЕНТ 13.09.2026, вечер (T-287). Каждая подача держала свой поток, славший LEASE
отдельным scp раз в 30 с. При parallel 60 это шестьдесят соединений залпом каждые
полминуты; sshd фермы (MaxStartups 10:30:100, sudo на ферме требует пароль) отбивал их
- "drop connection #13 past MaxStartups", 279 записей за день. Аренды протухали,
watch-сессии умирали с "exit 3 with 1 jobs unreported", задания терялись: из 54 окон
AUDCAD посчитано 11. Лечится клиент: один реестр аренд на процесс, один поток, одна
команда `touch -c` на хост.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge import dispatch as d                                   # noqa: E402


def test_all_leases_of_a_host_go_in_one_command(monkeypatch):
    """ГЛАВНОЕ: пять подач - одно соединение."""
    monkeypatch.setattr(d, "_LEASES", {})
    for i in range(5):
        d.register_lease("worker@farm", "/r/s%d/LEASE" % i, "local%d" % i, _start=False)
    calls = []
    res = d.refresh_all_leases_once(run=lambda cmd, **kw: calls.append(cmd))
    assert res == {"worker@farm": True}, res
    assert len(calls) == 1, calls
    assert calls[0][0] == "ssh" and calls[0][-2] == "worker@farm"
    assert calls[0][-1] == d.lease_touch_cmd(["/r/s%d/LEASE" % i for i in range(5)])
    assert calls[0][-1].startswith("touch -c "), "без -c пропавшая сессия воскресала бы файлом"


def test_unregistered_lease_is_no_longer_touched(monkeypatch):
    monkeypatch.setattr(d, "_LEASES", {})
    d.register_lease("worker@farm", "/r/a/LEASE", "la", _start=False)
    d.register_lease("worker@farm", "/r/b/LEASE", "lb", _start=False)
    d.unregister_lease("worker@farm", "/r/a/LEASE")
    calls = []
    d.refresh_all_leases_once(run=lambda cmd, **kw: calls.append(cmd))
    assert "/r/a/LEASE" not in calls[0][-1] and "/r/b/LEASE" in calls[0][-1], calls


def test_empty_registry_makes_no_connection(monkeypatch):
    monkeypatch.setattr(d, "_LEASES", {})
    calls = []
    assert d.refresh_all_leases_once(run=lambda cmd, **kw: calls.append(cmd)) == {}
    assert calls == []


def test_a_failed_host_is_reported_not_raised(monkeypatch):
    monkeypatch.setattr(d, "_LEASES", {})
    d.register_lease("worker@farm", "/r/a/LEASE", "la", _start=False)

    def boom(cmd, **kw):
        raise RuntimeError("kex_exchange_identification")
    assert d.refresh_all_leases_once(run=boom) == {"worker@farm": False}


def test_hosts_are_separate_connections(monkeypatch):
    monkeypatch.setattr(d, "_LEASES", {})
    d.register_lease("worker@farm1", "/r/a/LEASE", "la", _start=False)
    d.register_lease("worker@farm2", "/r/b/LEASE", "lb", _start=False)
    calls = []
    d.refresh_all_leases_once(run=lambda cmd, **kw: calls.append(cmd))
    assert sorted(c[-2] for c in calls) == ["worker@farm1", "worker@farm2"]


def test_paths_are_shell_quoted():
    assert d.lease_touch_cmd(["/a b/LEASE"]) == "touch -c '/a b/LEASE'"


def test_refresh_period_is_the_old_thirty_seconds():
    """Срок аренды на ферме 300 с рассчитан на обновление раз в 30: период не трогаем."""
    assert d.LEASE_REFRESH_SEC == 30.0
