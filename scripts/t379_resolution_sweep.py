# -*- coding: utf-8 -*-
"""T-379: РАЗРЕШЕНИЕ ПРОТИВ ДАЛЬНОБОЙНОСТИ - расцепить две величины, которые у
нас всю жизнь были одной ручкой.

ЗАЧЕМ. Брокер не ограничивает ничего: у всех 59 спецификаций BrokerR-ECN шаг
лота 0.01, максимум 500, stops_level и freeze_level НОЛЬ. Шаг сетки у нас
искался широко (4..48 пипсов при паде книги 0.30), а ПОТОЛОК КОЛЕН не искался
НИ РАЗУ: max_open_orders равен 15 у всех 36 сторон 18 чемпионов, у всех 3071
карточки пулов и у 800 карточек V9.

Дальнобойность лестницы есть сумма её шагов. Пока колена приколочены к
пятнадцати, мелкий шаг НЕИЗБЕЖНО укорачивает достижимость - поиск не мог
купить разрешение, не продав дальнобойность, и потому мелкий шаг никогда не
платил. Расцепить их можно только отпустив потолок.

ПРЕОБРАЗОВАНИЕ, КОТОРОЕ ЗДЕСЬ ПРОВЕРЯЕТСЯ. Все расстояния в пипсах делятся на
k, все НОМЕРА колен умножаются на k, лотовый кап делится на k:
    grid_step_base_pips / k      (базовый шаг)
    grid_add_pips / k            (прибавка к шагу за колено - шаг РАСТЁТ с
                                  глубины grid_level, и без этой правки
                                  дальнобойность не сохранится)
    grid_level2_add_pips / k
    grid_level * k               (с какого колена шаг начинает расти)
    mult_start * k               (с какого колена работает множитель)
    multi_lots_level2_start * k
    max_open_orders * k
    max_lot / k                  (кап - КОЭФФИЦИЕНТ при lots_base, поэтому
                                  деление сохраняет суммарную экспозицию)
Идея в том, чтобы дальнобойность и экспозиция остались прежними, а разрешение
выросло в k раз.

ЧЕГО ПРЕОБРАЗОВАНИЕ НЕ СОХРАНЯЕТ, И ЭТО НАЗВАНО ДО ПРОГОНА: пипсы в конфиге
целые, поэтому при k=4 шаг 14 превращается в 4 (не 3.5), и дальнобойность
уезжает. Прибор СЧИТАЕТ отклонение дальнобойности и печатает его; рука с
отклонением больше DEVIATION_MAX в поле не ставится - иначе мы измерим не
разрешение, а случайно изменившуюся достижимость.

ДВЕ РУКИ-РАЗЛОЖЕНИЯ, без них преобразование не прочитать:
  knees_x2 - удвоен ТОЛЬКО потолок колен: отвечает, сколько стоит сама
             дальнобойность;
  step_d2  - вдвое мельче ТОЛЬКО шаг: это то, что поиск умел и раньше, то есть
             разрешение, купленное ценой достижимости.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362           # noqa: E402

DATE_FROM, DATE_TO = T362.DATE_FROM, T362.DATE_TO
DEPOSIT = T362.DEPOSIT
STUDY = "t379_resolution"

#: ЛИНЕЙНЫЕ расстояния в пипсах - делятся на k
PIP_FIELDS = ("grid_step_base_pips",)
#: КОЭФФИЦИЕНТЫ РОСТА шага - делятся на k В КВАДРАТЕ, и это не описка.
#: Шаг растёт линейно с колена grid_level, поэтому дальнобойность несёт
#: КВАДРАТИЧНЫЙ член add * m^2 / 2, где m - число колен после порога роста.
#: При m -> k*m этот член сохраняется только если add -> add / k^2.
#: Найдено 20.09 самопроверкой ДО прогона: деление на k давало отклонение
#: дальнобойности +47.4% на сцене AUDCAD, то есть рука мерила бы не разрешение,
#: а случайно выросшую достижимость.
#: T-525 (dw-12 C-F1): the third tier of the step schedule grows like the first two, so its growth is divided by k^2 too; flatten() zeroes it with the others
GROWTH_FIELDS = ("grid_add_pips_base", "grid_level2_add_pips_base", "grid_level3_add_pips_base")
#: номера колен - умножаются на k
#: grid_level2_start_base ОБЯЗАТЕЛЕН в этом списке, и его пропуск стоил мини-прогона
#: 20.09: советник в своём OnInit требует, чтобы это поле было нулём ЛИБО строго
#: больше grid_level. На стороне buy у чемпиона оно ноль, поэтому в дампе не
#: бросалось в глаза, а на sell равно 9 - и когда grid_level уехал с 6 на 12,
#: конфиг стал невалиден, и три руки из пяти отказали за две секунды.
#: T-525 (dw-12 C-F1): grid_level3_base (third tier start, must stay 0 or above grid_level2_start - the EA refuses it otherwise) and grid_stop_base (the knee where the
#: step stops growing) are knee numbers too; left unscaled the "x2" arm was 1.5x COARSER on a grid_stop side and the gate passed it (the fit raised the base step 14 -> 21).
#: t384_clean_resolution.KNEE_FIELDS already lists both. No champion card carries either today (22 of 22 are 0), so no published reach was built on the omission.
IDX_FIELDS = ("grid_level_base", "grid_level2_start_base", "grid_level3_base", "grid_stop_base", "mult_start_base",
              "multi_lots_level2_start_base", "max_open_orders_base")
DEVIATION_MAX = 0.10      # 10% отклонения дальнобойности - потолок годности
#: ПОЛ РАЗРЕШЕНИЯ, приёмка T-379 п.2, не выполненная в первом заходе.
#: Шаг сетки обязан превышать цену одного круга не меньше чем во столько раз.
#: Круг платит спред книги один раз (вход по одной стороне, выход по другой),
#: поэтому цена круга в пипсах равна паду книги. Десять - это НАЗВАННОЕ до
#: прогона число, а не подогнанное: при паде robo 0.30 оно даёт пол 3 пипса,
#: и под него не проходят ровно те руки, где tr_k4 упёрся в шаг 1 пипс.
STEP_FLOOR_IN_PADS = 10.0


def _g(cfg: dict, name: str, side: str, default=0):
    v = cfg.get("%s_%s" % (name, side))
    return default if v is None else v


def _ladder(cfg: dict, side: str):
    """The engine's own step settings for one side, for engine.tiers.grid_step_pips.

    WHY THE ENGINE FUNCTION AND NOT A WALK OF OUR OWN (rv-shared-2 F01, dw-05):
    the walk this file used to carry knew only tier 1 (grid_level / grid_add_pips)
    while the engine also applies tier 2 (grid_level2_start, ON by config default
    at 10 / +6), tier 3 and the grid_stop cap. On an AUDCAD-shaped sell side with
    tier 2 at knee 9 the old walk said 911 pips, the engine 715, and the deviation
    gate passed an arm whose real reach moved +15.7%. A key missing from `cfg`
    reads as 0 (tier off), as before - note that SupervisorConfig's own default
    for tier 2 is ON (10 / +6), so a dict that lacks the key describes a ladder
    the engine would NOT run (dw-05 could not check card configs: no run_catalog).
    """
    import types
    return types.SimpleNamespace(
        grid_step=float(_g(cfg, "grid_step_base_pips", side)),
        grid_level=int(_g(cfg, "grid_level_base", side) or 0),
        grid_value=float(_g(cfg, "grid_add_pips_base", side)),
        grid_level2=int(_g(cfg, "grid_level2_start_base", side) or 0),
        grid_level2_add_pips=float(_g(cfg, "grid_level2_add_pips_base", side)),
        grid_level3=int(_g(cfg, "grid_level3_base", side) or 0),
        grid_level3_add_pips=float(_g(cfg, "grid_level3_add_pips_base", side)),
        grid_stop=int(_g(cfg, "grid_stop_base", side) or 0))


def _steps(cfg: dict, side: str) -> list:
    """[(knee, step in pips)] for knees 2..max_open_orders: the distance from
    the previous rung to this one, as the engine computes it."""
    from python_bridge.engine.tiers import grid_step_pips
    s = _ladder(cfg, side)
    n = int(_g(cfg, "max_open_orders_base", side) or 0)
    return [(knee, max(float(grid_step_pips(s, knee)), 0.0)) for knee in range(2, n + 1)]


def reach(cfg: dict, side: str) -> float:
    """Дальнобойность лестницы в пипсах: сумма всех шагов до потолка колен.

    Шаг каждого колена берётся из движка (engine.tiers.grid_step_pips): ярус 1
    (grid_level), ярус 2 (grid_level2_start), ярус 3 и потолок grid_stop -
    первое колено дистанции не стоит.
    """
    return float(sum(st for _k, st in _steps(cfg, side)))


def below_floor(cfg: dict, pad: float) -> list:
    """Sides whose grid step is too fine to pay for itself, given the book's pad.

    T-379 asked for this in its own acceptance ("name the resolution floor in
    pips BEFORE the run and place no arm below it") and the first pass shipped
    without it: three tr_k4 arms landed on a base step of ONE pip - EURGBP buy,
    GBPCHF buy, NZDUSD sell - which at a robo pad of 0.30 is a grid trading
    inside three spreads. Such an arm does not measure resolution.
    """
    out = []
    floor = STEP_FLOOR_IN_PADS * float(pad or 0.0)
    if floor <= 0:
        return out
    for side in ("buy", "sell"):
        s = float(_g(cfg, "grid_step_base_pips", side) or 0)
        if s and s < floor:
            out.append((side, s, floor))
    return out


def knees_within(cfg: dict, side: str, dist: float) -> int:
    """How many rungs of this ladder stand within `dist` pips of the first one.
    Same walk as reach(), stopped at a distance instead of at the ceiling."""
    total, cnt = 0.0, 1
    for knee, st in _steps(cfg, side):
        total += st
        if total > dist:
            break
        cnt = knee
    return cnt


def _tp_tiers(cfg: dict, side: str):
    """The engine's take-profit settings for one side, for engine.tiers.tp_pips (T-520, dw05-n2).

    The seven names are the engine attributes tp_pips reads (python_bridge/engine/tiers.py:51-70);
    the config keys carry the _base suffix and a side. The int casts mirror the engine's int-typed
    fields (configs hold integer pips). A key missing from `cfg` reads as 0 (tier off), as in
    _ladder."""
    import types

    def g(name):
        return int(_g(cfg, name, side) or 0)
    return types.SimpleNamespace(
        take_proffit=g("take_proffit_base_pips"),
        take_proffit_level1=g("take_proffit_level1_base"), take_proffit_level1_corr=g("take_proffit_level1_corr_base"),
        take_proffit_level2=g("take_proffit_level2_base"), take_proffit_level2_corr=g("take_proffit_level2_corr_base"),
        take_proffit_level3=g("take_proffit_level3_base"), take_proffit_level3_fix_pips=g("take_proffit_level3_fix_pips_base"))


def tp_target(cfg: dict, side: str, order_count: int) -> float:
    """The tier take-profit in pips at `order_count` orders - the ENGINE's own function
    (engine.tiers.tp_pips, a line-for-line port of calc_take_profit::get_pips()).

    THE HAND PORT THIS REPLACES knew two tiers (dw-05 review, finding dw05-n2): at level 3
    (`take_proffit_level3_base` > 0 and order_count >= it) the engine returns
    `take_proffit_level3_fix_pips` outright, an absolute value that replaces the base plus the
    tier-1/2 corrections, so a side with tier 3 on was compared on the wrong targets (31 550 of
    90 000 probe cases differed, all at order_count >= level 3; 0 of 90 000 with tier 3 off). No
    champion side has tier 3 on (44 of 44 read 0), so no published number moved. order_count is the
    count after the new order, as in the engine."""
    from python_bridge.engine.tiers import tp_pips
    return float(tp_pips(_tp_tiers(cfg, side), order_count))


def tp_shift(base: dict, arm: dict, side: str, points: int = 24) -> float:
    """THE GUARD THIS INSTRUMENT WAS MISSING, and it is not a nicety.

    The tier take-profit is keyed to the ORDER COUNT, not to price. The
    resolution transformation multiplies every knee NUMBER by k, so at the same
    price distance the arm stands on knee k*n while the control stands on knee
    n - and reads a completely different exit target off the same schedule.
    Measured 20.09 on the five legs of this task: on four of them the schedule
    depends on the knee number, and on EURGBP sell the target at full reach
    moves from -15 to -45 pips. Such an arm is not "the same recipe at higher
    resolution"; it is a different exit rule wearing the same name.

    Returned: the largest gap in pips between the arm's exit target and the
    control's, sampled along the CONTROL's reach. Zero means the schedule is
    flat in the knee number (AUDCAD) and the arm is clean.
    """
    r = reach(base, side)
    if r <= 0:
        return 0.0
    worst = 0.0
    for i in range(1, points + 1):
        d = r * i / points
        a = tp_target(arm, side, knees_within(arm, side, d))
        b = tp_target(base, side, knees_within(base, side, d))
        worst = max(worst, abs(a - b))
    return worst


def exposure(cfg: dict, side: str, dist: float, lots_base: float = 0.01) -> float:
    """Lots standing open once price has moved `dist` pips against the basket.

    The lot cap is a COEFFICIENT at lots_base (T-180), so the cap here is
    max_lot_base * lots_base. lots_base itself cancels out of every ratio, and
    0.01 is only a scale.
    """
    ms = int(_g(cfg, "mult_start_base", side, 1) or 1)
    mult = float(cfg.get("multi_lots_factor_base_%s" % side) or 1.0)
    cap = float(_g(cfg, "max_lot_base", side, 0) or 0) * lots_base
    n = int(_g(cfg, "max_open_orders_base", side, 0) or 0)
    step_of = dict(_steps(cfg, side))           # the engine's step per knee, all tiers
    lot, d, cum = lots_base, 0.0, 0.0
    for knee in range(1, n + 1):
        if knee >= ms:
            lot = lot * mult
        if knee > 1:
            d += step_of[knee]
        if d > dist:
            break
        cum += min(lot, cap) if cap else lot
    return cum


def floating_loss(cfg: dict, side: str, dist: float, lots_base: float = 0.01) -> float:
    """Floating loss (lots x pips) once price has moved `dist` against the basket.

    THIS IS THE QUANTITY CAPITAL IS CHARGED FOR, and it is not the same as the
    sum of lots: an order opened close to the current price carries almost no
    floating loss, and a denser ladder puts more of its lots close. Measuring
    the promise "exposure is conserved" by the LOT SUM overstates the mismatch
    for exactly that reason - checked 21.09 on AUDCAD buy, where tr_k2 shows a
    40% gap in lots but 0.95..1.09 of the control's floating loss past the
    shallow end, while tr_k4 shows 1.31..2.10 and is genuinely heavier.
    """
    ms = int(_g(cfg, "mult_start_base", side, 1) or 1)
    mult = float(cfg.get("multi_lots_factor_base_%s" % side) or 1.0)
    cap = float(_g(cfg, "max_lot_base", side, 0) or 0) * lots_base
    n = int(_g(cfg, "max_open_orders_base", side, 0) or 0)
    step_of = dict(_steps(cfg, side))           # the engine's step per knee, all tiers
    lot, d, loss = lots_base, 0.0, 0.0
    for knee in range(1, n + 1):
        if knee >= ms:
            lot = lot * mult
        if knee > 1:
            d += step_of[knee]
        if d > dist:
            break
        loss += (min(lot, cap) if cap else lot) * (dist - d)
    return loss


def risk_shift(base: dict, arm: dict, side: str, points: int = 24,
               skip_shallow: float = 0.15) -> float:
    """The exposure promise judged on FLOATING LOSS instead of on the lot sum.

    The shallowest part of the reach is skipped on purpose and the amount is
    named: there the whole difference is ONE lot quantum (the control holds
    0.01 and the arm's second rung has not opened yet), which no transformation
    can remove while lots_base sits at the broker's minimum. Beyond it the
    comparison is meaningful, and that is where a real breach would show.
    """
    r = reach(base, side)
    if r <= 0:
        return 0.0
    worst = 0.0
    for i in range(1, points + 1):
        f = i / points
        if f < skip_shallow:
            continue
        d = r * f
        b = floating_loss(base, side, d)
        if b <= 0:
            continue
        worst = max(worst, abs(floating_loss(arm, side, d) - b) / b)
    return worst


def exposure_shift(base: dict, arm: dict, side: str, points: int = 24) -> float:
    """THE SECOND THING THE TRANSFORMATION PROMISES AND DOES NOT DELIVER.

    Dividing max_lot by k is supposed to keep total exposure fixed, and in the
    CAPPED part of the ladder it does. But the shallow part runs on
    lots_base * mult^n, which the transformation does not touch, so k times as
    many rungs stand in the same stretch of price at the same lot sizes.
    Measured 20.09 on AUDCAD: at 100 pips of adverse move tr_k4 holds 1.93x the
    control's lots and tr_k2 holds 0.71x; at full reach every arm holds 1.10x to
    1.33x. Exposure is not conserved, it is merely redistributed - and capital
    is charged for the worst point, not the average.

    Returned: the largest RELATIVE gap in exposure along the control's reach,
    so 0.0 is exact conservation and 0.93 means "held almost twice as much".
    """
    r = reach(base, side)
    if r <= 0:
        return 0.0
    worst = 0.0
    for i in range(1, points + 1):
        d = r * i / points
        b = exposure(base, side, d)
        if b <= 0:
            continue
        worst = max(worst, abs(exposure(arm, side, d) - b) / b)
    return worst


def transform(cfg: dict, k: int, pips: bool = True, idx: bool = True,
              cap: bool = True) -> dict:
    """Преобразование разрешения. Флаги позволяют собрать руки-разложения."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        if pips:
            for f in PIP_FIELDS:
                key = "%s_%s" % (f, side)
                v = out.get(key)
                if v:
                    out[key] = max(1, int(round(float(v) / k)))
            for f in GROWTH_FIELDS:
                key = "%s_%s" % (f, side)
                v = out.get(key)
                if v:
                    out[key] = max(1, int(round(float(v) / (k * k))))
        if idx:
            for f in IDX_FIELDS:
                key = "%s_%s" % (f, side)
                v = out.get(key)
                if v:
                    out[key] = int(round(float(v) * k))
        if cap:
            key = "max_lot_base_%s" % side
            v = out.get(key)
            if v:
                out[key] = float(v) / k
    return out


def fit_step(base: dict, arm: dict, side: str) -> dict:
    """Подогнать ЦЕЛЫЙ базовый шаг так, чтобы дальнобойность сошлась с исходной.

    Почему это нужно, а не косметика: пипсы в конфиге целые, а номера колен
    отображаются со сдвигом на единицу (m = n - level + 1 переходит в 2m - 1, а
    не в 2m). Точного деления не существует, поэтому шаг подбирается перебором
    по целым - это единственная свободная величина, входящая в дальнобойность
    ЛИНЕЙНО. Перебор мал и детерминирован, подгонки под ИСХОД здесь нет: цель
    известна заранее и равна дальнобойности контроля.
    """
    key = "grid_step_base_pips_%s" % side
    if not arm.get(key):
        return arm
    target = reach(base, side)
    if target <= 0:
        return arm
    best, best_d = arm[key], None
    # ДИАПАЗОН ОТ ЦЕЛИ, А НЕ ОТ ИСХОДНОГО ШАГА: ровной лестнице нужен шаг
    # много больше исходного (у AUDCAD 65 против 14), и первая редакция с
    # диапазоном "четыре исходных шага" его не доставала - самопроверка
    # поймала это отклонением 12.4%.
    for cand in range(1, min(4000, int(target) + 2)):
        probe = dict(arm)
        probe[key] = cand
        d = abs(reach(probe, side) - target) / target
        if best_d is None or d < best_d:
            best, best_d = cand, d
    out = dict(arm)
    out[key] = best
    return out


def flatten(base: dict, k: int = 1) -> dict:
    """ФОРМА ЛЕСТНИЦЫ КАК ОТДЕЛЬНАЯ ОСЬ (заказ оператора 20.09).

    Пока дальнобойность и разрешение были одной ручкой, рост шага
    (grid_add_pips) был единственным способом достать далеко, и потому он
    во всех наших конфигах велик: у чемпиона AUDCAD из 911 пипсов
    дальнобойности 715, то есть 78%, даёт именно рост. Когда потолок колен
    отпущен, до той же дальнобойности ведут ДВА разных пути, и они дают
    РАЗНЫЙ профиль разрешения:
      растущий шаг - густо наверху, редко в глубине;
      ровный шаг   - одинаково везде.
    Эта рука зануляет рост и добирает дальнобойность ровным шагом. Оператор
    прав: замораживать такую величину нельзя, правила игры поменялись.
    """
    out = dict(base)
    for side in ("buy", "sell"):
        for f in GROWTH_FIELDS:
            key = "%s_%s" % (f, side)
            if out.get(key):
                out[key] = 0
        if k != 1:
            key = "max_open_orders_base_%s" % side
            if out.get(key):
                out[key] = int(round(float(out[key]) * k))
            key = "max_lot_base_%s" % side
            if out.get(key):
                out[key] = float(out[key]) / k
    return _fitted(base, out)


def _fitted(base: dict, arm: dict) -> dict:
    for side in ("buy", "sell"):
        arm = fit_step(base, arm, side)
    return arm


def arms_for(base: dict) -> dict:
    return {
        "control": dict(base),
        "tr_k2": _fitted(base, transform(base, 2)),
        "tr_k4": _fitted(base, transform(base, 4)),
        # ТОЛЬКО потолок колен: сколько стоит сама дальнобойность
        "knees_x2": transform(base, 2, pips=False, cap=False),
        # ТОЛЬКО мелкий шаг: то, что поиск умел и раньше
        "step_d2": transform(base, 2, idx=False, cap=False),
        # ФОРМА как ось: ровная лестница той же дальнобойности
        "flat_k1": flatten(base, 1),
        "flat_k2": flatten(base, 2),
    }


def deviation(base: dict, arm: dict) -> float:
    """Наибольшее по сторонам относительное отклонение дальнобойности."""
    worst = 0.0
    for side in ("buy", "sell"):
        r0, r1 = reach(base, side), reach(arm, side)
        if r0 > 0:
            worst = max(worst, abs(r1 - r0) / r0)
    return worst


def catalog(symbol: str, profile: str = "robo") -> str:
    name = "T379_RESOLUTION_%s" % symbol.upper()
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def jobs_for(symbol: str, profile: str = "robo", strict: bool = True) -> dict:
    base = T362.base_config(symbol, profile)
    out = {}
    for name, cfg in arms_for(base).items():
        if name == "control":
            out[name] = cfg
            continue
        d = deviation(base, cfg)
        # РУКА, У КОТОРОЙ УЕХАЛА ДАЛЬНОБОЙНОСТЬ, МЕРИТ НЕ ТО. Кроме step_d2 -
        # она для того и сделана, чтобы дальнобойность продать.
        # РУКИ-РАЗЛОЖЕНИЯ ОБЯЗАНЫ МЕНЯТЬ ДАЛЬНОБОЙНОСТЬ - в этом их смысл, и
        # отсеивать их по отклонению нельзя. Отсев сторожит только ЧИСТОЕ
        # преобразование tr_*, которое обещает дальнобойность сохранить.
        if strict and name.startswith("tr_") and d > DEVIATION_MAX:
            print("[t379] %s %s: пропущена - дальнобойность уехала на %.1f%%"
                  % (symbol, name, 100.0 * d), flush=True)
            continue
        # ПОЛ РАЗРЕШЕНИЯ, приёмка T-379 п.2. Рука с шагом ниже пола торгует
        # внутри спреда и меряет не разрешение, а издержки; в поле она не
        # ставится по тому же правилу, что и рука с уехавшей дальнобойностью.
        # Добавлено 21.09 после того, как три таких руки (EURGBP buy, GBPCHF
        # buy, NZDUSD sell - все с шагом 1 пипс) молча уехали на ферму, и одна
        # из них держала очередь ног больше получаса.
        thin = below_floor(cfg, float(base.get("spread_pad_pips") or 0.0))
        if strict and thin:
            side, s, floor = thin[0]
            print("[t379] %s %s: пропущена - шаг %.0f на стороне %s ниже пола "
                  "разрешения %.1f пипса (пад %.2f)"
                  % (symbol, name, s, side, floor,
                     float(base.get("spread_pad_pips") or 0.0)), flush=True)
            continue
        out[name] = cfg
    return out


def plan(symbol: str, profile: str) -> int:
    base = T362.base_config(symbol, profile)
    j = jobs_for(symbol, profile)
    print("[t379] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    print("   %-10s %9s %9s %7s %7s %9s %9s %9s"
          % ("рука", "дальн.buy", "дальн.sell", "колен", "откл.",
             "цель.buy", "цель.sell", "экспоз."))
    for k in sorted(j):
        cfg = j[k]
        print("   %-10s %9.0f %9.0f %7s %6.1f%% %9.1f %9.1f %8.0f%%"
              % (k, reach(cfg, "buy"), reach(cfg, "sell"),
                 cfg.get("max_open_orders_base_buy"), 100.0 * deviation(base, cfg),
                 tp_shift(base, cfg, "buy"), tp_shift(base, cfg, "sell"),
                 100.0 * max(risk_shift(base, cfg, "buy"),
                             risk_shift(base, cfg, "sell"))))
    print("ЦЕЛЬ - на сколько пипсов уехала ЦЕЛЬ ВЫХОДА на том же расстоянии цены.")
    print("Ярусный тейк привязан к НОМЕРУ колена, а преобразование номера умножает,")
    print("поэтому ненулевой сдвиг значит: рука несёт другое правило выхода, и её")
    print("вердикт отвечает не на вопрос о разрешении. Ноль - схема плоская, чисто.")
    print("ЭКСПОЗ. - расхождение ПЛАВАЮЩЕГО УБЫТКА (лот x пипсы) на том же расстоянии")
    print("цены, а не суммы лотов: капитал платит именно за него, и ордер, открытый")
    print("рядом с ценой, почти ничего не стоит. Мелкая часть дальнобойности (15%)")
    print("пропущена намеренно - там вся разница есть ОДИН квант лота, и убрать её")
    print("нельзя, пока lots_base равен минимуму брокера. Ноль - обещание сдержано.")
    pad = float(base.get("spread_pad_pips") or 0.0)
    thin = [(name, below_floor(j[name], pad)) for name in sorted(j)]
    thin = [(n, b) for n, b in thin if b]
    if pad and thin:
        print("НИЖЕ ПОЛА РАЗРЕШЕНИЯ (пад книги %.2f пипса, пол %.1f пипса):"
              % (pad, STEP_FLOOR_IN_PADS * pad))
        for name, bad in thin:
            for side, s, floor in bad:
                print("   %-10s %-5s шаг %.0f при поле %.1f - рука меряет не разрешение"
                      % (name, side, s, floor))
    elif pad:
        print("ПОЛ РАЗРЕШЕНИЯ: все руки выше (пад %.2f, пол %.1f пипса)."
              % (pad, STEP_FLOOR_IN_PADS * pad))
    return 0


def run(symbol: str, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, profile)
    if len(j) < 2:
        print("[t379] %s: рук меньше двух - нога пропущена" % symbol)
        return 0
    cat = catalog(symbol, profile)
    widest = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[widest],
        ["grid_step_base_pips_*", "grid_add_pips_*", "grid_level_*",
         "mult_start_*", "multi_lots_level2_start_*", "max_open_orders_*",
         "max_lot_*", "grid_level2_add_pips_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-379", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "разрешение лестницы при сохранённой дальнобойности"})
    print("[t379] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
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


#: a basket alive longer than this is a hang, not a censored tail (T-361)
HANG_HOURS = 720.0


def depth_and_hang(cycles: list, cap: int, ref_cap: int) -> dict:
    """NON-EMPTINESS WATCHDOG plus the hang share, named 20.09 by the operator
    as the two judges the money columns cannot replace.

    A hand that raises the knee ceiling to `cap` PROVES the lever fired only by
    a basket that actually went past `ref_cap` - the control's own ceiling. If
    the deepest basket of a 30-knee hand still stops at 15, the extra knees were
    never reached and the run measured nothing; that is a FAILURE of the run,
    not a result, and the table must say so instead of printing a money verdict.

    The second judge is where the mechanism is expected to show at all: a denser
    ladder walks break-even after price more smoothly, so income may stay put
    while the share of baskets living past `HANG_HOURS` falls. Income unchanged
    with fewer hangs IS the finding.
    """
    lv = [c.get("levels") for c in cycles or []]
    lv = [x for x in lv if isinstance(x, int)]
    n = len(lv)
    deeper = sum(1 for x in lv if x > ref_cap)
    hang = sum(1 for c in cycles or []
               if isinstance(c.get("lifetime_hours"), (int, float))
               and c["lifetime_hours"] > HANG_HOURS)
    fired = None
    if cap > ref_cap:
        fired = deeper > 0
    return {"n": n, "max": max(lv) if lv else 0, "deeper": deeper,
            "deeper_share": (deeper / n) if n else 0.0,
            "hang": hang, "hang_share": (hang / n) if n else 0.0,
            "cap": cap, "fired": fired, "orders": sum(lv)}


def _cap_of(cfg: dict) -> int:
    return max(int(_g(cfg, "max_open_orders_base", s, 0) or 0)
               for s in ("buy", "sell"))


def report(symbol: str, profile: str = "robo") -> int:
    from edge_columns import card_cycles
    from verdict_table import render
    cat = catalog(symbol, profile)
    rows = T362._rows(cat)
    if not rows:
        print("[t379] карточек нет: %s" % cat)
        return 1
    if not any(n == "control" for n, _m, _c in rows):
        print("[t379] нет руки control - парный вердикт невозможен")
        return 1
    # РУКА, ОТСЕЯННАЯ ВОРОТАМИ, В ВЕРДИКТ НЕ ВХОДИТ, но и не исчезает молча:
    # её карточка могла остаться от прогона, сделанного ДО того, как ворота
    # появились (так 21.09 и вышло с EURGBP tr_k4 - шаг 1 пипс, ликвидация
    # -9250 - и она попала в парный счёт, ничего про разрешение не измерив).
    # Прецедент plateau_gate: негодный сосед считается отдельно и в вердикт
    # не входит - "неисполнимый" не равно "хрупкий".
    lawful = set(jobs_for(symbol, profile))
    dropped = [n for n, _m, _c in rows if n not in lawful]
    rows = [r for r in rows if r[0] in lawful]
    full = [(n, m, card_cycles(card)) for n, m, card in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="T-379 РАЗРЕШЕНИЕ ЛЕСТНИЦЫ: %s, %s..%s, депозит %d"
                       % (symbol, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    print()
    if dropped:
        print("В ВЕРДИКТ НЕ ВОШЛИ (карточка есть, ворота руку не пускают): %s"
              % ", ".join(sorted(dropped)))
        print("Причина печатается выше строками '[t379] ... пропущена'.")
        print()
    print("ЧИТАТЬ ТАК. tr_k2 и tr_k4 - ЧИСТОЕ преобразование: разрешение вверх")
    print("в 2 и 4 раза при сохранённой дальнобойности и экспозиции. Две руки")
    print("разложения: knees_x2 удваивает ТОЛЬКО потолок колен (цена самой")
    print("дальнобойности), step_d2 мельчит ТОЛЬКО шаг (разрешение, купленное")
    print("ценой достижимости - это то, что поиск умел и раньше).")
    print("ОБОРОТ ЗДЕСЬ ГЛАВНАЯ ЦЕНА: вдвое больше колен это вдвое больше")
    print("кругов, а проскальзывание в карточках не оплачено.")

    # ДВА СУДЬИ, КОТОРЫХ ДЕНЕЖНАЯ ТАБЛИЦА НЕ ЗАМЕНЯЕТ (заказ оператора 20.09)
    arms = jobs_for(symbol, profile)
    ref_cap = _cap_of(arms["control"]) if "control" in arms else 15
    print()
    print("ГЛУБИНА, ОБОРОТ И ВИСЯКИ (сторож непустоты + настоящая цена оборота):")
    print("   %-10s %5s %5s %14s %10s %6s %14s  %s"
          % ("рука", "кап", "макс", "глубже кап_к", "ордеров", "x контр",
             "висяков >720ч", "рычаг"))
    empty = []
    ctrl_orders = None
    d_by = {}
    for name, _m, card in sorted(rows, key=lambda r: r[0]):
        cfg = arms.get(name)
        if cfg is None:
            continue
        d_by[name] = depth_and_hang(card_cycles(card), _cap_of(cfg), ref_cap)
    ctrl_orders = (d_by.get("control") or {}).get("orders") or 0
    for name in sorted(d_by):
        d = d_by[name]
        mark = "-" if d["fired"] is None else ("сработал" if d["fired"] else "НЕ СРАБОТАЛ")
        if d["fired"] is False:
            empty.append(name)
        mult = (d["orders"] / ctrl_orders) if ctrl_orders else 0.0
        print("   %-10s %5d %5d %7d (%5.2f%%) %10d %6.2f %7d (%5.2f%%)  %s"
              % (name, d["cap"], d["max"], d["deeper"], 100.0 * d["deeper_share"],
                 d["orders"], mult, d["hang"], 100.0 * d["hang_share"], mark))
    print("ЧИТАТЬ ТАК: кап_контроля = %d. Рука с большим капом обязана иметь хотя бы"
          % ref_cap)
    print("одну корзину глубже него - иначе лишние колена не были достигнуты ни разу,")
    print("и её денежный вердикт есть ПРОВАЛ ПРОГОНА, а не результат.")
    print("ОРДЕРОВ - ЭТО И ЕСТЬ ОБОРОТ, а колонка 'сделок' денежной таблицы равна")
    print("числу КОРЗИН: у густой лестницы корзин меньше, а кругов внутри каждой")
    print("больше, и по корзинам цена оборота читается ровно наоборот.")
    print("Висяк здесь = жизнь свыше 720 ч. Доход не изменился, а висяков меньше -")
    print("это и есть находка, ради которой рычаг строился.")
    if empty:
        print("ПРОВАЛ ПРОГОНА (рычаг не сработал): %s" % ", ".join(empty))

    # СДВИГ ЦЕЛИ ВЫХОДА - названный род оговорки, а не сноска мелким шрифтом
    base_cfg = arms.get("control") or {}
    dirty = []
    for name in sorted(arms):
        if name == "control":
            continue
        s = max(tp_shift(base_cfg, arms[name], "buy"),
                tp_shift(base_cfg, arms[name], "sell"))
        if s > 0.0:
            dirty.append((name, s))
    print()
    if dirty:
        print("ДОЛГ (T-384): у этой ноги ярусный тейк привязан к НОМЕРУ колена, а")
        print("преобразование номера умножает - значит руки ниже несут ДРУГОЕ")
        print("правило выхода, и их вердикт отвечает не на вопрос о разрешении:")
        for name, s in dirty:
            print("   %-10s цель выхода уехала до %.0f пипсов" % (name, s))
        print("Лечит ПЕРЕПРОГОН с пересчитанной ярусной схемой, не оговорка.")
    else:
        print("ЦЕЛЬ ВЫХОДА ЧИСТА: ярусная схема этой ноги от номера колена не")
        print("зависит, сдвиг ноль на всех руках - вердикт про разрешение честен.")
    return 0


#: the five legs of the first pass, in the order they were run
LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
#: the decomposition, read left to right: what each HALF of the lever does
ARM_ORDER = ("step_d2", "knees_x2", "tr_k2", "tr_k4", "flat_k1", "flat_k2",
             "g000", "g025", "g050", "g075")


def parse_verdict_line(line: str) -> dict:
    """One row of the money table, read back: the arm, the two halves of the
    verdict in percent, the ratio and the paired verdict word.

    Reading a table back by position is fragile, so what it must NOT do is
    guess: a line whose percentages are absent gets "-", never a zero. A zero
    would read as "income did not move", which is a different statement from
    "the number is not there", and the tally counts the two differently.
    """
    import re
    p = line.split()
    if not p or p[0] not in ARM_ORDER:
        return {}
    pct = re.findall(r"\(([+-][0-9.]+)%\)", line)
    return {"arm": p[0], "ratio": p[3] if len(p) > 3 else "-",
            "d_income": pct[0] if len(pct) > 0 else "-",
            "d_floor": pct[1] if len(pct) > 1 else "-",
            "verdict": p[-1]}


def _verdict_rows(symbol: str, profile: str = "robo") -> list:
    from edge_columns import card_cycles
    from verdict_table import render
    lawful = set(jobs_for(symbol, profile))
    rows = [r for r in T362._rows(catalog(symbol, profile)) if r[0] in lawful]
    if not rows:
        return []
    full = [(n, m, card_cycles(c)) for n, m, c in rows]
    out = []
    for line in render(full, DATE_TO, DEPOSIT, title="x").splitlines():
        r = parse_verdict_line(line)
        if r:
            out.append(r)
    return out


def summary(profile: str = "robo", legs=LEGS) -> int:
    """THE DECOMPOSITION ACROSS LEGS - the table the whole field was built for.

    A single leg cannot say whether the lever's cost sits in the finer step or
    in the released ceiling; the two halves have their own arms precisely so
    the question can be answered. Read by ARM, not by leg.
    """
    print("T-379 РАЗЛОЖЕНИЕ РЫЧАГА ПО НОГАМ: что делает КАЖДАЯ половина")
    print("окно %s..%s, депозит %d, книга %s" % (DATE_FROM, DATE_TO, DEPOSIT, profile))
    print()
    by_leg = {}
    for sym in legs:
        by_leg[sym] = {r["arm"]: r for r in _verdict_rows(sym, profile)}
    print("%-9s %-9s %10s %10s %9s  %s"
          % ("рука", "нога", "d доход%", "d пол%", "дох/пол", "вердикт"))
    tally = {}
    for arm in ARM_ORDER:
        seen = False
        for sym in legs:
            r = by_leg.get(sym, {}).get(arm)
            if not r:
                continue
            seen = True
            t = tally.setdefault(arm, {"win": 0, "n": 0, "inc_up": 0, "floor_up": 0})
            t["n"] += 1
            t["win"] += 1 if r["verdict"] == "ВЫИГРАЛА" else 0
            for key, fld in (("inc_up", "d_income"), ("floor_up", "d_floor")):
                try:
                    t[key] += 1 if float(r[fld]) > 0 else 0
                except ValueError:
                    pass
            print("%-9s %-9s %10s %10s %9s  %s"
                  % (arm, sym, r["d_income"], r["d_floor"], r["ratio"], r["verdict"]))
        if seen:
            print()
    print("ИТОГ ПО РУКАМ: выиграла в ОБЕИХ крайностях среза / ног; доход вырос; пол вырос")
    for arm in ARM_ORDER:
        t = tally.get(arm)
        if t:
            print("   %-9s %d из %d   доход вверх %d из %d   пол вверх %d из %d"
                  % (arm, t["win"], t["n"], t["inc_up"], t["n"], t["floor_up"], t["n"]))
    print()
    print("ЧИТАТЬ ТАК. Пол ВВЕРХ - плохо: это требование капитала. Рука knees_x2")
    print("отпускает ТОЛЬКО потолок колен, ничего не трогая в шаге, и отвечает на")
    print("вопрос, ради которого задача заведена. Рука step_d2 мельчит ТОЛЬКО шаг -")
    print("это то, что поиск умел и раньше, ценой дальнобойности.")
    return 0


def self_test() -> int:
    bad = []
    # сцена: шаг 14, растёт на 13 с колена 6, потолок 15 - как у AUDCAD
    base = {}
    for side in ("buy", "sell"):
        base["grid_step_base_pips_%s" % side] = 14
        base["grid_add_pips_base_%s" % side] = 13
        base["grid_level_base_%s" % side] = 6
        base["mult_start_base_%s" % side] = 4
        base["multi_lots_level2_start_base_%s" % side] = 9
        base["max_open_orders_base_%s" % side] = 15
        base["max_lot_base_%s" % side] = 8.72
        base["grid_level2_add_pips_base_%s" % side] = 0

    # 1. ДАЛЬНОБОЙНОСТЬ СЧИТАЕТСЯ, А НЕ УГАДЫВАЕТСЯ: шаг растёт с колена 6
    r = reach(base, "buy")
    hand = 14.0 * 4 + sum(14.0 + 13.0 * (k - 6 + 1) for k in range(6, 16))
    if abs(r - hand) > 1e-6:
        bad.append("дальнобойность посчитана неверно: %.1f против %.1f" % (r, hand))

    # 2. ГЛАВНЫЙ ИНВАРИАНТ: РУКА, КОТОРАЯ ПОЕДЕТ НА ФЕРМУ, сохраняет
    #    дальнобойность. Проверять надо именно её, а не сырое преобразование:
    #    первая редакция этой проверки смотрела на transform() без подгонки
    #    шага и падала на 15.1%, хотя настоящая рука сходится в пределах
    #    процента.
    t2 = arms_for(base)["tr_k2"]
    d2 = deviation(base, t2)
    if d2 > DEVIATION_MAX:
        bad.append("рука tr_k2 не сохранила дальнобойность: %.1f%%"
                   % (100.0 * d2))
    # 2а. И СЫРОЕ ПРЕОБРАЗОВАНИЕ БЕЗ ПОДГОНКИ ОБЯЗАНО ПРОМАХИВАТЬСЯ - иначе
    #     подгонка шага не нужна, и её надо убрать, а не носить мёртвой
    if deviation(base, transform(base, 2)) <= DEVIATION_MAX:
        bad.append("сырое преобразование внезапно сходится - подгонка лишняя")
    if t2["max_open_orders_base_buy"] != 30:
        bad.append("колена не удвоились: %s" % t2["max_open_orders_base_buy"])
    if transform(base, 2)["grid_step_base_pips_buy"] != 7:
        bad.append("сырой шаг не поделился: %s"
                   % transform(base, 2)["grid_step_base_pips_buy"])
    if not (7 <= t2["grid_step_base_pips_buy"] <= 14):
        bad.append("подогнанный шаг вне разумного: %s"
                   % t2["grid_step_base_pips_buy"])
    if abs(t2["max_lot_base_buy"] - 4.36) > 1e-9:
        bad.append("кап не поделился: %s" % t2["max_lot_base_buy"])
    if t2["grid_level_base_buy"] != 12 or t2["mult_start_base_buy"] != 8:
        bad.append("номера колен не умножились: %s / %s"
                   % (t2["grid_level_base_buy"], t2["mult_start_base_buy"]))

    # 3. ПОДСУНУТАЯ ПОЛОМКА: забыть про рост шага (grid_add_pips) - и
    #    дальнобойность обязана уехать, а прибор обязан это заметить
    broken = transform(base, 2)
    for side in ("buy", "sell"):
        broken["grid_add_pips_%s" % side] = base["grid_add_pips_base_%s" % side]
    if deviation(base, broken) <= DEVIATION_MAX:
        bad.append("забытый рост шага НЕ поймался - проверка дальнобойности пуста")

    # 4. РУКИ-РАЗЛОЖЕНИЯ ДЕЛАЮТ ИМЕННО ТО, ЧТО ОБЕЩАЮТ
    a = arms_for(base)
    if a["knees_x2"]["grid_step_base_pips_buy"] != 14:
        bad.append("knees_x2 тронула шаг")
    if a["knees_x2"]["max_open_orders_base_buy"] != 30:
        bad.append("knees_x2 не удвоила колена")
    if a["step_d2"]["max_open_orders_base_buy"] != 15:
        bad.append("step_d2 тронула потолок колен")
    if a["step_d2"]["grid_step_base_pips_buy"] != 7:
        bad.append("step_d2 не помельчила шаг")
    if deviation(base, a["step_d2"]) < 0.2:
        bad.append("step_d2 обязана УКОРОТИТЬ дальнобойность - в этом её смысл")

    # 5. ЦЕЛОЧИСЛЕННОСТЬ ПИПСОВ: k=4 обязан дать заметное отклонение на этой
    #    сцене, и рука должна отсеиваться, а не тихо ехать
    if deviation(base, transform(base, 4)) <= 0.0:
        bad.append("k=4 не даёт отклонения вовсе - округление не моделируется")

    # 6. ФОРМА - ОТДЕЛЬНАЯ ОСЬ: ровная рука обязана занулить рост, сохранить
    #    дальнобойность и НЕ трогать потолок колен при k=1
    f1 = a["flat_k1"]
    if f1["grid_add_pips_base_buy"] != 0:
        bad.append("flat_k1 не занулила рост шага")
    if f1["max_open_orders_base_buy"] != 15:
        bad.append("flat_k1 тронула потолок колен")
    if deviation(base, f1) > DEVIATION_MAX:
        bad.append("flat_k1 не сохранила дальнобойность: %.1f%%"
                   % (100.0 * deviation(base, f1)))
    f2 = a["flat_k2"]
    if f2["max_open_orders_base_buy"] != 30 or f2["grid_add_pips_base_buy"] != 0:
        bad.append("flat_k2 собрана неверно")
    if deviation(base, f2) > DEVIATION_MAX:
        bad.append("flat_k2 не сохранила дальнобойность: %.1f%%"
                   % (100.0 * deviation(base, f2)))

    # 7. КАЖДАЯ РУКА ОБЯЗАНА БЫТЬ ВАЛИДНОЙ ПО ПРОВЕРКЕ САМОГО СОВЕТНИКА.
    #    Это единственная проверка, которая ловит ЛЮБОЕ пропущенное поле,
    #    привязанное к номеру колена, а не только те, о которых я вспомнил.
    #    Оплачена 20.09: пропуск grid_level2_start увёл три руки из пяти в
    #    отказ за две секунды, и мини поймал это вместо ночной кампании.
    try:
        from champions import champion_card
        from python_bridge.catalog import cardfile
        from python_bridge.config import SupervisorConfig
        real = dict((cardfile.read_json(champion_card("AUDCAD")).get("config") or {}))
        real.pop("symbol", None)
        for nm, cfg in arms_for(real).items():
            c = dict(cfg)
            c.pop("symbol", None)
            probs = SupervisorConfig(symbol="AUDCAD", **c).validate()
            if probs:
                bad.append("рука %s невалидна по проверке советника: %s"
                           % (nm, "; ".join(probs)[:160]))
    except Exception as e:                                      # noqa: BLE001
        bad.append("проверка рук настоящим валидатором не отработала: %s" % e)

    # 7а. СТОРОЖ ЦЕЛИ ВЫХОДА. Оплачен 20.09 ночью: четыре ноги из пяти несут
    #     ярусный тейк, привязанный к НОМЕРУ колена, а преобразование номера
    #     умножает. Сторож обязан отличать плоскую схему от зависящей.
    flat = dict(base)                    # схема, не зависящая от колена
    for side in ("buy", "sell"):
        flat["take_proffit_base_pips_%s" % side] = 13
        flat["take_proffit_level1_base_%s" % side] = 0
        flat["take_proffit_level1_corr_base_%s" % side] = 0
    if tp_shift(flat, arms_for(flat)["tr_k2"], "buy") != 0.0:
        bad.append("плоская схема тейка объявлена уехавшей - сторож шумит")
    sloped = dict(flat)                  # схема EURGBP sell: цель 13 - 2*(n-1)
    for side in ("buy", "sell"):
        sloped["take_proffit_level1_base_%s" % side] = 2
        sloped["take_proffit_level1_corr_base_%s" % side] = -2
    sh = tp_shift(sloped, arms_for(sloped)["tr_k2"], "buy")
    if sh < 5.0:
        bad.append("уехавшая цель выхода НЕ поймана: сдвиг %.1f пипса" % sh)
    # и в ту же дудку: рука, вовсе не трогавшая номера колен, сдвига не даёт
    if tp_shift(sloped, sloped, "buy") != 0.0:
        bad.append("конфиг сравнён сам с собой и дал ненулевой сдвиг")

    # 7б. СТОРОЖ ЭКСПОЗИЦИИ. Обещание "экспозиция сохраняется" проверяется, а
    #     не принимается на слово: на AUDCAD оно не выполняется ни на одной
    #     руке. Прибор обязан отличать сохранённую экспозицию от уехавшей.
    flat_lot = dict(base)                # лестница РОВНЫМ лотом: кап связывает всё
    for side in ("buy", "sell"):
        flat_lot["multi_lots_factor_base_%s" % side] = 1.0
        flat_lot["mult_start_base_%s" % side] = 1
        flat_lot["max_lot_base_%s" % side] = 1.0
    # у ровного лота деление капа на k ТОЧНО сохраняет экспозицию - и это
    # единственный случай, когда обещание преобразования выполнимо
    if exposure_shift(flat_lot, arms_for(flat_lot)["tr_k2"], "buy") > 0.35:
        bad.append("ровный лот: экспозиция обязана почти сохраняться, а уехала")
    # ПОДСУНУТАЯ ПОЛОМКА: удвоить колена, НЕ поделив кап - экспозиция обязана
    # уехать заметно, и сторож обязан это увидеть
    greedy = transform(base, 2, cap=False)
    if exposure_shift(base, greedy, "buy") < 0.15:
        bad.append("неподелённый кап НЕ пойман сторожем экспозиции")
    if exposure_shift(base, base, "buy") != 0.0:
        bad.append("конфиг сравнён сам с собой и дал ненулевое расхождение экспозиции")

    # 7г. РИСК СЧИТАЕТСЯ ПЛАВАЮЩИМ УБЫТКОМ, А НЕ СУММОЙ ЛОТОВ. Ордер, стоящий
    #     ВПЛОТНУЮ к текущей цене, в сумму лотов входит целиком, а в плавающий
    #     убыток - нулём; на этом 21.09 чуть не уехал вывод, будто tr_k2 держит
    #     на 40% больше риска, тогда как по плавающему она в пределах 9%.
    if floating_loss(base, "buy", 0.0) != 0.0:
        bad.append("плавающий убыток на нулевом ходе не равен нулю")
    near = floating_loss(base, "buy", 1.0)
    far = floating_loss(base, "buy", 500.0)
    if not (0.0 < near < far):
        bad.append("плавающий убыток не растёт с ходом: %.4f против %.4f" % (near, far))
    if risk_shift(base, base, "buy") != 0.0:
        bad.append("конфиг сравнён сам с собой и дал ненулевое расхождение риска")
    # ПОДСУНУТАЯ ПОЛОМКА: вдвое более тяжёлая лестница. У синтетической сцены
    # множитель не задан, то есть лот ровный и кап не кусает вовсе - поэтому
    # тяжесть задаётся множителем, а не капом. (Первая редакция этой проверки
    # двигала кап и не срабатывала: сторож молчал не потому, что слеп, а
    # потому, что двигали величину, которая на этой сцене ни на что не влияет.)
    heavy = dict(base)
    for side in ("buy", "sell"):
        heavy["multi_lots_factor_base_%s" % side] = 1.5
        heavy["mult_start_base_%s" % side] = 1
    if risk_shift(base, heavy, "buy") < 0.15:
        bad.append("вдвое более тяжёлая лестница НЕ поймана сторожем риска")

    # 7в. ПОЛ РАЗРЕШЕНИЯ. Приёмка T-379 п.2, не выполненная в первом заходе:
    #     руки с шагом в ОДИН пипс при паде 0.30 доехали до фермы молча.
    thin = dict(base)
    for side in ("buy", "sell"):
        thin["grid_step_base_pips_%s" % side] = 1
    if not below_floor(thin, 0.30):
        bad.append("шаг в один пипс при паде 0.30 НЕ пойман полом разрешения")
    if below_floor(base, 0.30):
        bad.append("шаг чемпиона 14 пипсов объявлен ниже пола - сторож шумит")
    # пад неизвестен - молчать, а не выдумывать пол
    if below_floor(thin, 0.0):
        bad.append("при неизвестном паде выдуман пол разрешения")

    # 8. СТОРОЖ НЕПУСТОТЫ И ВИСЯКИ. Оба судьи названы оператором 20.09 и оба
    #    обязаны ЛОВИТЬ подсунутую поломку, а не просто считать.
    cy_fired = [{"levels": 22, "lifetime_hours": 900.0},
                {"levels": 3, "lifetime_hours": 10.0},
                {"levels": 16, "lifetime_hours": 100.0},
                {"levels": 9, "lifetime_hours": 721.0}]
    d = depth_and_hang(cy_fired, cap=30, ref_cap=15)
    if d["fired"] is not True or d["deeper"] != 2 or d["max"] != 22:
        bad.append("сторож непустоты не увидел корзины глубже капа контроля: %s" % d)
    if d["hang"] != 2 or abs(d["hang_share"] - 0.5) > 1e-9:
        bad.append("висяки посчитаны неверно: %s" % d)
    # ОБОРОТ СЧИТАЕТСЯ ОРДЕРАМИ, А НЕ КОРЗИНАМИ. Подсунутая поломка: четыре
    # корзины глубиной 22+3+16+9 дают 50 ордеров, а не 4 - если прибор вернёт
    # число корзин, густая лестница будет выглядеть ДЕШЕВЛЕ контроля.
    if d["orders"] != 50:
        bad.append("оборот посчитан не ордерами, а чем-то другим: %s" % d["orders"])
    # ПОДСУНУТАЯ ПОЛОМКА: лишние колена не достигнуты НИ РАЗУ - прибор обязан
    #    объявить провал прогона, а не напечатать денежный вердикт молча
    cy_dead = [{"levels": 15, "lifetime_hours": 5.0},
               {"levels": 2, "lifetime_hours": 5.0}]
    if depth_and_hang(cy_dead, cap=30, ref_cap=15)["fired"] is not False:
        bad.append("рука с недостигнутыми коленами НЕ объявлена провалом")
    # у контроля вопроса не возникает вовсе - его кап и есть эталон
    if depth_and_hang(cy_dead, cap=15, ref_cap=15)["fired"] is not None:
        bad.append("контролю выписан вердикт рычага, которого у него нет")
    # 720 ч - ГРАНИЦА СТРОГАЯ: ровно 720 это ещё не висяк
    if depth_and_hang([{"levels": 1, "lifetime_hours": 720.0}], 15, 15)["hang"] != 0:
        bad.append("граница висяка нестрогая: ровно 720 ч посчитано висяком")

    # 9. РАЗБОР СТРОКИ ВЕРДИКТА ДЛЯ СВОДКИ. Читать таблицу обратно по позициям
    #    рискованно, поэтому проверяется и удача, и неудача разбора.
    line = ("tr_k2                 2444      2520     0.970    3397    3397"
            "      4952     -2507    462   -4157 (-63.0%)  +1613 (+177.9%)  проиграла")
    r = parse_verdict_line(line)
    if r.get("arm") != "tr_k2" or r.get("ratio") != "0.970":
        bad.append("строка вердикта разобрана неверно: %s" % r)
    if r.get("d_income") != "-63.0" or r.get("d_floor") != "+177.9":
        bad.append("половины вердикта разобраны неверно: %s" % r)
    if r.get("verdict") != "проиграла":
        bad.append("слово вердикта разобрано неверно: %s" % r)
    # ПОДСУНУТАЯ ПОЛОМКА: строка БЕЗ процентов обязана дать прочерк, а не ноль -
    # "число не напечатано" и "доход не сдвинулся" считаются по-разному
    bare = parse_verdict_line("tr_k2   2444  2520  0.970  3397  3397  проиграла")
    if bare.get("d_income") != "-" or bare.get("d_floor") != "-":
        bad.append("отсутствующие проценты подменены нулём: %s" % bare)
    # чужая строка не разбирается вовсе
    if parse_verdict_line("контроль: ликвидация 6601, пол 907"):
        bad.append("строка контроля разобрана как рука")
    if parse_verdict_line(""):
        bad.append("пустая строка разобрана как рука")

    if bad:
        print("САМОПРОВЕРКА t379_resolution_sweep: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t379_resolution_sweep: OK (дальнобойность считается по "
          "растущему шагу, преобразование её сохраняет, забытый рост шага ловится)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--summary", action="store_true",
                    help="разложение рычага по всем ногам сразу")
    ap.add_argument("--remote-max-workers", type=int, default=16)
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.summary:
        return summary(a.profile)
    if not a.symbol:
        ap.error("нужен --symbol")
    if a.report:
        return report(a.symbol, a.profile)
    if a.run:
        return run(a.symbol, a.profile, a.remote_max_workers)
    return plan(a.symbol, a.profile)


if __name__ == "__main__":
    sys.exit(main())
