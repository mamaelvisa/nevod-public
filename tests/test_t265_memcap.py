# -*- coding: utf-8 -*-
"""Предел памяти на воркера: переподписка безопасна, когда падает ОДИН.

09.09.2026, вопрос оператора «опять половина памяти в работе». Резерв по пику держал
машину полупустой; пускать по среднему можно только тогда, когда перерасход бьёт по
одному заданию, а не по всей ферме.

Первая редакция создавала группу руками и переносила туда pid - группы появились, а
процессы в них нет: перенос требует прав на общего предка. Поэтому здесь проверяется
обёртка systemd-run, которая запускает процесс СРАЗУ внутри делегированного поддерева.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import memcap                        # noqa: E402

CMD = ["python3", "-m", "python_bridge.remote.remote_worker", "cfg.json", "EURUSD"]


def test_limits_scale_with_the_declared_price(monkeypatch):
    monkeypatch.setattr(memcap, "available", lambda: True)
    got = " ".join(memcap.wrap(CMD, 4200, "job1"))
    assert "MemoryHigh=8400M" in got and "MemoryMax=12600M" in got, got
    big = " ".join(memcap.wrap(CMD, 10200, "job2"))
    assert "MemoryMax=30600M" in big, "четырёхлетнее окно обязано получить свой предел"


def test_workers_share_one_slice_with_a_group_ceiling(monkeypatch):
    """ГРУППОВОЙ потолок - вторая половина защиты, и без неё первая не спасает.

    09.09: сорок нормальных воркеров вышли на пик разом, машина ушла в своп на 3 ГБ и
    задушила sshd. Предел на воркера тогда не сработал ни разу - он и не должен был."""
    monkeypatch.setattr(memcap, "available", lambda: True)
    assert "--slice=%s" % memcap.SLICE in memcap.wrap(CMD, 4200)


def test_swap_is_forbidden_for_this_work(monkeypatch):
    """Съехавший воркер не должен тянуть в своп остальных - это и был весь страх."""
    monkeypatch.setattr(memcap, "available", lambda: True)
    assert "--property=MemorySwapMax=0" in memcap.wrap(CMD, 4200)


def test_command_is_preserved_and_prefixed(monkeypatch):
    monkeypatch.setattr(memcap, "available", lambda: True)
    got = memcap.wrap(CMD, 4200)
    assert got[0] == "systemd-run" and got[-len(CMD):] == CMD


def test_no_systemd_run_returns_the_command_unchanged(monkeypatch):
    """Машина без systemd-run (или Windows) обязана работать как раньше."""
    monkeypatch.setattr(memcap, "available", lambda: False)
    assert memcap.wrap(CMD, 4200) == CMD


def test_zero_price_asks_for_no_group(monkeypatch):
    """Цена не объявлена - предел не выдумываем."""
    monkeypatch.setattr(memcap, "available", lambda: True)
    assert memcap.wrap(CMD, 0) == CMD


def test_availability_needs_both_the_tool_and_the_session(monkeypatch):
    monkeypatch.setattr(memcap.shutil, "which", lambda name: "/usr/bin/systemd-run")
    monkeypatch.setattr(memcap.os, "name", "posix")
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    assert memcap.available() is False, "без пользовательской сессии scope не создать"
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    assert memcap.available() is True
    monkeypatch.setattr(memcap.shutil, "which", lambda name: None)
    assert memcap.available() is False
