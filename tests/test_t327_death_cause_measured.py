# -*- coding: utf-8 -*-
"""T-327 п.2: причина смерти воркера берётся ЗАМЕРОМ, а не догадкой.

ИНЦИДЕНТ, КОТОРЫЙ ЭТОТ ТЕСТ ДЕРЖИТ ЗАКРЫТЫМ. 16.09 четырёхлетнее задание по AUDNZD было
убито сигналом 9 четыре раза подряд, и пул на каждую смерть писал "OOM killer suspected"
и ПОДНИМАЛ цену слота. Догадка оказалась ложной: OOM-killer не срабатывал ни разу -
воркеров душил собственный memory.high их скоупа (461 171 событие торможения при
memory.max 2 410 МБ), а предел пришёл из засорённой семьи пиков. Лечили не ту болезнь, и
подъём цены делал теснее ровно там, где было тесно.

ПОЧЕМУ СЧЁТЧИКИ БЕРУТСЯ У СЛАЙСА, А НЕ У СКОУПА. Проверено на живой ферме 16.09: скоуп
воркера называется run-<хэш>.scope, а не по имени задания, и systemd убирает его, как
только вышел последний процесс - к моменту разбора смерти читать там нечего. Слайс
nevod-workers.slice стоит всё время, поэтому берётся РАЗНИЦА его счётчиков до и после.

ЧТО ИМЕННО ЗАПРЕЩЕНО ВЕРНУТЬ: формулировку, которая называет причину, не сверившись со
счётчиками. Отсутствие замера обязано звучать как отсутствие замера.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote.batch_runner import (                # noqa: E402
    classify_worker_death, events_delta, slice_events)

pytestmark = pytest.mark.guard


def test_the_incident_wording_cannot_come_back():
    """Счётчики не двинулись - значит память НИ ПРИ ЧЁМ, и цену поднимать нельзя."""
    msg = classify_worker_death(-9, "", {"oom_kill": 0, "max": 0, "high": 461171})
    assert msg and "OUTSIDE the memory limit" in msg, msg
    assert "do NOT raise the slot price" in msg, msg
    assert "suspected" not in msg.lower(), "догадка вернулась в текст: " + msg


def test_oom_is_named_only_when_the_counter_says_so():
    a = classify_worker_death(-9, "", {"oom_kill": 1, "max": 3, "high": 17})
    assert "OOM inside the cgroup" in a and "oom_kill +1" in a, a
    b = classify_worker_death(-9, "", {"oom_kill": 0, "max": 2, "high": 40})
    assert "hit memory.max (+2)" in b and "no oom_kill" in b, b


def test_absence_of_measurement_sounds_like_absence():
    """Без счётчиков причина НЕ НАЗЫВАЕТСЯ - это и есть исправленная ошибка."""
    msg = classify_worker_death(-9, "")
    assert "cause NOT established" in msg, msg
    assert "OOM" not in msg, msg


def test_ordinary_failures_are_still_not_kills():
    assert classify_worker_death(1, "ValueError: nope") is None
    assert classify_worker_death(0, "") is None
    assert classify_worker_death(1, "MemoryError: boom") == "MemoryError in worker"


def test_exit_137_counts_as_a_kill():
    """128+SIGKILL через оболочку - тот же кил, и он тоже требует счётчиков."""
    msg = classify_worker_death(137, "", {"oom_kill": 0, "max": 0, "high": 0})
    assert msg and "signal 9" in msg, msg


def test_delta_refuses_to_invent_zeros():
    """Нет одного из замеров - пустая разница, а НЕ нули: нули соврали бы 'память ни
    при чём' там, где просто не померили."""
    assert events_delta(None, {"high": 5}) == {}
    assert events_delta({"high": 5}, None) == {}
    assert events_delta({"high": 10, "max": 1}, {"high": 15, "max": 1}) == {
        "high": 5, "max": 0}


def test_slice_events_is_silent_where_there_is_no_cgroup():
    """На Windows и на машине без cgroup - None, а не исключение и не выдумка."""
    if os.name == "nt":
        assert slice_events() is None
    else:
        v = slice_events()
        assert v is None or isinstance(v, dict)
