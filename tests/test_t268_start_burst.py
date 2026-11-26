# -*- coding: utf-8 -*-
"""Рождения воркеров разводятся во времени: пик живёт секунды, а платили за него часами.

НАБЛЮДЕНИЕ ОПЕРАТОРА 10.09.2026: «переполнение мы ловим только на старте, когда все
воркеры спешат начать; в остальное время занято 30-90 ГБ». Замер на живой ферме
подтвердил и дал число: зрелый воркер держит 1.6 ГБ, а в первые 2-8 секунд жизни - от
2.4 до 4.9 ГБ. В эти секунды сосуществуют кадр pandas и массивы numpy.

Отсюда правило: опасен не воркер, а ОДНОВРЕМЕННОСТЬ рождений. Пятнадцать зрелых стоят
24 ГБ, пятнадцать новорождённых - под семьдесят.

Проверяются обе стороны: пачка новорождённых закрывает допуск, а как только они
взрослеют - допуск открывается снова. Иначе предохранитель превратился бы в стоп-кран.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool                     # noqa: E402


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _pool(clock):
    p = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    p.clock = clock
    p.futures = {}
    p.started_at = {}
    return p


def test_newborns_are_counted_only_while_young():
    clock = _Clock()
    p = _pool(clock)
    for i in range(3):
        p.futures["f%d" % i] = object()
        p.started_at["f%d" % i] = clock.t
    assert p.newborns() == 3
    clock.t += farm_pool.START_BURST_SEC + 1
    assert p.newborns() == 0, "через порог воркеры перестают быть новорождёнными"


def test_finished_jobs_stop_counting():
    """Задание кончилось - его пик тоже: считать его в пачке значит душить ферму зря."""
    clock = _Clock()
    p = _pool(clock)
    p.futures["a"] = object()
    p.started_at["a"] = clock.t
    p.started_at["ушедший"] = clock.t          # запись есть, а среди живых его нет
    assert p.newborns() == 1


def test_threshold_is_a_real_limit_not_a_formality():
    assert 0 < farm_pool.START_BURST_MAX < 10, "порог вне разумного"
    assert 5.0 <= farm_pool.START_BURST_SEC <= 60.0, "окно рождения вне разумного"
    # запас: пачка новорождённых стоит примерно START_BURST_MAX x (пик минус норма)
    spike_gb = 4.9 - 1.6
    assert farm_pool.START_BURST_MAX * spike_gb < 20.0, \
        "разрешённая пачка обязана стоить меньше двадцати гигабайт всплеска"
