# -*- coding: utf-8 -*-
"""Предел cgroup считается от ИЗМЕРЕННОГО пика RSS, а не от цены допуска.

ИНЦИДЕНТ 13.09.2026, ночь. Весь день ферма выглядела недогруженной, и объяснений
перебрано много: диск, соединения, размер слота, сироты. Настоящая причина оказалась в
нашем же предохранителе. Кап заводился 09.09 от ОБЪЯВЛЕННОЙ цены задания и был щедрым,
потому что цена тогда означала средний расход, почти целиком приватный. После T-281
лента стала общей и файловой, и цена допуска стала считать ТОЛЬКО приватные страницы
(Pss_Anon, p90 3 735 МБ). Ядро же в cgroup v2 записывает на группу и страницы
страничного кэша, которые процесс тронул первым, то есть общую ленту тоже: пик RSS того
же задания 6 143 МБ по 43 карточкам, а memory.high выходил 2 x 2 600 = 5 200.

ЧТО БЫЛО ВИДНО НА МАШИНЕ: memory.current 5 419 при high 5 200, memory.events high
1 004 762 у одного воркера и 1 318 457 у второго, wchan __mem_cgroup_handle_over_high,
состояние D, процессор 2% при нулевом ожидании диска. Воркер не падал и не писал ни
строчки. ОПЫТ A/B с одной переменной: двум живым воркерам одного задания подняли предел
ОДНОМУ - процессор 2% -> 91%, у контрольного 1%. Предсказание записано до опыта.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import memcap                        # noqa: E402

CMD = ["python3", "-m", "python_bridge.remote.remote_worker", "cfg.json", "AUDNZD"]
#: числа инцидента: цена допуска и настоящий пик RSS того же 24-месячного задания
DECLARED, REAL_PEAK = 2600.0, 6143.0


def test_the_incident_cannot_come_back():
    """ГЛАВНОЕ: мягкий предел обязан быть выше настоящего RSS, иначе воркер ползёт."""
    high, hard = memcap.limits_mb(DECLARED, [REAL_PEAK])
    assert high > REAL_PEAK, (high, REAL_PEAK)
    assert hard > high
    # старая формула дала бы ровно тот предел, на котором ядро душило
    assert DECLARED * memcap.HIGH_FACTOR < REAL_PEAK


def test_the_first_worker_of_a_namespace_is_not_throttled():
    """Пика ещё нет - работает пол; 24-месячное окно держит 6.1-6.7 ГБ."""
    high, _ = memcap.limits_mb(DECLARED, [])
    assert high >= 8000.0, high
    assert high > 6663.0, "max пика 24-месячных окон по замеру - предел обязан быть выше"


def test_cap_follows_the_measured_peak_not_the_admission_price():
    """Четырёхлетнее окно (пик 10.8 ГБ) получает свой предел при той же цене допуска."""
    small, _ = memcap.limits_mb(DECLARED, [3000.0] * 10)
    big, big_max = memcap.limits_mb(DECLARED, [10800.0] * 10)
    assert big > small, (small, big)
    assert big > 10800.0 and big_max > big


def test_a_single_heavy_peak_does_not_own_the_cap_forever():
    """p90, а не максимум: одно тяжёлое задание не задирает предел навсегда."""
    peaks = [3000.0] * 19 + [20000.0]
    high, _ = memcap.limits_mb(DECLARED, peaks)
    assert high < 20000.0, high
    # и не ниже самого типового пика: предел обязан покрывать обычную работу
    assert high > 3000.0, high


def test_declared_price_still_works_when_nothing_is_measured():
    """Дорогая нога с большой объявленной ценой не теряет предел."""
    high, hard = memcap.limits_mb(12000.0, [])
    assert high == 12000.0 * memcap.HIGH_FACTOR, high
    assert hard == high * memcap.MAX_OVER_HIGH


def test_wrap_takes_ready_limits(monkeypatch):
    monkeypatch.setattr(memcap, "available", lambda: True)
    got = " ".join(memcap.wrap(CMD, None, "job1", high_mb=8000.0, max_mb=12000.0))
    assert "MemoryHigh=8000M" in got and "MemoryMax=12000M" in got, got
    assert "--property=MemorySwapMax=0" in got and "--slice=%s" % memcap.SLICE in got


def test_old_callers_are_untouched(monkeypatch):
    """Прежний вызов с одной ценой обязан дать прежние пределы (T-265 приколочен)."""
    monkeypatch.setattr(memcap, "available", lambda: True)
    got = " ".join(memcap.wrap(CMD, 4200))
    assert "MemoryHigh=8400M" in got and "MemoryMax=12600M" in got, got


def test_no_limits_no_wrap(monkeypatch):
    monkeypatch.setattr(memcap, "available", lambda: True)
    assert memcap.wrap(CMD, None) == CMD
    assert memcap.wrap(CMD, 0) == CMD


def test_pool_feeds_the_cap_from_its_own_rss_history():
    """Пул обязан ЗАПОМИНАТЬ пики RSS отдельно от приватных и кормить ими предел."""
    from python_bridge.remote import farm_pool
    ns = farm_pool.Namespace.__new__(farm_pool.Namespace)
    ns.name, ns.prior_mb, ns.mem_mb = "study_x", 2600.0, 2600.0
    ns.worst_seen_mb, ns.kills = 0.0, 0
    ns.recent_peaks, ns.rss_peaks = [], []
    pool = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    pool.shared_mb, pool.log, pool.rss_hist = 0.0, lambda _m: None, {}
    # ПРИВАТНАЯ ПАМЯТЬ ПО СЕМЬЕ (15.09, T-293): скользящее окно наблюдений переехало
    # из пространства имён в семью - у марафона пространство живёт одно задание, и
    # личный список всегда длиной в единицу. Поддельный пул обязан нести это поле;
    # глушить его отсутствие hasattr-ом в самом пуле нельзя - откат "поля нет, беру
    # прежний список" спрятал бы ошибку сборки.
    pool.recent_by_family = {}
    pool._feedback(ns, {"peak_mb": 6143.0, "private_mb": 3540.0, "tick_count": 55_000_000})
    assert ns.rss_peaks == [6143.0], ns.rss_peaks
    assert ns.mem_mb < 4500.0, "цена допуска по-прежнему идёт за приватной памятью"
    high, _ = memcap.limits_mb(ns.mem_mb, ns.rss_peaks)
    assert high > 6143.0, (high, ns.mem_mb)


def test_rss_history_is_a_window_not_a_ledger():
    from python_bridge.remote import farm_pool
    ns = farm_pool.Namespace.__new__(farm_pool.Namespace)
    ns.name, ns.prior_mb, ns.mem_mb = "study_x", 2600.0, 2600.0
    ns.worst_seen_mb, ns.kills = 0.0, 0
    ns.recent_peaks, ns.rss_peaks = [], []
    pool = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    pool.shared_mb, pool.log, pool.rss_hist = 0.0, lambda _m: None, {}
    pool.recent_by_family = {}   # окно замеров по семье, T-293
    for _ in range(40):
        pool._feedback(ns, {"peak_mb": 6000.0, "private_mb": 3500.0, "tick_count": 55_000_000})
    assert len(ns.rss_peaks) <= 20, len(ns.rss_peaks)


# ---- 14.09: замер ГЛАВНЕЕ пола, иначе фиксированный кусок вернулся в новом месте ----
# Замечание оператора: «целый день бились за плотную загрузку памяти ради возможности
# запустить больше одновременно, и пришли к тому, с чего начали». Проверка показала, что
# оно точнее, чем выглядело: у марафона каждое окно - отдельное пространство имён с ОДНИМ
# заданием, поэтому его личная история пиков пуста ровно тогда, когда предел назначается,
# и предел падал на пол 10 ГБ при ЛЮБОМ окне. Измерительная ветка была мёртвым кодом.


def test_measurement_beats_the_floor_and_goes_down_too():
    """ГЛАВНОЕ: на лёгком окне предел обязан СЖАТЬСЯ, а не остаться полом."""
    light, light_max = memcap.limits_mb(DECLARED, [3200.0] * 10)
    assert light < memcap.HIGH_FLOOR_MB, (light, memcap.HIGH_FLOOR_MB)
    assert light > 3200.0, light
    assert light_max > light
    # тяжёлое окно по-прежнему получает своё
    heavy, _ = memcap.limits_mb(DECLARED, [7548.0] * 10)
    assert heavy > 7548.0 and heavy > light


def test_the_floor_is_the_price_of_not_knowing_only():
    assert memcap.limits_mb(DECLARED, [])[0] == memcap.HIGH_FLOOR_MB
    assert memcap.limits_mb(DECLARED, [0, None])[0] == memcap.HIGH_FLOOR_MB


def test_a_tiny_measurement_still_leaves_air():
    """Замер в 200 МБ не должен дать предел 260: воркеру нужен воздух на отчёт."""
    high, _ = memcap.limits_mb(0, [200.0])
    assert high >= memcap.MIN_HIGH_MB, high


def test_family_survives_the_window_and_the_dispatcher():
    """Семья - это study и символ; pid подачи и хэш окна в неё не входят."""
    from python_bridge.remote import farm_pool as fp
    assert fp.family("study_t260_daily_AUDCAD_53024_f95ee0") == "study_t260_daily_AUDCAD"
    assert fp.family("study_t260_daily_AUDNZD_6836_aa373d") == "study_t260_daily_AUDNZD"
    # разные ноги - разные семьи: ленты разной длины, предел у них разный
    assert fp.family("study_t260_daily_AUDCAD_1_a") != fp.family("study_t260_daily_AUDNZD_1_a")
    assert fp.family("noname") == "noname"


def test_the_cap_of_a_new_window_uses_the_family_history():
    """Тот самый мёртвый код: окно живёт одно задание, память обязана быть у ПУЛА."""
    from python_bridge.remote import farm_pool as fp
    pool = fp.FarmPool.__new__(fp.FarmPool)
    pool.shared_mb, pool.log, pool.rss_hist = 0.0, lambda _m: None, {}
    pool.recent_by_family = {}   # окно замеров по семье, T-293
    first = fp.Namespace.__new__(fp.Namespace)
    first.name, first.prior_mb, first.mem_mb = "study_t260_daily_AUDCAD_1_aaa", 4500.0, 4500.0
    first.worst_seen_mb, first.kills, first.recent_peaks, first.rss_peaks = 0.0, 0, [], []
    pool._feedback(first, {"peak_mb": 6143.0, "private_mb": 3540.0, "tick_count": 55_000_000})
    assert pool.rss_hist["study_t260_daily_AUDCAD"] == [6143.0], pool.rss_hist
    # НОВОЕ окно той же ноги: своей истории нет, но семья помнит
    nxt = fp.Namespace.__new__(fp.Namespace)
    nxt.name, nxt.prior_mb, nxt.mem_mb = "study_t260_daily_AUDCAD_1_bbb", 4500.0, 4500.0
    nxt.worst_seen_mb, nxt.kills, nxt.recent_peaks, nxt.rss_peaks = 0.0, 0, [], []
    peaks = pool.rss_hist.get(fp.family(nxt.name)) or nxt.rss_peaks
    high, _ = memcap.limits_mb(nxt.mem_mb, peaks)
    assert 6143.0 < high < memcap.HIGH_FLOOR_MB, high


def test_family_history_is_a_window_not_a_ledger():
    from python_bridge.remote import farm_pool as fp
    pool = fp.FarmPool.__new__(fp.FarmPool)
    pool.shared_mb, pool.log, pool.rss_hist = 0.0, lambda _m: None, {}
    pool.recent_by_family = {}   # окно замеров по семье, T-293
    ns = fp.Namespace.__new__(fp.Namespace)
    ns.name, ns.prior_mb, ns.mem_mb = "study_x_AUDCAD_1_a", 4500.0, 4500.0
    ns.worst_seen_mb, ns.kills, ns.recent_peaks, ns.rss_peaks = 0.0, 0, [], []
    for _ in range(80):
        pool._feedback(ns, {"peak_mb": 6000.0, "private_mb": 3500.0, "tick_count": 55_000_000})
    assert len(pool.rss_hist["study_x_AUDCAD"]) <= 40
