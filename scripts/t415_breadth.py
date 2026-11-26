# -*- coding: utf-8 -*-
"""T-415, ПРОВЕРКА НА ШИРИНУ: рычаг свопа по всем чемпионам.

ЗАЧЕМ ОТДЕЛЬНЫЙ ПРОХОД. На EURUSD рычаг дал +11.1% дохода при чуть
УПАВШЕМ поле и обнулил все пять убыточных корзин, и чужая лента повторила
это независимо (+14.2%). Но по ФОРМЕ это рычаг "держать убыточную корзину
дольше", а у такой формы хвост уже измерен в этом проекте в другом месте:
один висяк стоит дохода двадцати шести хороших кварталов. Вывод с одного
символа тут стоит ровно столько, сколько стоит один бросок монеты.

ЧТО СЧИТАЕТСЯ ОТВЕТОМ. Не среднее по символам, а ПАРНЫЙ СЧЁТ: на скольких
ногах рычаг выиграл по доход/пол, на скольких проиграл, и - отдельно -
что он сделал с ЧИСЛОМ УБЫТОЧНЫХ КОРЗИН, потому что именно его он чинит по
замыслу. Нога, где доход вырос, а пол взорвался, считается проигрышем:
рычаг продаётся как бесплатный, и одна такая нога это опровергает.

ЭТО НЕ ОТБОР. Ни один символ не получает рекомендации; печатается счёт
побед и поражений и те ноги, где рычаг сделал ХУЖЕ.

ЗАПУСК:
    python -X utf8 scripts/t415_breadth.py --self-test
    python -X utf8 scripts/t415_breadth.py
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: один рычаг по многим ногам, парный счёт
#            печатается явно строкой ниже; вердиктная таблица двух рук одного
#            прогона живёт в scripts/t415_swap_lever.py.
# rank:ok - ранжирования нет: ноги не сортируются в отбор, печатается счёт.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")
MODE = "cost_only"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T415_breadth.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T415_breadth.json")

#: Пол вырос в полтора раза - это уже не шум, а цена. Порог мягче, чем у
#: карты обрывов (там 2.0), нарочно: там искали катастрофу, здесь - плату.
FLOOR_WORSE = 1.5


def outcome(off, on, floor_worse=FLOOR_WORSE):
    """Вердикт по одной ноге: 'выиграл' | 'проиграл' | 'ничья'.

    Взрыв пола перебивает любой доход. Рычаг продаётся как бесплатный, и
    одна нога с выросшим в полтора раза полом это опровергает - поэтому
    проверка стоит ПЕРВОЙ, а не входит в отношение.
    """
    if off["floor"] and on["floor"] / off["floor"] >= floor_worse:
        return "проиграл"
    a, b = off["ratio"], on["ratio"]
    if abs(b - a) <= 1e-9:
        return "ничья"
    return "выиграл" if b > a else "проиграл"


def one(ch, mode, cache_dir=OURS):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    from t415_swap_lever import losers
    patch = None if mode == "off" else {
        "noloss_swap_mode_base_buy": mode,
        "noloss_swap_mode_base_sell": mode,
    }
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=cache_dir, sink=sink,
                       config_patch=patch)
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    n, tot, old = losers(sink.get("cycles"))
    return {"mode": mode, "income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "holding": m.get("holding_hours_mean"),
            "loss_count": n, "loss_sum": tot, "loss_old": old}


def _selftest() -> int:
    # 1. ВЗРЫВ ПОЛА ПЕРЕБИВАЕТ ЛЮБОЙ ДОХОД. Нога, где доход вырос вдвое, а
    #    пол втрое, - это проигрыш, а не победа по отношению.
    off = {"floor": 1000.0, "ratio": 3.0}
    assert outcome(off, {"floor": 3000.0, "ratio": 4.0}) == "проиграл"

    # 2. ПОРОГ ИМЕННО ПОЛТОРА, И ОН ГРАНИЧНЫЙ СЛУЧАЙ ВКЛЮЧАЕТ.
    assert outcome(off, {"floor": 1500.0, "ratio": 9.0}) == "проиграл"
    assert outcome(off, {"floor": 1499.0, "ratio": 9.0}) == "выиграл"

    # 3. БЕЗ ВЗРЫВА СУДИТ ОТНОШЕНИЕ, В ОБЕ СТОРОНЫ.
    assert outcome(off, {"floor": 1000.0, "ratio": 3.5}) == "выиграл"
    assert outcome(off, {"floor": 1000.0, "ratio": 2.5}) == "проиграл"
    assert outcome(off, {"floor": 1000.0, "ratio": 3.0}) == "ничья"

    # 4. НУЛЕВОЙ ПОЛ БАЗЫ НЕ РОНЯЕТ И НЕ ОБЪЯВЛЯЕТ ВЗРЫВ.
    assert outcome({"floor": 0.0, "ratio": 1.0},
                   {"floor": 5000.0, "ratio": 2.0}) == "выиграл"

    print("t415_breadth: 4 самопроверки пройдено")
    return 0


def render(st) -> str:
    import provenance
    L = ["T-415 НА ШИРИНУ: РЫЧАГ СВОПА ПО ЧЕМПИОНАМ"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"ног": len(st), "режим": MODE, "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="чемпионы T215, лента tick_cache (наша)"))
    L.append("")
    L.append("%-8s %10s %10s %9s %9s %8s %8s  %s"
             % ("символ", "доход off", "доход on", "пол off", "пол on",
                "убыт off", "убыт on", "вердикт"))
    won = lost = tie = 0
    fixed = broke = 0
    for sym, rec in sorted(st.items()):
        off, on = rec.get("off"), rec.get(MODE)
        if not off or not on or "error" in off or "error" in on:
            continue
        v = outcome(off, on)
        won += v == "выиграл"
        lost += v == "проиграл"
        tie += v == "ничья"
        if off["loss_count"] and not on["loss_count"]:
            fixed += 1
        if on["loss_count"] > off["loss_count"]:
            broke += 1
        L.append("%-8s %10.0f %10.0f %9.0f %9.0f %8d %8d  %s"
                 % (sym, off["income"], on["income"], off["floor"],
                    on["floor"], off["loss_count"], on["loss_count"], v))
    L.append("")
    L.append("ПАРНЫЙ СЧЁТ по доход/пол: выиграл %d, проиграл %d, ничья %d из %d ног"
             % (won, lost, tie, won + lost + tie))
    L.append("УБЫТОЧНЫЕ КОРЗИНЫ: обнулены на %d ногах, стало больше на %d"
             % (fixed, broke))
    L.append("")
    L.append("ЧИТАТЬ ТАК: нога, где доход вырос, а пол вырос в полтора раза,")
    L.append("считается ПРОИГРЫШЕМ - рычаг продаётся как бесплатный, и одна")
    L.append("такая нога это опровергает. Счёт, а не среднее: среднее по")
    L.append("символам прячет ровно тот хвост, ради которого проход ставился.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        print(render(st))
        return 0

    from t414_cliff_map import champions
    chs = champions()
    print("[ширина] ног в работе: %d" % len(chs), flush=True)
    for i, ch in enumerate(chs, 1):
        rec = st.setdefault(ch["symbol"], {})
        for mode in ("off", MODE):
            if mode in rec:
                continue
            t0 = time.time()
            try:
                rec[mode] = one(ch, mode)
            except Exception as e:                           # noqa: BLE001
                rec[mode] = {"error": repr(e)[:200]}
                print("[ширина] %-8s %-10s ОТКАЗ %r" % (ch["symbol"], mode, e),
                      flush=True)
            else:
                r = rec[mode]
                print("[ширина] %2d/%d %-8s %-10s: доход %8.0f, пол %8.0f, "
                      "убыточных %d (%.0f с)"
                      % (i, len(chs), ch["symbol"], mode, r["income"],
                         r["floor"], r["loss_count"], time.time() - t0),
                      flush=True)
            with open(OUT_JSON, "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=1)

    text = render(st)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
