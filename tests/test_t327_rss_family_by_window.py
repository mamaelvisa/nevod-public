# -*- coding: utf-8 -*-
"""T-327: история пиков RSS ключуется ДЛИНОЙ ОКНА, иначе мини душит длинное задание.

ИНЦИДЕНТ 16.09, КОТОРЫЙ ЭТОТ ТЕСТ ДЕРЖИТ ЗАКРЫТЫМ. Четырёхлетнее задание по AUDNZD
убито сигналом 9 ЧЕТЫРЕ РАЗА подряд - на 846, 830, 853 и 853 секунде, то есть разброс
23 секунды при объявленных слотах 13 000, 10 744, 32 000 и 10 744 МБ. Машина при этом
показывала 174 ГБ свободных, и один живой воркер.

Причина оказалась не в машине и не в объявленной цене: воркеры стояли в состоянии Dl
с wchan = mem_cgroup_handle_over_high, а у их скоупа memory.max был 2 410 МБ при
memory.high 1 607 МБ и 461 171 событии торможения. Предел пришёл из семьи пиков
study_t294_live_AUDNZD, куда ПЕРВЫМ лёг пик МЕСЯЧНОГО мини-прогона того же
исследования. Собственный мини задал потолок четырём годам.

ПОЧЕМУ ЭТО БЫЛ РЕГРЕСС, А НЕ НОВАЯ БОЛЕЗНЬ. 09.09 предел считался от ЦЕНЫ ЗАДАНИЯ, и
докстрока memcap прямо называла защищаемый случай: "тот же пул обслуживает
четырёхлетние окна с пиком 10.8 ГБ, поэтому пороги считаются от цены задания, а не
константой". 13-14.09 (коммит f9268089 "ферму душил НАШ ЖЕ предел памяти - опыт A/B
дал 2% -> 91% процессора") предел перевели на ИЗМЕРЕННЫЙ пик, и declared_mb выпал из
формулы совсем. Лечили переподписку - получили обратную крайность для окна, которого
в замерах не было. Признак тот же самый: воркер жив, а процессора у него единицы
процентов.

ЧТО ИМЕННО ЗАКРЫВАЕТСЯ. Ключ истории пиков - price_family (нога И длина окна), а не
family (нога). Для дневного марафона это не меняет НИЧЕГО: у него все окна одной ноги
одной длины, семья лишь получает суффикс "@12m", и выигрыш T-287 сохраняется в
точности. Меняется только смешанное исследование, где под одним именем считаются
окна разной длины.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import memcap                      # noqa: E402

pytestmark = pytest.mark.guard


def _ns(farm_pool, name, meta):
    ns = farm_pool.Namespace.__new__(farm_pool.Namespace)
    ns.name, ns.prior_mb, ns.mem_mb = name, 2600.0, 2600.0
    ns.worst_seen_mb, ns.kills = 0.0, 0
    ns.recent_peaks, ns.rss_peaks = [], []
    ns.meta = meta
    return ns


def _pool(farm_pool):
    pool = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    pool.shared_mb, pool.log, pool.rss_hist = 0.0, lambda _m: None, {}
    pool.recent_by_family = {}
    return pool


def test_the_incident_cannot_come_back():
    """Пик МЕСЯЧНОГО задания не попадает в семью ЧЕТЫРЁХЛЕТНЕГО того же исследования."""
    from python_bridge.remote import farm_pool
    pool = _pool(farm_pool)
    mini = _ns(farm_pool, "study_t294_live_AUDNZD_46152_a7b842",
               {"date_from": "2022-06-01", "date_to": "2022-07-01"})
    pool._feedback(mini, {"peak_mb": 1236.0, "private_mb": 900.0, "tick_count": 4_500_000})
    keys = sorted(pool.rss_hist)
    assert keys and keys[0].endswith("@1m"), keys
    # четырёхлетнее задание того же исследования НЕ ВИДИТ этой истории
    big = farm_pool.price_family("study_t294_live_AUDNZD_49928_e246e0",
                                 {"date_from": "2022-06-01", "date_to": "2026-06-01"})
    assert big.endswith("@48m"), big
    assert pool.rss_hist.get(big) is None, "мини не смеет задавать потолок четырём годам"


def test_without_history_the_declared_price_decides_and_it_is_enough():
    """Задание без истории обязано получить предел ОТ ЦЕНЫ, и она должна хватать.

    Это та самая ветка, ради которой предел заводился 09.09; после 13.09 в неё
    перестали попадать все, у кого семья была засорена чужой длиной окна.
    """
    high, mx = memcap.limits_mb(10744.0, None)
    assert high >= 10744.0, high
    assert mx > 20000.0, mx
    # НАСТОЯЩИЙ ПИК ЧЕТЫРЁХЛЕТНЕГО ОКНА, НАЗВАННЫЙ ДОКСТРОКОЙ memcap 09.09, - 10.8 ГБ.
    # Предел обязан быть ВЫШЕ него, иначе задание умрёт ровно так, как 16.09.
    assert mx > 10800.0, (high, mx)


def test_the_marathon_is_untouched_so_T287_still_holds():
    """У однородной семьи ключ меняется, а ПОВЕДЕНИЕ - нет: T-287 не отменяется."""
    from python_bridge.remote import farm_pool
    pool = _pool(farm_pool)
    meta = {"date_from": "2022-06-01", "date_to": "2023-06-01"}
    for suffix, peak in (("53024_f95ee0", 3100.0), ("6836_aa373d", 3300.0),
                         ("41155_bc0091", 3200.0)):
        pool._feedback(_ns(farm_pool, "study_t260_daily_AUDCAD_" + suffix, meta),
                       {"peak_mb": peak, "private_mb": 1800.0, "tick_count": 27_000_000})
    key = farm_pool.price_family("study_t260_daily_AUDCAD_99999_zzzzzz", meta)
    hist = pool.rss_hist.get(key)
    assert hist == [3100.0, 3300.0, 3200.0], (key, hist)
    # предел идёт за замером и остаётся ТЕСНЫМ - ровно то, что дал T-287
    high, mx = memcap.limits_mb(6000.0, hist)
    assert high < 6000.0, ("предел обязан быть НИЖЕ объявленной цены", high)
    assert high > 3300.0, ("и всё же выше наблюдённого пика", high)
    assert mx == pytest.approx(high * 1.5), mx


def test_window_is_read_from_the_job_when_the_namespace_lies():
    """Окно берётся из задания, а не из имени: многосимвольная подача не склеивается."""
    from python_bridge.remote import farm_pool
    a = farm_pool.price_family("study_mix_12345_abcdef",
                               {"date_from": "2022-06-01", "date_to": "2023-06-01"})
    b = farm_pool.price_family("study_mix_12345_abcdef",
                               {"date_from": "2022-06-01", "date_to": "2026-06-01"})
    assert a != b, (a, b)
    assert a.endswith("@12m") and b.endswith("@48m"), (a, b)
    # окна не назвали - семья остаётся общей, как было до T-293
    c = farm_pool.price_family("study_mix_12345_abcdef", {})
    assert "@" not in c, c
