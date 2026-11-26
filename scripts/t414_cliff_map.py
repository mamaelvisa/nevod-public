# -*- coding: utf-8 -*-
"""КАРТА ОБРЫВОВ: СКОЛЬКО ПИПСОВ ТЕЙКА ОТДЕЛЯЕТ ЧЕМПИОНА ОТ ВЗРЫВА ПОЛА.

ОТКУДА ВОПРОС. 22.09 развёртка ярусного тейка на EURUSD нашла не вершину, а
СТУПЕНЬКУ: пол держится в полосе 1100-1600 на девяти точках подряд, а на
десятой (тейк +6 пипсов к карточке) прыгает в пять раз - 1214 -> 6331, и то
же самое на чужой ленте, 1314 -> 6571. Обрыв стоит в ОДНОМ И ТОМ ЖЕ месте у
двух разных поставщиков данных, значит это свойство рынка и стратегии.

ЗАЧЕМ КАРТА. Если у каждого чемпиона есть такой обрыв, то главный вопрос не
"где оптимум", а "далеко ли мы от края". Чемпион в одном пипсе от обрыва -
это живой риск: кампания выбирала по доход/пол на ОДНОМ окне, а не по
запасу, и соседнее окно могло бы сдвинуть край.

МЕХАНИЗМ ОБРЫВА ВИДЕН ПО ТОЙ ЖЕ РАЗВЁРТКЕ: с ростом тейка корзина держится
дольше (52 -> 113 часов) и сделок вдвое меньше. До края это выгодный обмен -
реже, но дороже. За краем корзины перестают закрываться вовремя, копятся, и
одна уходит на глубину, которая съедает всё. Это "асимметрия висяка",
измеренная проектом раньше и в другом месте.

КАК ИЩЕТСЯ КРАЙ. Сначала грубо (+4 и +8 пипсов к обеим сторонам), потом
деление пополам на тех символах, где пол прыгнул. Так край находится с
точностью до пипса за 4-5 прогонов вместо десяти.

ЭТО ИЗМЕРЕНИЕ РИСКА, А НЕ ОТБОР: никакой тейк никому не назначается,
считается только РАССТОЯНИЕ до края.

ЗАПУСК:
    python -X utf8 scripts/t414_cliff_map.py --self-test
    python -X utf8 scripts/t414_cliff_map.py --coarse
    python -X utf8 scripts/t414_cliff_map.py --refine
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: расстояние до края по каждому символу,
#            парного вердикта двух рук в ней нет по построению.
# rank:ok - ранжирования нет: символы не сортируются в отбор, печатается
#           запас в пипсах, победитель не назначается.
import argparse
import glob
import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CHAMPS = os.path.join(ROOT, "docs", "reports", "T215_passport_champions.json")
OURS = os.path.join(ROOT, "tick_cache")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
COARSE = (4, 8)
CLIFF_RATIO = 2.0        # пол вырос вдвое - это уже ступенька, а не шум
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T414_cliff_map.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T414_cliff_map.json")

#: ЗАПРЕТ ОПЕРАТОРА, А НЕ МОЙ ВЫБОР: CADJPY выведен из кампаний. Карта
#: рисков кампанией не является, но правило держим буквально и дырку
#: называем вслух, а не замазываем.
BANNED = ("CADJPY",)


def champions():
    """[(символ, каталог, run_id, тейк_buy, тейк_sell)] из реестра."""
    with open(CHAMPS, encoding="utf-8") as f:
        reg = json.load(f)
    out = []
    for c in reg:
        sym = c["symbol"]
        if sym in BANNED:
            continue
        cat = os.path.join(ROOT, "run_catalog", c["catalog"])
        hit = None
        for p in glob.glob(os.path.join(cat, "*%s*" % c["run_id"][:8])):
            try:
                op = (gzip.open(p, "rt", encoding="utf-8") if p.endswith(".gz")
                      else open(p, encoding="utf-8"))
                with op as fh:
                    hit = json.load(fh)
                break
            except Exception:                                # noqa: BLE001
                continue
        if not hit:
            continue
        g = hit["config"]
        out.append({"symbol": sym, "catalog": c["catalog"],
                    "run_id": c["run_id"],
                    "tp_buy": int(g.get("take_proffit_base_pips_buy") or 0),
                    "tp_sell": int(g.get("take_proffit_base_pips_sell") or 0)})
    out.sort(key=lambda r: r["symbol"])
    return out


def patch_for(ch, delta):
    return {"take_proffit_base_pips_buy": max(1, ch["tp_buy"] + delta),
            "take_proffit_base_pips_sell": max(1, ch["tp_sell"] + delta)}


def is_cliff(base_floor, floor, ratio=CLIFF_RATIO):
    """Ступенька это РОСТ пола в разы, а не любое ухудшение. Порог назван
    заранее: на EURUSD полоса шума была 1.0-1.3, а прыжок 5.2."""
    return bool(base_floor) and floor / base_floor >= ratio


#: ВТОРОЙ ВИД ОБРЫВА, найденный самим прогоном 23.09. У AUDJPY пол вырос
#: всего в 1.15 раза (порог не взят), а ДОХОД рухнул с 9405 до 2707 - минус
#: 71%. Значит "чемпион разваливается" бывает двух видов, и детектор,
#: смотрящий только на пол, второй вид пропускает. Поиск края по-прежнему
#: ведётся по полу - он находит висяк, - а эта мера идёт отдельной колонкой,
#: чтобы читатель видел оба.
INCOME_DROP = 0.5


def income_collapse(base_income, income, drop=INCOME_DROP):
    """Упал ли доход более чем вдвое. Отрицательная база вердикта не имеет:
    делить на минус и сравнивать с долей значит получить бессмыслицу."""
    if not base_income or base_income <= 0:
        return False
    return (base_income - income) / base_income >= drop


def next_probe(known, lo_max, hi_min):
    """Следующая точка деления пополам между безопасным lo и обрывным hi.
    None - когда край найден с точностью до пипса."""
    if hi_min is None or lo_max is None:
        return None
    if hi_min - lo_max <= 1:
        return None
    return (lo_max + hi_min) // 2


def one(ch, delta, cache_dir=OURS):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=cache_dir, sink=sink,
                       config_patch=patch_for(ch, delta) if delta else None)
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return {"delta": delta, "income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "holding": m.get("holding_hours_mean")}


def load_state():
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(st):
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def edges(points):
    """(последняя безопасная, первая обрывная) по набору точек."""
    base = points.get("0")
    # ТОЧКА С ОШИБКОЙ - НЕ ТОЧКА. Прогон мог упасть (нет ленты, нет баров),
    # и тогда в наборе лежит словарь с "error" вместо чисел. Первая версия
    # об это спотыкалась KeyError прямо в цепочке уточнения, 23.09.
    if not base or "floor" not in base:
        return None, None
    lo, hi = 0, None
    for k in sorted((int(x) for x in points), key=int):
        p = points[str(k)]
        if k <= 0 or "floor" not in p:
            continue
        if is_cliff(base["floor"], p["floor"]):
            if hi is None or k < hi:
                hi = k
        elif hi is None or k < hi:
            lo = max(lo, k)
    return lo, hi


def _selftest() -> int:
    # 1. СТУПЕНЬКА - ЭТО РАЗЫ, А НЕ ЛЮБОЕ УХУДШЕНИЕ. Полоса шума на EURUSD
    #    была 1.0-1.3, прыжок 5.2; порог 2.0 их разделяет.
    assert is_cliff(1214, 6331) is True
    assert is_cliff(1214, 1467) is False
    assert is_cliff(1214, 1594) is False
    assert is_cliff(0, 9999) is False          # нет базы - нет вердикта

    # 2. КРАЙ ИЩЕТСЯ МЕЖДУ ПОСЛЕДНЕЙ БЕЗОПАСНОЙ И ПЕРВОЙ ОБРЫВНОЙ.
    pts = {"0": {"floor": 1214}, "4": {"floor": 1462}, "8": {"floor": 9000}}
    assert edges(pts) == (4, 8), edges(pts)
    assert next_probe(pts, 4, 8) == 6

    # 3. КОГДА ГРАНИЦЫ СОШЛИСЬ НА ПИПС - ДЕЛИТЬ БОЛЬШЕ НЕЧЕГО.
    assert next_probe(pts, 5, 6) is None
    assert next_probe(pts, 6, 6) is None

    # 4. ОБРЫВА НЕТ ВОВСЕ - ДЕЛИТЬ НЕЧЕГО, И ЭТО НЕ ОШИБКА.
    pts2 = {"0": {"floor": 1000}, "4": {"floor": 1100}, "8": {"floor": 1200}}
    assert edges(pts2) == (8, None), edges(pts2)
    assert next_probe(pts2, 8, None) is None

    # 5. СДВИГ НЕ ОПУСКАЕТ ТЕЙК НИЖЕ ЕДИНИЦЫ.
    ch = {"tp_buy": 3, "tp_sell": 2}
    assert patch_for(ch, -9) == {"take_proffit_base_pips_buy": 1,
                                 "take_proffit_base_pips_sell": 1}

    # 6. ЗАПРЕТ ОПЕРАТОРА СОБЛЮДЁН СПИСКОМ, А НЕ ПАМЯТЬЮ.
    assert "CADJPY" in BANNED

    # 6b. ТОЧКА С ОШИБКОЙ НЕ ЛОМАЕТ ПОИСК КРАЯ, А ПРОПУСКАЕТСЯ.
    assert edges({"0": {"error": "нет ленты"}, "4": {"floor": 9.0}}) == (None, None)
    assert edges({"0": {"floor": 1000.0}, "4": {"error": "x"},
                  "8": {"floor": 9000.0}}) == (0, 8)

    # 7. ВТОРОЙ ВИД ОБРЫВА: доход вдвое. Числа настоящие - AUDJPY 23.09,
    #    где пол вырос всего в 1.15 раза и порог по полу не взял.
    assert income_collapse(9405, 2707) is True
    assert is_cliff(6941, 7961) is False
    assert income_collapse(9405, 5000) is False

    # 8. ОТРИЦАТЕЛЬНАЯ БАЗА ВЕРДИКТА НЕ ИМЕЕТ. Деление на минус дало бы
    #    "обвал" там, где убыток стал меньше.
    assert income_collapse(-100, -500) is False
    assert income_collapse(0, -500) is False

    print("t414_cliff_map: 8 самопроверок пройдено")
    return 0


def render(st) -> str:
    import provenance
    L = ["КАРТА ОБРЫВОВ: ЗАПАС ТЕЙКА ДО ВЗРЫВА ПОЛА"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"символов": len(st), "депозит": int(DEPOSIT),
               "порог ступеньки": "пол вырос в %.1f раза" % CLIFF_RATIO},
        window="%s..%s" % (D_FROM, D_TO),
        source="чемпионы T215, лента tick_cache (наша)"))
    L.append("")
    L.append("%-8s %9s %10s %10s %8s %8s  %-11s %s"
             % ("символ", "тейк b/s", "пол базы", "пол за краем", "безоп.",
                "обрыв", "запас", "обвал дохода"))
    rows = []
    for sym, rec in sorted(st.items()):
        pts = rec.get("points") or {}
        base = pts.get("0")
        if not base or "floor" not in base or "income" not in base:
            continue
        lo, hi = edges(pts)
        gap = "нет обрыва" if hi is None else "%+d пипса" % hi
        worst = max((p["floor"] for p in pts.values() if "floor" in p),
                    default=0.0)
        drop = None
        for k in sorted((int(x) for x in pts), key=int):
            if k <= 0 or "income" not in pts[str(k)]:
                continue
            if income_collapse(base["income"], pts[str(k)]["income"]):
                drop = k if drop is None else min(drop, k)
        rows.append((hi if hi is not None else 999, sym))
        L.append("%-8s %9s %10.0f %10.0f %8s %8s  %-11s %s"
                 % (sym, "%d/%d" % (rec["tp_buy"], rec["tp_sell"]),
                    base["floor"], worst,
                    "%+d" % lo, "-" if hi is None else "%+d" % hi, gap,
                    "" if drop is None else "доход вдвое с %+d" % drop))
    L.append("")
    tight = [s for k, s in sorted(rows) if k <= 4]
    if tight:
        L.append("БЛИЖЕ ВСЕГО К КРАЮ (обрыв в четырёх пипсах или меньше): %s"
                 % ", ".join(tight))
    L.append("")
    L.append("ЧИТАТЬ ТАК: запас - это расстояние в пипсах ярусного тейка от")
    L.append("карточки до первой точки, где пол вырастает В РАЗЫ. Это НЕ")
    L.append("рекомендация двигать тейк и не оценка вероятности: окно одно,")
    L.append("край мерен на нём же. Это мера ХРУПКОСТИ выбранной геометрии.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coarse", action="store_true")
    ap.add_argument("--refine", action="store_true")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    st = load_state()
    if a.render:
        # ОТЧЁТ ПИШЕТСЯ И ЗДЕСЬ. Первая версия только печатала, и файла не
        # появлялось - а пересборка отчёта по готовому состоянию нужна
        # ровно тогда, когда прогон упал на отрисовке (23.09).
        text = render(st)
        with open(OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
        print(text)
        return 0

    chs = champions()
    print("[обрыв] чемпионов в работе: %d" % len(chs), flush=True)
    todo = []
    for ch in chs:
        rec = st.setdefault(ch["symbol"], {"tp_buy": ch["tp_buy"],
                                           "tp_sell": ch["tp_sell"],
                                           "catalog": ch["catalog"],
                                           "run_id": ch["run_id"],
                                           "points": {}})
        if a.coarse:
            for d in (0,) + COARSE:
                if str(d) not in rec["points"]:
                    todo.append((ch, d))
        if a.refine:
            lo, hi = edges(rec["points"])
            p = next_probe(rec["points"], lo, hi)
            if p is not None:
                todo.append((ch, p))
    print("[обрыв] прогонов в очереди: %d" % len(todo), flush=True)

    for i, (ch, d) in enumerate(todo, 1):
        t0 = time.time()
        try:
            r = one(ch, d)
        except Exception as e:                               # noqa: BLE001
            print("[обрыв] %s d%+d: ОТКАЗ %r" % (ch["symbol"], d, e), flush=True)
            st[ch["symbol"]]["points"][str(d)] = {"error": repr(e)[:200]}
            save_state(st)
            continue
        st[ch["symbol"]]["points"][str(d)] = r
        save_state(st)
        base = st[ch["symbol"]]["points"].get("0")
        mark = ""
        if base and "floor" in base and d and is_cliff(base["floor"], r["floor"]):
            mark = "  <- ОБРЫВ"
        print("[обрыв] %2d/%d %-8s d%+d: доход %8.0f, пол %8.0f, д/п %6.3f%s "
              "(%.0f с)" % (i, len(todo), ch["symbol"], d, r["income"],
                            r["floor"], r["ratio"], mark, time.time() - t0),
              flush=True)

    text = render(st)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
