# -*- coding: utf-8 -*-
"""T-392: ПАСПОРТ РЫЧАГОВ НА ТИКЕР - меню рычагов по измеренным свойствам символа.

ВОПРОС ОПЕРАТОРА 21.09: есть ли методика подъёма доходности без увеличения
лота в виде ИНДИВИДУАЛЬНОЙ программы для каждого тикера. Ответ по источникам:
НЕТ, и устроено наоборот - результат индивидуальный, программа общая.
search_band(symbol) в python_bridge/config.py имеет ровно ДВЕ записи, "FX" и
"XAUUSD"; все 20 с лишним валютных пар ищутся в одной коробке.

ПОЧЕМУ ПАСПОРТ НАЗЫВАЕТ МЕНЮ РЫЧАГОВ, А НЕ ЗНАЧЕНИЯ ПАРАМЕТРОВ. Это не
стилистика, а прямое следствие двух измерений. Геометрия, подогнанная под окно
отбора, несёт АНТИ-сигнал (медиана случайной половины кандидатов била медиану
отобранных на 3 ногах из 5). А "ранжировать можно то, чего отбор не производил -
символ, ногу, СТРУКТУРНЫЙ признак" разрешено правилом прямо. Значит подбирать
символу ГЕОМЕТРИЮ нельзя, а выбирать ему РЫЧАГ по структурному признаку можно.

СВОЙСТВО ПАРЫ ПРОТИВ СВОЙСТВА ЛЕНТЫ, и различие не косметическое. Правило,
опирающееся на ИМЯ пары или на её КОНФИГ, не переносится на пару, которой мы не
торговали. Правило, опирающееся на измеренное свойство ЛЕНТЫ, переносится - им
можно выбирать НОВЫЙ инструмент. Каждая строка паспорта помечена одним из двух.

ПРАВИЛА МЕНЮ, НАЗВАННЫЕ ДО ПРОВЕРКИ, с источником каждого:
  R1 ЯРУС. Сторона, у которой ярусная цель уходит В МИНУС, несёт ВСТРОЕННУЮ
     капитуляцию: глубокая корзина закрывается в убыток по причине "tp".
     Выключать ярус (flat100) такой ноге ПРОТИВОПОКАЗАНО. Источник: перепись
     ярусов 21.09 объяснила катастрофу flat100 на CADCHF (доход -448.5%, пол
     +618.4%) одним знаком поправки, до прогона. Проверяется в T-390.
     Свойство КОНФИГА (значит пары), не ленты.
  R2 ДЛИНА. Удлинять лестницу нельзя НИКОМУ: доход вниз на 7 ногах из 7,
     знаковый нуль 0.0156, знак переживает выброс сильнейшей ноги (T-391).
     Это ЗАКОН ПО ЗНАКУ и он не зависит от тикера - строка общая для всех.
  R3 УКОРАЧИВАНИЕ. Укорачивать - НЕ правило: 3/7, 4/7, 4/7, 5/7 при p=1.0000.
     Показано только там, где это уже измерено НА ЭТОЙ ноге.
  R4 ЛОТ. Единственный закон корпуса (доход вверх 7 ног из 7 при лоте x3), но
     инвариантность доход/пол к лоту держится НЕ ВЕЗДЕ: сломалась на 3 ногах из
     7, у AUDNZD пол идёт x15.2 при лоте x2 и возвращается к x3.0 при x3.
     Поэтому лот показан только ноге, где инвариантность ПРОВЕРЕНА.
  R5 ГЛУБИНА. Сторона, чьи корзины от 4 колен дают ОТРИЦАТЕЛЬНЫЙ вклад в итог
     ноги, - кандидат на ограничение глубины. Источник: T-358, у EURGBP sell
     это -82.6% итога всей ноги.

ЧЕГО ПАСПОРТ НЕ ДЕЛАЕТ. Он не обещает денег. Он говорит, какой рычаг этой ноге
показан и какой противопоказан, и НАЗЫВАЕТ ПРИЗНАК, по которому так решено, -
чтобы правило можно было оспорить числом, а не мнением.

    python -X utf8 scripts/t392_ticker_passport.py --self-test
    python -X utf8 scripts/t392_ticker_passport.py
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t379_resolution_sweep as T379             # noqa: E402
import t390_tier_flat as T390                    # noqa: E402
import t358_depth_diagnosis as T358              # noqa: E402

#: где у T-388 измерена инвариантность лота, и с каким исходом
LOT_INVARIANCE = {"AUDCAD": True, "CADCHF": True, "EURCAD": True, "USDCAD": True,
                  "AUDNZD": False, "GBPUSD": False, "NZDCAD": False}
#: порог глубины, с которого считается вклад - назван в T-358
DEEP_K = 4


def facts(symbol: str) -> dict:
    """Измеренные структурные факты одного символа. Ничего не решает."""
    from champions import champion_card
    from python_bridge.catalog import cardfile
    out = {"symbol": symbol}
    try:
        cfg = dict((cardfile.read_json(champion_card(symbol)).get("config") or {}))
    except Exception:
        return out
    out["tiers"] = {s: T390.tier_of(cfg, s) for s in ("buy", "sell")}
    out["reach"] = {s: T379.reach(cfg, s) for s in ("buy", "sell")}
    out["step"] = {s: float(T379._g(cfg, "grid_step_base_pips", s) or 0)
                   for s in ("buy", "sell")}
    try:
        sp = T358.spec_of(symbol)
        rng, ndays = T358.daily_range_pips(symbol, sp)
        out["range"] = rng
        out["range_days"] = ndays
        out["step_per_range"] = ((out["step"]["buy"] + out["step"]["sell"]) / 2.0
                                 / rng) if rng else None
        out["swap"] = {"buy": float(sp.get("swap_long") or 0),
                       "sell": float(sp.get("swap_short") or 0)}
    except Exception:
        pass
    card = T358.card_of(symbol)
    if card is not None:
        t = T358.depth_table(card)
        out["total"] = t["total"]
        out["deep"] = {}
        for side in ("buy", "sell"):
            s = t["sides"].get(side)
            if not s:
                continue
            pr, n = T358.deep_share(s, DEEP_K)
            out["deep"][side] = {"profit": pr, "n": n, "side_total": s["total"],
                                 "share_of_leg": (pr / t["total"]) if t["total"] else None}
    out["lot_invariance"] = LOT_INVARIANCE.get(symbol)
    return out


def menu(f: dict) -> list:
    """Меню рычагов: (правило, приговор, ПРИЗНАК, свойство пары или ленты)."""
    out = []
    t = f.get("tiers") or {}
    neg = [s for s in ("buy", "sell") if (t.get(s) or {}).get("neg_from")]
    live = [s for s in ("buy", "sell") if (t.get(s) or {}).get("live")]
    # НАПРАВЛЕНИЕ ПРАВИЛА ПЕРЕВЁРНУТО 21.09 ПО ИЗМЕРЕНИЮ T-390, и это не
    # уточнение, а разворот: предсказание "минус -> flat100 проиграет" сбылось
    # на 0 ногах из 7, причём ЗЕРКАЛЬНО - все пять ног с РАСТУЩЕЙ целью
    # проиграли, обе с ОТРИЦАТЕЛЬНОЙ выиграли. Перевёрнутое правило на
    # НЕЗАВИСИМОМ наборе T-388 берёт 4 из 6 (p 0.3438), то есть подсказка, а
    # не закон - и помечено НЕПОДТВЕРЖДЁННЫМ.
    if neg:
        out.append(("R1 ярус", "возможно показан flat100 (НЕ ПОДТВ.)",
                    "цель уходит в минус: %s; T-390 дал выигрыш на 2 из 2 таких "
                    "ног, но правило выведено из тех же данных" % ", ".join(
                        "%s с колена %d" % (s, t[s]["neg_from"]) for s in neg),
                    "пара"))
    elif live:
        out.append(("R1 ярус", "ПРОТИВОПОКАЗАН flat100 (НЕ ПОДТВ.)",
                    "ярус жив (%s), цель с глубиной РАСТЁТ - на 5 таких ногах из "
                    "5 выключение яруса проиграло (T-390)" % ", ".join(live),
                    "пара"))
    else:
        out.append(("R1 ярус", "БЕСПОЛЕЗЕН flat100",
                    "ярус мёртв обеими сторонами - рука совпадёт с контролем",
                    "пара"))

    out.append(("R2 длина", "ПРОТИВОПОКАЗАНО удлинение",
                "закон по знаку: доход вниз на 7 ногах из 7 (T-391)", "общее"))
    out.append(("R3 укорачивание", "не правило",
                "3/7, 4/7, 4/7, 5/7 при p=1.0000 - только по измерению на ноге",
                "пара"))

    inv = f.get("lot_invariance")
    if inv is True:
        out.append(("R4 лот", "показан подъём лота",
                    "инвариантность доход/пол к лоту ПРОВЕРЕНА на этой ноге",
                    "пара"))
    elif inv is False:
        out.append(("R4 лот", "ОПАСЕН подъём лота",
                    "инвариантность на этой ноге СЛОМАНА (T-388)", "пара"))
    else:
        out.append(("R4 лот", "не проверено",
                    "инвариантность на этой ноге не мерена - сначала померить",
                    "пара"))

    deep = f.get("deep") or {}
    bad = [s for s in ("buy", "sell")
           if (deep.get(s) or {}).get("profit") is not None
           and deep[s]["profit"] < 0]
    if bad:
        out.append(("R5 глубина", "показано ограничение глубины",
                    "вклад от %d колен отрицателен: %s" % (DEEP_K, ", ".join(
                        "%s %.1f%% итога ноги" % (s, 100.0 * deep[s]["share_of_leg"])
                        for s in bad if deep[s].get("share_of_leg") is not None)),
                    "пара"))
    else:
        out.append(("R5 глубина", "не показано",
                    "глубина от %d колен не в минусе ни на одной стороне" % DEEP_K,
                    "пара"))

    spr = f.get("step_per_range")
    if spr is not None:
        out.append(("справка", "шаг/размах %.4f" % spr,
                    "шаг в единицах СВОЕЙ ленты - переносится на пару, которой мы "
                    "не торговали", "лента"))

    # ВТОРАЯ ЛЕНТОЧНАЯ СТРОКА, ДОБАВЛЕНА 21.09 (T-386). До неё в паспорте была
    # ровно одна строка со свойством "лента", и это делало весь паспорт
    # непереносимым на незнакомый инструмент. Отношение дисперсий - величина
    # безразмерная, считается по одной только ленте и ОРТОГОНАЛЬНА шаг/размаху
    # (rho +0.027 на 13 символах), то есть несёт другое знание, а не то же.
    vr = _variance_ratio(f.get("symbol"))
    if vr is not None:
        # ФОРМУЛИРОВКА ЧИСТО ЭМПИРИЧЕСКАЯ, И ЭТО НАМЕРЕННО. Первая версия
        # объясняла знак тем, что на возвратной ленте "колена не
        # добавляются" - и это опровергнуто в тот же день: фатальность
        # живёт ГЛУБОКО (на первом колене ноль из 21.6 млн корзин, на
        # десятом 6.7%), то есть у долгих корзин лестница как раз
        # растянулась. Проверенного механизма нет, поэтому строка называет
        # НАБЛЮДЕНИЕ и не называет причину.
        word = ("возвратная - НАБЛЮДАЛОСЬ БОЛЬШЕ ДОЛГИХ КОРЗИН" if vr < 0.96
                else "трендовая - наблюдалось меньше долгих корзин"
                if vr > 1.0 else "посередине")
        out.append(("справка", "отн.дисперсий %.3f" % vr,
                    "%s. Связь с фатальностью rho -0.816 на 17 символах "
                    "(p 0.0014), ортогональна шаг/размаху, но ВНЕ ВЫБОРКИ лишь "
                    "-0.29 и ПРОВЕРЕННОГО МЕХАНИЗМА НЕТ: это наблюдение, а не "
                    "правило" % word, "лента"))
    return out


def _variance_ratio(sym):
    """Отношение дисперсии 5-дневной доходности к пятикратной однодневной.

    Считается прибором T-396, чтобы определение было ОДНО на весь проект: два
    разных определения одной величины разойдутся молча и первым же пострадает
    паспорт, который её печатает.
    """
    if not sym:
        return None
    try:
        import t396_tape_predicts as TP
        f = TP.features(sym)
        return f["var_ratio"] if f else None
    except Exception:                                   # noqa: BLE001
        return None


def report(symbols=None) -> int:
    from champions import all_effective
    syms = symbols or [e["symbol"] for e in all_effective()]
    L = []
    A = L.append
    A("T-392 ПАСПОРТ РЫЧАГОВ НА ТИКЕР: что показано и что противопоказано, и ПОЧЕМУ")
    A("Паспорт называет МЕНЮ РЫЧАГОВ, а не значения параметров: геометрия, подогнанная")
    A("под окно отбора, несёт АНТИ-сигнал, а структурный признак ранжировать разрешено.")
    A("Столбец 'свойство' решает судьбу правила: 'пара' не переносится на инструмент,")
    A("которым мы не торговали, 'лента' переносится, 'общее' верно для всех.")
    A("")
    rows = {}
    for sym in syms:
        try:
            f = facts(sym)
        except Exception as e:
            print("[t392] %s: %r" % (sym, e), flush=True)
            continue
        if "tiers" not in f:
            continue
        rows[sym] = {"facts": f, "menu": menu(f)}

    A("ИЗМЕРЕННЫЕ ФАКТЫ:")
    A("   %-8s %11s %11s %9s %9s %10s %11s %11s"
      % ("символ", "ярус buy", "ярус sell", "шаг buy", "размах", "шаг/размах",
         "глуб buy%", "глуб sell%"))
    for sym in sorted(rows):
        f = rows[sym]["facts"]
        t = f["tiers"]

        def tw(s):
            x = t[s]
            if not x["live"]:
                return "мёртв"
            return ("минус с %d" % x["neg_from"]) if x["neg_from"] else "растёт"
        d = f.get("deep") or {}

        def dw(s):
            v = (d.get(s) or {}).get("share_of_leg")
            return "%11.1f" % (100.0 * v) if v is not None else "%11s" % "-"
        A("   %-8s %11s %11s %9.0f %9s %10s%s%s"
          % (sym, tw("buy"), tw("sell"), f["step"]["buy"],
             "%.1f" % f["range"] if f.get("range") else "-",
             "%.4f" % f["step_per_range"] if f.get("step_per_range") else "-",
             dw("buy"), dw("sell")))
    A("ГЛУБ %% - вклад корзин от %d колен в ИТОГ НОГИ, в процентах. Отрицательное"
      % DEEP_K)
    A("значит: эта часть лестницы отнимает деньги. Прочерк - контрольной карточки")
    A("ноги нет ни в одном из полей, и это НЕ ноль, а отсутствие измерения.")
    A("")

    A("МЕНЮ РЫЧАГОВ ПО СИМВОЛАМ:")
    for sym in sorted(rows):
        A("   == %s" % sym)
        for rule, verdict, why, kind in rows[sym]["menu"]:
            A("      %-16s %-28s [%s] %s" % (rule, verdict, kind, why))
    A("")

    # честный контроль: что даёт ОДНО меню для всех
    A("ЧЕСТНЫЙ КОНТРОЛЬ - НАСКОЛЬКО МЕНЮ ВООБЩЕ РАЗЛИЧАЕТ СИМВОЛЫ:")
    from collections import Counter
    for rule in ("R1 ярус", "R4 лот", "R5 глубина"):
        c = Counter(v for r in rows.values() for (ru, v, _w, _k) in r["menu"]
                    if ru == rule)
        A("   %-16s %s" % (rule, "; ".join("%s: %d" % (k, n)
                                           for k, n in c.most_common())))
    A("   Правило, у которого один исход на ВСЕ символы, символы не различает и")
    A("   паспортом не является - оно просто общее место. Строка R2 такова по")
    A("   построению и честно помечена 'общее'.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T392_ticker_passport.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    io.open(out.replace(".txt", ".json"), "w", encoding="utf-8").write(
        json.dumps({k: v["facts"] for k, v in rows.items()},
                   ensure_ascii=False, indent=1, default=str))
    print(text)
    print("[t392] ->", out)
    return 0


def self_test() -> int:
    ok = True
    # 1. ОТРИЦАТЕЛЬНЫЙ ярус -> flat100 ВОЗМОЖНО ПОКАЗАН. Направление развёрнуто
    #    21.09 по T-390: исходное предсказание сбылось на 0 ногах из 7, причём
    #    зеркально. Самотест сторожит именно РАЗВЁРНУТОЕ направление, чтобы
    #    случайный откат правки был пойман, а не прошёл молча.
    f = {"tiers": {"buy": {"live": True, "neg_from": 5},
                   "sell": {"live": True, "neg_from": None}}}
    m = dict((r, v) for r, v, _w, _k in menu(f))
    if not m["R1 ярус"].startswith("возможно показан"):
        print("САМОТЕСТ 1 ПРОВАЛ:", m["R1 ярус"])
        ok = False
    # 2. РАСТУЩИЙ ярус -> flat100 ПРОТИВОПОКАЗАН (5 таких ног из 5 проиграли)
    f2 = {"tiers": {"buy": {"live": True, "neg_from": None},
                    "sell": {"live": True, "neg_from": None}}}
    if not dict((r, v) for r, v, _w, _k in menu(f2))["R1 ярус"].startswith("ПРОТИВОПОКАЗАН"):
        print("САМОТЕСТ 2 ПРОВАЛ")
        ok = False
    # 2b. И ОБА исхода обязаны нести пометку НЕ ПОДТВ.: правило выведено из тех
    #     же данных, на независимом наборе оно берёт лишь 4 из 6 (p 0.3438)
    for ff in (f, f2):
        if "НЕ ПОДТВ." not in dict((r, v) for r, v, _w, _k in menu(ff))["R1 ярус"]:
            print("САМОТЕСТ 2b ПРОВАЛ: неподтверждённое правило выдано за факт")
            ok = False
    # 3. мёртвый ярус -> бесполезен, и это СТОРОЖ: рука совпадёт с контролем
    f3 = {"tiers": {"buy": {"live": False, "neg_from": None},
                    "sell": {"live": False, "neg_from": None}}}
    if not dict((r, v) for r, v, _w, _k in menu(f3))["R1 ярус"].startswith("БЕСПОЛЕЗЕН"):
        print("САМОТЕСТ 3 ПРОВАЛ")
        ok = False
    # 4. ПОДСАЖЕННАЯ ПОЛОМКА: R2 обязана быть ОБЩЕЙ, а не свойством пары -
    #    иначе паспорт выдаст закон за личное дело ноги
    kinds = dict((r, k) for r, _v, _w, k in menu(f))
    if kinds["R2 длина"] != "общее":
        print("САМОТЕСТ 4 ПРОВАЛ: закон помечен как свойство пары")
        ok = False
    # 5. и ровно одна строка обязана быть помечена ЛЕНТОЙ, иначе паспорт
    #    вообще не переносим на новый инструмент
    f4 = dict(f)
    f4["step_per_range"] = 0.5
    tape = [r for r, _v, _w, k in menu(f4) if k == "лента"]
    if len(tape) != 1:
        print("САМОТЕСТ 5 ПРОВАЛ: строк 'лента'", len(tape))
        ok = False
    # 6. сломанная инвариантность лота -> ОПАСЕН
    f5 = dict(f)
    f5["lot_invariance"] = False
    if not dict((r, v) for r, v, _w, _k in menu(f5))["R4 лот"].startswith("ОПАСЕН"):
        print("САМОТЕСТ 6 ПРОВАЛ")
        ok = False
    # 7. непроверенная нога НЕ смеет читаться как безопасная
    f6 = dict(f)
    f6.pop("lot_invariance", None)
    if dict((r, v) for r, v, _w, _k in menu(f6))["R4 лот"] != "не проверено":
        print("САМОТЕСТ 7 ПРОВАЛ: непроверенное выдано за проверенное")
        ok = False
    print("САМОТЕСТ T-392:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    syms = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    return report(syms or None)


if __name__ == "__main__":
    raise SystemExit(main())
