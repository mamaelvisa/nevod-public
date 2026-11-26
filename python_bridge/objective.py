# -*- coding: utf-8 -*-
"""T-072: целевая функция поиска, построенная из величин, оценимых при alpha < 2.

ЗАЧЕМ ОТДЕЛЬНЫЙ МОДУЛЬ. Формулу зовут ДВА разных потребителя - кампания
(python_bridge/optimize_supervisor_config_fast.py) и офлайновый замер
переранжировки (scripts/objective_rerank.py). Копия формулы в двух местах -
это будущее расхождение, ровно того класса, что уже стоил проекту эталона
детерминизма в трёх файлах с тремя разными числами.

ЧТО НЕ ТАК СО СТАРОЙ ЦЕЛЕВОЙ ФУНКЦИЕЙ (разбор целиком - docs/FINDINGS.md,
раздел «ЦЕЛЕВАЯ ФУНКЦИЯ ПОИСКА НЕСОСТОЯТЕЛЬНА ПРИ НАШЕМ ХВОСТЕ»). Обвинений
ДВА, и смешивать их нельзя, потому что лечатся они разным:

  1. НЕ ТА ВЕЛИЧИНА. `equity_recovery_factor` = net_profit / equity_max_drawdown.
     Числитель - прибыль ЗАКРЫТЫХ корзин: висящая корзина в него не входит
     ВООБЩЕ. Знаменатель - просадка эквити, которая висяк видит. То есть конфиг,
     спрятавший убыток в незакрытую корзину, выглядит по этой метрике лучше, чем
     тот, кто тот же убыток зафиксировал. Ворота приёмки судят другое - ДОХОД НА
     ДОЛЛАР ПОЛА, где доход ликвидационный (net_profit_liquidation), а пол
     считается из собственных кривых конфига (scripts/capital_floor.py).

  2. НЕ ТОТ ОЦЕНИВАТЕЛЬ. Хвост заходов степенной, alpha ~ 1.35: дисперсии нет,
     выборочное среднее не сходится, а МАКСИМУМ просадки растёт с длиной окна
     как n^(1/alpha), поэтому recF механически падает на длинных окнах и не
     сравним между окнами разной длины. Сумма P&L по окну - тот же несходящийся
     оцениватель. Медиана под-периода - квантиль, состоятельна при любом
     распределении с плотностью и моментов не требует.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ. Три числа, а не одно, и это сознательно: разделять
обвинения можно только измеряя их по отдельности.

    gate  = net_profit_liquidation / floor          величина приёмки, как есть
    tail  = n_sub * median(net_liq под-периода) / floor
                                                    та же величина, но
                                                    оцениватель квантильный
    hang  = доля под-периодов, кончившихся с открытой корзиной (Бернулли)

ПОЛ - ОГРАНИЧЕНИЕ, А НЕ ОЦЕНКА (docs/FINDINGS.md). Максимум просадки при
alpha < 2 оценивать нельзя, но требование капитала им и не ОЦЕНИВАЮТ - его
ОГРАНИЧИВАЮТ: правило so50 с множителем 1.25 отвечает на вопрос «какой депозит
пережил бы худший наблюдавшийся час», а не «каков ожидаемый максимум». Поэтому
пол законно стоит в знаменателе, а сумма P&L в числителе - нет.

ЧЕГО ЗДЕСЬ НЕТ НАМЕРЕННО. Ни одного молчаливого дефолта: конфиг без почасовых
кривых пола не имеет, и функция возвращает `None` с названной причиной, а не
ноль и не «пол = депозит». Молчаливый ноль в этом проекте один раз уже напечатал
«мы ниже порога разорения» - см. FINDINGS, раздел про переписи T4B.
"""
from __future__ import annotations

import math

import numpy as np

#: правило резерва по умолчанию - решение оператора 2026-08-11 (so50).
DEFAULT_RESERVE_RULE = "so50"

#: минимальный пол, ниже которого отношение «доход на доллар пола» теряет
#: смысл: конфиг, чья плавающая не уходила в минус вовсе, не имеет требования
#: капитала, и делить на него нельзя. Такой конфиг не «бесконечно хорош» -
#: он НЕ СРАВНИМ, и об этом надо сказать вслух.
MIN_FLOOR_USD = 1.0


class ObjectiveUnavailable(ValueError):
    """Целевую функцию посчитать нечем, и причина названа."""


def joint_floating(hourly_curves: dict):
    """Почасовые (плавающая, маржа) СЧЁТА, а не одной стороны.

    Пол - свойство СЧЁТА: обе стороны бота живут на одном депозите, и худший
    час счёта это сумма сторон в этот час, а не худший час каждой по
    отдельности. Суммирование - та же конвенция, что у
    capital_floor.joint_curves для ног корзины (худшие внутричасовые моменты
    считаются совпадающими - оценка консервативная и названная).

    Возвращает (fmin, margin, hours, mode), где mode - как совмещены сетки:
    "single" (одна сторона), "same_grid" (сетки совпали), "intersect"
    (пришлось пересекать - число таких карточек печатается отчётом, потому что
    пересечение молча укорачивает выборку, и именно так floor_ab.py однажды
    занизил пол в 12 раз).
    """
    if not isinstance(hourly_curves, dict) or not hourly_curves:
        raise ObjectiveUnavailable("нет hourly_curves")
    sides = []
    for name, cur in hourly_curves.items():
        if not isinstance(cur, dict):
            continue
        hours = np.asarray(cur.get("hour_epoch") or [], dtype=np.int64)
        fmin = np.asarray([np.nan if v is None else float(v)
                           for v in (cur.get("floating_min") or [])],
                          dtype=np.float64)
        if hours.size == 0 or hours.shape != fmin.shape:
            continue
        mc = cur.get("margin_close") or []
        margin = (np.asarray([np.nan if v is None else float(v) for v in mc],
                             dtype=np.float64)
                  if len(mc) == len(hours) else None)
        order = np.argsort(hours)
        sides.append((hours[order], fmin[order],
                      margin[order] if margin is not None else None))
    if not sides:
        raise ObjectiveUnavailable("hourly_curves без пригодных рядов")
    if len(sides) == 1:
        h, f, m = sides[0]
        return f, m, h, "single"

    grids = [s[0] for s in sides]
    same = all(g.shape == grids[0].shape and np.array_equal(g, grids[0])
               for g in grids[1:])
    if same:
        grid = grids[0]
        mode = "same_grid"
    else:
        grid = grids[0]
        for g in grids[1:]:
            grid = np.intersect1d(grid, g, assume_unique=True)
        mode = "intersect"
        if grid.size == 0:
            raise ObjectiveUnavailable("сетки сторон не пересекаются")
    fsum = np.zeros(grid.shape)
    msum = np.zeros(grid.shape)
    have_margin = False
    for h, f, m in sides:
        idx = np.searchsorted(h, grid)
        fsum += np.nan_to_num(f[idx], nan=0.0)
        if m is not None:
            msum += np.nan_to_num(m[idx], nan=0.0)
            have_margin = True
    return fsum, (msum if have_margin else None), grid, mode


def floor_of(metrics: dict, *, reserve_rule: str = DEFAULT_RESERVE_RULE):
    """Капитальный пол ОДНОГО испытания по его собственным кривым.

    Возвращает FloorEstimate. Поднимает ObjectiveUnavailable, если кривых нет:
    отсутствие данных обязано отличаться от «просадки не было».

    Импорт ЛЕНИВЫЙ и это не стиль, а требование развёртки: на FARMNODE лежит
    scp-копия ОДНОГО python_bridge без scripts/ (LAB_MANUAL, раздел FARMNODE), и
    импорт на уровне модуля уронил бы там каждое удалённое испытание - модуль
    грузится кампанией всегда, а пол нужен только когда его спросили. Тот же
    приём и по той же причине - в python_bridge/manager/launch_gates.py:340.
    """
    from scripts.capital_floor import floor_estimate

    fmin, margin, hours, mode = joint_floating(metrics.get("hourly_curves"))
    est = floor_estimate(fmin, margin, reserve_rule=reserve_rule,
                         n_obs=1, obs_kind="прогону")
    est.margin_source = est.margin_source if margin is not None else "none"
    return est, mode, int(hours.size)


# --------------------------------------------------------------------------
# Под-периоды: квантильный оцениватель и частота висяка
# --------------------------------------------------------------------------

def sub_period_incomes(metrics: dict) -> list:
    """Ликвидационный доход каждого под-периода (месяца), в порядке карточки.

    Ликвидационный, а не балансовый: под-период, кончившийся с открытой
    корзиной, обязан нести её плавающую - иначе повторяется ровно та ошибка,
    из-за которой recF не видит висяка.
    """
    out = []
    for sp in metrics.get("sub_periods") or []:
        if not isinstance(sp, dict):
            continue
        v = sp.get("net_profit_liquidation")
        if v is None:
            v = sp.get("net_profit")
        if v is None:
            continue
        out.append(float(v))
    return out


def hang_frequency(metrics: dict):
    """(k, n) - под-периоды, кончившиеся с ОТКРЫТОЙ корзиной, из всех.

    ЭТО НЕ КВАРТАЛЬНЫЙ ВИСЯК ПЕРЕПИСИ. Перепись T4B гоняет каждый квартал
    ОТДЕЛЬНЫМ прогоном, и там открытая корзина на конце - это корзина, которая
    не закрылась НИКОГДА. Здесь под-период - месяц внутри одного длинного
    прогона, и открытая на конце месяца корзина может закрыться в следующем.
    Величина законная (Бернулли, интервал Уилсона применим) и монотонная по
    риску, но сравнивать её с порогом разорения p* = 5.6%/мес НЕЛЬЗЯ - это
    разные события. Отчёт обязан называть её отдельным именем.
    """
    n = k = 0
    for sp in metrics.get("sub_periods") or []:
        if not isinstance(sp, dict):
            continue
        ocf = sp.get("open_cycle_floating")
        if ocf is None:
            npl, npf = sp.get("net_profit_liquidation"), sp.get("net_profit")
            if npl is None or npf is None:
                continue
            ocf = float(npl) - float(npf)
        n += 1
        if abs(float(ocf)) > 1e-9:
            k += 1
    return k, n


def wilson(k: int, n: int, z: float = 1.959963985) -> tuple:
    """Интервал Уилсона для доли. Написан здесь, а не взят из scipy: этот
    проект держит правило «считается на коробке, где scipy не гарантирован»
    (scripts/drift_persistence.py:119), а арифметика тут в четыре строки."""
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1.0 + z * z / n
    c = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - half) / d, (c + half) / d)


def median_ci(sample, conf: float = 0.95) -> tuple:
    """Непараметрический интервал для МЕДИАНЫ по порядковым статистикам.

    Никаких предположений о распределении - именно поэтому он здесь: при
    alpha ~ 1.35 интервалы из ЦПТ недействительны, а этот законен, потому что
    опирается только на биномиальный счёт «сколько наблюдений ниже медианы».

    Возвращает (lo, hi) или (nan, nan), если наблюдений слишком мало.
    """
    xs = sorted(float(x) for x in sample)
    n = len(xs)
    if n < 6:
        return (float("nan"), float("nan"))
    alpha = 1.0 - conf
    # наибольшее k, при котором P(Bin(n,1/2) < k) <= alpha/2
    cum = 0.0
    k = 0
    for i in range(n + 1):
        p = math.comb(n, i) * 0.5 ** n
        if cum + p > alpha / 2:
            break
        cum += p
        k = i + 1
    lo_idx = max(0, k - 1)
    hi_idx = min(n - 1, n - k)
    return (xs[lo_idx], xs[hi_idx])


# --------------------------------------------------------------------------
# Целевые функции
# --------------------------------------------------------------------------

def gate_objective(metrics: dict, *, reserve_rule: str = DEFAULT_RESERVE_RULE,
                   tail_safe: bool = False) -> float:
    """ДОХОД НА ДОЛЛАР ПОЛА - ровно та величина, которой судит приёмка.

    tail_safe=False: числитель - ликвидационный доход окна как есть (то, что
        печатают ворота сегодня).
    tail_safe=True: числитель - n_sub x медиана под-периода, то есть тот же
        доход, но оценённый квантилем. При alpha < 2 это единственный из двух,
        который состоятелен; при лёгком хвосте оба сходятся к одному.

    Поднимает ObjectiveUnavailable, когда посчитать нечем. Вызывающая сторона
    ОБЯЗАНА решить, что с этим делать, - молча вернуть 0.0 значило бы поставить
    неизмеримый конфиг посреди ранжировки.
    """
    if metrics.get("trades", 0) == 0:
        # мёртвый конфиг: та же конвенция, что у кампании - активно наказать,
        # а не проигнорировать, иначе «никогда не торговать» станет оптимумом.
        #
        # ДЕФОЛТ 0 ЗДЕСЬ БЕЗОПАСЕН, и это надо сказать вслух, потому что класс
        # «чтение чужой структуры с безобидным дефолтом» в этом проекте уже
        # прятал цену стратегии (scripts/review.py его и ловит). Отличие в
        # НАПРАВЛЕНИИ ошибки: отсутствующий ключ trades уводит конфиг в ШТРАФ,
        # то есть может только выбросить его из верхушки, но никогда не поднять.
        # Дефолт, способный НАГРАДИТЬ неизмеренное, был бы запрещён.
        return -1000.0
    est, _mode, _hours = floor_of(metrics, reserve_rule=reserve_rule)
    if est.floor < MIN_FLOOR_USD:
        raise ObjectiveUnavailable(
            f"пол {est.floor:.2f} $ ниже {MIN_FLOOR_USD:.0f} $ - "
            "требования капитала нет, отношение несравнимо")
    if tail_safe:
        xs = sub_period_incomes(metrics)
        # Медиана состоятельна и на трёх наблюдениях; ПОЛОСА вокруг неё - нет.
        # Порог здесь минимальный, а честность интервала стоит отдельно в
        # median_ci: непараметрический интервал требует n >= 6, иначе его
        # покрытие меньше объявленных 95% (при n = 5 самый широкий интервал
        # покрывает 93.75%). Разводить эти два порога обязательно: иначе
        # короткое окно молча остаётся без квантильной колонки, и разбор
        # «не тот оцениватель» подменяется отсутствием данных.
        if len(xs) < 3:
            raise ObjectiveUnavailable(
                f"под-периодов {len(xs)} - медиана не оценивается")
        income = float(np.median(xs)) * len(xs)
    else:
        income = metrics.get("net_profit_liquidation")
        if income is None:
            raise ObjectiveUnavailable("нет net_profit_liquidation")
        income = float(income)
    return income / est.floor


#: доля депозита, выше которой пол отвергается целиком (T-176 follow-up)
FLOOR_CAP_SHARE = 0.25
#: депозит по умолчанию, если метрики его не несут - тот же, на котором живёт
#: вся раскатка и приёмка
DEFAULT_DEPOSIT_USD = 10000.0


def capped_income(metrics: dict, *, reserve_rule: str = DEFAULT_RESERVE_RULE,
                  cap_share: float = FLOOR_CAP_SHARE) -> float:
    """ДЕНЬГИ ОКНА ПРИ ЯВНОМ ПОТОЛКЕ ПОЛА - кандидат в целевую функцию.

    ЗАЧЕМ ОН ЕСТЬ, измерено 30.08 (T-176). gate_objective - ОТНОШЕНИЕ, и пол
    стоит в знаменателе. Кампания, получившая доступ к семье выходов (рычаги
    ПОЛА), купила почти вдвое лучший балл - доход/пол 4.86 -> 8.74 - сжав
    знаменатель, и проиграла ВСЕ десять окон вне выборки с медианой -525.

    Но дыра глубже эксплойта. Доход на доллар пола - это капиталоэффективность,
    и она окупается, когда освобождённый капитал можно ДОЛОЖИТЬ. Мы работаем
    фиксированным депозитом и фиксированным лотом: конфиг с полом 215 $ не
    позволяет запустить три таких, он просто зарабатывает меньше. Переранжировка
    2440 испытаний это показала прямо - верхушка по отношению зарабатывает
    1 541-1 671 $ при поле 210-225 $, а рядом лежат конфиги на 2 565-2 962 $ с
    полом 473-1 490 $, и по отношению они лишь в сотнях мест.

    ПОЭТОМУ ЗДЕСЬ НЕ ОТНОШЕНИЕ, А ОГРАНИЧЕНИЕ: максимизируем деньги, а риск
    задаём ЛИНИЕЙ (пол не выше доли депозита). Знаменателя нет - нечего и
    сжимать.

    ЧИСЛИТЕЛЬ - ЛИКВИДАЦИОННЫЙ ДОХОД ОКНА, а не медиана под-периода, и это
    отдельный урок того же дня: первая редакция брала медиану, и её верхушка
    состояла из конфигов с медианой 475-726 $ при НУЛЕВОМ итоге окна. Медиана
    честна про типичный период и слепа к тому, который окно и губит; она -
    правильный инструмент, чтобы СУДИТЬ рычаг по многим окнам, и неправильный,
    чтобы ОТБИРАТЬ внутри одного.
    """
    if metrics.get("trades", 0) == 0:
        return -1000.0                      # та же конвенция, что у ворот
    est, _mode, _hours = floor_of(metrics, reserve_rule=reserve_rule)
    deposit = float(metrics.get("deposit") or DEFAULT_DEPOSIT_USD)
    if est.floor > cap_share * deposit:
        # НЕ ObjectiveUnavailable: пол посчитан, конфиг измерим - он просто
        # не проходит по риску. Отказ и отсутствие данных обязаны различаться.
        return -1000.0
    income = metrics.get("net_profit_liquidation")
    if income is None:
        raise ObjectiveUnavailable("нет net_profit_liquidation")
    return float(income)


#: минимальная доля под-периодов в плюсе, ниже которой конфиг не рассматривается
CONSISTENCY_MIN_SHARE = 0.5
#: сколько под-периодов нужно, чтобы доля вообще что-то значила
CONSISTENCY_MIN_N = 3


def consistent_income(metrics: dict, *,
                      reserve_rule: str = DEFAULT_RESERVE_RULE,
                      cap_share: float = FLOOR_CAP_SHARE,
                      min_share: float = CONSISTENCY_MIN_SHARE) -> float:
    """КОМПЛЕКСНЫЙ КРИТЕРИЙ: устойчивость - ворота, деньги - цель, пол - линия.

    ТРИ ЧАСТИ, И КАЖДАЯ ЗАКРЫВАЕТ ИЗМЕРЕННЫЙ ПРОВАЛ, а не добавлена «для
    равновесия»:

    1. УСТОЙЧИВОСТЬ ПО ПОД-ПЕРИОДАМ - ворота, не слагаемое. 30.08 дважды
       подтвердилось, что агрегат за одно окно и парный знак по окнам говорят
       РАЗНОЕ, и предсказывает знак: чемпион с удвоенным баллом на отборе
       проиграл все десять окон вне выборки. Конфиг, выигрывающий большинство
       под-периодов, структурно другой, чем выигравший на сумме.
    2. ДЕНЬГИ ОКНА - цель. Ликвидационные, не медиана: медианой судят рычаг по
       многим окнам, но не отбирают внутри одного (первая редакция capped_income
       брала медиану, и её верхушка была из конфигов с НУЛЕВЫМ итогом окна).
    3. ПОЛ - ЛИНИЯ, а не слагаемое: слагаемое можно перевесить остальными,
       линию нельзя. Это и есть лечение эксплойта «сжать знаменатель».

    ПОРЯДОК ЛЕКСИКОГРАФИЧЕСКИЙ, а не взвешенная сумма: сумма требует
    коэффициентов, а коэффициенты подбирались бы под ту же выборку, то есть
    переобучение переехало бы в сам критерий.

    ЧЕСТНАЯ ГРАНИЦА, которую надо помнить при чтении: доля под-периодов
    считается ВНУТРИ окна отбора, то есть это заменитель устойчивости, а не
    доказательство переноса. Доказательство дают только ноги вне выборки.
    """
    if metrics.get("trades", 0) == 0:
        return -1000.0
    est, _mode, _hours = floor_of(metrics, reserve_rule=reserve_rule)
    deposit = float(metrics.get("deposit") or DEFAULT_DEPOSIT_USD)
    if est.floor > cap_share * deposit:
        return -1000.0                      # линия риска: отказ, не плохой балл
    xs = sub_period_incomes(metrics)
    if len(xs) < CONSISTENCY_MIN_N:
        raise ObjectiveUnavailable(
            f"под-периодов {len(xs)} - доля не оценивается")
    share = sum(1 for v in xs if v > 0) / float(len(xs))
    income = metrics.get("net_profit_liquidation")
    if income is None:
        raise ObjectiveUnavailable("нет net_profit_liquidation")
    if share < min_share:
        # НЕ ОТКАЗ НАСМЕРТЬ: конфиг измерим и может быть лучшим из плохих,
        # поэтому он ранжируется НИЖЕ любого прошедшего ворота, но сохраняет
        # порядок между собой - иначе оптимизатор потеряет градиент и будет
        # блуждать по плато из одинаковых -1000.
        return -1000.0 + share * 100.0 + min(float(income), 0.0) / 1e6
    return float(income)


def can_score(metrics: dict, *, tail_safe: bool = False,
              reserve_rule: str = DEFAULT_RESERVE_RULE) -> tuple:
    """(можно ли посчитать целевую функцию по ЭТОЙ карточке, причина отказа).

    Нужна там, где число берут из УЖЕ СОХРАНЁННОЙ карточки, а не из свежего
    прогона, - в дедупликации кампании. Карточка, записанная урезанным
    payload'ом (T-073: ферма 27-28.07 теряла hourly_curves у 90+ процентов
    испытаний), не несёт кривых, а значит и пола. Отдать за неё штраф мёртвого
    конфига значило бы вычеркнуть хороший конфиг за дефект ЗАПИСИ месячной
    давности, поэтому вызывающая сторона обязана спросить ЗАРАНЕЕ и, получив
    отказ, честно пересчитать испытание.

    Мёртвый конфиг (trades == 0) считается ОЦЕНИМЫМ: у него законное значение
    - штраф, и пересчитывать его незачем.
    """
    if metrics.get("trades", 0) == 0:
        return True, ""
    try:
        gate_objective(metrics, reserve_rule=reserve_rule, tail_safe=tail_safe)
    except ObjectiveUnavailable as exc:
        return False, str(exc)
    return True, ""


def legacy_objective(metrics: dict) -> float:
    """Действующая целевая функция кампании, скопированная ПО СМЫСЛУ.

    Держится здесь ради одного: замер переранжировки обязан сравнивать с тем,
    что кампания РЕАЛЬНО оптимизирует, включая наказание мёртвого конфига и
    запасной путь при нулевой просадке эквити. Оригинал -
    optimize_supervisor_config_fast.py::_objective_value; расхождение между
    ними ловит tests/test_objective.py.
    """
    if metrics.get("trades", 0) == 0:
        return -1000.0
    rf = metrics.get("equity_recovery_factor")
    if rf is not None:
        return float(rf)
    net_profit = metrics.get("net_profit", 0.0) or 0.0
    return 100.0 + net_profit if net_profit > 0 else -500.0
