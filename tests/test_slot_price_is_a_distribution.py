# -*- coding: utf-8 -*-
"""Память воркера - величина непостоянная, и цена слота идёт за распределением.

ТРЕБОВАНИЕ ОПЕРАТОРА 13.09.2026, дословно: «заложи в код, что размер памяти воркера
величина непостоянная, чтобы опять не нарезать память крупными кусками, которые будут
стоять незаполненными».

ЧТО БЫЛО. update_mem_estimate считала цену как `max(худший пик за сессию, этот пик) x
запас`. Худший пик становился ВЕЧНЫМ полом: одно тяжёлое задание - и каждый следующий
воркер оплачивался по нему. На ферме это выглядело так: бюджет 121 928 МБ, занято
117 000 при ДЕВЯТИ живых воркерах, то есть по 13 000 на каждого, при том что живой замер
той же работы давал 1 597 МБ приватных (пик RSS 6 431, разница - общие страницы, которые
с новым воркером не дорожают).

ЧТО СТАЛО. При переданном скользящем окне наблюдений цена считается высоким квантилем
последних N: тяжёлое задание поднимает её, пока свежо, и отпускает по мере накопления
обычных. Событийные защиты не тронуты - кил взлетает сразу, нижний предел и кап cgroup
на месте: беглец ловится СОБЫТИЕМ, а не средним.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote.batch_runner import update_mem_estimate    # noqa: E402
from python_bridge.remote import farm_pool                           # noqa: E402


def _ns(prior=13000.0):
    ns = farm_pool.Namespace.__new__(farm_pool.Namespace)
    ns.name, ns.prior_mb, ns.mem_mb = "study_x", prior, prior
    ns.worst_seen_mb, ns.kills, ns.recent_peaks = 0.0, 0, []
    ns.rss_peaks = []          # пики RSS для предела cgroup (13.09 ночь)
    return ns


def _pool():
    p = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    p.shared_mb, p.log, p.rss_hist = 0.0, lambda _m: None, {}
    # ПРИВАТНАЯ ПАМЯТЬ ПО СЕМЬЕ (15.09, T-293): скользящее окно наблюдений переехало
    # из пространства имён в семью - у марафона пространство живёт одно задание, и
    # личный список всегда длиной в единицу. Поддельный пул обязан нести это поле;
    # глушить его отсутствие hasattr-ом в самом пуле нельзя - откат "поля нет, беру
    # прежний список" спрятал бы ошибку сборки.
    p.recent_by_family = {}
    return p


def test_one_heavy_job_no_longer_pins_the_price_forever():
    """ГЛАВНОЕ ТРЕБОВАНИЕ: крупный кусок не остаётся нарезанным навсегда."""
    recent = []
    after_heavy = update_mem_estimate(2000.0, 9000.0, recent=recent)[0]
    assert after_heavy > 9000.0, after_heavy
    for _ in range(20):
        price = update_mem_estimate(2000.0, 1600.0, recent=recent)[0]
    assert price < after_heavy / 3.0, (after_heavy, price)
    assert price >= 1600.0, "цена не должна падать ниже наблюдаемого типового пика"


def test_heavy_job_still_protects_while_it_is_recent():
    """Отпускать - не значит забывать сразу: свежий тяжёлый пик держит цену."""
    recent = []
    update_mem_estimate(2000.0, 9000.0, recent=recent)
    price = update_mem_estimate(2000.0, 1600.0, recent=recent)[0]
    assert price > 5000.0, price


def test_old_callers_keep_the_old_behaviour():
    """Без скользящего окна поведение прежнее - чужой вызывающий ничего не заметил."""
    assert update_mem_estimate(2000.0, 9000.0)[0] == 9000.0 * 1.15
    assert update_mem_estimate(2000.0, 1600.0, worst_seen_mb=9000.0)[0] == 9000.0 * 1.15


def test_pool_price_follows_the_window_and_opens_slots():
    """Сквозь пул: после тяжёлого - защита, после обычных - плотность."""
    pool, ns = _pool(), _ns()
    pool._feedback(ns, {"peak_mb": 9000.0, "tick_count": 55_000_000})
    heavy = ns.mem_mb
    assert heavy > 5000.0, heavy
    for _ in range(20):
        pool._feedback(ns, {"peak_mb": 2900.0, "tick_count": 55_000_000})
    assert ns.mem_mb < heavy / 3.0, (heavy, ns.mem_mb)
    slots_before, slots_after = 120 * 1024 / heavy, 120 * 1024 / ns.mem_mb
    assert slots_after > slots_before * 3, (slots_before, slots_after)


def test_a_kill_still_escalates_at_once():
    """Событийная защита не заменяется средним: кил взлетает сразу."""
    pool, ns = _pool(), _ns(3000.0)
    pool._feedback(ns, {"killed": "OOM"})
    assert ns.mem_mb == 4500.0, ns.mem_mb
    assert ns.kills == 1


def test_price_never_sinks_below_the_floor():
    pool, ns = _pool(), _ns(4000.0)
    for _ in range(30):
        pool._feedback(ns, {"peak_mb": 10.0, "tick_count": 1000})
    assert ns.mem_mb >= farm_pool.MIN_SLOT_MB, ns.mem_mb


def test_pool_prefers_the_measured_private_over_the_computed_one():
    """Измеренная приватная память бьёт вычитание оценки общего блока (T-281).

    Вычитание врало предсказуемо: оценка общего блока покрывает основную ленту, а воркер
    держит ещё конверсионную пару, бары и производные слои. Число промаха видели живьём -
    пул резервировал 116.8 ГБ там, где машина занимала 36, и ферма стояла при 12%
    процессора."""
    pool, ns = _pool(), _ns(13000.0)
    # пик RSS большой, но приватной памяти измерено мало - верить надо замеру
    pool._feedback(ns, {"peak_mb": 6400.0, "private_mb": 1600.0,
                        "tick_count": 55_000_000})
    assert ns.mem_mb < 2400.0, ns.mem_mb
    # без замера остаётся прежний путь через вычитание
    pool2, ns2 = _pool(), _ns(13000.0)
    pool2._feedback(ns2, {"peak_mb": 6400.0, "tick_count": 55_000_000})
    assert ns2.mem_mb > 4000.0, ns2.mem_mb


def test_zero_private_means_not_measured_not_free():
    """Ноль - это "не смог измерить", а не "воркер бесплатен"."""
    pool, ns = _pool(), _ns(13000.0)
    pool._feedback(ns, {"peak_mb": 6400.0, "private_mb": 0.0,
                        "tick_count": 55_000_000})
    assert ns.mem_mb > 4000.0, ns.mem_mb
