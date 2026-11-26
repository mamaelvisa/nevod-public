# -*- coding: utf-8 -*-
"""Цена слота идёт за ЗАМЕРОМ, а не за догадкой драйвера.

ТРЕБОВАНИЕ ОПЕРАТОРА 12.09.2026, дословно: «мы постоянно разбиваем лоб об прожорливый
старт воркеров, поднимаем потолок на воркера, а потом сутки наблюдаем недогруз 70%».

Механизм этого недогруза был ровно один: в `_feedback` стояло `new = max(new, ns.prior_mb)`
- объявленная драйвером цена была НЕСНИЖАЕМЫМ полом. Марафон объявляет 6 000 МБ на слот,
воркер по факту держит около 1 600 приватных, и бюджет резервировал вчетверо больше
нужного: 20 воркеров вместо 75 на том же железе. Замер приходил каждым заданием, но
опустить цену не мог никогда.

Прежнее обоснование пола («лёгкие конфиги финишируют первыми и сдуют цену как раз перед
тяжёлыми») закрыто другими средствами, и здесь проверяется, что они на месте: худший пик
пространства имён помнится и не даёт цене упасть ниже него, а кап cgroup берётся из
ОБЪЯВЛЕННОЙ цены и потому остаётся щедрым - снижение цены допуска не делает кап тесным и
не убивает законно тяжёлого воркера.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool                    # noqa: E402
from python_bridge.remote import memcap                       # noqa: E402


def _ns(prior_mb):
    ns = farm_pool.Namespace.__new__(farm_pool.Namespace)
    ns.name = "study_x"
    ns.prior_mb = prior_mb
    ns.mem_mb = prior_mb
    ns.worst_seen_mb = 0.0
    ns.kills = 0
    ns.recent_peaks = []          # скользящее окно наблюдений (13.09)
    ns.rss_peaks = []             # пики RSS для предела cgroup (13.09 ночь)
    return ns


def _pool():
    p = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    p.shared_mb = 0.0
    p.log = lambda _m: None
    p.rss_hist = {}          # пики RSS по семье: от них предел cgroup (14.09)
    # ПРИВАТНАЯ ПАМЯТЬ ПО СЕМЬЕ (15.09, T-293): скользящее окно наблюдений переехало
    # из пространства имён в семью - у марафона пространство живёт одно задание, и
    # личный список всегда длиной в единицу. Поддельный пул обязан нести это поле;
    # глушить его отсутствие hasattr-ом в самом пуле нельзя - откат "поля нет, беру
    # прежний список" спрятал бы ошибку сборки.
    p.recent_by_family = {}
    return p


def test_measured_peak_lowers_the_price_below_the_declared_prior():
    """ГЛАВНОЕ: замер обязан уметь ОПУСКАТЬ цену, иначе ферма стоит недогруженной."""
    pool, ns = _pool(), _ns(6000.0)
    pool._feedback(ns, {"peak_mb": 1600.0, "tick_count": 0})
    assert ns.mem_mb < 6000.0, "объявленная цена снова стала неснижаемым полом"
    assert ns.mem_mb <= 1600.0 * 1.25, ns.mem_mb
    assert ns.mem_mb >= farm_pool.MIN_SLOT_MB


def test_a_single_light_job_does_not_blow_the_price_down_right_after_a_heavy_one():
    """КОНТРАКТ УТОЧНЁН 13.09 по требованию оператора, и вот в чём разница.

    Было: цена НИКОГДА не опускается ниже худшего пика за сессию. Это защищало от
    «лёгкое сдует цену перед тяжёлым», но ценой того, что одно тяжёлое задание резало
    память крупными кусками навсегда - на ферме бюджет 121 928 МБ был занят на 117 000
    при девяти воркерах, по 13 000 на каждого, тогда как живой замер той же работы давал
    1 597 МБ приватных.

    Стало: цена идёт за скользящим высоким квантилём. Защита сохраняется там, где она
    нужна - ОДНО лёгкое задание сразу после тяжёлого цену не обрушивает (проверяется
    здесь); отпускает её только НАКОПЛЕННАЯ статистика обычных заданий (проверяется в
    tests/test_slot_price_is_a_distribution.py)."""
    pool, ns = _pool(), _ns(2000.0)
    pool._feedback(ns, {"peak_mb": 9000.0, "tick_count": 0})     # тяжёлое прошло
    heavy = ns.mem_mb
    assert heavy > 9000.0, heavy
    pool._feedback(ns, {"peak_mb": 700.0, "tick_count": 0})      # лёгкое следом
    assert ns.mem_mb > heavy * 0.5, (heavy, ns.mem_mb)


def test_price_has_a_floor_so_admission_never_divides_by_almost_zero():
    pool, ns = _pool(), _ns(4000.0)
    pool._feedback(ns, {"peak_mb": 10.0, "tick_count": 0})
    assert ns.mem_mb >= farm_pool.MIN_SLOT_MB, ns.mem_mb
    assert 300.0 <= farm_pool.MIN_SLOT_MB <= 3000.0, "пол вне разумного"


def test_a_kill_still_escalates_at_once():
    """Недогруз лечится, но недооценка по-прежнему обязана взлетать сразу."""
    pool, ns = _pool(), _ns(3000.0)
    pool._feedback(ns, {"killed": "OOM"})
    assert ns.mem_mb == 4500.0, ns.mem_mb
    assert ns.kills == 1


def test_hard_cap_stays_generous_because_it_uses_the_declared_price(monkeypatch):
    """Снижение цены ДОПУСКА не должно делать cgroup-кап тесным.

    Кап берётся из meta клиента (объявленной цены), а не из текущей цены пространства
    имён - иначе законно тяжёлый воркер погиб бы от нашей же экономии."""
    monkeypatch.setattr(memcap, "available", lambda: True)
    got = " ".join(memcap.wrap(["python", "-m", "w"], 6000.0))
    assert "MemoryHigh=12000M" in got and "MemoryMax=18000M" in got, got
