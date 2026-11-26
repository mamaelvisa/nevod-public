# -*- coding: utf-8 -*-
"""T-437: ФАТАЛЬНАЯ КОРЗИНА - ЭТО ДЕНЬГИ, А НЕ 720 ЧАСОВ.

ЧТО НЕ ТАК СО СТАРОЙ ТАБЛИЦЕЙ. Профиль фатальности по коленам (T-395) -
одна из самых цитируемых в проекте: доля фатальных корзин по коленам у buy
0.000 / 0.000 / 0.005 / 0.032 / 0.404 / 1.868 / 6.676 процента, у sell
0.000 / 0.000 / 0.021 / 0.126 / 0.564 / 5.860 / 10.284. На неё смотрел
оператор, спрашивая про матожидание.

Но "фатальная" там значит ПРОЖИВШАЯ СВЫШЕ 720 ЧАСОВ, а не убыточная, и это
измерено прямо: денежный прогон 2175 карточек и 13 075 фатальных корзин
показал, что 48.6% ФАТАЛЬНЫХ ЗАКРЫЛИСЬ В ПЛЮС. Перемножать частоту из той
таблицы на цену проект прямо запретил - знак на краях переворачивается.

ТО ЕСТЬ САМАЯ ЦИТИРУЕМАЯ ТАБЛИЦА ПРО РИСК МЕРЯЕТ ВРЕМЯ, и половина её
"фатальных" - прибыльные сделки.

ЧТО СЧИТАЕТ ЭТОТ ПРИБОР. Ту же разбивку по коленам и сторонам, но с двумя
определениями рядом: ВРЕМЕННЫМ (свыше 720 часов) и ДЕНЕЖНЫМ (вклад в итог
ноги отрицателен). И перекрёстную таблицу между ними - сколько времянных
фатальных на самом деле прибыльны и наоборот. Без этой перекрёстной
таблицы замена определения была бы просто вторым мнением.

ЧЕМ ЭТО ЛУЧШЕ ПЕРЕСЧЁТА ВСЕГО КОРПУСА. Старая таблица снята на 63 млн
корзин БЕЗ СПРЕДА. Здесь - корзины чемпионов на полной книге издержек,
собранные прогоном (docs/reports/T418_cycles). Это МЕНЬШЕ корзин и ДРУГАЯ
популяция, и потому сравниваются не уровни, а ФОРМЫ кривой по коленам.

ЗАПУСК:
    python -X utf8 scripts/t437_fatal_money.py --self-test
    python -X utf8 scripts/t437_fatal_money.py
"""
# netprofit:ok - о доходе прогона не судит, разбирает корзины.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись корзин, не вердикт рук.
# rank:ok - ранжирования нет.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T437_fatal_money.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T437_fatal_money.json")
#: Порог старого определения, в часах. Тридцать суток.
HOURS = 720.0
KNEES = (1, 2, 3, 4, 6, 8, 10)


def is_time_fatal(c, hours=HOURS):
    """Старое определение: прожила дольше порога. Незакрытая корзина
    фатальна по времени, если уже прожила больше порога."""
    lt = c.get("lifetime_hours")
    if lt is None:
        return None
    return float(lt) > hours


def is_money_fatal(c):
    """Новое определение: вклад в итог ноги ОТРИЦАТЕЛЕН.

    Ноль не считается фатальным: корзина, закрывшаяся в ровный ноль,
    денег не забрала. Нет прибыли в записи - нет ответа, и это None, а
    не False: молчаливое "не фатальна" занизило бы долю.
    """
    p = c.get("profit")
    if p is None:
        return None
    return float(p) < 0.0


def side_of(c):
    d = c.get("direction")
    if d is None:
        return None
    return "buy" if float(d) > 0 else "sell"


def tabulate(cycles, knees=KNEES, hours=HOURS):
    """Доли по обоим определениям в стратах сторона x глубина, плюс
    перекрёстная таблица между определениями."""
    out = {"by_side": {}, "cross": {"tf_mp": 0, "tf_mf": 0,
                                    "nf_mf": 0, "nf_mp": 0},
           "n": 0, "skipped": 0}
    for side in ("buy", "sell"):
        out["by_side"][side] = {k: {"n": 0, "time": 0, "money": 0}
                                for k in knees}
    for c in cycles or []:
        tf, mf, s = is_time_fatal(c, hours), is_money_fatal(c), side_of(c)
        if tf is None or mf is None or s is None:
            out["skipped"] += 1
            continue
        out["n"] += 1
        key = "%s_%s" % ("tf" if tf else "nf", "mf" if mf else "mp")
        out["cross"][key] += 1
        lv = int(c.get("levels") or 1)
        # СТРАТА - ТОЧНОЕ ЧИСЛО КОЛЕН, как в старой таблице, а не ведро:
        # иначе формы кривых нельзя будет положить рядом.
        if lv in out["by_side"][s]:
            cell = out["by_side"][s][lv]
            cell["n"] += 1
            cell["time"] += 1 if tf else 0
            cell["money"] += 1 if mf else 0
    return out


def _selftest() -> int:
    # 1. ДВА ОПРЕДЕЛЕНИЯ РАЗЛИЧАЮТСЯ, и прибор обязан их различать: долгая
    #    прибыльная корзина фатальна по времени и НЕ фатальна по деньгам.
    long_win = {"lifetime_hours": 900.0, "profit": 12.0, "direction": 1,
                "levels": 3}
    assert is_time_fatal(long_win) is True
    assert is_money_fatal(long_win) is False

    # 2. КОРОТКАЯ УБЫТОЧНАЯ - наоборот, и это вторая половина подмены.
    short_loss = {"lifetime_hours": 5.0, "profit": -80.0, "direction": -1,
                  "levels": 4}
    assert is_time_fatal(short_loss) is False
    assert is_money_fatal(short_loss) is True

    # 3. НОЛЬ НЕ ФАТАЛЕН: корзина, закрывшаяся в ровный ноль, денег не
    #    забрала, и считать её убыточной значило бы завысить долю.
    assert is_money_fatal({"profit": 0.0}) is False

    # 4. ОТСУТСТВУЮЩЕЕ ПОЛЕ - None, А НЕ False. Молчаливое "не фатальна"
    #    занизило бы долю ровно на долю брака.
    assert is_money_fatal({}) is None
    assert is_time_fatal({}) is None
    assert side_of({}) is None

    # 5. ПЕРЕКРЁСТНАЯ ТАБЛИЦА СЧИТАЕТ ВСЕ ЧЕТЫРЕ КЛЕТКИ, и именно она
    #    показывает, насколько старое определение промахивается.
    t = tabulate([long_win, short_loss,
                  {"lifetime_hours": 900.0, "profit": -5.0, "direction": 1,
                   "levels": 6},
                  {"lifetime_hours": 2.0, "profit": 3.0, "direction": -1,
                   "levels": 1}])
    assert t["n"] == 4, t
    assert t["cross"]["tf_mp"] == 1, t          # долгая прибыльная
    assert t["cross"]["tf_mf"] == 1, t          # долгая убыточная
    assert t["cross"]["nf_mf"] == 1, t          # короткая убыточная
    assert t["cross"]["nf_mp"] == 1, t          # короткая прибыльная

    # 6. СТРАТЫ РАЗНОСЯТСЯ ПО СТОРОНЕ И ТОЧНОЙ ГЛУБИНЕ.
    assert t["by_side"]["buy"][3]["n"] == 1, t["by_side"]["buy"][3]
    assert t["by_side"]["buy"][3]["time"] == 1
    assert t["by_side"]["buy"][3]["money"] == 0
    assert t["by_side"]["sell"][4]["money"] == 1

    # 6b. СВЕРКА ЛОВИТ РАСХОЖДЕНИЕ, А НЕ ПРЯЧЕТ ЕГО: если сумма корзин
    #     не сходится с доходом прогона, поле profit несёт не те деньги, и
    #     вся таблица считается не про то.
    r = reconcile({"X": [{"profit": 10.0}, {"profit": -3.0}]}, {"X": 7.0})
    assert r and abs(r[0][3]) < 1e-9, r
    r2 = reconcile({"X": [{"profit": 10.0}]}, {"X": 7.0})
    assert abs(r2[0][3] - 3.0) < 1e-9, r2
    #     нога без известного дохода в сверку не попадает вовсе.
    assert reconcile({"X": [{"profit": 1.0}]}, {}) == []

    # 6c. ПРИЧИНЫ ЗАКРЫТИЯ РАЗБИРАЮТСЯ ТОЛЬКО У УБЫТОЧНЫХ ЗАКРЫТЫХ, а
    #     запись без поля считается СЛЕПОЙ, а не "причина не названа":
    #     это разные вещи, и смешать их значит выдать отсутствие данных
    #     за результат.
    hit, blind = why_negative([
        {"closed": True, "profit": -5.0, "close_reason": "stop_out"},
        {"closed": True, "profit": -1.0, "close_reason": "daily"},
        {"closed": True, "profit": 9.0, "close_reason": "tp"},
        {"closed": False, "profit": -50.0, "close_reason": None},
        {"closed": True, "profit": -2.0},
    ])
    assert hit["stop_out"] == 1 and hit["daily"] == 1, hit
    assert "tp" not in hit, hit
    assert blind == 1, blind
    assert sum(hit.values()) == 2, hit

    # 7. БРАК СЧИТАЕТСЯ ОТДЕЛЬНО, а не растворяется.
    t2 = tabulate([{"levels": 2}])
    assert t2["skipped"] == 1 and t2["n"] == 0, t2

    print("t437_fatal_money: 9 самопроверок пройдено")
    return 0


def why_negative(cycles):
    """Чем закрывались УБЫТОЧНЫЕ корзины, по причине закрытия.

    ЗАЧЕМ. Сетка по замыслу не закрывается в убыток: она ведёт безубыток
    за ценой и берёт тейк. Значит убыточная закрытая корзина закрыта
    ЧЕМ-ТО ДРУГИМ - стоп-аутом, дневным закрытием, гардом, укусом,
    частичным выходом или ct при отрицательном ярусном тейке. Без этой
    переписи доля "убыточных по деньгам" - число без механизма.

    Возвращает (перепись по причинам, сколько записей вовсе без поля).
    """
    import collections
    hit, blind = collections.Counter(), 0
    for c in cycles or []:
        if not c.get("closed"):
            continue
        p = c.get("profit")
        if p is None or float(p) >= 0:
            continue
        if "close_reason" not in c:
            blind += 1
            continue
        hit[c.get("close_reason") or "не названа"] += 1
    return hit, blind


def reconcile(per_cycles, incomes):
    """Сверка: закрытые плюс висяки против дохода прогона.

    ЗАЧЕМ ОНА В ПРИБОРЕ. Всё здесь держится на одном поле - profit, - и
    вопрос "входят ли в него своп с комиссией" решается не памятью, а этим
    сложением: если сумма корзин совпадает с ликвидационным доходом
    прогона, значит поле несёт те же деньги, что и вердиктная таблица.
    Проверено 24.09 на трёх ногах до цента; здесь считается на всех, и
    расхождение печатается, а не замалчивается.
    """
    out = []
    for sym, cyc in (per_cycles or {}).items():
        inc = (incomes or {}).get(sym)
        if inc is None:
            continue
        got = sum(float(c.get("profit") or 0.0) for c in cyc)
        out.append((sym, got, float(inc), got - float(inc)))
    return sorted(out, key=lambda x: -abs(x[3]))


def render(per, total, recon=None, why=None):
    import provenance
    L = ["T-437: ФАТАЛЬНАЯ КОРЗИНА ПО ВРЕМЕНИ И ПО ДЕНЬГАМ"]
    L.append(provenance.stamp(
        profile="корзины чемпионов, ПОЛНАЯ книга издержек",
        units={"ног": len(per), "порог времени, часов": HOURS,
               "корзин": total["n"]},
        window="2022-06-01..2026-07-15",
        source="docs/reports/T418_cycles (собраны прогоном); старая таблица "
               "T-395 снята на 63 млн корзин БЕЗ спреда"))
    from t418_effective_spread import legs_line
    L.append(legs_line())
    L.append("")
    L.append("СТАРОЕ ОПРЕДЕЛЕНИЕ: прожила свыше %g часов." % HOURS)
    L.append("НОВОЕ: вклад в итог ноги отрицателен.")
    L.append("")
    c = total["cross"]
    tf = c["tf_mp"] + c["tf_mf"]
    mf = c["tf_mf"] + c["nf_mf"]
    L.append("ПЕРЕКРЁСТНАЯ ТАБЛИЦА (корзин %d, брак %d)"
             % (total["n"], total["skipped"]))
    L.append("  долгих и убыточных   %7d" % c["tf_mf"])
    L.append("  ДОЛГИХ И ПРИБЫЛЬНЫХ  %7d" % c["tf_mp"])
    L.append("  коротких и убыточных %7d" % c["nf_mf"])
    L.append("  коротких прибыльных  %7d" % c["nf_mp"])
    if tf:
        L.append("  ДОЛЯ ДОЛГИХ, КОТОРЫЕ ПРИБЫЛЬНЫ: %.1f%% (старое"
                 " определение промахивается на эту долю)"
                 % (100.0 * c["tf_mp"] / tf))
    if mf:
        L.append("  ДОЛЯ УБЫТОЧНЫХ, КОТОРЫЕ КОРОТКИЕ: %.1f%% (их старое"
                 " определение не видит вовсе)" % (100.0 * c["nf_mf"] / mf))
    L.append("")
    L.append("%-6s %-5s %9s %11s %11s" % ("колен", "стор", "корзин",
                                          "долгих,%", "убыточных,%"))
    for side in ("buy", "sell"):
        for k in KNEES:
            cell = total["by_side"][side][k]
            if not cell["n"]:
                continue
            L.append("%-6d %-5s %9d %11.3f %11.3f"
                     % (k, side, cell["n"],
                        100.0 * cell["time"] / cell["n"],
                        100.0 * cell["money"] / cell["n"]))
    L.append("")
    if why is not None:
        hit, blind = why
        L.append("")
        if blind:
            L.append("ЧЕМ ЗАКРЫВАЛИСЬ УБЫТОЧНЫЕ: НЕИЗВЕСТНО, поле причины в")
            L.append("записи отсутствует у %d корзин. Пересобрать корзины -"
                     % blind)
            L.append("save() пишет close_reason с 24.09.")
        else:
            tot = sum(hit.values()) or 1
            L.append("ЧЕМ ЗАКРЫВАЛИСЬ УБЫТОЧНЫЕ КОРЗИНЫ (всего %d)" % tot)
            L.append("  Сетка по замыслу в убыток не закрывается - значит")
            L.append("  закрыл кто-то другой, и вот кто:")
            for k, v in hit.most_common():
                L.append("    %-22s %7d  %5.1f%%" % (k, v, 100.0 * v / tot))
    if recon:
        worst = recon[0]
        L.append("")
        L.append("СВЕРКА ПОЛЯ profit С ДОХОДОМ ПРОГОНА (ног %d): наибольшее"
                 " расхождение %.2f у %s" % (len(recon), worst[3], worst[0]))
        L.append("  Закрытые плюс висяки обязаны дать ликвидационный доход.")
        L.append("  Сходится - значит profit несёт ТЕ ЖЕ деньги, что и")
        L.append("  вердиктная таблица, со свопом и комиссией внутри.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: сравниваются ФОРМЫ кривых по коленам, а не уровни -")
    L.append("популяции разные (там 63 млн корзин без спреда, тут корзины")
    L.append("чемпионов на полной книге). Если формы расходятся, старая")
    L.append("таблица про риск говорит не то, что из неё читают.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    import glob
    from t418_effective_spread import load_cycles, CYC_DIR
    per, agg = {}, None
    syms = sorted(os.path.basename(x)[:-8]
                  for x in glob.glob(os.path.join(CYC_DIR, "*.json.gz")))
    allc, per_cycles = [], {}
    for sym in syms:
        cyc = load_cycles(sym)
        if not cyc:
            continue
        t = tabulate(cyc)
        if not t["n"]:
            print("[фатальность] %s: нет прибыли или направления в записи, "
                  "пропуск" % sym, flush=True)
            continue
        per[sym] = t
        per_cycles[sym] = cyc
        allc += cyc
    if not allc:
        print("корзин с прибылью и направлением нет - сперва пересобрать "
              "docs/reports/T418_cycles")
        return 1
    agg = tabulate(allc)
    incomes = {}
    noise = os.path.join(ROOT, "docs", "reports", "T431_noise_floor.json")
    if os.path.exists(noise):
        try:
            with open(noise, encoding="utf-8") as f:
                d = json.load(f)
            for sym, v in (d or {}).items():
                b = ((v or {}).get("base") or {}).get("income")
                if b is not None:
                    incomes[sym] = b
        except Exception:                                    # noqa: BLE001
            incomes = {}
    text = render(per, agg, reconcile(per_cycles, incomes),
                  why_negative(allc))
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"per_symbol": per, "total": agg}, f, ensure_ascii=False,
                  indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
