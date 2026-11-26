# -*- coding: utf-8 -*-
"""T-388: ПОЛОСА ПО ДАЛЬНОБОЙНОСТИ - самый крупный денежный рычаг недели.

ОТКУДА ЭТО ВЗЯЛОСЬ, И ПОЧЕМУ ЭТО НАШЛОСЬ ТОЛЬКО 21.09. Ночь 20-21.09
посчитала поле разрешения (T-379) и записала вердикты по доход/пол.
Оператор заметил, что судья выбран неудачно, и оказался прав: если
читать ту же таблицу по ДОХОДУ, рука step_d2 (шаг вдвое мельче при том
же числе колен) поднимает доход на ЧЕТЫРЁХ ногах из пяти - AUDCAD
6601 -> 16441 (+149.0%), EURGBP 1120 -> 2474 (+121.0%), EURCHF 6305 ->
9446 (+49.8%), NZDUSD 10051 -> 13492 (+34.2%) - и падает только на
GBPCHF (28864 -> -29883). Четыре раза подписано "проиграла", потому что
пол рос быстрее дохода.

НО МЕХАНИЗМ НЕ В МЕЛКОМ ШАГЕ, и это главное, что здесь проверяется.
В той же таблице есть рука с ТЕМ ЖЕ разрешением и НЕИЗМЕННОЙ
дальнобойностью (tr_k2: колен вдвое больше, шаг вдвое мельче) - она
поднимает доход на 1 ноге из 5. И рука, которая дальнобойность только
УДЛИНЯЕТ (knees_x2) - на 0 ногах из 5. Порядок чистый:
    короче дальнобойность (-60..-71%)  ->  доход вверх на 4 ногах из 5
    дальнобойность та же               ->  на 1 ноге из 5
    длиннее (+169..+216%)              ->  на 0 ногах из 5
То есть платит не разрешение, а УКОРАЧИВАНИЕ, которое едет с мелким
шагом в комплекте. Знак обратный интуиции всего проекта: лестницу
строили длинной, чтобы пережить ход, а деньги приносит короткая.

ЧТО ЗДЕСЬ ДЕЛАЕТСЯ ИНАЧЕ, ЧЕМ В T-379:
  * ДАЛЬНОБОЙНОСТЬ СТАНОВИТСЯ НЕПРЕРЫВНОЙ ОСЬЮ, а не одной точкой k=2.
    Руки c025..c200 масштабируют её в 0.25 .. 2.00 раза при НЕИЗМЕННОМ
    числе колен - то есть номера колен и их ярусные цели на своих
    местах, меняется только цена деления лестницы.
  * НОГИ ДРУГИЕ. Закон найден на AUDCAD/EURCHF/EURGBP/GBPCHF/NZDUSD;
    судится он на ногах, которые его не рожали. AUDCAD оставлена одна,
    мостом, и в заголовочный счёт НЕ входит.
  * СУДЬЯ НАЗВАН ЗАРАНЕЕ И ОН ДВОЙНОЙ. Парный счёт печатается и по
    ДОХОДУ, и по доход/пол, потому что T-387 в тот же день меряет,
    какая из двух половин дроби вообще переносится.
  * ЯРУСНАЯ СХЕМА РАЗВЕДЕНА КАК ОТДЕЛЬНАЯ ОСЬ. Мелкий шаг подгоняет
    номера колен ближе к цене, а ярусный тейк привязан к НОМЕРУ, - в
    T-379 это дало сдвиг цели выхода на 4 ногах из 5, и там это
    оговорка. Здесь стоит квадрат 2x2: (control, c050) x (ярусы как
    есть, ярусы выключены). Разность разностей и есть цена ярусов.
  * ОТДЕЛЬНАЯ РУКА c050tp: дальнобойность вдвое короче И цель выхода
    вдвое ближе. Отвечает на вопрос "должна ли цель ужиматься вместе с
    лестницей", который иначе остаётся догадкой.

ЛОВУШКА, НАЗВАННАЯ ДО ПРОГОНА. Укорачивание не может быть бесплатным:
GBPCHF - нога с САМОЙ короткой дальнобойностью из пяти (499 пипсов на
buy) - на c=0.5 дала ордеров x0.30, циклов 379 против 1539 и пол 77473
при депозите 90000. Корзины перестали закрываться. Значит у полосы есть
край, и предсказывать его должна не абсолютная дальнобойность, а её
отношение к размаху ленты - та самая нормировка, которую заводит T-386.
Полоса ставится в том числе ради того, чтобы этот край УВИДЕТЬ на семи
ногах, а не на одной.

ПРОВЕРКИ, ВСТРОЕННЫЕ В ПРИБОР:
  1  ДОСТИГНУТОЕ ПРОТИВ ЗАКАЗАННОГО. Пипсы в конфиге целые, поэтому
     после округления дальнобойность не равна c x исходной. Считается
     фактическое отношение по каждой стороне; рука, промахнувшаяся мимо
     заказанного c больше чем на 5%, в поле НЕ СТАВИТСЯ.
  2  ПОЛ РАЗРЕШЕНИЯ (из T-379): шаг обязан быть не меньше 10 падов книги,
     иначе рука торгует внутри спреда и меряет издержки, а не геометрию.
  3  СТОРОЖ НЕПУСТОТЫ (из T-379): рука обязана показать корзины, реально
     дошедшие до глубины; иначе её денежный вердикт есть провал прогона.
  4  СДВИГ ЦЕЛИ ВЫХОДА печатается по каждой руке (из T-379).
  5  ХОЛДАУТ: заголовочный счёт считается ТОЛЬКО по ногам, не рождавшим
     гипотезу. Нога-мост печатается отдельной строкой.
  6  МОНОТОННОСТЬ С НУЛЁМ: ранговая связь дохода с c по каждой ноге,
     и знаковый счёт по ногам против перестановочного нуля.

ПРЕДСКАЗАНИЕ ЗАПИСАНО В docs/tasks.yaml ДО ПРОГОНА (T-388).

    python -X utf8 scripts/t388_reach_band.py --self-test
    python -X utf8 scripts/t388_reach_band.py --symbol EURCAD --plan
    python -X utf8 scripts/t388_reach_band.py --symbol EURCAD --run
    python -X utf8 scripts/t388_reach_band.py --summary
"""
import argparse
import io
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362            # noqa: E402
import t379_resolution_sweep as T379           # noqa: E402

DATE_FROM, DATE_TO = T362.DATE_FROM, T362.DATE_TO
DEPOSIT = T362.DEPOSIT
STUDY = "t388_reach_band"

#: расстояния в пипсах, которые масштабируются ВМЕСТЕ с дальнобойностью.
#: take_proffit СЮДА НЕ ВХОДИТ намеренно: цель выхода есть другая ось, и
#: смешать её с дальнобойностью значит снова получить вердикт про две вещи
#: сразу. Для неё есть отдельная рука c050tp.
DIST_FIELDS = ("grid_step_base_pips", "grid_add_pips_base",
               "grid_level2_add_pips_base", "grid_level3_add_pips_base")
#: ярусные пороги цели выхода: ноль в каждом = плоская схема
TIER_FIELDS = ("take_proffit_level1_base", "take_proffit_level2_base",
               "take_proffit_level3_base")
#: сама цель выхода - для руки c050tp
TP_FIELDS = ("take_proffit_base_pips",)

#: полоса. 1.00 есть контроль и в список не входит.
BAND = (0.25, 0.35, 0.50, 0.70, 1.40, 2.00)
#: заказанное c и достигнутое не смеют разойтись больше чем на это
BAND_TOL = 0.05

#: НОГИ. Гипотезу родили пять ног T-379; судить её на них нельзя.
DISCOVERY = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
#: мост - одна нога из тех пяти, чтобы увидеть воспроизводимость; в
#: заголовочный счёт НЕ входит
BRIDGE = ("AUDCAD",)
#: холдаут - ноги, не участвовавшие в находке
HOLDOUT = ("AUDNZD", "CADCHF", "EURCAD", "GBPUSD", "NZDCAD", "USDCAD")
LEGS = BRIDGE + HOLDOUT


# ---------------------------------------------------------------- физика --
def _g(cfg, name, side, default=0):
    return T379._g(cfg, name, side, default)


def scale_dist(cfg: dict, c: float) -> dict:
    """Умножить ВСЕ пиповые расстояния лестницы на c. Дальнобойность линейна
    и по шагу, и по коэффициентам роста, поэтому она множится ровно на c -
    до целочисленного округления, которое потом добирается подгонкой шага."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        for f in DIST_FIELDS:
            key = "%s_%s" % (f, side)
            v = out.get(key)
            if v:
                out[key] = max(1, int(round(float(v) * c)))
    return out


def fit_to(arm: dict, side: str, target: float) -> dict:
    """Добрать ЦЕЛЫМ базовым шагом точную дальнобойность target.

    Тот же приём, что T379.fit_step, но цель произвольная, а не исходная:
    базовый шаг - единственная величина, входящая в дальнобойность линейно
    и свободная к перебору. Перебор идёт ОТ ЦЕЛИ (урок 20.09: диапазон от
    текущего шага не доставал до нужного, и самопроверка поймала 12.4%).
    """
    key = "grid_step_base_pips_%s" % side
    if not arm.get(key) or target <= 0:
        return arm
    best, best_d = arm[key], None
    for cand in range(1, min(4000, int(target) + 2)):
        probe = dict(arm)
        probe[key] = cand
        d = abs(T379.reach(probe, side) - target)
        if best_d is None or d < best_d:
            best, best_d = cand, d
    out = dict(arm)
    out[key] = best
    return out


def growth_share(cfg: dict, side: str) -> float:
    """Какая доля дальнобойности сделана РОСТОМ шага, а не базовым шагом.

    Нужна как колонка отчёта: когда короткий конец полосы упирается в пол
    разрешения, форму приходится менять, и это обязано быть ВИДНО числом,
    а не оставаться в комментарии.
    """
    r = T379.reach(cfg, side)
    if r <= 0:
        return 0.0
    n = int(_g(cfg, "max_open_orders_base", side) or 0)
    flat = float(_g(cfg, "grid_step_base_pips", side)) * max(0, n - 1)
    return max(0.0, (r - flat) / r)


def fit_pair(base: dict, arm: dict, side: str, target: float, floor_pips: float):
    """Попасть в target ЦЕЛЫМИ пипсами, не уйдя шагом ниже пола разрешения.

    ЗАЧЕМ ЭТО ВООБЩЕ ПОНАДОБИЛОСЬ, и это находка планирования 21.09, а не
    украшение. У EURCAD базовый шаг buy равен 4 пипсам, а 90% дальнобойности
    делает РОСТ. Масштабируешь рост на c и округляешь до целого - округление
    грубое, вклад роста перескакивает цель, и подгонка шага загоняет его в 1-2
    пипса, то есть ниже пола разрешения 3.0. В первой редакции это молча
    вырезало ЧЕТЫРЕ руки из десяти на одной ноге, и короткий конец полосы -
    ровно тот, ради которого полоса ставится, - остался бы пустым.

    Порядок попыток, от самого честного к вынужденному:
      1. ФОРМА СОХРАНЕНА: рост уже умножен на c, подбираем целый шаг.
         Годится, если шаг вышел не ниже пола.
      2. ФОРМА ПОЕХАЛА: ставим шаг ровно на пол и подбираем целый рост.
         Дальнобойность та же, профиль разрешения другой - и рука
         помечается, а её доля роста печатается рядом с контрольной.
      3. НЕВОЗМОЖНО: даже шаг на полу перелетает цель. Рука не ставится,
         и это физика ленты и книги, а не дефект прибора.
    Возвращает (рука, метка) где метка: "" | "форма" | "нельзя".
    """
    key = "grid_step_base_pips_%s" % side
    gkey = "grid_add_pips_base_%s" % side
    if not arm.get(key) or target <= 0:
        return arm, ""
    a = fit_to(arm, side, target)
    if float(a.get(key) or 0) >= floor_pips:
        return a, ""
    lo = max(1, int(math.ceil(floor_pips)))
    probe = dict(arm)
    probe[key] = lo
    probe[gkey] = 0
    if T379.reach(probe, side) > target * (1.0 + BAND_TOL):
        return arm, "нельзя"
    best, best_d = 0, None
    for g in range(0, max(2, int(target)) + 1):
        probe[gkey] = g
        d = abs(T379.reach(probe, side) - target)
        if best_d is None or d < best_d:
            best, best_d = g, d
    out = dict(arm)
    out[key] = lo
    out[gkey] = best
    return out, "форма"


def reach_arm(base: dict, c: float, floor_pips: float = 0.0):
    """Рука полосы: дальнобойность ровно в c раз, колена и их номера на месте.

    Возвращает (рука, метки по сторонам). Метки пусты, если форма сохранена.
    """
    arm = scale_dist(base, c)
    marks = {}
    for side in ("buy", "sell"):
        arm, mark = fit_pair(base, arm, side, c * T379.reach(base, side), floor_pips)
        if mark:
            marks[side] = mark
    return arm, marks


def flat_tier(cfg: dict) -> dict:
    """Выключить ярусную схему цели выхода: tp_pips возвращает take_proffit всегда."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        for f in TIER_FIELDS:
            key = "%s_%s" % (f, side)
            if out.get(key):
                out[key] = 0
    return out


def scale_tp(cfg: dict, c: float) -> dict:
    """Сжать цель выхода в c раз - отдельная ось, только для руки c050tp."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        for f in TP_FIELDS:
            key = "%s_%s" % (f, side)
            v = out.get(key)
            if v:
                out[key] = max(1, int(round(float(v) * c)))
    return out


#: ЭТАЛОН ЦЕНЫ ДОХОДА, и он не теоретический. Самый тупой способ купить
#: доход - поднять базовый объём, и он ИЗМЕРЕН: T-328, 13 ног, лот x2 даёт
#: доход x1.990 и пол x2.025, сдвиг отношения -1.4% по медиане. То есть
#: доход/пол с точностью до полутора процентов ЕСТЬ доход при равном
#: капитале, а судить по одному доходу значит объявлять победителем того,
#: кто взял больше риска. Поэтому лотовые руки стоят В ЭТОЙ ЖЕ ТАБЛИЦЕ, на
#: той же ленте и в том же окне: геометрический рычаг обязан бить ИХ, а не
#: абстрактный ноль. Без них полоса отвечала бы на вопрос, который никто
#: не задавал.
LOTS = (2.0, 3.0)


def scale_lot(cfg: dict, c: float) -> dict:
    """Базовый объём обеих сторон в c раз. max_lot_base НЕ трогается - это
    КОЭФФИЦИЕНТ при lots_base и масштабируется сам."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        key = "lots_base_%s" % side
        v = out.get(key)
        if v:
            out[key] = round(float(v) * c, 2)
    return out


def arm_name(c: float) -> str:
    return "c%03d" % int(round(c * 100))


def arms_for(base: dict, pad: float = 0.0):
    """Все руки поля. Возвращает (руки, метки формы, невозможные)."""
    floor_pips = T379.STEP_FLOOR_IN_PADS * float(pad or 0.0)
    out = {"control": dict(base)}
    marks, impossible = {}, {}
    for c in BAND:
        arm, mk = reach_arm(base, c, floor_pips)
        name = arm_name(c)
        if "нельзя" in mk.values():
            impossible[name] = mk
            continue
        out[name] = arm
        if mk:
            marks[name] = mk
    # квадрат 2x2 по ярусной схеме: цена ярусов как отдельное слагаемое
    out["flat100"] = flat_tier(base)
    half, mk_half = reach_arm(base, 0.5, floor_pips)
    if "нельзя" in mk_half.values():
        impossible["flat050"] = mk_half
        impossible["c050tp"] = mk_half
    else:
        out["flat050"] = flat_tier(half)
        out["c050tp"] = scale_tp(half, 0.5)
        if mk_half:
            marks["flat050"] = mk_half
            marks["c050tp"] = mk_half
    # ЭТАЛОН: доход, купленный лотом, на той же ленте и в том же окне
    for lc in LOTS:
        out["lot_x%d" % int(round(lc))] = scale_lot(base, lc)
    return out, marks, impossible


def achieved(base: dict, arm: dict) -> float:
    """Фактическое отношение дальнобойностей, худшее по сторонам (проверка 1)."""
    worst = None
    for side in ("buy", "sell"):
        r0 = T379.reach(base, side)
        if r0 <= 0:
            continue
        r = T379.reach(arm, side) / r0
        if worst is None or abs(r - 1.0) > abs(worst - 1.0):
            worst = r
    return 1.0 if worst is None else worst


def wanted_c(name: str) -> float:
    """Какое c рука ОБЕЩАЛА. Нужно для проверки 1."""
    if name == "control" or name == "flat100":
        return 1.0
    if name in ("flat050", "c050tp"):
        return 0.5
    if name.startswith("c") and name[1:].isdigit():
        return int(name[1:]) / 100.0
    return 1.0


# ----------------------------------------------------------------- поле --
#: the catalog family. A re-run of arms rebuilt by the NEW code goes into a family of its own (T-527: T527_REACH): a catalog is resumed BY KEY (dispatch_configs skips
#: a card whose key is present and never looks at the config behind it), so the same arm name in the old family would silently return the old card.
CATALOG_PREFIX = os.environ.get("NEVOD_T388_PREFIX", "T388_REACH")


def catalog(symbol: str, profile: str = "robo") -> str:
    name = "%s_%s" % (CATALOG_PREFIX, symbol.upper())
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def jobs_for(symbol: str, profile: str = "robo", strict: bool = True,
             full: bool = False):
    base = T362.base_config(symbol, profile)
    pad = float(base.get("spread_pad_pips") or 0.0)
    all_arms, marks, impossible = arms_for(base, pad)
    for name, mk in sorted(impossible.items()):
        print("[t388] %s %s: НЕВОЗМОЖНА - даже шаг на полу разрешения (%.1f пипса) "
              "перелетает цель по стороне %s. Это физика книги, не дефект прибора."
              % (symbol, name, T379.STEP_FLOOR_IN_PADS * pad,
                 ",".join(sorted(mk))), flush=True)
    out = {}
    for name, cfg in all_arms.items():
        if name == "control":
            out[name] = cfg
            continue
        if name.startswith("lot_x"):
            out[name] = cfg          # геометрия не тронута, проверки 1-2 не про неё
            continue
        # ПРОВЕРКА 1: достигнутое против заказанного
        want, got = wanted_c(name), achieved(base, cfg)
        if strict and abs(got - want) > BAND_TOL * max(want, 1.0):
            print("[t388] %s %s: пропущена - заказано c=%.2f, вышло %.3f "
                  "(целые пипсы не дают такой лестницы)" % (symbol, name, want, got),
                  flush=True)
            continue
        # ПРОВЕРКА 2: пол разрешения
        thin = T379.below_floor(cfg, pad)
        if strict and thin:
            side, s, floor = thin[0]
            print("[t388] %s %s: пропущена - шаг %.0f на стороне %s ниже пола "
                  "разрешения %.1f пипса (пад %.2f)"
                  % (symbol, name, s, side, floor, pad), flush=True)
            continue
        out[name] = cfg
    return (out, base, marks, impossible) if full else out


def plan(symbol: str, profile: str) -> int:
    j, base, marks, impossible = jobs_for(symbol, profile, full=True)
    print("[t388] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    print("   %-9s %6s %6s %9s %9s %7s %7s %9s %9s %8s %s"
          % ("рука", "зак.c", "факт", "дальн.buy", "дальн.sell", "шаг.buy",
             "рост.b", "цель.buy", "цель.sell", "экспоз.", "форма"))
    for k in sorted(j, key=lambda x: (wanted_c(x), x)):
        cfg = j[k]
        print("   %-9s %6.2f %6.3f %9.0f %9.0f %7s %6.0f%% %9.1f %9.1f %7.0f%% %s"
              % (k, wanted_c(k), achieved(base, cfg),
                 T379.reach(cfg, "buy"), T379.reach(cfg, "sell"),
                 cfg.get("grid_step_base_pips_buy"),
                 100.0 * growth_share(cfg, "buy"),
                 T379.tp_shift(base, cfg, "buy"), T379.tp_shift(base, cfg, "sell"),
                 100.0 * max(T379.risk_shift(base, cfg, "buy"),
                             T379.risk_shift(base, cfg, "sell")),
                 ",".join(sorted(marks.get(k, {}))) if k in marks else ""))
    print("РОСТ.B - какая доля дальнобойности buy сделана РОСТОМ шага. У контроля")
    print("это форма чемпиона; сильно другая доля значит, что рука мерит ещё и форму.")
    print("ФОРМА - стороны, где шаг упёрся в пол разрешения и цель добрана ростом.")
    print("ЗАК.C - во сколько раз рука ОБЕЩАЛА изменить дальнобойность, ФАКТ - во")
    print("сколько изменила на самом деле после округления пипсов до целых. Расхождение")
    print("больше %.0f%% - рука в поле не ставится: она мерит не ту точку полосы." % (100 * BAND_TOL))
    print("ЦЕЛЬ - сдвиг цели выхода в пипсах на том же расстоянии цены. Здесь он")
    print("НЕИЗБЕЖЕН и является частью рычага (ярусный тейк привязан к НОМЕРУ колена,")
    print("а мелкий шаг подгоняет номера ближе к цене), поэтому рядом стоит квадрат")
    print("flat100/flat050 с выключенными ярусами - он и отделяет одно от другого.")
    print("ЭКСПОЗ. - расхождение плавающего убытка на том же расстоянии цены.")
    pad = float(base.get("spread_pad_pips") or 0.0)
    if pad:
        print("ПОЛ РАЗРЕШЕНИЯ: пад %.2f, пол %.1f пипса."
              % (pad, T379.STEP_FLOOR_IN_PADS * pad))
    return 0


def missing(symbol: str, profile: str = "robo") -> list:
    """Руки, которых нет в каталоге: цена одной гонки на ферме.

    21.09 одна рука из десяти упала за 72 секунды с UnverifiedDataError на
    КОНВЕРСИОННОМ символе (USDCAD для AUDCAD), пока девять других с той же
    конверсией считались нормально - то есть это гонка за пометкой
    проверенности, а не дефект руки. Ручной перезапуск такого - ровно то,
    что по уставу становится кодом.
    """
    from python_bridge.catalog import cardfile
    cat = catalog(symbol, profile)
    have = set()
    if os.path.isdir(cat):
        for f in os.listdir(cat):
            if f.endswith(".json") or f.endswith(".json.gz"):
                have.add(f.split(".json")[0])
    return sorted(k for k in jobs_for(symbol, profile) if k not in have)


def run(symbol: str, profile: str, remote_max_workers: int,
        only: list = None) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, profile)
    if only:
        keep = set(only) | {"control"}
        j = {k: v for k, v in j.items() if k in keep}
        print("[t388] %s: добор %d рук: %s"
              % (symbol, len(only), ", ".join(sorted(only))), flush=True)
    if len(j) < 2:
        print("[t388] %s: рук меньше двух - нога пропущена" % symbol)
        return 0
    if not only and len(j) < 5:
        print("[t388] %s: рук всего %d - полоса дырявая, нога считается, но её "
              "вердикт читается как частичный" % (symbol, len(j)), flush=True)
    cat = catalog(symbol, profile)
    widest = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[widest],
        ["grid_step_base_pips_*", "grid_add_pips_*", "grid_level2_add_pips_*",
         "grid_level3_add_pips_*", "take_proffit_level1_base_*",
         "take_proffit_level2_base_*", "take_proffit_level3_base_*",
         "take_proffit_base_pips_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-388", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "полоса по дальнобойности при неизменном числе колен"})
    print("[t388] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    ok_warm, lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in lines:
        print("[прогрев] %s" % l, flush=True)
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, T362.flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


# ----------------------------------------------------------------- отчёт --
def _cap_of(cfg):
    return T379._cap_of(cfg)


def price_index(p_inc: float, p_fl: float):
    """ЦЕНА ДОХОДА: сколько процентов дохода куплено за процент пола.

    Эталон не выдуман, а измерен: T-328, 13 ног, лот x2 даёт доход x1.990 и
    пол x2.025, то есть индекс 0.98. Всё, что ниже, покупает доход дороже,
    чем простой подъём базового объёма - а объём поднять можно всегда, он не
    требует ни новой геометрии, ни нового прогона.
    Возвращает (число_или_None, слово).
    """
    if p_inc > 0 and p_fl <= 0:
        return None, "ДОМИНИРУЕТ"          # доход вверх, пол вниз - бьёт лот всегда
    if p_inc > 0 and p_fl > 0:
        return p_inc / p_fl, ""
    if p_inc <= 0 and p_fl < 0:
        # ДОХОД ВНИЗ, НО ПОЛ ВНИЗ СИЛЬНЕЕ - это не проигрыш, а МЕНЬШАЯ МАШИНА,
        # и её доход возвращается подъёмом лота. Вердикт такой руки решает
        # не маржинальный индекс, а доход/пол: поймано 21.09 на EURCAD c140
        # (доход -11.5%, пол -15.0%, доход/пол 3.341 против 3.208 у контроля,
        # то есть при равном капитале рука ВЫИГРЫВАЕТ, а индекс её вывел бы
        # из зачёта).
        return None, "машина меньше"
    return None, "хуже во всём"


def beats_capital(dp_arm: float, dp_ctrl: float) -> bool:
    """ЕДИНСТВЕННЫЙ универсальный критерий 'бьёт лот'.

    Он работает во всех четырёх четвертях (доход вверх/вниз x пол вверх/вниз)
    именно потому, что доход/пол инвариантно к размеру лота - а это в поле
    ПРОВЕРЯЕТСЯ руками lot_x2 и lot_x3 на той же ноге, а не берётся на веру.
    Маржинальный индекс остаётся справочной колонкой: он отвечает на вопрос
    'дорого ли куплена ПРИБАВКА', а не 'кто больше зарабатывает на доллар'.
    """
    return dp_ctrl > 0 and dp_arm / dp_ctrl > 1.0


def _collect(symbol: str, profile: str):
    """Карточки ноги -> {рука: (метрики, циклы)}, конфиги рук, отсеянные."""
    from edge_columns import card_cycles
    cat = catalog(symbol, profile)
    rows = T362._rows(cat)
    arms = jobs_for(symbol, profile)
    out = {}
    for name, m, card in rows:
        if name not in arms:
            continue                        # ворота руку не пускают
        out[name] = (m, card_cycles(card))
    dropped = sorted({n for n, _m, _c in rows} - set(out))
    return out, arms, dropped


def _raw_cards(symbol: str, profile: str = "robo") -> list:
    """Сами карточки ноги - нужны ТОЛЬКО для книги издержек в шапке таблицы."""
    from python_bridge.catalog import cardfile
    import glob as _g
    cat = catalog(symbol, profile)
    out = []
    for f in sorted(_g.glob(os.path.join(cat, "*.json*"))):
        if "_manifest" in f:
            continue
        try:
            out.append(cardfile.read_json(f))
        except Exception:
            pass
    return out


def _money(m, cyc):
    from edge_columns import edge_metrics
    e = edge_metrics(m, cyc, DATE_TO)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return e["liquidation"], fl, e


def report(symbol: str, profile: str = "robo") -> int:
    from verdict_table import render
    got, arms, dropped = _collect(symbol, profile)
    if "control" not in got:
        print("[t388] %s: нет контроля - парный вердикт невозможен" % symbol)
        return 1
    L = []
    A = L.append

    full = [(n, m, c) for n, (m, c) in got.items()]
    A(render(full, DATE_TO, DEPOSIT,
             title="T-388 ПОЛОСА ПО ДАЛЬНОБОЙНОСТИ: %s, %s..%s, депозит %d"
                   % (symbol, DATE_FROM, DATE_TO, DEPOSIT),
             cards=_raw_cards(symbol, profile)).rstrip())
    if dropped:
        A("")
        A("В ВЕРДИКТ НЕ ВОШЛИ (карточка есть, ворота руку не пускают): %s"
          % ", ".join(dropped))

    c_inc, c_fl, _ = _money(*got["control"])

    # --- 1. ЛОТОВЫЙ ЭТАЛОН: инвариантность ПРОВЕРЯЕТСЯ, а не берётся на веру
    A("")
    A("ЛОТОВЫЙ ЭТАЛОН НА ЭТОЙ ЖЕ НОГЕ (без него полосу не с чем сравнивать):")
    A("   %-9s %10s %10s %10s %9s %9s %14s"
      % ("рука", "доход", "пол", "доход/пол", "доход x", "пол x", "индекс"))
    A("   %-9s %10.0f %10.0f %10.3f %9s %9s %14s"
      % ("control", c_inc, c_fl, c_inc / c_fl, "-", "-", "-"))
    inv = []
    for lc in LOTS:
        nm = "lot_x%d" % int(round(lc))
        if nm not in got:
            continue
        i, f, _ = _money(*got[nm])
        p_i = 100.0 * (i - c_inc) / c_inc if c_inc > 0 else float("nan")
        p_f = 100.0 * (f - c_fl) / c_fl
        idx, word = price_index(p_i, p_f)
        inv.append((i / f) / (c_inc / c_fl) - 1.0 if c_inc > 0 else float("nan"))
        A("   %-9s %10.0f %10.0f %10.3f %9.3f %9.3f %14s"
          % (nm, i, f, i / f, i / c_inc if c_inc else float("nan"), f / c_fl,
             word if word else "%.2f" % idx))
    if inv:
        A("   СДВИГ ОТНОШЕНИЯ у лотовых рук: %s"
          % ", ".join("%+.1f%%" % (100 * s) for s in inv))
        worst = max(abs(s) for s in inv)
        if worst <= 0.10:
            A("   ИНВАРИАНТНОСТЬ ДЕРЖИТСЯ (худший сдвиг %.1f%% при пороге 10%%),"
              % (100 * worst))
            A("   и ИЗМЕРЕНА ЗДЕСЬ, а не перенесена из T-328. Значит доход/пол на")
            A("   этой ноге ЕСТЬ доход при равном капитале, и 'побить лот' равно")
            A("   'побить контроль по доход/пол'.")
        else:
            A("   ИНВАРИАНТНОСТЬ НЕ ДЕРЖИТСЯ: худший сдвиг %.1f%% больше порога 10%%."
              % (100 * worst))
            A("   Тогда доход/пол здесь НЕ равен доходу при равном капитале, и")
            A("   вердикты этой ноги читаются отдельно - это находка, а не помеха.")

    # --- 2. ПОЛОСА -------------------------------------------------------
    A("")
    A("ПОЛОСА ПО ДАЛЬНОБОЙНОСТИ (то, ради чего поле ставилось), в порядке оси:")
    A("   %-9s %6s %10s %10s %9s %9s %9s %8s %13s %8s %8s"
      % ("рука", "c", "доход", "пол", "d дох%", "d пол%", "доход/пол",
         "дп/контр", "индекс", "ордеров", "висяк"))
    band_rows = []
    for name in sorted(got, key=lambda x: (wanted_c(x), x)):
        if name.startswith("lot_x") or name in ("flat100", "flat050", "c050tp"):
            continue
        m, cyc = got[name]
        i, f, _ = _money(m, cyc)
        p_i = 100.0 * (i - c_inc) / c_inc if c_inc > 0 else float("nan")
        p_f = 100.0 * (f - c_fl) / c_fl
        idx, word = price_index(p_i, p_f)
        d = T379.depth_and_hang(cyc, _cap_of(arms[name]), _cap_of(arms["control"]))
        band_rows.append((wanted_c(name), name, i, f, p_i, p_f, idx, word, d))
        # a ratio against a control that earned nothing has no direction (rv-shared-4 H7, 30.09.2026)
        dp_ratio = "%.3f" % ((i / f) / (c_inc / c_fl)) if c_inc > 0 else "n/a"
        A("   %-9s %6.2f %10.0f %10.0f %+9.1f %+9.1f %9.3f %8s %13s %8d %7.2f%%"
          % (name, wanted_c(name), i, f, p_i, p_f, i / f,
             dp_ratio, word if word else "%.2f" % idx,
             d["orders"], 100.0 * d["hang_share"]))
    A("ИНДЕКС - сколько процентов дохода куплено за процент пола. Эталон 0.98:")
    A("столько стоит доход, купленный простым подъёмом базового объёма (T-328,")
    A("13 ног). Ниже эталона - рычаг дороже лота и не нужен. ДОМИНИРУЕТ - доход")
    A("вверх при поле вниз: такая рука бьёт лот при любой цене капитала.")
    A("ДП/КОНТР - ГЛАВНАЯ КОЛОНКА. Больше 1.000 значит: при равном капитале рука")
    A("зарабатывает больше контроля, то есть бьёт и простой подъём лота. Она")
    A("работает во всех четырёх четвертях, в отличие от маржинального индекса.")

    # --- 3. КРАЙ ПОЛОСЫ --------------------------------------------------
    c_cycles = got["control"][0].get("cycles") or 0
    edge = None
    for c, name, i, f, p_i, p_f, idx, word, d in sorted(band_rows):
        n_cyc = got[name][0].get("cycles") or 0
        if c < 1.0 and (i < 0 or (c_cycles and n_cyc < 0.5 * c_cycles)):
            edge = (c, name, i, n_cyc)
            break
    A("")
    if edge:
        A("КРАЙ ПОЛОСЫ НАЙДЕН: на c=%.2f (%s) доход %.0f, циклов %d против %d у"
          % (edge[0], edge[1], edge[2], edge[3], c_cycles))
        A("контроля - лестница перестаёт доставать, корзины перестают закрываться.")
    elif band_rows:
        A("КРАЙ ПОЛОСЫ НЕ НАЙДЕН: до c=%.2f корзины продолжают закрываться, то есть"
          % min(c for c, *_ in band_rows))
        A("дно полосы на этой ноге ещё не достигнуто.")

    # --- 4. КВАДРАТ ЯРУСОВ ------------------------------------------------
    A("")
    if all(k in got for k in ("flat100", "flat050", "c050")):
        f100_i, f100_f, _ = _money(*got["flat100"])
        f050_i, f050_f, _ = _money(*got["flat050"])
        c050_i, c050_f, _ = _money(*got["c050"])
        eff_live = c050_i - c_inc            # эффект укорачивания при живых ярусах
        eff_flat = f050_i - f100_i           # он же при выключенных
        A("КВАДРАТ ЯРУСОВ 2x2 - сколько в рычаге от дальнобойности, а сколько от")
        A("ярусной схемы цели выхода (ярусный тейк привязан к НОМЕРУ колена):")
        A("   %-28s %12s %12s" % ("", "доход", "пол"))
        A("   %-28s %12.0f %12.0f" % ("control  (ярусы как есть)", c_inc, c_fl))
        A("   %-28s %12.0f %12.0f" % ("c050     (ярусы как есть)", c050_i, c050_f))
        A("   %-28s %12.0f %12.0f" % ("flat100  (ярусы выключены)", f100_i, f100_f))
        A("   %-28s %12.0f %12.0f" % ("flat050  (ярусы выключены)", f050_i, f050_f))
        A("   ЭФФЕКТ УКОРАЧИВАНИЯ при живых ярусах:      %+.0f" % eff_live)
        A("   ЭФФЕКТ УКОРАЧИВАНИЯ при выключенных:       %+.0f" % eff_flat)
        if eff_live:
            share = abs(eff_live - eff_flat) / abs(eff_live)
            A("   РАЗНОСТЬ РАЗНОСТЕЙ (цена ярусов):          %+.0f, это %.0f%% эффекта"
              % (eff_flat - eff_live, 100.0 * share))
            A("   ПРЕДСКАЗАНИЕ T-388 было: меньше трети. %s"
              % ("СБЫЛОСЬ." if share < 1.0 / 3 else
                 "НЕ СБЫЛОСЬ - значит рычаг во многом про правило выхода."))
    else:
        A("КВАДРАТ ЯРУСОВ НЕПОЛОН: нет рук %s"
          % ", ".join(k for k in ("flat100", "flat050", "c050") if k not in got))

    # --- 5. ЦЕЛЬ ВЫХОДА ---------------------------------------------------
    A("")
    if "c050tp" in got and "c050" in got:
        tp_i, tp_f, _ = _money(*got["c050tp"])
        c050_i, c050_f, _ = _money(*got["c050"])
        A("ЦЕЛЬ ВЫХОДА КАК ТРЕТЬЯ ОСЬ: сжимать ли её вместе с лестницей.")
        A("   c050   (цель как у чемпиона): доход %10.0f пол %9.0f дп %7.3f"
          % (c050_i, c050_f, c050_i / c050_f))
        A("   c050tp (цель тоже вдвое)   : доход %10.0f пол %9.0f дп %7.3f"
          % (tp_i, tp_f, tp_i / tp_f))
        A("   ВЕРДИКТ: сжимать цель %s (%+.0f дохода, %+.0f пола)"
          % ("СТОИТ" if tp_i / tp_f > c050_i / c050_f else "НЕ СТОИТ",
             tp_i - c050_i, tp_f - c050_f))

    # --- 6. СТОРОЖ НЕПУСТОТЫ ----------------------------------------------
    A("")
    A("ГЛУБИНА, ОБОРОТ И ВИСЯКИ (сторож непустоты и настоящая цена оборота):")
    A("   %-9s %5s %5s %10s %8s %16s" % ("рука", "кап", "макс", "ордеров",
                                         "x контр", "висяков >720ч"))
    ref = _cap_of(arms["control"])
    ctrl_orders = T379.depth_and_hang(got["control"][1], ref, ref)["orders"] or 1
    for name in sorted(got, key=lambda x: (wanted_c(x), x)):
        d = T379.depth_and_hang(got[name][1], _cap_of(arms[name]), ref)
        A("   %-9s %5d %5d %10d %8.2f %8d (%5.2f%%)"
          % (name, d["cap"], d["max"], d["orders"], d["orders"] / ctrl_orders,
             d["hang"], 100.0 * d["hang_share"]))
    A("ОБОРОТ СЧИТАЕТСЯ ОРДЕРАМИ: колонка 'сделок' денежной таблицы равна числу")
    A("КОРЗИН, и для рычага, меняющего геометрию лестницы, читается наоборот.")
    A("Проскальзывание в карточках НЕ оплачено - оборот есть неоплаченный счёт.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T388_band_%s.txt" % symbol.upper())
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t388] ->", out)
    return 0


def _leg_band(symbol: str, profile: str = "robo"):
    """Сырьё ноги для свода."""
    got, arms, _ = _collect(symbol, profile)
    if "control" not in got:
        return None
    c_inc, c_fl, _ = _money(*got["control"])
    out = {}
    for name, (m, cyc) in got.items():
        i, f, _ = _money(m, cyc)
        p_i = 100.0 * (i - c_inc) / c_inc if c_inc > 0 else float("nan")
        p_f = 100.0 * (f - c_fl) / c_fl
        idx, word = price_index(p_i, p_f)
        out[name] = {"c": wanted_c(name), "inc": i, "floor": f, "p_inc": p_i,
                     "p_fl": p_f, "idx": idx, "word": word, "dp": i / f,
                     "cycles": m.get("cycles") or 0}
    out["_ctrl"] = {"inc": c_inc, "floor": c_fl, "dp": c_inc / c_fl,
                    "cycles": got["control"][0].get("cycles") or 0}
    return out


ORDER = ("c025", "c035", "c050", "c070", "c140", "c200")


def summary(profile: str = "robo") -> int:
    import rank_signal as RS
    L = []
    A = L.append
    A("T-388 СВОД ПО ПОЛОСЕ ДАЛЬНОБОЙНОСТИ, окно %s..%s, депозит %d, книга %s"
      % (DATE_FROM, DATE_TO, DEPOSIT, profile))
    A("ХОЛДАУТ (гипотезу не рождали): %s" % ", ".join(HOLDOUT))
    A("МОСТ (родил гипотезу, в заголовочный счёт НЕ входит): %s" % ", ".join(BRIDGE))
    A("")
    legs = {}
    for sym in LEGS:
        try:
            b = _leg_band(sym, profile)
        except Exception as e:
            print("[t388] %s: %r" % (sym, e), flush=True)
            b = None
        if b:
            legs[sym] = b
    if not legs:
        print("[t388] нечего сводить")
        return 1

    A("ПРОВЕРКА ЭТАЛОНА: держится ли инвариантность доход/пол к размеру лота.")
    A("Если держится - доход/пол ЕСТЬ доход при равном капитале, и спор про")
    A("судью закрыт измерением, а не доводом.")
    A("   %-9s %13s %13s %14s" % ("нога", "сдвиг lot_x2", "сдвиг lot_x3", "вывод"))
    inv_ok = 0
    for sym in sorted(legs):
        b = legs[sym]
        s2 = b["lot_x2"]["dp"] / b["_ctrl"]["dp"] - 1.0 if "lot_x2" in b else float("nan")
        s3 = b["lot_x3"]["dp"] / b["_ctrl"]["dp"] - 1.0 if "lot_x3" in b else float("nan")
        good = [abs(x) for x in (s2, s3) if x == x]
        worst = max(good) if good else float("nan")
        ok = worst == worst and worst <= 0.10
        inv_ok += 1 if ok else 0
        A("   %-9s %+12.1f%% %+12.1f%% %14s"
          % (sym, 100 * s2, 100 * s3, "держится" if ok else "НЕ ДЕРЖИТСЯ"))
    A("   Инвариантность держится на %d ногах из %d." % (inv_ok, len(legs)))
    A("")

    A("ДОХОД против контроля (d дох%), по оси c. X - руки нет в поле:")
    A("   %-9s %5s %s" % ("нога", "", "".join("%10s" % o for o in ORDER)))
    for sym in sorted(legs):
        b = legs[sym]
        A("   %-9s %5s %s" % (sym, "мост" if sym in BRIDGE else "хол.", "".join(
            ("%+9.1f%%" % b[o]["p_inc"]) if o in b else "%10s" % "X" for o in ORDER)))
    A("")
    A("ДОХОД/ПОЛ против контроля (во сколько раз). Больше 1.000 - рука бьёт")
    A("контроль при равном капитале, то есть бьёт и лот:")
    A("   %-9s %5s %s" % ("нога", "", "".join("%10s" % o for o in ORDER)))
    beat = dict((o, 0) for o in ORDER)
    have = dict((o, 0) for o in ORDER)
    binc = dict((o, 0) for o in ORDER)
    for sym in sorted(legs):
        b = legs[sym]
        cells = []
        for o in ORDER:
            if o not in b:
                cells.append("%10s" % "X")
                continue
            # the same rule as the rest of the page: beats_capital demands a positive control; against a
            # control with dp <= 0 a ratio is not printed and nothing is counted as won (rv-shared-4 H7)
            c_dp = b["_ctrl"]["dp"]
            cells.append("%10.3f" % (b[o]["dp"] / c_dp) if c_dp > 0 else "%10s" % "n/a")
            if sym in HOLDOUT:
                have[o] += 1
                beat[o] += 1 if beats_capital(b[o]["dp"], c_dp) else 0
                binc[o] += 1 if b[o]["p_inc"] > 0 else 0
        A("   %-9s %5s %s" % (sym, "мост" if sym in BRIDGE else "хол.", "".join(cells)))
    A("   %-9s %5s %s" % ("ХОЛДАУТ", "дп", "".join(
        "%10s" % ("%d/%d" % (beat[o], have[o])) for o in ORDER)))
    A("   %-9s %5s %s" % ("ХОЛДАУТ", "дох", "".join(
        "%10s" % ("%d/%d" % (binc[o], have[o])) for o in ORDER)))
    A("ДВА СУДЬИ РЯДОМ: строка 'дп' - сколько ног холдаута бьют контроль по")
    A("доход/пол, строка 'дох' - сколько поднимают ДОХОД. Расхождение между")
    A("ними и есть цена выбора судьи, названная числом.")
    A("")

    rhos = []
    for sym in sorted(legs):
        b = legs[sym]
        xs = [b[o]["c"] for o in ORDER if o in b] + [1.0]
        ys = [b[o]["inc"] for o in ORDER if o in b] + [b["_ctrl"]["inc"]]
        if len(xs) >= 3:
            rhos.append((sym, RS.spearman(xs, ys)))
    A("МОНОТОННОСТЬ: ранговая связь дохода с c по каждой ноге. ОТРИЦАТЕЛЬНАЯ rho")
    A("значит 'короче лестница - больше денег', то есть ночной закон:")
    for sym, r in rhos:
        A("   %-9s rho %+6.3f  %s" % (sym, r, "мост" if sym in BRIDGE else "холдаут"))
    hold = [r for s, r in rhos if s in HOLDOUT]
    if hold:
        n = len(hold)
        neg = sum(1 for r in hold if r < 0)
        p = sum(math.comb(n, k) for k in range(neg, n + 1)) / (2.0 ** n)
        A("   ХОЛДАУТ: rho отрицательна на %d ногах из %d, знаковый нуль p = %.4f"
          % (neg, n, p))
        A("   Нуль биномиальный ПО НОГАМ: независимых наблюдений здесь %d, а не" % n)
        A("   число рук - руки одной ноги делят одну ленту и одно событие.")
    A("")

    A("КТО БЬЁТ ЛОТ: руки, зарабатывающие больше контроля ПРИ РАВНОМ КАПИТАЛЕ")
    A("(доход/пол выше контрольного). Критерий работает во всех четырёх")
    A("четвертях именно потому, что инвариантность проверена выше. ТОЛЬКО ХОЛДАУТ:")
    hits = 0
    for sym in sorted(legs):
        if sym not in HOLDOUT:
            continue
        b = legs[sym]
        for name in sorted(b, key=lambda x: (wanted_c(x) if x != "_ctrl" else 9, x)):
            if name == "_ctrl" or name.startswith("lot_x"):
                continue
            v = b[name]
            r = v["dp"] / b["_ctrl"]["dp"] if b["_ctrl"]["dp"] else 0.0
            if beats_capital(v["dp"], b["_ctrl"]["dp"]):
                hits += 1
                A("   %-9s %-9s дп/контр %6.3f  d дох %+8.1f%%  d пол %+8.1f%%  %s"
                  % (sym, name, r, v["p_inc"], v["p_fl"],
                     v["word"] if v["word"] else "индекс %.2f" % v["idx"]))
    if not hits:
        A("   НИ ОДНОЙ. На холдауте ни одна геометрическая рука не купила доход")
        A("   дешевле, чем его покупает простой подъём базового объёма.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T388_summary.txt")
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t388] ->", out)
    return 0


# --------------------------------------------------------------- самотест --
def self_test() -> int:
    ok = True
    base = {
        "grid_step_base_pips_buy": 14, "grid_step_base_pips_sell": 41,
        "grid_add_pips_base_buy": 13, "grid_add_pips_base_sell": 8,
        "grid_level2_add_pips_base_buy": 6, "grid_level2_add_pips_base_sell": 1,
        "grid_level_base_buy": 6, "grid_level_base_sell": 6,
        "grid_level2_start_base_buy": 0, "grid_level2_start_base_sell": 9,
        "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
        "max_lot_base_buy": 8.72, "max_lot_base_sell": 12.65,
        "take_proffit_base_pips_buy": 13, "take_proffit_base_pips_sell": 3,
        "take_proffit_level1_base_buy": 0, "take_proffit_level1_base_sell": 4,
        "take_proffit_level1_corr_base_buy": 2, "take_proffit_level1_corr_base_sell": 0,
        "take_proffit_level2_base_buy": 0, "take_proffit_level2_base_sell": 0,
        "take_proffit_level3_base_buy": 0, "take_proffit_level3_base_sell": 0,
        "lots_base_buy": 0.01, "lots_base_sell": 0.01,
        "spread_pad_pips": 0.30,
    }

    # 1. полоса попадает в заказанное c с точностью лучше допуска
    for c in BAND + (0.5,):
        arm, _ = reach_arm(base, c)
        got = achieved(base, arm)
        if abs(got - c) > BAND_TOL * max(c, 1.0):
            print("САМОТЕСТ 1 ПРОВАЛ: c=%.2f, достигнуто %.3f" % (c, got))
            ok = False

    # 2. ЧИСЛО КОЛЕН И ИХ НОМЕРА НЕ ТРОГАЮТСЯ - в этом весь смысл полосы
    for c in BAND:
        arm, _ = reach_arm(base, c)
        for f in ("max_open_orders_base", "grid_level_base",
                  "grid_level2_start_base", "max_lot_base"):
            for side in ("buy", "sell"):
                k = "%s_%s" % (f, side)
                if arm.get(k) != base.get(k):
                    print("САМОТЕСТ 2 ПРОВАЛ: c=%.2f тронула %s (%s -> %s)"
                          % (c, k, base.get(k), arm.get(k)))
                    ok = False

    # 3. ПОДСАЖЕННАЯ ПОЛОМКА: если бы руки не меняли дальнобойность,
    #    полоса была бы плоской - прибор обязан видеть РАЗНЫЕ значения
    reaches = sorted(round(T379.reach(reach_arm(base, c)[0], "buy")) for c in BAND)
    if len(set(reaches)) != len(BAND):
        print("САМОТЕСТ 3 ПРОВАЛ: полоса вырождена", reaches)
        ok = False
    if reaches != sorted(reaches):
        print("САМОТЕСТ 3b ПРОВАЛ: полоса немонотонна", reaches)
        ok = False

    # 4. выключение ярусов. У ЭТОГО конфига (чемпион AUDCAD) схема УЖЕ
    #    плоская: на buy порог ноль, на sell поправка ноль, - потому T-379
    #    и намерил на AUDCAD сдвиг цели 0.0 на всех руках. Значит проверка
    #    делится надвое: на плоской схеме выключение обязано не менять
    #    НИЧЕГО, а на живой - менять.
    fl = flat_tier(base)
    for side in ("buy", "sell"):
        for n in (2, 8, 14):
            if T379.tp_target(base, side, n) != T379.tp_target(fl, side, n):
                print("САМОТЕСТ 4 ПРОВАЛ: у плоской схемы выключение что-то сдвинуло",
                      side, n)
                ok = False
    live = dict(base)          # живой ярус, как у чемпиона CADCHF: l1=2, corr=-1
    live["take_proffit_level1_base_sell"] = 2
    live["take_proffit_level1_corr_base_sell"] = -1
    if T379.tp_target(live, "sell", 8) == T379.tp_target(base, "sell", 8):
        print("САМОТЕСТ 4b ПРОВАЛ: живой ярус не отличается от плоского")
        ok = False
    lf = flat_tier(live)
    if T379.tp_target(lf, "sell", 2) != T379.tp_target(lf, "sell", 12):
        print("САМОТЕСТ 4c ПРОВАЛ: выключенный ярус всё ещё зависит от колена")
        ok = False
    if T379.tp_target(lf, "sell", 8) != T379.tp_target(base, "sell", 8):
        print("САМОТЕСТ 4d ПРОВАЛ: выключение не вернуло схему к базовой цели")
        ok = False

    # 5. c050tp двигает цель выхода, а c050 - нет (это и есть разведение осей)
    a50, _ = reach_arm(base, 0.5)
    atp = scale_tp(a50, 0.5)
    if a50.get("take_proffit_base_pips_buy") != base.get("take_proffit_base_pips_buy"):
        print("САМОТЕСТ 5 ПРОВАЛ: c050 тронула цель выхода")
        ok = False
    if atp.get("take_proffit_base_pips_buy") >= base.get("take_proffit_base_pips_buy"):
        print("САМОТЕСТ 5b ПРОВАЛ: c050tp не сжала цель выхода")
        ok = False

    # 6. ПОДСАЖЕННАЯ ПОЛОМКА в проверке 1: рука с заведомо промахнувшейся
    #    дальнобойностью обязана быть отсеяна
    liar = dict(base)
    liar["grid_step_base_pips_buy"] = 3
    if abs(achieved(base, liar) - 1.0) <= BAND_TOL:
        print("САМОТЕСТ 6 ПРОВАЛ: промах дальнобойности не замечен")
        ok = False

    # 7. пол разрешения ловит слишком мелкий шаг
    if not T379.below_floor({"grid_step_base_pips_buy": 2,
                             "grid_step_base_pips_sell": 41}, 0.30):
        print("САМОТЕСТ 7 ПРОВАЛ: пол разрешения не сработал")
        ok = False

    # 8. холдаут и ноги-источники не пересекаются нигде, кроме моста
    bad = set(HOLDOUT) & set(DISCOVERY)
    if bad:
        print("САМОТЕСТ 8 ПРОВАЛ: нога и родила гипотезу, и судит её:", sorted(bad))
        ok = False
    if not set(BRIDGE) <= set(DISCOVERY):
        print("САМОТЕСТ 8b ПРОВАЛ: мост обязан быть из ног-источников")
        ok = False

    # 9. СОВМЕСТНАЯ ПОДГОНКА, и это путь, найденный планированием 21.09.
    #    Нога, у которой почти вся дальнобойность сделана РОСТОМ (базовый шаг
    #    4 пипса, как у EURCAD buy): короткий конец полосы обязан не проваливать
    #    шаг ниже пола, а добирать цель ростом, и обязан это ПОМЕТИТЬ.
    thin = dict(base)
    thin["grid_step_base_pips_buy"] = 4
    thin["grid_add_pips_base_buy"] = 10
    thin["grid_level2_add_pips_base_buy"] = 0
    floor = T379.STEP_FLOOR_IN_PADS * 0.30        # 3.0 пипса
    for c in (0.35, 0.50):
        arm, mk = reach_arm(thin, c, floor)
        step = float(arm.get("grid_step_base_pips_buy") or 0)
        got = T379.reach(arm, "buy") / T379.reach(thin, "buy")
        if step < floor:
            print("САМОТЕСТ 9 ПРОВАЛ: c=%.2f уронила шаг до %.0f при поле %.1f"
                  % (c, step, floor))
            ok = False
        if abs(got - c) > BAND_TOL:
            print("САМОТЕСТ 9b ПРОВАЛ: c=%.2f, достигнуто %.3f" % (c, got))
            ok = False
        if mk.get("buy") != "форма":
            print("САМОТЕСТ 9c ПРОВАЛ: c=%.2f поехала формой и не пометилась (%r)"
                  % (c, mk))
            ok = False
    #    и метка обязана НЕ ставиться там, где форма сохранена
    _, mk_ok = reach_arm(base, 1.4, floor)
    if mk_ok:
        print("САМОТЕСТ 9d ПРОВАЛ: форма цела, а метка стоит:", mk_ok)
        ok = False
    #    ПОДСАЖЕННАЯ ПОЛОМКА: доля роста обязана РАЗЛИЧАТЬ формы
    flat_like = dict(thin)
    flat_like["grid_add_pips_base_buy"] = 0
    if abs(growth_share(flat_like, "buy") - growth_share(thin, "buy")) < 0.3:
        print("САМОТЕСТ 9e ПРОВАЛ: доля роста не различает ровную и растущую")
        ok = False

    # 10. ЛОТОВЫЙ ЭТАЛОН обязан трогать ТОЛЬКО базовый объём: иначе он
    #     перестаёт быть эталоном и становится ещё одним рычагом.
    lot2 = scale_lot(base, 2.0)
    if lot2.get("lots_base_buy") != round(2.0 * base["lots_base_buy"], 2):
        print("САМОТЕСТ 10 ПРОВАЛ: лот не удвоился")
        ok = False
    for k in base:
        if k.startswith("lots_base_"):
            continue
        if lot2.get(k) != base.get(k):
            print("САМОТЕСТ 10b ПРОВАЛ: лотовая рука тронула %s" % k)
            ok = False
    if abs(T379.reach(lot2, "buy") - T379.reach(base, "buy")) > 1e-9:
        print("САМОТЕСТ 10c ПРОВАЛ: лотовая рука сдвинула дальнобойность")
        ok = False
    if lot2.get("max_lot_base_buy") != base.get("max_lot_base_buy"):
        print("САМОТЕСТ 10d ПРОВАЛ: тронут потолок лота, а он коэффициент")
        ok = False
    #     и лотовые руки обязаны ПРОХОДИТЬ отбор jobs_for, а не вылетать по
    #     проверке дальнобойности, которая к ним не относится
    if abs(achieved(base, lot2) - 1.0) > 1e-9:
        print("САМОТЕСТ 10e ПРОВАЛ: у лотовой руки уехала дальнобойность")
        ok = False

    print("САМОТЕСТ T-388:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=16)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--fill", action="store_true",
                    help="досчитать только руки, которых нет в каталоге")
    ap.add_argument("--only", default="",
                    help="со --run: только эти руки (через запятую) и контроль; семейство каталога - NEVOD_T388_PREFIX (T-527)")
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.summary:
        return summary(a.profile)
    if not a.symbol:
        print("нужен --symbol (ноги: %s), либо --summary" % ", ".join(LEGS))
        return 2
    if a.plan:
        return plan(a.symbol, a.profile)
    if a.report:
        return report(a.symbol, a.profile)
    if a.fill:
        miss = missing(a.symbol, a.profile)
        if not miss:
            print("[t388] %s: все руки на месте" % a.symbol)
            return 0
        return run(a.symbol, a.profile, a.remote_max_workers, only=miss)
    if a.run:
        only = [x.strip() for x in a.only.split(",") if x.strip()]
        return run(a.symbol, a.profile, a.remote_max_workers, only=only or None)
    print("укажи --plan, --run или --self-test")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
