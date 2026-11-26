# -*- coding: utf-8 -*-
"""T-414: КРУТИМ ТЕЙК НА ОБЕИХ ЛЕНТАХ - ДВИГАЕТСЯ ЛИ ОПТИМУМ ГЕОМЕТРИИ.

ЗАКАЗ ОПЕРАТОРА 22.09: "мы не корректируем TP под увеличенный спред, это
может влиять на результаты... больше платим при той же зарплате. Давай
попробуем ради эксперимента покрутить TP на новой ленте."

ЧТО ИМЕННО КРУТИТСЯ, И ЭТО НЕ ТО, ЧТО КАЖЕТСЯ ПО ИМЕНИ ПОЛЯ. У карточки
tp_type = tp_level_without_loss, и поле take_profit_control_noloss_fixpips=3
в НАШЕМ движке для неё МЁРТВОЕ: ветка ct-таймера недостижима, потому что
tiers.tp_type_for возвращает эту строку на любой глубине при
take_proffit_level3 = 0 (python_bridge/engine/tick_core.py:1099-1105;
расхождение с советником известно и висит на T-338, ENGINE_PARITY.md:27).
Настоящая "зарплата" - ЯРУСНОЕ смещение над безубытком:
take_proffit_base_pips_buy = 33, sell = 16, и с глубиной цель у buy
сокращается на 1 за колено (level1 = 4, corr = -1), а у sell растёт на 2
(level1 = 2, corr = +2). Поля целочисленные, поэтому шаг развёртки - целый
пипс; долей пипса, равной разнице спредов (0.174), не существует.

ПОЧЕМУ РАЗВЁРТКА ИДЁТ НА ОБЕИХ ЛЕНТАХ. Одна лента отвечает на вопрос "что
будет, если поднять тейк", а нужен другой: "двигается ли оптимум ОТ СМЕНЫ
ЛЕНТЫ". Без контрольной кривой подъём дохода на чужой ленте нельзя отличить
от того, что тейк вообще недокручен - и тогда вывод был бы про карточку, а
не про поставщика данных.

ЭТО ИЗМЕРЕНИЕ, А НЕ ОТБОР. Скрипт печатает КРИВУЮ отклика и НЕ назначает
победителя: выбирать лучшую точку из развёртки - ровно тот случай, который
конституция проекта запрещает без проверки переноса ранга
(scripts/rank_signal.py). Здесь считается смещение вершины, а не её
значение.

ЗАПУСК:
    python -X utf8 scripts/t414_tp_sweep.py --self-test
    python -X utf8 scripts/t414_tp_sweep.py
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: кривая отклика одного рычага по сетке
#            значений, а не парный вердикт двух рук. Парность живёт в
#            scripts/t414_tape_swap.py, куда и смотрит правило.
# rank:ok - ранжирования нет: печатается вершина кривой и её СМЕЩЕНИЕ между
#           лентами, победитель не назначается и в кампанию не уходит.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CARD = "6942bdb4"
CATALOG = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_EURUSD")
SYMBOL = "EURUSD"
DEPOSIT = 90000.0
D_FROM, D_TO = "2022-06-01", "2026-07-15"
OURS = os.path.join(ROOT, "tick_cache")
THEIRS = os.path.join(ROOT, "tick_cache_duka")
TP_BUY, TP_SELL = 33, 16
DELTAS = (-3, -2, -1, 0, 1, 2, 3)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T414_tp_sweep.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T414_tp_sweep.json")


def patch_for(delta: int) -> dict:
    """Сдвиг ЯРУСНОГО тейка на обе стороны. Ниже единицы не опускаем:
    тейк в ноль пипсов над безубытком - это другой механизм, а не соседняя
    точка кривой."""
    return {"take_proffit_base_pips_buy": max(1, TP_BUY + delta),
            "take_proffit_base_pips_sell": max(1, TP_SELL + delta)}


def peak(rows, key="ratio"):
    """(дельта, значение) вершины кривой. rows - [(дельта, словарь)]."""
    best = max(rows, key=lambda r: r[1][key])
    return best[0], best[1][key]


def one(cache_dir, delta):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    sink = {}
    m = run_fixed_pass(RunCatalog(CATALOG), CARD, SYMBOL, DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=cache_dir, sink=sink,
                       config_patch=patch_for(delta))
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return {"income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "closed": m.get("gross_profit", 0.0)
            + m.get("gross_loss", 0.0),
            "floating": m.get("open_cycle_floating"),
            "holding": m.get("holding_hours_mean"),
            "ticks": sink.get("tick_count")}


def render(data) -> str:
    import provenance
    L = ["T-414: РАЗВЁРТКА ЯРУСНОГО ТЕЙКА НА ДВУХ ЛЕНТАХ"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"точек на ленту": len(DELTAS), "депозит": int(DEPOSIT),
               "тейк базовый": "buy %d / sell %d" % (TP_BUY, TP_SELL)},
        window="%s..%s" % (D_FROM, D_TO),
        source="карточка %s; ленты tick_cache и tick_cache_duka" % CARD))
    L.append("")
    L.append("КРУТИТСЯ take_proffit_base_pips (обе стороны сразу), целым пипсом.")
    L.append("Поле take_profit_control_noloss_fixpips для этой карточки МЁРТВОЕ")
    L.append("(ветка ct-таймера недостижима при tp_level_without_loss, T-338).")
    L.append("")
    for tag, rows in data:
        L.append("ЛЕНТА: %s" % tag)
        L.append("%6s %8s %11s %10s %10s %8s %10s %10s %8s"
                 % ("d тейк", "buy/sell", "ликвидация", "пол", "доход/пол",
                    "сделок", "закрытый", "плавающий", "держ,ч"))
        for d, r in rows:
            p = patch_for(d)
            L.append("%+6d %8s %11.2f %10.2f %10.3f %8s %10.2f %10.2f %8.2f"
                     % (d, "%d/%d" % (p["take_proffit_base_pips_buy"],
                                      p["take_proffit_base_pips_sell"]),
                        r["income"], r["floor"], r["ratio"], r["trades"],
                        r["closed"], r["floating"], r["holding"]))
        d_inc, v_inc = peak(rows, "income")
        d_rat, v_rat = peak(rows, "ratio")
        L.append("  вершина по доходу:     %+d пипса (%.2f)" % (d_inc, v_inc))
        L.append("  вершина по доход/пол:  %+d пипса (%.3f)" % (d_rat, v_rat))
        L.append("")
    if len(data) == 2:
        (t1, r1), (t2, r2) = data
        a1, _ = peak(r1, "income")
        a2, _ = peak(r2, "income")
        b1, _ = peak(r1, "ratio")
        b2, _ = peak(r2, "ratio")
        base1 = dict(r1)[0]
        base2 = dict(r2)[0]
        L.append("СМЕЩЕНИЕ ОПТИМУМА МЕЖДУ ЛЕНТАМИ")
        L.append("  по доходу:    %s %+d  ->  %s %+d   (смещение %+d пипса)"
                 % (t1, a1, t2, a2, a2 - a1))
        L.append("  по доход/пол: %s %+d  ->  %s %+d   (смещение %+d пипса)"
                 % (t1, b1, t2, b2, b2 - b1))
        L.append("")
        best2 = dict(r2)[a2]
        L.append("ВОССТАНАВЛИВАЕТ ЛИ ПОДКРУТКА ТЕЙКА ПОТЕРЮ ОТ ЧУЖОЙ ЛЕНТЫ:")
        L.append("  наша лента при своём тейке      %10.2f" % base1["income"])
        L.append("  чужая лента при том же тейке    %10.2f (%+.2f)"
                 % (base2["income"], base2["income"] - base1["income"]))
        L.append("  чужая лента при лучшем тейке    %10.2f (%+.2f к своему,"
                 " %+.2f к нашей)"
                 % (best2["income"], best2["income"] - base2["income"],
                    best2["income"] - base1["income"]))
        L.append("")
        L.append("ЧИТАТЬ ТАК: вершина, СОВПАВШАЯ на двух лентах, значит что")
        L.append("геометрия тейка не брокероспецифична - её можно настраивать на")
        L.append("своей ленте и переносить. Разъехавшаяся вершина значит обратное.")
        L.append("Само ЗНАЧЕНИЕ вершины тут не рекомендация: выбирать лучшую")
        L.append("точку развёртки без проверки переноса ранга запрещено")
        L.append("(scripts/rank_signal.py), и этот отчёт победителя не называет.")
    return "\n".join(L) + "\n"


def _selftest() -> int:
    # 1. СДВИГ ИДЁТ НА ОБЕ СТОРОНЫ И ЦЕЛЫМ ПИПСОМ.
    p = patch_for(2)
    assert p == {"take_proffit_base_pips_buy": 35,
                 "take_proffit_base_pips_sell": 18}, p

    # 2. НОЛЬ - ЭТО ИСХОДНАЯ КАРТОЧКА, БЕЗ ПРАВКИ ПО СУЩЕСТВУ.
    p = patch_for(0)
    assert p["take_proffit_base_pips_buy"] == TP_BUY, p
    assert p["take_proffit_base_pips_sell"] == TP_SELL, p

    # 3. ВНИЗ НЕ ПРОВАЛИВАЕМСЯ В НОЛЬ: тейк в ноль пипсов над безубытком -
    #    другой механизм, и точка кривой из него ложная.
    assert patch_for(-99)["take_proffit_base_pips_sell"] == 1

    # 4. ВЕРШИНА ИЩЕТСЯ ПО НАЗВАННОМУ СТОЛБЦУ, А НЕ ПО ПЕРВОМУ ПОПАВШЕМУСЯ.
    rows = [(-1, {"income": 10.0, "ratio": 1.0}),
            (0, {"income": 5.0, "ratio": 9.0}),
            (1, {"income": 7.0, "ratio": 2.0})]
    assert peak(rows, "income") == (-1, 10.0), peak(rows, "income")
    assert peak(rows, "ratio") == (0, 9.0), peak(rows, "ratio")

    # 5. СЕТКА ПО УМОЛЧАНИЮ СИММЕТРИЧНА И СОДЕРЖИТ НОЛЬ - иначе "смещение
    #    вершины" считалось бы от края, а не от исходной точки. Расширенная
    #    сетка (--deltas) симметрии не обязана: она ставится уже ЗНАЯ, в
    #    какую сторону упёрлась вершина.
    assert 0 in DELTAS and min(DELTAS) == -max(DELTAS), DELTAS

    print("t414_tp_sweep: 5 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deltas", default=None,
                    help="сетка сдвигов через запятую; по умолчанию -3..+3. "
                         "Расширять приходится, когда вершина упёрлась в край: "
                         "монотонная кривая на своей сетке вершины не называет.")
    ap.add_argument("--suffix", default="",
                    help="хвост к имени отчёта, чтобы расширение не затёрло базу")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    global DELTAS, OUT_TXT, OUT_JSON
    if a.deltas:
        DELTAS = tuple(int(x) for x in a.deltas.replace(" ", "").split(","))
    if a.suffix:
        OUT_TXT = OUT_TXT.replace(".txt", "_%s.txt" % a.suffix)
        OUT_JSON = OUT_JSON.replace(".json", "_%s.json" % a.suffix)

    data, raw = [], {}
    for tag, cache in (("наша (robo)", OURS), ("чужая (duka)", THEIRS)):
        rows = []
        for d in DELTAS:
            t0 = time.time()
            r = one(cache, d)
            rows.append((d, r))
            raw.setdefault(tag, {})[str(d)] = r
            print("[тейк] %s d%+d (buy %d/sell %d): ликвидация %.2f, пол %.2f, "
                  "доход/пол %.3f, сделок %s (%.0f с)"
                  % (tag, d, patch_for(d)["take_proffit_base_pips_buy"],
                     patch_for(d)["take_proffit_base_pips_sell"],
                     r["income"], r["floor"], r["ratio"], r["trades"],
                     time.time() - t0), flush=True)
            with open(OUT_JSON, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=1)
        data.append((tag, rows))

    text = render(data)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
