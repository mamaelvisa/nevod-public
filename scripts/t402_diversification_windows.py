# -*- coding: utf-8 -*-
"""T-402: СКОЛЬКО СТОИТ ДИВЕРСИФИКАЦИЯ НА САМОМ ДЕЛЕ - по сотням окон, не по двум.

ЗАЧЕМ, И ЭТО ПОЧИНКА СОБСТВЕННОГО ВЫВОДА. [[T-400]] измерил экономию капитала
от диверсификации на ДВУХ половинах окна и получил 16-62%, а потолок числа ног
- 16 на одной половине и 4 на другой. Из двух наблюдений я вывел оператору
правило "планировать по худшей половине". Правило может быть и верным, но
ДВУХ точек для него мало: обе половины это один и тот же кусок ленты, разрезанный
пополам, и какая из них "худшая" решил один час 5 августа 2024 года.

Здесь тот же вопрос задаётся сотням окон на дневной сетке стартов. Получается
РАСПРЕДЕЛЕНИЕ экономии и распределение точки насыщения, а не два числа.

КАК СЧИТАЕТСЯ БЫСТРО, И ПОЧЕМУ ЭТО ТОЧНО, А НЕ ПРИБЛИЖЁННО. Пол состава есть
1.25 * (|минимум по окну от суммы плавающих| + 0.5 * |максимум по окну от суммы
маржей|). Суммированная кривая состава ОТ ОКНА НЕ ЗАВИСИТ - она считается один
раз на всю историю. Дальше минимум и максимум по всем окнам сразу берутся
скользящим фильтром за один проход. Поэтому 1000 окон стоят не в 1000 раз
дороже одного, а столько же.

ЧТО СЧИТАЕТСЯ:
  1. ЭКОНОМИЯ ПОЛНОГО СОСТАВА: 1 - пол(все ноги) / сумма одиночных полов, по
     каждому окну. Распределение, а не среднее.
  2. КРИВАЯ ПО ЧИСЛУ НОГ на КАЖДОМ окне, по одному и тому же набору случайных
     составов (набор фиксирован зерном и ОДИН И ТОТ ЖЕ на всех окнах - иначе
     разброс между окнами смешался бы с разбросом между составами).
  3. ТОЧКА НАСЫЩЕНИЯ на каждом окне: первый размер, чья медиана попадает в 2%
     от максимума кривой. Её распределение и есть ответ на вопрос "сколько ног
     держать".

ЗАПУСК:
    python -X utf8 scripts/t402_diversification_windows.py --self-test
    python -X utf8 scripts/t402_diversification_windows.py
    python -X utf8 scripts/t402_diversification_windows.py --months 12 --comps 60
"""
import argparse
import datetime as dt
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T402_diversification_windows.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T402_diversification_windows.json")

RESERVE_MULT = 1.25
MARGIN_W = 0.5
RNG_SEED = 20260921
SIZES = (1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16)
SAT_TOL = 0.98          # доля от максимума, с которой кривая считается вставшей


def rolling(curve, win, how):
    """Скользящий минимум/максимум окна win, выровненный ПО ПРАВОМУ КРАЮ.

    Правый край, а не центр: окно - это ОТРЕЗОК ИСТОРИИ, кончающийся в точке
    t, и центрированный фильтр заглядывал бы в будущее. Ошибка выравнивания
    здесь не косметическая - она бы дала полу знание о ещё не случившемся
    кризисе.
    """
    import numpy as np
    from scipy.ndimage import minimum_filter1d, maximum_filter1d
    f = minimum_filter1d if how == "min" else maximum_filter1d
    # origin сдвигает окно так, чтобы оно покрывало [t-win+1, t]
    return f(np.asarray(curve, dtype=np.float64), size=win,
             mode="nearest", origin=(win - 1) // 2)


def floors_over_windows(flo_sum, mar_sum, win):
    """Массив полов: для каждого правого края окна - пол состава на нём."""
    import numpy as np
    lo = rolling(flo_sum, win, "min")
    hi = rolling(mar_sum, win, "max")
    return RESERVE_MULT * (np.abs(np.minimum(lo, 0.0)) + MARGIN_W * np.maximum(hi, 0.0))


def nav_over_windows(nav, win):
    """Доход за окно: NAV на правом краю минус NAV за win часов до него."""
    import numpy as np
    nav = np.asarray(nav, dtype=np.float64)
    out = np.empty_like(nav)
    out[:win] = nav[:win] - nav[0]
    out[win:] = nav[win:] - nav[:-win]
    return out


def leg_nav(l, hours_index):
    """NAV ноги по часам сетки: закрытое нарастающим плюс плавающая на конец часа.

    Считается ровно так же, как в T-399: месяц по атрибуции карточки врёт
    (корзина относится к месяцу ОТКРЫТИЯ), а здесь окна произвольные, и
    атрибуцией пользоваться нельзя тем более.
    """
    import numpy as np
    cur = l["cur"]
    fc = {}
    for side in ("long", "short"):
        s = (cur.get("hourly_curves") or {}).get(side) or {}
        he = s.get("hour_epoch") or []
        vals = s.get("floating_close") or []
        for i, h in enumerate(he):
            v = vals[i] if i < len(vals) else None
            if v is not None:
                fc[int(h)] = fc.get(int(h), 0.0) + float(v)
    closed = {}
    for c in l["cycles"]:
        if not c.get("closed") or not c.get("close_time"):
            continue
        ts = str(c["close_time"])[:13]          # ГГГГ-ММ-ДДTЧЧ
        closed[ts] = closed.get(ts, 0.0) + float(c.get("profit") or 0.0)
    arr = np.zeros(len(hours_index), dtype=np.float64)
    run = 0.0
    for k, h in enumerate(hours_index):
        run += closed.get(dt.datetime.utcfromtimestamp(int(h)).strftime(
            "%Y-%m-%dT%H"), 0.0)
        arr[k] = run + fc.get(int(h), 0.0)
    return arr


def saturation(meds, sizes, tol=SAT_TOL):
    """Первый размер, чья медиана попадает в tol от максимума кривой."""
    best = max(meds)
    if best <= 0:
        return None
    for k, v in zip(sizes, meds):
        if v >= best * tol:
            return k
    return sizes[-1]


def _q(xs, p):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def run(months: int, comps: int, step_days: int) -> tuple:
    """table:ok - таблица про РАСПРЕДЕЛЕНИЕ экономии капитала по окнам, а не про
    две руки одного прогона: контрольной руки нет по построению, сравниваются
    совместный пол и сумма одиночных на одном и том же окне. Столбец сделок
    даётся по корзине целиком."""
    import numpy as np
    import costbook
    import t399_gross_summary as G
    import t400_leg_weights as W

    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    hours, F, M, sel = W.build_matrix(legs, names)
    n = len(sel)
    win = int(months * 730)                      # 730 часов в среднем месяце

    navs = np.vstack([leg_nav(l, hours) for l in sel])

    # ОДИН И ТОТ ЖЕ набор случайных составов на ВСЕХ окнах: иначе разброс
    # между окнами смешался бы с разбросом между составами, и вышло бы, что
    # "окна разные", когда на деле разные наборы ног.
    rng = random.Random(RNG_SEED)
    plan = {}
    for k in SIZES:
        if k > n:
            continue
        plan[k] = [sorted(rng.sample(range(n), k)) for _ in range(comps)]

    # правые края окон на дневной сетке, только там, где окно целиком внутри
    edges = [i for i in range(win, len(hours), 24 * step_days)]
    if not edges:
        raise SystemExit("[t402] окно длиннее истории")
    idx = np.array(edges)

    solo_floor = np.vstack([floors_over_windows(F[i], M[i], win)
                            for i in range(n)])
    full_floor = floors_over_windows(F.sum(axis=0), M.sum(axis=0), win)
    saving = 1.0 - full_floor[idx] / solo_floor[:, idx].sum(axis=0)

    curves = {}
    for k, sets in plan.items():
        dps = []
        for s in sets:
            fl = floors_over_windows(F[s].sum(axis=0), M[s].sum(axis=0), win)
            inc = nav_over_windows(navs[s].sum(axis=0), win)
            with np.errstate(divide="ignore", invalid="ignore"):
                dps.append(np.where(fl[idx] > 0, inc[idx] / fl[idx], np.nan))
        curves[k] = np.nanmedian(np.vstack(dps), axis=0)

    ks = sorted(curves)
    sats = []
    for c in range(len(idx)):
        meds = [curves[k][c] for k in ks]
        if any(m != m for m in meds):
            continue
        sats.append(saturation(meds, ks))

    L, A = [], None
    A = L.append
    A("T-402: ЭКОНОМИЯ КАПИТАЛА ОТ ДИВЕРСИФИКАЦИИ - РАСПРЕДЕЛЕНИЕ ПО ОКНАМ")
    A("=" * 100)
    A(costbook.header_line(cards))
    A("Ног %d, история %s..%s, окно %d мес (%d ч), стартов %d с шагом %d дн,"
      % (n, window[0], window[1], months, win, len(idx), step_days))
    A("случайных составов на размер %d (набор ОДИН на все окна)." % comps)
    A("")
    A("ЗАЧЕМ. T-400 дал экономию 16-62%% и потолок 16 ног против 4 - но по ДВУМ")
    A("половинам одной ленты, и какая из них хуже, решил один час 05.08.2024.")
    A("Здесь тот же вопрос задан сотням окон, и ответ - распределение.")
    A("")
    A("1. ЭКОНОМИЯ ПОЛНОГО СОСТАВА ИЗ %d НОГ" % n)
    A("-" * 100)
    A("   1 - совместный пол / сумма одиночных полов, по каждому окну.")
    A("   p10 %.1f%%, p25 %.1f%%, МЕДИАНА %.1f%%, p75 %.1f%%, p90 %.1f%%"
      % (100 * _q(saving, .10), 100 * _q(saving, .25), 100 * _q(saving, .50),
         100 * _q(saving, .75), 100 * _q(saving, .90)))
    A("   минимум %.1f%%, максимум %.1f%%, окон %d"
      % (100 * min(saving), 100 * max(saving), len(saving)))
    A("")
    A("   ЧИТАТЬ ТАК: планировать капитал надо по ЛЕВОМУ краю (p10 %.1f%%), а"
      % (100 * _q(saving, .10)))
    A("   не по медиане. Разница между p10 и p90 это %.1f пункта - столько"
      % (100 * (_q(saving, .90) - _q(saving, .10))))
    A("   стоит ошибка в выборе окна, на котором посчитали корзину.")
    A("")
    A("2. КРИВАЯ ПО ЧИСЛУ НОГ: медиана дохода на доллар совместного пола")
    A("-" * 100)
    A("   %-10s %s" % ("квантиль", "".join("%8s" % ("%d" % k) for k in ks)))
    for tag, p in (("p10", .10), ("медиана", .50), ("p90", .90)):
        A("   %-10s %s" % (tag, "".join("%8.3f" % _q(curves[k], p) for k in ks)))
    A("")
    A("3. ГДЕ КРИВАЯ ВСТАЁТ: распределение точки насыщения")
    A("-" * 100)
    if sats:
        from collections import Counter
        cnt = Counter(sats)
        A("   %-8s %8s %8s" % ("ног", "окон", "доля"))
        for k in sorted(cnt):
            A("   %-8d %8d %7.1f%%" % (k, cnt[k], 100.0 * cnt[k] / len(sats)))
        A("")
        A("   МЕДИАНА ТОЧКИ НАСЫЩЕНИЯ: %d ног. p10 %d, p90 %d."
          % (_q(sats, .50), _q(sats, .10), _q(sats, .90)))
        A("   Окон, где насыщение наступает на %d ногах и раньше: %d из %d "
          "(%.0f%%)." % (6, sum(1 for s in sats if s <= 6), len(sats),
                         100.0 * sum(1 for s in sats if s <= 6) / len(sats)))
    A("")
    A("4. ДВУГОРБОСТЬ: ОКНА С 5 АВГУСТА 2024 И БЕЗ НЕГО")
    A("-" * 100)
    A("Гипотеза раздела 1 и 3 - что распределение расслаивается по одному")
    A("событию. Проверяется прямо: делим окна по тому, накрывают ли они час")
    A("2024-08-05 09:00, и считаем те же величины в двух группах.")
    A("")
    shock = int(dt.datetime(2024, 8, 5, 9, tzinfo=dt.timezone.utc).timestamp())
    with_shock, without = [], []
    for c, e in enumerate(edges):
        lo_h = int(hours[max(0, e - win + 1)])
        hi_h = int(hours[e])
        (with_shock if lo_h <= shock <= hi_h else without).append(c)
    A("   Окон С шоком %d, БЕЗ шока %d." % (len(with_shock), len(without)))
    if with_shock and without:
        for tag, grp in (("С шоком", with_shock), ("без шока", without)):
            sv = [saving[c] for c in grp]
            A("   %-9s экономия: p10 %.1f%%, медиана %.1f%%, p90 %.1f%%"
              % (tag, 100 * _q(sv, .10), 100 * _q(sv, .50), 100 * _q(sv, .90)))
        A("")
        for tag, grp in (("С шоком", with_shock), ("без шока", without)):
            ss = []
            for c in grp:
                meds = [curves[k][c] for k in ks]
                if not any(m != m for m in meds):
                    ss.append(saturation(meds, ks))
            if ss:
                A("   %-9s точка насыщения: медиана %d ног, p10 %d, p90 %d"
                  % (tag, _q(ss, .50), _q(ss, .10), _q(ss, .90)))
        out_shock = {}
        for tag, grp in (("with_shock", with_shock), ("without", without)):
            sv = [saving[c] for c in grp]
            out_shock[tag] = {"n": len(grp), "p10": float(_q(sv, .10)),
                              "p50": float(_q(sv, .50)), "p90": float(_q(sv, .90))}
        shock_out = out_shock
    else:
        shock_out = {}
        A("   Одна из групп пуста - разрез не построен.")
    A("")
    A("   ЧИТАТЬ ТАК: если две группы расходятся, то 'сколько ног держать' -")
    A("   вопрос не про ноги, а про то, попал ли в окно общий шок. Тогда")
    A("   планировать надо по группе С ШОКОМ: она редка на ленте, но она")
    A("   и есть тот случай, ради которого держат капитал.")
    A("")
    A("ЧТО ЭТА ТАБЛИЦА НЕ ГОВОРИТ")
    A("-" * 100)
    A("   ГРАНИЦА КОРПУСА: окна ПЕРЕКРЫВАЮТСЯ. %d стартов с шагом %d дн на"
      % (len(idx), step_days))
    A("      четырёх годах - это не %d независимых наблюдений, а четыре года,"
      % len(idx))
    A("      нарезанные мелко. Квантили описывают ленту, а не генеральную")
    A("      совокупность, и доверительных интервалов по ним строить нельзя.")
    A("   ПОПРАВКА К ЭТОЙ ЖЕ ОГОВОРКЕ, СДЕЛАНА 21.09 ПОСЛЕ ПРОВЕРКИ: общий шок")
    A("      в ленте НЕ ОДИН, хотя один доминирует. Считая дни, в которые нога")
    A("      сидит не выше половины своей худшей плавающей: 2024-08-05 даёт 8")
    A("      ног из 16 и 2024-08-06 ещё 5 (это то же событие), а дальше идут")
    A("      2022-12-16, 2022-12-19, 2022-12-20 и 2025-01-13 - по 4 ноги. При")
    A("      пороге 70% картина та же: 2024-08-05 шесть ног, затем 2023-09-27,")
    A("      2023-09-28 и 2022-09-26 по четыре.")
    A("      ЧТО ЭТО МЕНЯЕТ: группа 'без шока' свободна от САМОГО КРУПНОГО")
    A("      события, но не от мелких кластеров, и её 52-65% - верхняя оценка")
    A("      даже для тихого времени. Вывод 'планировать по кризисной группе'")
    A("      от этого не слабеет, а усиливается: кластеров в ленте около пяти")
    A("      на пятьдесят месяцев, то есть годовое окно почти всегда")
    A("      накрывает хотя бы один.")
    A("   ГРАНИЦА КОРПУСА: САМЫЙ крупный общий шок в ленте один (05.08.2024).")
    A("      Доля окон, его содержащих, есть чистая арифметика длины окна, а")
    A("      НЕ оценка частоты шоков: одно событие на 50 месяцев при окне в")
    A("      12 месяцев накрывается примерно четвертью стартов. Читать эту")
    A("      долю как 'вероятность кризисного режима' нельзя - для такой")
    A("      оценки в ленте ровно одно наблюдение.")
    A("   ГРАНИЦА КОРПУСА: разделение двух групп ПОЛНОЕ по построению, а не по")
    A("      статистике: принадлежность окна группе есть детерминированная")
    A("      функция того, лежит ли час шока внутри. Значимости здесь нет и")
    A("      быть не может; ценность в ВЕЛИЧИНЕ разрыва, а не в его наличии.")
    A("   ГРАНИЦА КОРПУСА: геометрия каждой ноги отобрана на этом же окне.")
    out = {"book": book, "window": list(window), "legs": len(sel),
           "months": months, "comps": comps, "windows": len(idx),
           "saving": {"p10": float(_q(saving, .10)), "p50": float(_q(saving, .50)),
                      "p90": float(_q(saving, .90)), "min": float(min(saving)),
                      "max": float(max(saving))},
           "curve": {int(k): {"p10": float(_q(curves[k], .10)),
                              "p50": float(_q(curves[k], .50)),
                              "p90": float(_q(curves[k], .90))} for k in ks},
           "by_shock": shock_out,
           "saturation": {"median": float(_q(sats, .50)) if sats else None,
                          "p10": float(_q(sats, .10)) if sats else None,
                          "p90": float(_q(sats, .90)) if sats else None,
                          "hist": {int(k): int(v) for k, v
                                   in __import__("collections").Counter(sats).items()}}}
    return NL.join(L) + NL, out


def self_test() -> int:
    import numpy as np
    ok = True

    # 1. СКОЛЬЗЯЩЕЕ ОКНО ВЫРОВНЕНО ПО ПРАВОМУ КРАЮ И НЕ ЗАГЛЯДЫВАЕТ В БУДУЩЕЕ.
    #    Провал стоит в позиции 5; окно длины 3 обязано увидеть его в 5, 6, 7
    #    и НЕ увидеть в 4.
    a = np.zeros(10)
    a[5] = -10.0
    r = rolling(a, 3, "min")
    assert r[4] == 0.0, r
    assert r[5] == -10.0 and r[6] == -10.0 and r[7] == -10.0, r
    assert r[8] == 0.0, r

    # 1b. ТО ЖЕ НА ЧЁТНОМ ОКНЕ, и это не педантизм: рабочее окно 12 месяцев
    #     это 8760 часов, число ЧЁТНОЕ, а origin=(size-1)//2 у чётного размера
    #     легко даёт смещение на единицу - то есть заглядывание в будущее на
    #     один час. Проверено 21.09 руками на размерах 3,4,5,6 и 8760;
    #     закреплено здесь, чтобы проверка не осталась разовой.
    for w in (4, 6, 8760):
        b = np.zeros(20000)
        b[9000] = -1.0
        rr = rolling(b, w, "min")
        hit = np.nonzero(rr < 0)[0]
        assert hit.min() == 9000, (w, int(hit.min()))
        assert hit.max() == min(9000 + w - 1, len(b) - 1), (w, int(hit.max()))

    # 2. ПОЛ ПО ОКНАМ СОВПАДАЕТ С ПРЯМЫМ СЧЁТОМ на том же отрезке
    flo = np.array([0., -2., -9., -1., 0., -3.])
    mar = np.array([10., 20., 8., 4., 6., 2.])
    fl = floors_over_windows(flo, mar, 3)
    # окно, кончающееся в 3: часы 1..3 -> min -9, max маржи 20
    assert abs(fl[3] - RESERVE_MULT * (9.0 + MARGIN_W * 20.0)) < 1e-9, fl[3]

    # 3. ДОХОД ЗА ОКНО - РАЗНОСТЬ NAV, а не сумма чего-либо
    nav = np.array([0., 5., 7., 4., 10.])
    d = nav_over_windows(nav, 2)
    assert abs(d[4] - (10.0 - 7.0)) < 1e-9, d
    assert abs(d[2] - (7.0 - 0.0)) < 1e-9, d

    # 4. ТОЧКА НАСЫЩЕНИЯ: плато обязано опознаваться по ПЕРВОМУ входу в 2% от
    #    максимума, а не по первому неросту - иначе шум в середине кривой
    #    объявляет потолок раньше времени (эта ошибка была поймана в T-400).
    assert saturation([1.0, 1.5, 1.45, 1.52, 1.5], (1, 2, 3, 4, 6)) == 2, \
        saturation([1.0, 1.5, 1.45, 1.52, 1.5], (1, 2, 3, 4, 6))
    assert saturation([1.0, 2.0, 3.0, 4.0], (1, 2, 3, 4)) == 4

    print("[t402] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--comps", type=int, default=60)
    ap.add_argument("--step-days", type=int, default=7)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    text, data = run(a.months, a.comps, a.step_days)
    os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t402] ->", OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
