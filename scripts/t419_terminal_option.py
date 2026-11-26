# -*- coding: utf-8 -*-
"""T-419: ТЕРМИНАЛЬНЫЙ ВИСЯК - ОЦЕНКА ПО ОДНОЙ ТОЧКЕ ИЛИ ЗАРАБОТАННЫЕ ДЕНЬГИ.

ЗАЧЕМ. net_profit_liquidation оценивает КАЖДУЮ открытую на конце окна
корзину по последнему тику. То есть итог любого четырёхлетнего прогона
содержит оценку по ОДНОЙ точке - удачной или неудачной, - и она не отличима
от денег, которые действительно получены. На EURUSD это мелочь (-265 из
4684), но у ног с тяжёлыми висяками может быть основным слагаемым.

ЧТО ДЕЛАЕТ ПРОВЕРКУ ВОЗМОЖНОЙ. Лента доведена дальше отсечки корпуса: у
семи ног есть окно до 2026-07-28 при корпусном 07-15. Тринадцать дней
НАСТОЯЩЕГО рынка после отсечки - не экстраполяция.

ПОЧЕМУ НЕЛЬЗЯ ПРОСТО СРАВНИТЬ ДВА ИТОГА. Прогон до 07-28 содержит ещё и
тринадцать дней НОВОЙ торговли, и разница двух итогов смешала бы два
разных слагаемых. Поэтому считается адресно: берутся корзины, открытые ДО
07-15 и не закрытые к ней, и смотрится, ЧЕМ ОНИ КОНЧИЛИСЬ в продлённом
прогоне. Первые 07-15 прогона совпадают дословно - движок детерминирован,
и это проверено отдельной строкой.

ЗАПУСК:
    python -X utf8 scripts/t419_terminal_option.py --self-test
    python -X utf8 scripts/t419_terminal_option.py
"""
# netprofit:ok - судит по net_profit_liquidation и разбирает именно его.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: поножный разбор одного слагаемого.
# rank:ok - ранжирования нет: ноги не отбираются.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T419_terminal_option.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T419_terminal_option.json")
D_FROM = "2022-06-01"
D_CUT = "2026-07-15"
D_EXT = "2026-07-28"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")


def open_at(cycles, cut):
    """Корзины, открытые ДО отсечки и не закрытые к ней.

    Именно они и оценены "по одной точке". Корзина, закрытая до отсечки,
    свои деньги уже получила и к вопросу отношения не имеет.
    """
    out = []
    for c in cycles or []:
        ot = c.get("open_time")
        if not ot or str(ot)[:10] > cut[:10] or str(ot) >= cut:
            continue
        ct = c.get("close_time") if c.get("closed") else None
        if ct is None or str(ct) >= cut:
            out.append(c)
    return out


def fate(cycles_ext, cut):
    """Что стало в продлённом прогоне с корзинами, висевшими на отсечке.

    Возвращает (закрылось, осталось висеть, деньги закрывшихся). Деньги
    берутся ТОЛЬКО у закрывшихся: у оставшихся висеть та же беда, что и у
    исходных - оценка по точке, только по другой.
    """
    still, closed, money = 0, 0, 0.0
    for c in open_at(cycles_ext, cut):
        if c.get("closed") and c.get("close_time"):
            closed += 1
            money += float(c.get("profit") or 0.0)
        else:
            still += 1
    return closed, still, money


def _selftest() -> int:
    CUT = "2026-07-15"
    # 1. КОРЗИНА, ЗАКРЫТАЯ ДО ОТСЕЧКИ, НЕ ВИСЕЛА - и в счёт не идёт.
    done = {"open_time": "2026-07-01T00:00:00", "closed": True,
            "close_time": "2026-07-10T00:00:00", "profit": 5.0}
    assert open_at([done], CUT) == []

    # 2. КОРЗИНА, ОТКРЫТАЯ ДО ОТСЕЧКИ И ЗАКРЫТАЯ ПОСЛЕ, НА ОТСЕЧКЕ ВИСЕЛА.
    late = {"open_time": "2026-07-01T00:00:00", "closed": True,
            "close_time": "2026-07-20T00:00:00", "profit": 7.0}
    assert open_at([late], CUT) == [late]

    # 3. КОРЗИНА, ОТКРЫТАЯ ПОСЛЕ ОТСЕЧКИ, К ВОПРОСУ ОТНОШЕНИЯ НЕ ИМЕЕТ:
    #    в корпусном прогоне её не существовало вовсе.
    new = {"open_time": "2026-07-20T00:00:00", "closed": False}
    assert open_at([new], CUT) == []

    # 4. НЕЗАКРЫТАЯ И ОТКРЫТАЯ ДО ОТСЕЧКИ - висела и висит.
    hang = {"open_time": "2026-07-01T00:00:00", "closed": False}
    assert open_at([hang], CUT) == [hang]

    # 5. СУДЬБА СЧИТАЕТ ДЕНЬГИ ТОЛЬКО У ЗАКРЫВШИХСЯ. У оставшихся висеть
    #    та же беда - оценка по точке, только по другой, - и приписать им
    #    деньги значило бы повторить ровно ту ошибку, которую мерим.
    cl, st, money = fate([late, hang, new, done], CUT)
    assert (cl, st) == (1, 1), (cl, st)
    assert abs(money - 7.0) < 1e-9, money

    # 6. ПУСТОЕ НЕ РОНЯЕТ.
    assert fate([], CUT) == (0, 0, 0.0)
    assert open_at(None, CUT) == []

    print("t419_terminal_option: 6 самопроверок пройдено")
    return 0


def one(ch, date_to):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=date_to, save=False,
                       require_cache=True, cache_dir=OURS, sink=sink)
    return {"income": float(m.get("net_profit_liquidation") or 0.0),
            "net": float(m.get("net_profit") or 0.0),
            "floating": float(m.get("open_cycle_floating") or 0.0),
            "floor": abs(m.get("equity_max_drawdown") or 0.0),
            "trades": m.get("trades"), "cycles": m.get("cycles")}, \
        sink.get("cycles") or []


def render(st):
    import provenance
    L = ["T-419: ТЕРМИНАЛЬНЫЙ ВИСЯК - ЧЕМ ОН КОНЧИЛСЯ НА САМОМ ДЕЛЕ"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт; два окна, второе длиннее на 13 дней",
        units={"ног": len(st), "депозит": int(DEPOSIT)},
        window="%s..%s против %s..%s" % (D_FROM, D_CUT, D_FROM, D_EXT),
        source="чемпионы T215; лента tick_cache (наша), у семи ног она "
               "доведена до 2026-07-28"))
    L.append("")
    L.append("ПЛАВАЮЩИЙ НА ОТСЕЧКЕ - это и есть оценка по одной точке.")
    L.append("ЗАКРЫЛОСЬ / ВИСИТ - что стало с теми же корзинами за 13 дней.")
    L.append("")
    L.append("%-8s %10s %10s %8s %6s %6s %10s %10s"
             % ("символ", "доход 15", "плаваюш", "доля,%", "закр", "висит",
                "деньги", "ошибка"))
    errs = []
    for sym in sorted(st):
        r = st[sym]
        if "cut" not in r or "ext" not in r:
            continue
        cut, ext = r["cut"], r["ext"]
        share = 100.0 * cut["floating"] / cut["income"] if cut["income"] else float("nan")
        err = r["money"] - cut["floating"] if r["still"] == 0 else float("nan")
        if err == err:
            errs.append(err)
        L.append("%-8s %10.0f %10.1f %8.1f %6d %6d %10.1f %10s"
                 % (sym, cut["income"], cut["floating"], share,
                    r["closed"], r["still"], r["money"],
                    "%.1f" % err if err == err else "-"))
    L.append("")
    L.append("ОШИБКА - это (деньги закрывшихся) минус (плавающая оценка), и")
    L.append("она считается ТОЛЬКО когда висеть не осталось ничего: иначе")
    L.append("часть корзин снова оценена по точке, и сравнивать нечего.")
    if errs:
        import statistics as sst
        L.append("ПО НОГАМ С ПОЛНЫМ РАЗРЕШЕНИЕМ: %d штук, медиана ошибки %.1f, "
                 "сумма %.1f" % (len(errs), sst.median(errs), sum(errs)))
        pos = sum(1 for e in errs if e > 0)
        L.append("ОЦЕНКА ПО ТОЧКЕ ОКАЗАЛАСЬ ЗАНИЖЕННОЙ у %d ног из %d"
                 % (pos, len(errs)))
    L.append("")
    L.append("ЧИТАТЬ ТАК: если ошибка мала и разнозначна, оценка по точке -")
    L.append("честное приближение, и четырёхлетние итоги можно читать как")
    L.append("есть. Если она систематически одного знака, все итоги корпуса")
    L.append("смещены в эту сторону на величину терминального висяка.")
    L.append("ГРАНИЦА КОРПУСА: тринадцать дней - это ОДНА реализация будущего")
    L.append("для каждой ноги, а не распределение. Ног с продлённой лентой")
    L.append("семь, и никакой прогон этого не расширит - лента такая, какая")
    L.append("есть.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    import datetime as dt
    from python_bridge import tick_cache
    from t414_cliff_map import champions
    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        print(render(st))
        return 0

    lo = dt.datetime.strptime(D_FROM, "%Y-%m-%d")
    hi = dt.datetime.strptime(D_EXT, "%Y-%m-%d")
    todo, skip = [], []
    for c in champions():
        if tick_cache._find_covering_window(c["symbol"], lo, hi, OURS):
            todo.append(c)
        else:
            skip.append(c["symbol"])
    print("[висяк] ног с продлённой лентой: %d, без неё: %d (%s)"
          % (len(todo), len(skip), ", ".join(skip)), flush=True)
    for i, ch in enumerate(todo, 1):
        sym = ch["symbol"]
        if sym in st and "ext" in st[sym]:
            continue
        t0 = time.time()
        try:
            cut, cyc_cut = one(ch, D_CUT)
            ext, cyc_ext = one(ch, D_EXT)
        except Exception as e:                               # noqa: BLE001
            print("[висяк] %-8s ОТКАЗ %r" % (sym, e), flush=True)
            st[sym] = {"error": repr(e)[:200]}
        else:
            closed, still, money = fate(cyc_ext, D_CUT)
            st[sym] = {"cut": cut, "ext": ext, "closed": closed,
                       "still": still, "money": money,
                       "hung_at_cut": len(open_at(cyc_cut, D_CUT))}
            print("[висяк] %d/%d %-8s плавающая %8.1f -> закрылось %d на "
                  "%8.1f, висит %d (%.0f с)"
                  % (i, len(todo), sym, cut["floating"], closed, money,
                     still, time.time() - t0), flush=True)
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
