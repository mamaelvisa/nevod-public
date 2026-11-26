# -*- coding: utf-8 -*-
"""Цена слота берётся из ЯДРА, а не из модели приватной памяти.

ИНЦИДЕНТ 14.09.2026, день. Пул допустил 54 воркера, считая занятыми 116 из 119 ГБ: цена
слота 2 200 МБ взята из измеренной ПРИВАТНОЙ памяти (Pss_Anon около 1 800). Машина при этом
держала 183 ГБ из 188, слайс воркеров стоял на 168 при потолке 165, придушиваний группы
35 406 за 20 секунд, давление памяти 90%, и за десять минут не вышло НИ ОДНОГО результата
при живых воркерах на 99% процессора - они не стояли, а ползли.

ПОЧЕМУ ДВА ЧИСЛА РАЗОШЛИСЬ. Приватная память - то, что принадлежит воркеру. Ядро в cgroup
v2 пишет на группу ЕЩЁ И страницы страничного кэша, тронутые процессом первым, то есть
общую ленту. Пул вычитал общий блок из бюджета ОДИН раз, как будто лента в машине одна; в
полёте же несколько ног, и вытесненные страницы перечитываются заново и снова ложатся на
воркера. Реальная цена вышла 183/54 = 3.4 ГБ против объявленных 2.2.

ЛЕЧЕНИЕ: спросить ядро. memory.current слайса воркеров, делённое на число живых, и есть
фактическая цена слота; она не зависит ни от модели, ни от реклейма (в отличие от пика RSS,
чья зависимость от плотности загрузки измерена в тот же день: 121.7 против 115.2 байта на
тик). Берётся как ПОЛ: модель может ошибаться в меньшую сторону, ядро - нет.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool as fp                   # noqa: E402

#: числа инцидента
CHARGE_MB, ACTIVE, DECLARED = 183 * 1024.0, 54, 2200.0


def test_the_incident_cannot_repeat():
    """ГЛАВНОЕ: на числах инцидента цена обязана стать реальной, а не объявленной."""
    price = fp.kernel_price_mb(CHARGE_MB, ACTIVE, DECLARED)
    assert 3300 <= price <= 3600, price
    fits = 119 * 1024 / price
    assert 30 <= fits <= 40, fits      # 35 воркеров вместо 54


def test_kernel_price_is_a_floor_not_a_replacement():
    """Объявленная цена выше замеренной остаётся: клиент может знать про тяжёлое окно."""
    assert fp.kernel_price_mb(10 * 1024, 10, 5000.0) == 5000.0
    assert fp.kernel_price_mb(50 * 1024, 10, 1000.0) == 5120.0


def test_a_thin_sample_is_not_trusted():
    """На первых воркерах общая лента ложится на них целиком - замер завышен вдвое."""
    assert fp.kernel_price_mb(20 * 1024, 1, DECLARED) == DECLARED
    assert fp.kernel_price_mb(20 * 1024, fp.KERNEL_PRICE_MIN_ACTIVE - 1, DECLARED) == DECLARED
    assert fp.kernel_price_mb(20 * 1024, fp.KERNEL_PRICE_MIN_ACTIVE, DECLARED) > DECLARED


def test_no_measurement_no_change():
    """Не Linux или нет слайса - поведение прежнее, и это не авария."""
    assert fp.kernel_price_mb(0.0, 50, DECLARED) == DECLARED
    assert fp.kernel_price_mb(-1.0, 50, DECLARED) == DECLARED


def test_slice_charge_never_raises():
    """Спрашивать ядро можно откуда угодно: на Windows это просто ноль."""
    v = fp.slice_charge_mb()
    assert isinstance(v, float) and v >= 0.0


def test_refusal_uses_the_kernel_price():
    """Отказ обязан считать по ПОЛУ, иначе поправка не доедет до допуска."""
    pool = fp.FarmPool.__new__(fp.FarmPool)
    pool._kernel_price = 3470.0
    pool.avail_floor_mb = 6144.0
    job = fp.PooledJob.__new__(fp.PooledJob)
    job.mem_mb = 2200.0
    assert pool.job_price_mb(job) == 3470.0
    # бюджет 119 ГБ, занято 116 - по объявленной цене влезло бы, по ядру нет
    why = fp.FarmPool._refusal(pool, job, active=54, allow=104,
                               committed=116 * 1024.0, budget=119 * 1024.0,
                               avail=20 * 1024.0)
    assert why and "бюджет памяти" in why and "по ядру" in why, why


def test_the_price_does_not_break_a_healthy_pool():
    """Пока машина держит объявленную цену, ничего не меняется."""
    pool = fp.FarmPool.__new__(fp.FarmPool)
    pool._kernel_price = 2000.0
    pool.avail_floor_mb = 6144.0
    job = fp.PooledJob.__new__(fp.PooledJob)
    job.mem_mb = 2200.0
    assert pool.job_price_mb(job) == 2200.0
    assert fp.FarmPool._refusal(pool, job, active=10, allow=104,
                                committed=10 * 1024.0, budget=119 * 1024.0,
                                avail=50 * 1024.0) is None


def test_committed_is_counted_by_the_kernel_price_too():
    """ПРОМАХ ПРЕДСКАЗАНИЯ 14.09 НАШЁЛ ВТОРУЮ ПОЛОВИНУ ДЕФЕКТА.

    Сперва цена по ядру применялась только к НОВОМУ заданию, а занятое суммировалось по
    объявленной - и пул набрал те же 55 воркеров: 55 x 2 200 это 121 ГБ при бюджете 120.8,
    всё сходится по учёту и не сходится на машине, где те же 55 держали 187 ГБ."""
    pool = fp.FarmPool.__new__(fp.FarmPool)
    pool._kernel_price = 3470.0
    jobs = []
    for _ in range(55):
        j = fp.PooledJob.__new__(fp.PooledJob)
        j.mem_mb = 2200.0
        jobs.append(j)
    pool.futures = {i: j for i, j in enumerate(jobs)}
    by_model = sum(j.mem_mb for j in jobs) / 1024.0
    by_kernel = pool.committed_mb() / 1024.0
    assert 118 <= by_model <= 119, by_model          # так считал пул и допускал 55
    assert 180 <= by_kernel <= 190, by_kernel        # так держала машина
    # при бюджете 120.8 ГБ по цене ядра влезает 35, а не 55
    assert int(120.8 * 1024 / 3470.0) == 35


def test_without_a_kernel_price_committed_is_the_old_number():
    """Нет замера - поведение прежнее, и это не авария."""
    pool = fp.FarmPool.__new__(fp.FarmPool)
    pool._kernel_price = 0.0
    j = fp.PooledJob.__new__(fp.PooledJob)
    j.mem_mb = 2200.0
    pool.futures = {1: j}
    assert pool.committed_mb() == 2200.0
