# -*- coding: utf-8 -*-
"""T-434: ФОРМА ЛЕСТНИЦЫ - ДВЕ ОСИ, А НЕ ЧЕТЫРЕ.

АРИФМЕТИЧЕСКОЕ УПРОЩЕНИЕ, РАДИ КОТОРОГО ВСЁ. Требуемый откат зависит
ТОЛЬКО ОТ ФОРМЫ лестницы и не зависит от её уровня: retrace(k умножить на
лоты) = retrace(лоты) ТОЧНО, при любом k, потому что безубыток - это
взвешенное по лотам среднее, а вес сокращается. Значит "удешевить голову
вдвое" и "усилить хвост вдвое" - ОДНО И ТО ЖЕ движение. Четыре ручки
(старт, множитель, кап, лот головы) сводятся в терминах отката к ДВУМ:
ГДЕ лестница изгибается и НАСКОЛЬКО КРУТО. Уровень отвечает только за
размер - плавающую, маржу и доход, - и измерен как нейтральная ручка
(доход x1.990 при поле x2.025).

ЧТО ИЗ ЭТОГО СЛЕДУЕТ ДЛЯ ОПЫТА. Перебирать форму нужно ПРИ ФИКСИРОВАННОМ
УРОВНЕ, иначе опыт померит уровень. Здесь уровень фиксируется буквально:
лот головы пересчитывается так, чтобы СУММАРНЫЙ ЛОТ лестницы на равной
глубине остался прежним. Без этого пересчёта более ранний изгиб сам по
себе поднимает экспозицию, и любой выигрыш по полу окажется просто
уменьшённой ставкой.

ЧТО СЧИТАЕТСЯ ЗДЕСЬ И ЧТО - ПРОГОНОМ. Здесь: сведение осей, построение
рук, сладкая точка и колено капа у каждой руки, доля корзин, достающая до
ИЗМЕНЁННОЙ части лестницы. Прогоном (не запущен, цена названа в отчёте):
доход и пол каждой руки против шумового пола T-431.

ЗАПУСК:
    python -X utf8 scripts/t434_ladder_axes.py --self-test
    python -X utf8 scripts/t434_ladder_axes.py
"""
# netprofit:ok - денег прогона не судит, считает арифметику конфигов.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: геометрия рук, не вердикт рычага.
# rank:ok - ранжирования нет, ни одна рука не выбирается.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T434_ladder_axes.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T434_ladder_axes.json")
T433 = os.path.join(ROOT, "docs", "reports", "T433_breakeven_walk.json")
#: Глубина, на которой держится равным суммарный лот. Восемь колен - там,
#: где по T-433 уже связал кап у медианной стороны (кап на 8-м колене).
DEPTH = 8
#: Оси опыта. Изгиб двигается на колено в каждую сторону, крутизна - на
#: четверть. Больше не нужно: механизм трогает около 3% корзин, и крупный
#: шаг просто выведет руку за пределы, где корзины бывают.
BENDS = (-1, 0, 1)
STEEPS = (0.75, 1.0, 1.25)


def renorm(lots, base_lots, depth=DEPTH):
    """Множитель уровня, при котором суммарный лот на глубине depth равен
    прежнему. Это и есть "фиксированный уровень" из условия задачи.

    Возвращает None, если считать не из чего: молчаливая единица выдала бы
    несравнимые руки за сравнимые.
    """
    a = sum(base_lots[:depth])
    b = sum(lots[:depth])
    if not b or not a:
        return None
    return a / b


def axes(start, factor, cap):
    """Четыре ручки в терминах отката - это две: изгиб и крутизна.

    Кап входит третьим числом, но он не ось, а ГРАНИЦА: после него режим
    возвращается к плоскому, то есть кап задаёт, где ось крутизны
    перестаёт действовать. Уровень (лот головы) в откат не входит вовсе.
    """
    from t433_breakeven_walk import cap_knee
    return {"bend": int(start), "steep": float(factor),
            "cap_at": cap_knee(int(start), float(factor), float(cap))}


def arm(start, factor, cap, bend_delta, steep_mult, n=15):
    """Рука опыта: изгиб сдвинут, крутизна умножена, уровень пересчитан.

    Кап оставлен КАК ЕСТЬ нарочно: он измерен отдельной осью в T-433 и
    смешивать его с формой значит мерить две вещи сразу.
    """
    from t433_breakeven_walk import lot_ladder
    s2 = max(1, int(start) + int(bend_delta))
    f2 = float(factor) * float(steep_mult)
    base = lot_ladder(int(start), float(factor), float(cap), n)
    new = lot_ladder(s2, f2, float(cap), n)
    k = renorm(new, base, DEPTH)
    if k is None:
        return None
    return {"start": s2, "factor": f2, "level_mult": k,
            # МНОЖИТЕЛЬ НИЖЕ ЕДИНИЦЫ - ЭТО НЕ "ПОЛОГИЙ МАРТИНГЕЙЛ", А
            # УБЫВАЮЩАЯ ЛЕСТНИЦА. У ног с базовым множителем около единицы
            # (EURUSD buy - 1.193) крутизна x0.75 переводит руку через
            # качественную границу: кап перестаёт связывать вовсе, лот
            # головы становится самым крупным, и опыт мерит другую вещь.
            # Пометка обязана стоять в строке, иначе прогонная половина
            # потратит часы на руки, которых никто не задумывал.
            "degenerate": f2 < 1.0,
            "lots": [x * k for x in new], "base_lots": base}


def retrace_curve(step_pips, lots):
    """Требуемый откат на каждой ГЛУБИНЕ 1..n.

    retrace_needed отдаёт одно число на всю переданную лестницу, поэтому
    кривая строится обрезанием: глубина k - это первые k колен.
    """
    out = []
    for k in range(1, len(lots) + 1):
        out.append(retrace_at(step_pips, lots[:k]))
    return out


def retrace_at(step_pips, lots):
    from t433_breakeven_walk import retrace_needed
    v = retrace_needed(step_pips, lots)
    return 0.0 if v is None else float(v)


def sweet_knee(step_pips, lots):
    """Колено, на котором требуемый откат перестаёт расти (или начинает
    падать). None - если на всей лестнице он только растёт."""
    r = retrace_curve(step_pips, lots)
    best, bi = None, None
    for i in range(2, len(r)):
        d = r[i] - r[i - 1]
        if best is None or d < best:
            best, bi = d, i + 1
    return bi if (best is not None and best <= 0) else None


def reach(levels, knee):
    """Доля корзин, достававших до колена knee и глубже."""
    if not levels:
        return None
    n = sum(1 for x in levels if int(x or 1) >= knee)
    return 100.0 * n / len(levels)


def _selftest() -> int:
    from t433_breakeven_walk import lot_ladder

    # 1. ГЛАВНОЕ УТВЕРЖДЕНИЕ ЗАДАЧИ: откат НЕ ЗАВИСИТ ОТ УРОВНЯ. Если это
    #    неверно, вся редукция четырёх осей к двум разваливается. Проверяется
    #    НА ВСЕЙ КРИВОЙ, а не в одной точке: совпадение в одной точке уже
    #    ловили как ложное подтверждение.
    lots = lot_ladder(4, 2.0, 8.0, 12)
    r1 = retrace_curve(14.0, lots)
    r2 = retrace_curve(14.0, [x * 37.5 for x in lots])
    assert len(r1) == 12 and max(abs(a - b) for a, b in zip(r1, r2)) < 1e-9
    #    и кривая действительно РАСТЁТ на плоской голове - ровно на
    #    половину шага за колено, опорная скорость T-433.
    assert abs((r1[2] - r1[1]) - 7.0) < 1e-9, r1[:4]

    # 2. ПЕРЕСЧЁТ УРОВНЯ ДЕЛАЕТ СУММАРНЫЙ ЛОТ РАВНЫМ на глубине DEPTH -
    #    иначе опыт померит ставку, а не форму.
    a = arm(4, 2.0, 8.0, -1, 1.0)
    assert a is not None
    assert abs(sum(a["lots"][:DEPTH]) - sum(a["base_lots"][:DEPTH])) < 1e-9, \
        (sum(a["lots"][:DEPTH]), sum(a["base_lots"][:DEPTH]))

    # 3. ПЕРЕСЧЁТ НЕОБХОДИМ, А НЕ КОСМЕТИЧЕН: более ранний изгиб САМ ПО
    #    СЕБЕ поднимает суммарный лот, и без пересчёта выигрыш по полу был
    #    бы просто уменьшенной ставкой.
    raw = lot_ladder(3, 2.0, 8.0, 15)
    assert sum(raw[:DEPTH]) > sum(a["base_lots"][:DEPTH])
    assert a["level_mult"] < 1.0, a["level_mult"]

    # 4. НУЛЕВАЯ РУКА СОВПАДАЕТ С БАЗОЙ ДО ЦЕНТА. Прибор, у которого
    #    "ничего не меняем" даёт другое число, врёт про всё остальное.
    z = arm(4, 2.0, 8.0, 0, 1.0)
    assert abs(z["level_mult"] - 1.0) < 1e-12
    assert max(abs(x - y) for x, y in zip(z["lots"], z["base_lots"])) < 1e-12

    # 5. КРУТИЗНА ПРИБЛИЖАЕТ КАП: более крутая лестница упирается раньше.
    from t433_breakeven_walk import cap_knee
    assert cap_knee(4, 2.5, 8.0) <= cap_knee(4, 2.0, 8.0)

    # 6. ОСИ НАЗЫВАЮТСЯ ЯВНО, И КАП СРЕДИ НИХ - ГРАНИЦА, а не ось.
    ax = axes(4, 2.0, 8.0)
    assert set(ax) == {"bend", "steep", "cap_at"} and ax["bend"] == 4

    # 6b. МНОЖИТЕЛЬ НИЖЕ ЕДИНИЦЫ ПОМЕЧАЕТСЯ: у ноги с базовым 1.193
    #     крутизна x0.75 даёт 0.895, и это убывающая лестница, а не
    #     пологий мартингейл.
    d1 = arm(3, 1.193, 8.0, 0, 0.75)
    assert d1["degenerate"] is True, d1["factor"]
    d2 = arm(3, 1.193, 8.0, 0, 1.25)
    assert d2["degenerate"] is False, d2["factor"]
    #     а у ноги с крутым базовым та же четверть границы не переходит.
    d3 = arm(4, 2.262, 8.0, 0, 0.75)
    assert d3["degenerate"] is False, d3["factor"]

    # 7. ДОЛЯ ДОСТАВШИХ МОНОТОННО ПАДАЕТ С ГЛУБИНОЙ и не выдумывается на
    #    пустом входе.
    lv = [1, 1, 1, 2, 3, 8]
    assert reach(lv, 1) == 100.0
    assert reach(lv, 2) > reach(lv, 3) >= reach(lv, 8)
    assert reach([], 3) is None

    # 8. НЕСЧИТАЕМАЯ РУКА ВОЗВРАЩАЕТ None, А НЕ ЕДИНИЦУ: молчаливый
    #    уровень 1.0 выдал бы несравнимые руки за сравнимые.
    assert renorm([0.0] * 10, [1.0] * 10) is None
    assert renorm([1.0] * 10, [0.0] * 10) is None

    print("t434_ladder_axes: 9 самопроверок пройдено")
    return 0


def render(per, levels_by_sym):
    import provenance
    import statistics as st
    L = ["T-434: ФОРМА ЛЕСТНИЦЫ - ДВЕ ОСИ ПРИ ФИКСИРОВАННОМ УРОВНЕ"]
    L.append(provenance.stamp(
        profile="арифметика конфигов чемпионов, прогонов НЕ делалось",
        units={"сторон": len(per), "глубина фиксации уровня": DEPTH,
               "рук на сторону": len(BENDS) * len(STEEPS)},
        window="геометрия конфига, окна не имеет",
        source="docs/reports/T433_breakeven_walk.json; доли достававших - "
               "docs/reports/T418_cycles"))
    L.append("")
    L.append("СВЕДЕНИЕ ОСЕЙ. Откат = последний вход минус взвешенное по лотам")
    L.append("среднее. Умножение ВСЕХ лотов на k сокращается, поэтому откат от")
    L.append("уровня не зависит - проверено самопроверкой 1 с точностью 1e-9.")
    L.append("Значит осей две: ИЗГИБ (колено старта) и КРУТИЗНА (множитель).")
    L.append("Кап - не ось, а граница: после него режим снова плоский.")
    L.append("Уровень фиксируется пересчётом лота головы так, чтобы суммарный")
    L.append("лот на %d коленах остался прежним." % DEPTH)
    L.append("")
    L.append("%-8s %-5s %5s %7s %6s %7s %8s %9s %9s"
             % ("нога", "стор", "изгиб", "круто", "кап", "уровень", "сладкая",
                "достают,%", "сдвиг"))
    shifts, deg = [], 0
    for key in sorted(per):
        for a in per[key]["arms"]:
            L.append("%-8s %-5s %5d %7.3f %6d %7.3f %8s %9s %9s"
                     % (per[key]["symbol"], per[key]["side"], a["start"],
                        a["factor"], a["cap_at"] or 0, a["level_mult"],
                        a["sweet"] if a["sweet"] else "-",
                        ("%.2f" % a["reach"]) if a["reach"] is not None else "-",
                        "база" if a["is_base"]
                        else ("УБЫВ" if a.get("degenerate")
                              else "%+d/%.2f" % (a["bend_d"], a["steep_m"]))))
            if a.get("degenerate"):
                deg += 1
            if not a["is_base"] and a["reach"] is not None:
                shifts.append(a["reach"])
    L.append("")
    if shifts:
        L.append("ДОЛЯ КОРЗИН, ДОСТАЮЩАЯ ДО ИЗМЕНЁННОЙ ЧАСТИ ЛЕСТНИЦЫ:")
        L.append("  медиана %.2f%%, наибольшая %.2f%%, наименьшая %.2f%%"
                 % (st.median(shifts), max(shifts), min(shifts)))
        L.append("  БЕЗ ЭТОГО ЧИСЛА ТАБЛИЦА НЕ ЧИТАЕТСЯ: рука, до которой не")
        L.append("  достаёт ни одна корзина, обязана дать базу в точности, и")
        L.append("  её совпадение с базой - не результат, а проверка прибора.")
    L.append("")
    if deg:
        L.append("РУК С УБЫВАЮЩЕЙ ЛЕСТНИЦЕЙ (множитель ниже единицы): %d."
                 % deg)
        L.append("  Это НЕ пологий мартингейл, а качественно другая вещь: кап")
        L.append("  не связывает вовсе, а самый крупный лот стоит в голове.")
        L.append("  Возникает у ног, чей базовый множитель и так около")
        L.append("  единицы. Гонять их вместе с остальными нельзя - опыт")
        L.append("  померит два разных вопроса одной таблицей.")
        L.append("")
    L.append("ЦЕНА ПРОГОННОЙ ПОЛОВИНЫ, НАЗВАННАЯ ЗАРАНЕЕ: %d рук на сторону "
             "минус база" % (len(BENDS) * len(STEEPS) - 1))
    L.append("даёт %d четырёхлетних прогонов на 21 ногу при двух сторонах."
             % ((len(BENDS) * len(STEEPS) - 1) * 21))
    L.append("По 300-500 секунд это 20-30 часов машинного времени. Судить их")
    L.append("надо против шумового пола T-431 (медиана 1.14% по доходу и")
    L.append("0.33% по полу), а ранжировать по деньгам нельзя без")
    L.append("предпроверки rank_signal: это геометрия, подогнанная на окне.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t433_breakeven_walk import cap_knee
    with open(T433, encoding="utf-8") as f:
        t433 = json.load(f)
    levels_by_sym = {}
    try:
        from t418_effective_spread import load_cycles
        for sym in t433:
            cyc = load_cycles(sym)
            if cyc:
                levels_by_sym[sym] = [c.get("levels") for c in cyc
                                      if c.get("levels")]
    except Exception as e:                                   # noqa: BLE001
        print("[оси] корзин нет (%r) - доли достававших будут пустыми" % e,
              flush=True)

    per = {}
    for sym in sorted(t433):
        for side in ("buy", "sell"):
            d = (t433[sym] or {}).get(side)
            if not d or not d.get("factor"):
                continue
            start, factor, cap = d["start"], d["factor"], d["cap"]
            step = d["step"]
            rec = {"symbol": sym, "side": side, "arms": []}
            for bd in BENDS:
                for sm in STEEPS:
                    x = arm(start, factor, cap, bd, sm)
                    if x is None:
                        continue
                    ck = cap_knee(x["start"], x["factor"], cap)
                    sw = sweet_knee(step, x["lots"])
                    # ИЗМЕНЁННАЯ ЧАСТЬ начинается с РАННЕЙШЕГО из двух
                    # изгибов: сдвинув старт назад, мы трогаем лестницу
                    # уже оттуда, а не с прежнего колена.
                    changed_from = min(int(start), x["start"])
                    rec["arms"].append({
                        "start": x["start"], "factor": x["factor"],
                        "level_mult": x["level_mult"], "cap_at": ck,
                        "degenerate": x["degenerate"],
                        "sweet": sw, "bend_d": bd, "steep_m": sm,
                        "is_base": (bd == 0 and abs(sm - 1.0) < 1e-12),
                        "reach": reach(levels_by_sym.get(sym), changed_from)})
            if rec["arms"]:
                per["%s_%s" % (sym, side)] = rec
    text = render(per, levels_by_sym)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(per, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
