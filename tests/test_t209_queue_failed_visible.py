# -*- coding: utf-8 -*-
"""Провалившийся тикет обязан быть ВИДЕН - сторожу и брифингу (T-209).

ЗАЧЕМ ОНА ЕСТЬ. 04.09 тикет 20260903_070313_7b15b1 перешёл в state=failed в
01:44 и был найден в 13:40 случайно, поиском по номеру. Двенадцать часов
сторож здоровья каждые десять минут докладывал «очередь: норма», а брифинг
показывал пустую очередь: check_queue считал бедой только приостановленный
тикет, а `manager list` по умолчанию печатает queued/running/paused, то есть
терминальные состояния не печатает вообще. Тишина прибора была прочитана как
здоровье - тот же класс, что и с монитором фермы 03.09.

ЧТО ЗДЕСЬ ЗАКРЕПЛЕНО, кроме самого факта видимости: остывание считается ПО
КЛЮЧУ, поэтому у каждого провала свой ключ - иначе первый провал глушил бы на
шесть часов все следующие, включая тот, что случится через минуту. И
самопроверка сторожа ходит по НАСТОЯЩЕЙ дороге провала, а не выдумывает
Problem: молчал сторож не голосом, а глазами.
"""
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import health_sweep as hs                                       # noqa: E402
import session_start as ss                                      # noqa: E402
from python_bridge.manager.queue_store import QueueStore        # noqa: E402

pytestmark = pytest.mark.guard


def _ticket(queue_dir, tid, state="failed", note="exit code 3",
            finished_ago_h=1.0, ttype="campaign", now=None):
    """Тикет на диске в том же виде, в каком его пишет QueueStore._write."""
    now = time.time() if now is None else now
    end = now - finished_ago_h * 3600.0
    body = {"id": tid, "type": ttype, "args": {}, "priority": 0, "state": state,
            "machines": ["local"], "preemptible": True,
            "created_at": end - 600.0, "started_at": end - 590.0,
            "finished_at": end if state in ("done", "failed") else None,
            "owner_pid": None, "note": note, "history": []}
    os.makedirs(str(queue_dir), exist_ok=True)
    with open(os.path.join(str(queue_dir), tid + ".json"), "w",
              encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    return body


# --------------------------------------------------------------- хранилище
def test_failed_recently_sees_the_failure_at_all(tmp_path):
    now = time.time()
    _ticket(tmp_path, "T_fresh", finished_ago_h=2.0, now=now)
    got = QueueStore(str(tmp_path)).failed_recently(24 * 3600.0, now=now)
    assert [t.id for t in got] == ["T_fresh"]


def test_the_window_keeps_the_old_failure_quiet(tmp_path):
    """Окно суток - не педантизм: провал недельной давности, звучащий вечно,
    перестаёт быть тревогой ровно так же, как повтор каждые десять минут."""
    now = time.time()
    _ticket(tmp_path, "T_old", finished_ago_h=30.0, now=now)
    assert QueueStore(str(tmp_path)).failed_recently(24 * 3600.0, now=now) == []


def test_only_failed_state_counts(tmp_path):
    now = time.time()
    _ticket(tmp_path, "T_done", state="done", note="", now=now)
    _ticket(tmp_path, "T_queued", state="queued", note="", now=now)
    _ticket(tmp_path, "T_bad", now=now)
    got = QueueStore(str(tmp_path)).failed_recently(24 * 3600.0, now=now)
    assert [t.id for t in got] == ["T_bad"]


def test_newest_failure_first(tmp_path):
    now = time.time()
    _ticket(tmp_path, "T_older", finished_ago_h=10.0, now=now)
    _ticket(tmp_path, "T_newer", finished_ago_h=1.0, now=now)
    got = QueueStore(str(tmp_path)).failed_recently(24 * 3600.0, now=now)
    assert [t.id for t in got] == ["T_newer", "T_older"]


# ------------------------------------------------------------------ сторож
def test_the_sweep_calls_the_failure_a_problem(tmp_path):
    now = time.time()
    _ticket(tmp_path, "T_bad", note="exit code 3", now=now)
    problems = hs.check_queue_failed(queue_dir=str(tmp_path), now=now)
    assert len(problems) == 1
    p = problems[0]
    assert "T_bad" in p.text, "в тексте обязан быть номер тикета"
    assert "exit code 3" in p.text, "в тексте обязана быть причина (код выхода)"
    assert "T_bad.log" in p.text, "в тексте обязан быть путь к логу"


def test_partial_and_crash_read_differently(tmp_path):
    """Ради этого различия задача и заведена: 3 - «дошёл до конца с дырами в
    выборке» (нужен ЧЕЛОВЕК), 1 - «упал» (перезапуск)."""
    now = time.time()
    _ticket(tmp_path, "T_partial", note="exit code 3", now=now)
    _ticket(tmp_path, "T_crash", note="exit code 1", now=now)
    texts = {p.key: p.text for p in hs.check_queue_failed(
        queue_dir=str(tmp_path), now=now)}
    partial = texts["queue_failed:T_partial"]
    crash = texts["queue_failed:T_crash"]
    assert "дыра в выборке" in partial
    assert "дыра в выборке" not in crash
    assert "упал" in crash


def test_each_failure_gets_its_own_cooldown_key(tmp_path):
    """Остывание считается по ключу. Будь ключ один, второй провал молчал бы
    шесть часов ровно потому, что первый уже прозвучал."""
    now = time.time()
    _ticket(tmp_path, "T_one", now=now)
    _ticket(tmp_path, "T_two", now=now)
    keys = {p.key for p in hs.check_queue_failed(queue_dir=str(tmp_path), now=now)}
    assert keys == {"queue_failed:T_one", "queue_failed:T_two"}


def test_healthy_queue_stays_silent(tmp_path):
    now = time.time()
    _ticket(tmp_path, "T_done", state="done", note="", now=now)
    assert hs.check_queue_failed(queue_dir=str(tmp_path), now=now) == []


def test_the_check_is_actually_wired_into_the_sweep():
    """Прибор без вызывающего равен отсутствию прибора - стоячее правило."""
    src = open(hs.__file__, encoding="utf-8").read()
    body = src.split("def main(", 1)[1]
    assert "check_queue_failed" in body, "проверка написана, но обход её не зовёт"


def test_selftest_carries_a_synthetic_failed_ticket():
    """Приёмка T-209 п.1 дословно: самопроверка несёт синтетический
    failed-тикет. Проверка, которая выдумывает Problem прямо в main, стерегла
    бы только голос - а слеп сторож был глазами."""
    found = hs.selftest_queue_failed()
    assert found, "самопроверка не породила ни одной беды"
    assert all(p.key.startswith("self_test:") for p in found), \
        "синтетика не должна делить остывание с живым тикетом"
    assert any("BLIND" not in p.key for p in found), \
        "синтетический тикет проверкой НЕ найден - сторож слеп на провалы"


def test_selftest_does_not_crash_the_sweep(monkeypatch, tmp_path):
    """--self-test падал на необъявленном blind (NameError) при любом ключе,
    оставшемся в logs/health_state.json от прошлого обхода."""
    monkeypatch.setattr(hs, "log", lambda *a, **k: None)
    monkeypatch.setattr(hs, "speak", lambda *a, **k: None)
    monkeypatch.setattr(hs, "STATE", str(tmp_path / "state.json"))
    hs.save_state({"старый_ключ": {"last_voice": 0, "since": 0}})
    assert hs.main(["--self-test", "--no-voice"]) == 1


# ----------------------------------------------------------------- брифинг
def test_the_briefing_prints_the_failure(tmp_path, capsys):
    now = time.time()
    _ticket(tmp_path, "T_bad", note="exit code 3", now=now)
    ss._failed_tickets_last_day(queue_dir=str(tmp_path))
    out = capsys.readouterr().out
    assert "T_bad" in out
    assert "exit code 3" in out
    assert "дыра в выборке" in out, "код выхода обязан быть расшифрован"


def test_the_briefing_says_nothing_on_a_clean_queue(tmp_path, capsys):
    _ticket(tmp_path, "T_done", state="done", note="")
    ss._failed_tickets_last_day(queue_dir=str(tmp_path))
    assert capsys.readouterr().out == ""


def test_the_briefing_actually_calls_it():
    src = open(ss.__file__, encoding="utf-8").read()
    body = src.split("def section_queue(", 1)[1].split("\ndef ", 1)[0]
    assert "_failed_tickets_last_day" in body, \
        "раздел ОЧЕРЕДЬ не зовёт печать провалов"
