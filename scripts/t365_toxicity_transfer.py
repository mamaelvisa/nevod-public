# -*- coding: utf-8 -*-
"""T-365: переносится ли ПРИЗНАК ТОКСИЧНОСТИ - долг, названный в выводе кампании.

ЗАЧЕМ. Кампания T-365 (20.09) показала, что рычаг сжатия цели, взведённый на
БОЛЬНУЮ сторону, прибавляет доход, а на здоровой - нет. Но признак токсичности
T-361 (отношение ставки по коротким корзинам к безусловной ставке стороны)
посчитан по ДЕНЬГАМ СУДИМОГО ОКНА. Чтобы применять правило ВПЕРЁД, больную
сторону надо назвать ЗАРАНЕЕ, а это уже отбор по денежной метрике, и правило
проекта требует сперва померить, переносится ли он.

ЧТО ИМЕННО МЕРЯЕТСЯ, И ЭТО НЕ ТО ЖЕ, ЧТО ОБЫЧНАЯ ПРЕДПРОВЕРКА. Решение, которое
принимается на самом деле, - БИНАРНОЕ И ВНУТРИ НОГИ: какую из ДВУХ сторон
лечить. Поэтому главная мера здесь - доля ног, где больная сторона, названная
по первой половине окна, осталась больной во второй. Ранговая корреляция по
всем сторонам сразу считается тоже, но она отвечает на другой вопрос (порядок
сторон МЕЖДУ ногами), и её легко принять за ответ на первый. Обе печатаются
рядом и подписаны.

ПРАВИЛО ПРОЕКТА СОБЛЮДЕНО: вердикт докладывается в ОБЕ стороны разреза -
сигнал с первой половины судится на второй И наоборот.

ГРАНИЦА КОРПУСА: корзина целиком относится к той половине, где она ЗАКРЫЛАСЬ
(почасовой разбивки колен в карточке нет), половины берутся из ОДНОГО окна,
и независимых наблюдений столько, сколько НОГ, а не сторон.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SHORT_H = 48.0            # тот же порог "короткой" корзины, что в T-361
MIN_BASKETS = 8           # меньше - сторона в половине не судится
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T365_toxicity_transfer.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T365_toxicity_transfer.json")


def toxicity_of(rows: list) -> tuple:
    """Признак T-361 по списку корзин стороны: (признак, корзин, ставка).

    Возвращает None вместо признака, когда безусловная ставка НЕ ПОЛОЖИТЕЛЬНА:
    отношение к нулю или к минусу не является мерой пересиживания, и подставлять
    туда бесконечность значило бы протащить в ранжирование выдуманное число.
    """
    if not rows:
        return None, 0, 0.0
    busy = sum(r[2] for r in rows)
    total = sum(r[3] for r in rows)
    if busy <= 0.0:
        return None, len(rows), 0.0
    rate = total / busy
    short = [r for r in rows if r[2] <= SHORT_H]
    sh = sum(r[2] for r in short)
    if rate <= 0.0 or sh <= 0.0:
        return None, len(rows), rate
    rate_hi = sum(r[3] for r in short) / sh
    return rate_hi / rate, len(rows), rate


def halves_of(rows: list, mid) -> tuple:
    """Корзины стороны, разложенные по половинам окна ПО МОМЕНТУ ЗАКРЫТИЯ."""
    a = [r for r in rows if r[1] is not None and r[1] <= mid]
    b = [r for r in rows if r[1] is not None and r[1] > mid]
    return a, b


def legs_data(symbols=None) -> list:
    """По каждой ноге: признак обеих сторон в обеих половинах."""
    import t361_toxic_exposure as TX
    from champions import champion_card, all_effective
    from python_bridge.catalog import cardfile
    if symbols:
        syms = list(symbols)
    else:
        syms = sorted({(e.get("symbol") or "").upper()
                       for e in all_effective() if e.get("symbol")})
    out = []
    for sym in syms:
        try:
            path = champion_card(sym)
            card = cardfile.read_json(path)
        except Exception as e:                                  # noqa: BLE001
            out.append({"symbol": sym, "skip": "карточка не прочлась: %s" % e})
            continue
        cyc = TX.cycles_of(card)
        if not cyc:
            out.append({"symbol": sym, "skip": "циклов нет"})
            continue
        rows = {s: TX.side_rows(cyc, w) for s, w in (("buy", 1), ("sell", -1))}
        opens = [r[0] for s in rows for r in rows[s] if r[0] is not None]
        closes = [r[1] for s in rows for r in rows[s] if r[1] is not None]
        if not opens or not closes:
            out.append({"symbol": sym, "skip": "нет моментов открытия/закрытия"})
            continue
        mid = min(opens) + (max(closes) - min(opens)) / 2
        rec = {"symbol": sym, "mid": str(mid), "sides": {}}
        for s in ("buy", "sell"):
            a, b = halves_of(rows[s], mid)
            ta, na, ra = toxicity_of(a)
            tb, nb, rb = toxicity_of(b)
            rec["sides"][s] = {"tox_a": ta, "n_a": na, "rate_a": ra,
                               "tox_b": tb, "n_b": nb, "rate_b": rb}
        out.append(rec)
    return out


def judge(legs: list) -> dict:
    """Главная мера: удержался ли ЯРЛЫК больной стороны при переходе половины."""
    import rank_signal as RS
    fwd_ok = fwd_n = back_ok = back_n = 0
    pairs_a, pairs_b, names = [], [], []
    detail = []
    for L in legs:
        if L.get("skip"):
            detail.append((L["symbol"], "-", L["skip"]))
            continue
        b, s = L["sides"]["buy"], L["sides"]["sell"]
        enough = all(x["n_a"] >= MIN_BASKETS and x["n_b"] >= MIN_BASKETS
                     for x in (b, s))
        known = all(x["tox_a"] is not None and x["tox_b"] is not None
                    for x in (b, s))
        if not (enough and known):
            why = ("корзин мало (%d/%d buy, %d/%d sell)"
                   % (b["n_a"], b["n_b"], s["n_a"], s["n_b"])) if not enough \
                  else "ставка стороны не положительна - признак не определён"
            detail.append((L["symbol"], "-", why))
            continue
        sick_a = "buy" if b["tox_a"] > s["tox_a"] else "sell"
        sick_b = "buy" if b["tox_b"] > s["tox_b"] else "sell"
        fwd_n += 1
        back_n += 1
        hit = sick_a == sick_b
        fwd_ok += 1 if hit else 0
        back_ok += 1 if hit else 0      # ярлык симметричен: совпал или нет
        detail.append((L["symbol"],
                       "%s -> %s" % (sick_a, sick_b),
                       "УДЕРЖАЛСЯ" if hit else "ПЕРЕВЕРНУЛСЯ"))
        for side in ("buy", "sell"):
            pairs_a.append(L["sides"][side]["tox_a"])
            pairs_b.append(L["sides"][side]["tox_b"])
            names.append("%s %s" % (L["symbol"], side))
    sig = RS.signal(pairs_a, pairs_b, name="признак токсичности, все стороны")
    sig_back = RS.signal(pairs_b, pairs_a, name="он же, обратный разрез")
    return {"fwd_ok": fwd_ok, "fwd_n": fwd_n, "back_ok": back_ok,
            "back_n": back_n, "detail": detail, "sig": sig,
            "sig_back": sig_back, "n_sides": len(pairs_a)}


def render(legs: list, j: dict) -> str:
    L = ["T-365: ПЕРЕНОСИТСЯ ЛИ ПРИЗНАК ТОКСИЧНОСТИ", "",
         "Долг, названный в выводе кампании T-365. Рычаг, взведённый на БОЛЬНУЮ",
         "сторону, прибавляет доход - но чтобы применять правило вперёд, больную",
         "сторону надо назвать ЗАРАНЕЕ, а признак посчитан по деньгам окна.",
         "Заданий ферме - ноль, читаются карточки паспортных чемпионов.", "",
         "ГЛАВНАЯ МЕРА - БИНАРНАЯ И ВНУТРИ НОГИ, потому что именно такое решение и",
         "принимается: какую из ДВУХ сторон лечить. Ранговая корреляция по всем",
         "сторонам сразу отвечает на другой вопрос и подписана отдельно.", "",
         "ПО НОГАМ (ярлык больной стороны: первая половина -> вторая):"]
    for sym, mv, note in j["detail"]:
        L.append("   %-10s %-14s %s" % (sym, mv, note))
    n, ok = j["fwd_n"], j["fwd_ok"]
    L += ["",
          "ЯРЛЫК УДЕРЖАЛСЯ на %d ногах из %d (%s)."
          % (ok, n, ("%.0f%%" % (100.0 * ok / n)) if n else "нет ног"),
          "СЛУЧАЙНОЕ ОЖИДАНИЕ при бросании монеты - 50%. Ног, которые прошли отбор",
          "по числу корзин и определённости признака: %d." % n, ""]
    if n:
        # ВЕРДИКТ ЧИСЛОМ, А НЕ ФРАЗОЙ: первая редакция печатала "запас мал" при
        # 13 из 14, то есть при вероятности случайного исхода меньше одной
        # тысячной. Шаблонная оценка вместо счёта - это ровно тот порок, за
        # который проект платил весь день.
        import math
        tail = sum(math.comb(n, k) for k in range(ok, n + 1)) / float(2 ** n)
        L.append("ВЕРОЯТНОСТЬ ТАКОГО ИЛИ ЛУЧШЕГО ИСХОДА У МОНЕТЫ: %.4f" % tail)
        if tail < 0.01:
            L.append("ЧИТАТЬ ТАК: устойчивость ярлыка НЕ объясняется случайностью.")
            L.append("Но ноги делят одно окно и один рынок, поэтому независимость")
            L.append("наблюдений здесь допущение, а не факт - число завышено в пользу")
            L.append("сигнала, и насколько, этим корпусом не установить.")
        elif ok * 2 <= n:
            L.append("ЧИТАТЬ ТАК: ярлык переворачивается не реже, чем держится.")
        else:
            L.append("ЧИТАТЬ ТАК: перевес есть, но монета даёт такой исход часто.")
    if False:
        if ok == n:
            L.append("ЧИТАТЬ ТАК: ярлык не перевернулся НИ РАЗУ. Это НЕ значит, что")
            L.append("признак переносится в сильном смысле - при %d ногах даже" % n)
            L.append("монета даёт такой исход с вероятностью 1 из %d." % (2 ** n))
        elif ok * 2 <= n:
            L.append("ЧИТАТЬ ТАК: ярлык переворачивается не реже, чем держится -")
            L.append("выбирать сторону заранее по этому признаку НЕЛЬЗЯ.")
        else:
            L.append("ЧИТАТЬ ТАК: ярлык чаще держится, чем нет, но запас мал;")
            L.append("на таком числе ног это не основание для отбора.")
    L += ["", "РАНГОВАЯ МЕРА ПО ВСЕМ СТОРОНАМ (это ДРУГОЙ вопрос - порядок сторон",
          "МЕЖДУ ногами; сторон %d, но независимых наблюдений всё равно %d):"
          % (j["n_sides"], n)]
    for s in (j["sig"], j["sig_back"]):
        L.append("   %-36s rho %-7s d/s %-6s %s"
                 % (s.get("name", ""), s.get("rho"), s.get("ratio"),
                    s.get("verdict")))
    L += ["", "ПОРОГИ ПРАВИЛА: rho > 0.4 И drift/spread < 1.0, в ОБЕ стороны разреза.",
          "",
          "ГРАНИЦА КОРПУСА: корзина целиком отнесена к половине, где ЗАКРЫЛАСЬ;",
          "половины взяты из ОДНОГО окна, независимых лет здесь нет; независимых",
          "наблюдений столько, сколько НОГ, а не сторон.",
          "ГРАНИЦА КОРПУСА: обратный разрез для БИНАРНОГО ярлыка совпадает с прямым",
          "по построению (ярлык либо тот же, либо нет), поэтому отдельного счёта",
          "назад у него нет - он есть только у ранговой меры."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    bad = []
    # 1. НЕПОЛОЖИТЕЛЬНАЯ СТАВКА НЕ ДАЁТ ПРИЗНАКА, а не даёт бесконечность
    t, n, r = toxicity_of([(0, 1, 100.0, -50.0), (0, 2, 10.0, -5.0)])
    if t is not None:
        bad.append("сторона в минусе получила признак %r" % t)
    # 2. нет висяков - признак равен 1 (все корзины короткие)
    t, _n, _r = toxicity_of([(0, 1, 10.0, 5.0), (0, 2, 20.0, 10.0)])
    if t is None or abs(t - 1.0) > 1e-9:
        bad.append("сторона без висяков дала признак %r вместо 1.0" % t)
    # 3. висяк ОБЯЗАН поднимать признак выше 1
    t2, _n, _r = toxicity_of([(0, 1, 10.0, 10.0), (0, 2, 1000.0, 0.0)])
    if t2 is None or t2 <= 1.0:
        bad.append("висяк не поднял признак: %r" % t2)
    # 4. РАЗРЕЗ ПО ЗАКРЫТИЮ, а не по открытию: корзина, открытая до середины и
    #    закрытая после, обязана попасть во ВТОРУЮ половину
    a, b = halves_of([(0, 10, 1.0, 1.0), (5, 30, 1.0, 1.0)], 20)
    if len(a) != 1 or len(b) != 1:
        bad.append("разрез по закрытию сломан: %d/%d" % (len(a), len(b)))
    # 5. ПОДСУНУТАЯ ПОЛОМКА: если ярлык считать по СТАВКЕ вместо признака,
    #    судья обязан дать другой ответ - проверяем, что судья вообще смотрит
    #    на признак, а не на что попало
    fake = [{"symbol": "X", "mid": "m",
             "sides": {"buy": {"tox_a": 40.0, "n_a": 10, "rate_a": 1.0,
                               "tox_b": 40.0, "n_b": 10, "rate_b": 1.0},
                       "sell": {"tox_a": 2.0, "n_a": 10, "rate_a": 1.0,
                                "tox_b": 2.0, "n_b": 10, "rate_b": 1.0}}},
            {"symbol": "Y", "mid": "m",
             "sides": {"buy": {"tox_a": 40.0, "n_a": 10, "rate_a": 1.0,
                               "tox_b": 2.0, "n_b": 10, "rate_b": 1.0},
                       "sell": {"tox_a": 2.0, "n_a": 10, "rate_a": 1.0,
                                "tox_b": 40.0, "n_b": 10, "rate_b": 1.0}}}]
    j = judge(fake)
    if j["fwd_n"] != 2 or j["fwd_ok"] != 1:
        bad.append("судья ошибся на сцене из двух ног: %d из %d"
                   % (j["fwd_ok"], j["fwd_n"]))
    # 6. НОГА С МАЛЫМ ЧИСЛОМ КОРЗИН НЕ СУДИТСЯ, а не считается удачей
    thin = [{"symbol": "Z", "mid": "m",
             "sides": {"buy": {"tox_a": 40.0, "n_a": 2, "rate_a": 1.0,
                               "tox_b": 40.0, "n_b": 2, "rate_b": 1.0},
                       "sell": {"tox_a": 2.0, "n_a": 2, "rate_a": 1.0,
                                "tox_b": 2.0, "n_b": 2, "rate_b": 1.0}}}]
    if judge(thin)["fwd_n"] != 0:
        bad.append("нога с двумя корзинами попала в счёт")
    if bad:
        print("САМОПРОВЕРКА t365_toxicity_transfer: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t365_toxicity_transfer: OK (неположительная ставка не даёт "
          "признака, разрез по закрытию, тонкая нога не судится)")
    return 0


def main(argv=None) -> int:
    import io
    import json
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = legs_data(a.symbols)
    j = judge(legs)
    txt = render(legs, j)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps({"legs": legs, "judge": {k: v for k, v in j.items()
                                            if k != "detail"}},
                   ensure_ascii=False, indent=1))
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
