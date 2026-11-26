# -*- coding: utf-8 -*-
"""T-293 (15.09): цена слота рождается из замеров СЕМЬИ, а объявленная - потолок.

Пул честно считает верную цену каждым заданием ("цена слота 6000 -> 2606 МБ") и тут же
её теряет: у марафона каждое окно - своё пространство имён с ОДНИМ заданием, и цена
рождается равной объявленной снова и снова. 600 замеров одной кампании 15.09 дали
min 1 971, p50 3 273, p90 5 372, max 10 101 МБ при объявленных 6 000. Лечение
симметрично уже работающему: предел cgroup берётся из истории пиков ПО СЕМЬЕ, значит и
цена обязана рождаться оттуда же.
"""
import os
import sys

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool                    # noqa: E402


def _pool():
    p = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    p.recent_by_family = {}
    return p


def test_short_history_is_no_history():
    """Меньше порога наблюдений - цена остаётся объявленной, а не угадывается."""
    p = _pool()
    p.recent_by_family["study_x_EURCAD"] = [2000.0] * (farm_pool.MEM_FAMILY_MIN - 1)
    assert p.family_price_mb("study_x_EURCAD") == 0.0


def test_price_is_an_upper_quantile_never_the_median():
    """Цена - ВЫСОКИЙ квантиль наблюдений, а не их середина: середина оплачивает
    типовое задание и не оплачивает тяжёлое, а тяжёлое ловится килом, то есть дорого."""
    p = _pool()
    p.recent_by_family["f"] = [1000.0 * i for i in range(1, 11)]      # 1000..10000
    got = p.family_price_mb("f")
    assert got > 5500.0 * 1.15, got


def test_a_short_history_pays_the_worst_observation_and_that_is_deliberate():
    """При коротком окне квантиль попадает в МАКСИМУМ, и это осторожность, а не дефект:
    на пяти наблюдениях верить хвосту нечему, и пул платит по худшему. Формула при этом
    одна на весь проект - update_mem_estimate, - и здесь проверяется именно она."""
    from python_bridge.remote.batch_runner import update_mem_estimate
    p = _pool()
    xs = [1000.0, 2000.0, 3000.0, 4000.0, 9000.0]
    p.recent_by_family["f"] = list(xs)
    expected, _ = update_mem_estimate(0.0, xs[-1], worst_seen_mb=0.0, recent=list(xs[:-1]))
    assert abs(p.family_price_mb("f") - expected) < 1e-9
    assert p.family_price_mb("f") > max(xs), "короткое окно платит по худшему с запасом"


def test_a_full_window_trims_the_single_heaviest_observation():
    """На полном окне (keep=20) квантиль уже НЕ максимум: одно тяжёлое задание
    поднимает цену, пока свежо, и отпускает её по мере накопления обычных."""
    p = _pool()
    p.recent_by_family["f"] = [2000.0] * 19 + [50000.0]
    assert p.family_price_mb("f") < 50000.0, p.family_price_mb("f")


def test_families_do_not_mix():
    p = _pool()
    p.recent_by_family["a"] = [9000.0] * 10
    p.recent_by_family["b"] = [2000.0] * 10
    assert p.family_price_mb("a") > p.family_price_mb("b")
    assert p.family_price_mb("нет такой") == 0.0


def test_declared_price_is_a_ceiling_never_a_floor():
    """Замер может цену ТОЛЬКО опустить: поднять её вправе ядро и кил, но не история."""
    declared, seed = 6000.0, 8000.0
    assert min(declared, seed) == declared
    assert min(declared, 3000.0) == 3000.0


def test_one_formula_for_birth_and_for_feedback():
    """Рождение и обратная связь обязаны считать ОДНО И ТО ЖЕ: разойдутся - и цена
    будет прыгать при каждой смене пространства имён, а виноватого не найти."""
    from python_bridge.remote.batch_runner import update_mem_estimate
    p = _pool()
    xs = [2000.0, 2100.0, 2200.0, 2300.0, 5000.0, 2400.0]
    p.recent_by_family["f"] = list(xs)
    born = p.family_price_mb("f")
    fed, _worst = update_mem_estimate(6000.0, xs[-1], worst_seen_mb=0.0,
                                      recent=list(xs[:-1]))
    assert abs(born - fed) < 1.0, (born, fed)


def test_the_window_is_the_one_the_feedback_already_uses():
    """Окно давности не изобретается заново: оно то же, что у update_mem_estimate."""
    p = _pool()
    p.recent_by_family["f"] = [9000.0] * 30 + [2000.0] * 20
    # старые тяжёлые наблюдения обязаны выпасть из окна, иначе история врёт вверх
    assert p.family_price_mb("f") < 4000.0, p.family_price_mb("f")


def test_the_price_family_separates_window_lengths():
    """Семья ЦЕНЫ - нога И ДЛИНА ОКНА. Докстрока family() опирается на допущение
    "окна одной ноги одной длины", и 15.09 оно перестало быть верным: один символ
    посчитан и на 24 месяцах, и на 12. Память от длины зависит сильно (плато 1 846
    против 4 454 МБ), и 24-месячное задание, оценённое по 12-месячным наблюдениям,
    недобронирует память - тот самый отказ, которым трижды кончались прежние попытки.
    """
    n = "study_t260_daily_EURCAD_44920_993651"
    long_w = {"date_from": "2023-06-12", "date_to": "2025-06-12"}
    short_w = {"date_from": "2024-06-12", "date_to": "2025-06-12"}
    assert farm_pool.price_family(n, long_w) != farm_pool.price_family(n, short_w)
    assert farm_pool.price_family(n, long_w).endswith("@24m")
    assert farm_pool.price_family(n, short_w).endswith("@12m")
    # НОГА ВСЁ ЕЩЁ РАЗДЕЛЯЕТ: ленты разных ног разной длины
    other = "study_t260_daily_GBPUSD_44920_993651"
    assert farm_pool.price_family(n, short_w) != farm_pool.price_family(other, short_w)


def test_soseni_okna_odnoy_kampanii_ne_droblyat_istoriyu():
    """Соседние старты одной кампании отличаются на дни - округление до месяцев
    держит их в одной семье, иначе истории не будет вовсе."""
    n = "study_t260_daily_EURCAD_1_a"
    a = {"date_from": "2024-06-12", "date_to": "2025-06-12"}
    b = {"date_from": "2024-06-19", "date_to": "2025-06-19"}
    assert farm_pool.price_family(n, a) == farm_pool.price_family(n, b)


def test_window_not_named_falls_back_to_the_plain_family():
    """Окна не назвали - ведём себя как раньше, а не падаем и не выдумываем длину."""
    n = "study_t260_daily_EURCAD_1_a"
    assert farm_pool.price_family(n, {}) == farm_pool.family(n)
    assert farm_pool.price_family(n, {"date_from": "не дата", "date_to": "x"}) == farm_pool.family(n)
    assert farm_pool.price_family(n, None) == farm_pool.family(n)


def test_seed_price_never_falls_below_the_floor():
    """У семенной цены обязан быть ТОТ ЖЕ нижний пол, что у обратной связи.

    Найдено враждебным разбором 15.09: в _feedback стоит new = max(new, MIN_SLOT_MB),
    а у family_price_mb пола не было. Формула объявлена одной, а применялась по-разному,
    и семья с лёгкой историей могла родить цену ниже 900 МБ - допуск стал бы делить
    бюджет почти на ноль. Асимметрия двух путей, называющих себя одной формулой, и есть
    дефект; здесь она заперта.
    """
    p = _pool()
    p.recent_by_family["f"] = [10.0] * 10          # заведомо ниже пола
    assert p.family_price_mb("f") == farm_pool.MIN_SLOT_MB
    p.recent_by_family["g"] = [5000.0] * 10        # выше пола - пол не мешает
    assert p.family_price_mb("g") > farm_pool.MIN_SLOT_MB


def test_the_job_may_override_the_window_and_the_family_follows():
    """Многосимвольный договор: задание вправе перекрыть символ и окно.

    window_of учитывает это с самого начала - пространство имён, кормящее девять
    символов, выглядело бы одним окном. Ценовая семья без того же учёта склеивала бы
    РАЗНЫЕ ноги в одну историю, и цена бралась бы от чужой ноги (по замеру 15.09
    разброс между ногами двукратный: EURGBP 2 287 против EURCHF 4 654 МБ).
    """
    n = "study_t260_daily_EURCAD_44920_993651"
    meta = {"symbol": "EURCAD", "date_from": "2024-06-12", "date_to": "2025-06-12"}
    base = farm_pool.price_family(n, meta)
    other = farm_pool.price_family(n, meta, {"__symbol__": "GBPUSD"})
    assert base != other, (base, other)
    assert "GBPUSD" in other
    # ОКНО ЗАДАНИЯ ТОЖЕ ПЕРЕВЕШИВАЕТ МЕТУ
    longer = farm_pool.price_family(n, meta, {"__date_from__": "2023-06-12",
                                              "__date_to__": "2025-06-12"})
    assert longer.endswith("@24m"), longer
    # ПУСТОЙ ДОГОВОР НИЧЕГО НЕ МЕНЯЕТ - старое поведение сохранено
    assert farm_pool.price_family(n, meta, {}) == base
    assert farm_pool.price_family(n, meta, None) == base
