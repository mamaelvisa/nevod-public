# -*- coding: utf-8 -*-
"""T-427: ИЗМЕРЕННЫЙ РЫЧАГ, КОТОРЫЙ ВЫКЛЮЧЕН У ВСЕХ - ДРОССЕЛЬ ПО ВРЕМЕНИ.

ЧТО НАШЛОСЬ 23.09 И КАК. Оператор поправил: "ADX и свечной фильтр мы
протестировали, а то, что это уплыло в архив и теперь никто не помнит -
плохо". Починка поиска по архиву (T-428) немедленно вернула вывод T-163 от
26.08.2026, который никто не помнил:

  "СЛЕПЫЕ ОСИ ПЕРЕПИСИ ОТСУЖЕНЫ: ЧЕТЫРЕ ИЗ ПЯТИ ПУСТЫ, А ПЯТАЯ - ДРОССЕЛЬ
   ПО ВРЕМЕНИ НА ЧЕТЫРЁХ ЧАСАХ - ЛУЧШИЙ ПОЛ-СБЕРЕГАЮЩИЙ РЫЧАГ СЕМЬИ"
  (2 040 прогонов фермы, ошибок 0; mts14400: висяков 105 из 170 против 116
   у базы, медиана медиан +197.3 против +136.4, доход/пол 0.0443 против
   0.0317, ПОЛ ЛУЧШЕ БАЗЫ 10 ИЗ 10, хуже базы не стало нигде)

А min_time_step у ВСЕХ 22 нынешних чемпионов стоит НОЛЬ. То есть рычаг,
измеренный положительно на двух тысячах прогонов, выключен везде - и это
ровно тот класс, о котором предупреждал оператор, только в обратную
сторону: не "крутим заново дискредитированное", а "держим выключенным
доказанное".

ЧТО ЗДЕСЬ ПРОВЕРЯЕТСЯ И ПОЧЕМУ ЭТО НЕ ПОВТОР T-163. T-163 мерил на СЕМЬЕ
EURCAD (12 плеч x 170 кварталов) - то есть на одном символе и на квартальных
окнах. Здесь: 21 чемпион, четырёхлетнее окно, полная книга издержек. Вопрос
не "работает ли рычаг" (это измерено), а "переносится ли он с одной семьи
на весь портфель" - и это другой вопрос, на который семья ответить не может.

БАЗА НЕ ПЕРЕСЧИТЫВАЕТСЯ: рука "off" каждого чемпиона уже посчитана сегодня
в T-415 на ширину, тем же драйвером и тем же окном. Брать её оттуда - не
экономия, а условие сравнимости.

ЗАПУСК:
    python -X utf8 scripts/t427_mts_revisit.py --self-test
    python -X utf8 scripts/t427_mts_revisit.py
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: один рычаг по многим ногам, парный счёт
#            печатается строкой ниже.
# rank:ok - ранжирования нет: ноги не сортируются в отбор.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

BASE = os.path.join(ROOT, "docs", "reports", "T415_breadth.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T427_mts_revisit.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T427_mts_revisit.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")

#: Четыре часа в СЕКУНДАХ - ровно то значение, на котором T-163 получил
#: лучший результат семьи. Другие значения тут не перебираются нарочно:
#: перебор был бы отбором, а это проверка ПЕРЕНОСА уже измеренной точки.
MTS = 14400


def one(ch, mts, cache_dir=OURS):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    from t415_swap_lever import losers
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=cache_dir, sink=sink,
                       config_patch={"min_time_step": mts} if mts else None)
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    n, tot, old = losers(sink.get("cycles"))
    return {"income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "holding": m.get("holding_hours_mean"),
            "loss_count": n, "loss_old": old}


def outcome(off, on):
    """Вердикт по ноге. Пол - первый критерий: рычаг продаётся как
    ПОЛ-СБЕРЕГАЮЩИЙ, значит нога с выросшим полом опровергает его по
    существу, чем бы ни кончился доход."""
    if off["floor"] and on["floor"] > off["floor"]:
        floor_ok = False
    else:
        floor_ok = True
    better = on["ratio"] > off["ratio"]
    if floor_ok and better:
        return "выиграл"
    if not floor_ok and not better:
        return "проиграл"
    return "пополам"


def _selftest() -> int:
    # 1. ПОЛ - ПЕРВЫЙ КРИТЕРИЙ, и нога с выросшим полом не может быть
    #    чистой победой, даже если отношение улучшилось.
    off = {"floor": 1000.0, "ratio": 3.0}
    assert outcome(off, {"floor": 900.0, "ratio": 3.5}) == "выиграл"
    assert outcome(off, {"floor": 1100.0, "ratio": 2.5}) == "проиграл"
    assert outcome(off, {"floor": 1100.0, "ratio": 3.5}) == "пополам"
    assert outcome(off, {"floor": 900.0, "ratio": 2.5}) == "пополам"

    # 2. РАВНЫЙ ПОЛ СЧИТАЕТСЯ НЕ ХУЖЕ: рычаг обещал "хуже не стало нигде".
    assert outcome(off, {"floor": 1000.0, "ratio": 3.5}) == "выиграл"

    # 3. ЗНАЧЕНИЕ РЫЧАГА - ИМЕННО ИЗМЕРЕННОЕ, а не круглое. Подмена на
    #    "4 часа в минутах" дала бы 240 и молча другой опыт.
    assert MTS == 14400

    print("t427_mts_revisit: 3 самопроверки пройдено")
    return 0


def render(rows):
    import provenance
    L = ["T-427: ДРОССЕЛЬ ПО ВРЕМЕНИ - ПЕРЕНОСИТСЯ ЛИ ИЗМЕРЕННЫЙ РЫЧАГ НА ПОРТФЕЛЬ"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"ног": len(rows), "min_time_step, с": MTS, "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="чемпионы T215; база - рука off из T415_breadth.json, тот же "
               "драйвер и то же окно"))
    L.append("")
    L.append("ИСТОЧНИК ГИПОТЕЗЫ: T-163 от 26.08 на семье EURCAD, 2 040 прогонов -")
    L.append("пол лучше базы 10 из 10, доход/пол 0.0443 против 0.0317. У всех 22")
    L.append("нынешних чемпионов min_time_step = 0.")
    L.append("")
    L.append("%-8s %10s %10s %9s %9s %8s %8s  %s"
             % ("символ", "доход 0", "доход 4ч", "пол 0", "пол 4ч",
                "сдел 0", "сдел 4ч", "вердикт"))
    won = lost = half = 0
    floor_better = 0
    for r in sorted(rows, key=lambda z: z["symbol"]):
        off, on = r["off"], r["on"]
        v = outcome(off, on)
        won += v == "выиграл"
        lost += v == "проиграл"
        half += v == "пополам"
        floor_better += on["floor"] <= off["floor"]
        L.append("%-8s %10.0f %10.0f %9.0f %9.0f %8s %8s  %s"
                 % (r["symbol"], off["income"], on["income"], off["floor"],
                    on["floor"], off["trades"], on["trades"], v))
    n = won + lost + half
    L.append("")
    L.append("ПАРНЫЙ СЧЁТ: выиграл %d, проиграл %d, пополам %d из %d ног"
             % (won, lost, half, n))
    L.append("ПОЛ НЕ ХУЖЕ БАЗЫ: %d из %d ног (T-163 обещал 10 из 10 на своей семье)"
             % (floor_better, n))
    L.append("")
    L.append("ЧИТАТЬ ТАК: рычаг продавался как ПОЛ-СБЕРЕГАЮЩИЙ, поэтому нога с")
    L.append("выросшим полом опровергает его по существу, чем бы ни кончился")
    L.append("доход. Это проверка ПЕРЕНОСА с одной семьи на портфель, а не")
    L.append("перепроверка самого рычага - его уже измерили двумя тысячами")
    L.append("прогонов, и переоткрывать это не нужно.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t414_cliff_map import champions
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        rows = [{"symbol": k, **v} for k, v in st.items() if "on" in v]
        print(render(rows))
        return 0

    chs = champions()
    print("[дроссель] ног в работе: %d" % len(chs), flush=True)
    for i, ch in enumerate(chs, 1):
        sym = ch["symbol"]
        b = (base.get(sym) or {}).get("off")
        if not b or "error" in b:
            print("[дроссель] %-8s базы нет, пропуск" % sym, flush=True)
            continue
        if sym in st and "on" in st[sym]:
            continue
        t0 = time.time()
        try:
            on = one(ch, MTS)
        except Exception as e:                               # noqa: BLE001
            print("[дроссель] %-8s ОТКАЗ %r" % (sym, e), flush=True)
            st[sym] = {"off": b, "error": repr(e)[:200]}
        else:
            st[sym] = {"off": b, "on": on}
            print("[дроссель] %2d/%d %-8s доход %8.0f -> %8.0f, пол %8.0f -> "
                  "%8.0f, сделок %s -> %s (%.0f с)"
                  % (i, len(chs), sym, b["income"], on["income"], b["floor"],
                     on["floor"], b["trades"], on["trades"], time.time() - t0),
                  flush=True)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)

    rows = [{"symbol": k, **v} for k, v in st.items() if "on" in v]
    text = render(rows)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
