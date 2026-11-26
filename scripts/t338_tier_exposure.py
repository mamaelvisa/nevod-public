# -*- coding: utf-8 -*-
"""T-338: СКОЛЬКО КАРТОЧЕК КОРПУСА ТРОГАЕТ РАСХОЖДЕНИЕ ПО ВОРОТАМ ct-ТАЙМЕРА.

ЧТО ЗА РАСХОЖДЕНИЕ (ENGINE_PARITY.md:27, UNVERIFIED). Советник пропускает
проверку ct-таймера, только когда корзина ДОШЛА ДО ЯРУСА 3
(logic/logic_handler.mqh:198, ворота по !is_lvl3). Наш движок выходит
раньше и по ДРУГОМУ условию - по ТИПУ тейка
(python_bridge/engine/tick_core.py:1100-1105). Условия разные, значит есть
конфигурации, где советник проверку выполняет, а мы нет.

КОГДА ЭТО ВООБЩЕ МЕНЯЕТ ХОТЬ ОДНО ЧИСЛО. Крючок советника срабатывает
тогда и только тогда, когда прибыль при ярусной цели отрицательна. В
режиме безубытка издержки в этой проверке сокращаются (линию строят те же
слагаемые, что потом добавляет проверка), поэтому остаётся ровно
"ярусный отступ x лоты x цена пункта". Значит крючок кусается РОВНО ТАМ,
ГДЕ САМ ЯРУСНЫЙ ОТСТУП УХОДИТ В НОЛЬ ИЛИ МИНУС на достижимой глубине.

ОТСЮДА МЕХАНИЧЕСКИЙ КРИТЕРИЙ, СЧИТАЕМЫЙ БЕЗ ЕДИНОГО ПРОГОНА:
  * тип тейка на стороне - tp_level_without_loss (иначе наши ворота не
    закрываются и расхождения нет), ЛИБО ярус 3 включён;
  * существует глубина n от 1 до max_open_orders, где отступ <= 0.
Обе части - чистая арифметика по полям конфига.

ЗАЧЕМ. Пункт приёмки T-338 "сколько карточек корпуса это уже трогало"
стоял открытым, потому что мерить его собирались прогонами. Прогоны тут не
нужны: вопрос отвечается перебором полей, а прогон нужен только чтобы
оценить ЦЕНУ на тех карточках, которые перебор назовёт.

ЗАПУСК:
    python -X utf8 scripts/t338_tier_exposure.py --self-test
    python -X utf8 scripts/t338_tier_exposure.py            (весь корпус)
    python -X utf8 scripts/t338_tier_exposure.py --catalogs T215_PASSPORT_*
"""
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись конфигов по признаку, прогонов
#            в ней нет вовсе, парного вердикта не бывает по построению.
import argparse
import fnmatch
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T338_tier_exposure.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T338_tier_exposure.json")


def tier_pips(base, l1, c1, l2, c2, l3, fix3, n):
    """Ярусный отступ в пипсах на глубине n колен.

    Порядок старшинства взят из logic/calc/calc_take_profit.mqh:25-46 и
    сверяется с python_bridge.engine.tiers.tp_pips в самопроверке - здесь
    он переписан ради скорости на двухстах тысячах карточек, а не ради
    независимости.
    """
    if l3 and n >= l3:
        return fix3
    if l2 and n >= l2:
        return tier_pips(base, l1, c1, 0, 0, 0, 0, l2 - 1) + (n - l2 + 1) * c2
    if l1 and n >= l1:
        return base + c1 * (n + 1 - l1)
    return base


def side_fields(cfg, side):
    g = cfg.get
    return dict(
        base=int(g("take_proffit_base_pips_%s" % side) or 0),
        l1=int(g("take_proffit_level1_base_%s" % side) or 0),
        c1=int(g("take_proffit_level1_corr_base_%s" % side) or 0),
        l2=int(g("take_proffit_level2_base_%s" % side) or 0),
        c2=int(g("take_proffit_level2_corr_base_%s" % side) or 0),
        l3=int(g("take_proffit_level3_base_%s" % side) or 0),
        fix3=int(g("take_proffit_level3_fix_pips_base_%s" % side) or 0),
        depth=int(g("max_open_orders_base_%s" % side) or 0),
        tp_type=str(g("tp_type_base_%s" % side) or ""),
    )


def first_nonpositive(f):
    """Первое колено, где отступ <= 0, или None. Глубже max_open_orders
    корзина не уходит - там смотреть нечего."""
    for n in range(1, max(f["depth"], 1) + 1):
        if tier_pips(f["base"], f["l1"], f["c1"], f["l2"], f["c2"],
                     f["l3"], f["fix3"], n) <= 0:
            return n
    return None


def exposed(f):
    """Трогает ли расхождение эту сторону этой карточки.

    Два условия вместе: наши ворота закрыты (тип тейка - безубыток, или
    включён ярус 3, который тип подменяет), И ярусный отступ где-то на
    достижимой глубине уходит в ноль или минус.
    """
    gate_shut = f["tp_type"] == "tp_level_without_loss" or bool(f["l3"])
    if not gate_shut:
        return None
    return first_nonpositive(f)


def scan(patterns=None, verbose=True):
    rows, seen, catalogs = [], 0, 0
    for d in sorted(os.scandir(os.path.join(ROOT, "run_catalog")),
                    key=lambda e: e.name):
        if not d.is_dir():
            continue
        if patterns and not any(fnmatch.fnmatch(d.name, p) for p in patterns):
            continue
        catalogs += 1
        for p in glob.glob(os.path.join(d.path, "*.json*")):
            try:
                op = (gzip.open(p, "rt", encoding="utf-8") if p.endswith(".gz")
                      else open(p, encoding="utf-8"))
                with op as fh:
                    c = json.load(fh)
            except Exception:                                # noqa: BLE001
                continue
            # В каталогах лежат не только карточки: встречаются списки и
            # служебные файлы. Не карточка - не кандидат, молча дальше.
            if not isinstance(c, dict):
                continue
            cfg = c.get("config") or {}
            if not isinstance(cfg, dict) or not cfg:
                continue
            seen += 1
            for side in ("buy", "sell"):
                f = side_fields(cfg, side)
                knee = exposed(f)
                if knee is not None:
                    rows.append({"catalog": d.name, "run_id": c.get("run_id"),
                                 "symbol": c.get("symbol"), "side": side,
                                 "knee": knee, "base": f["base"],
                                 "l1": f["l1"], "c1": f["c1"],
                                 "depth": f["depth"], "tp_type": f["tp_type"]})
        if verbose and catalogs % 100 == 0:
            print("[T-338] каталогов %d, карточек %d, задетых сторон %d"
                  % (catalogs, seen, len(rows)), flush=True)
    return rows, seen, catalogs


def _selftest() -> int:
    # 1. СВЕРКА С НАСТОЯЩЕЙ ФУНКЦИЕЙ ЯДРА, а не с моим пересказом её.
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine import tiers
    cases = [
        dict(base=33, l1=4, c1=-1, l2=0, c2=0, l3=0, fix3=0),
        dict(base=16, l1=2, c1=2, l2=0, c2=0, l3=0, fix3=0),
        dict(base=20, l1=4, c1=1, l2=8, c2=3, l3=12, fix3=5),
        dict(base=22, l1=4, c1=-2, l2=0, c2=0, l3=0, fix3=0),
        dict(base=14, l1=0, c1=5, l2=0, c2=0, l3=0, fix3=0),
    ]
    for cs in cases:
        s = EngineSettings.from_supervisor_config(
            grid_step_pips=20, take_proffit_pips=cs["base"], mult_stop=14,
            multi_lots_factor=1.5, max_lot=3.0,
            take_proffit_level1=cs["l1"],
            take_proffit_level1_corr=cs["c1"],
            take_proffit_level2=cs["l2"],
            take_proffit_level2_corr=cs["c2"],
            take_proffit_level3=cs["l3"],
            take_proffit_level3_fix_pips=cs["fix3"])
        for n in range(1, 16):
            mine = tier_pips(cs["base"], cs["l1"], cs["c1"], cs["l2"],
                             cs["c2"], cs["l3"], cs["fix3"], n)
            theirs = tiers.tp_pips(s, n)
            assert mine == theirs, (cs, n, mine, theirs)

    # 2. КАРТОЧКА 6942bdb4: у buy минимум 21 пипс, у sell цель растёт -
    #    значит ни одна сторона не задета, и это тот случай, которым
    #    проверено, что критерий не красит всё подряд.
    f = dict(base=33, l1=4, c1=-1, l2=0, c2=0, l3=0, fix3=0, depth=15,
             tp_type="tp_level_without_loss")
    assert exposed(f) is None, exposed(f)
    f2 = dict(f, base=16, l1=2, c1=2)
    assert exposed(f2) is None

    # 3. ЖИВОЙ ПРИМЕР ИЗ КОРПУСА (T274_OFF_BUY_NZDUSD: 22 / 4 / -2) -
    #    ноль на колене 14, и он обязан находиться.
    f3 = dict(base=22, l1=4, c1=-2, l2=0, c2=0, l3=0, fix3=0, depth=15,
              tp_type="tp_level_without_loss")
    assert exposed(f3) == 14, exposed(f3)

    # 4. ТИП ТЕЙКА tp_avg БЕЗ ЯРУСА 3 - НАШИ ВОРОТА ОТКРЫТЫ, расхождения
    #    нет, даже если отступ уходит в минус.
    f4 = dict(f3, tp_type="tp_avg")
    assert exposed(f4) is None, exposed(f4)

    # 5. ЯРУС 3 ЗАКРЫВАЕТ ВОРОТА НЕЗАВИСИМО ОТ ТИПА: он подменяет тип.
    f5 = dict(f3, tp_type="tp_avg", l3=10, fix3=0)
    assert exposed(f5) is not None, exposed(f5)

    # 6. ГЛУБИНА ОГРАНИЧИВАЕТ ПОИСК: если до нуля корзина не доживает,
    #    расхождение неощутимо.
    f6 = dict(f3, depth=10)
    assert exposed(f6) is None, exposed(f6)

    print("t338_tier_exposure: 6 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalogs", nargs="*", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    rows, seen, cats = scan(a.catalogs)
    import collections
    import provenance
    by_sym = collections.Counter(r["symbol"] for r in rows)
    by_cat = collections.Counter(r["catalog"] for r in rows)
    knees = sorted(r["knee"] for r in rows)
    L = ["T-338: СКОЛЬКО КАРТОЧЕК ТРОГАЕТ РАСХОЖДЕНИЕ ПО ВОРОТАМ ct-ТАЙМЕРА"]
    L.append(provenance.stamp(
        profile="перебор полей конфига, прогонов нет",
        units={"каталогов": cats, "карточек": seen, "задетых сторон": len(rows)},
        window="весь корпус run_catalog",
        source="критерий: ворота закрыты И ярусный отступ <= 0 на достижимой глубине"))
    L.append("")
    L.append("КРИТЕРИЙ. Расхождение меняет число только там, где советник")
    L.append("выполняет проверку, а мы нет, И крючок срабатывает. Второе равно")
    L.append(""'"ярусный отступ ушёл в ноль или минус"'" - в режиме безубытка")
    L.append("издержки в проверке сокращаются, остаётся только отступ.")
    L.append("")
    L.append("карточек просмотрено: %d в %d каталогах" % (seen, cats))
    L.append("сторон задето:        %d (%.3f%% от %d сторон)"
             % (len(rows), 100.0 * len(rows) / max(2 * seen, 1), 2 * seen))
    if knees:
        import statistics as st
        L.append("колено, где отступ уходит в ноль: минимум %d, медиана %.0f, "
                 "максимум %d" % (knees[0], st.median(knees), knees[-1]))
    L.append("")
    if by_sym:
        L.append("ПО СИМВОЛАМ (верх)")
        for s, n in by_sym.most_common(15):
            L.append("  %-10s %6d" % (s, n))
        L.append("")
        L.append("ПО КАТАЛОГАМ (верх)")
        for s, n in by_cat.most_common(15):
            L.append("  %-40s %6d" % (s, n))
    else:
        L.append("НИ ОДНОЙ ЗАДЕТОЙ СТОРОНЫ: расхождение по воротам ct-таймера")
        L.append("не меняет ни одного числа ни в одной карточке корпуса.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: это ВЕРХНЯЯ оценка охвата, а не цена. Задетая сторона")
    L.append("значит лишь, что корзина МОЖЕТ дойти до колена с неположительным")
    L.append("отступом; доходила ли она там на самом деле и сколько это стоило -")
    L.append("вопрос прогона, и он ставится только по этому списку.")
    text = "\n".join(L) + "\n"
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"seen": seen, "catalogs": cats, "rows": rows[:5000]}, f,
                  ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
