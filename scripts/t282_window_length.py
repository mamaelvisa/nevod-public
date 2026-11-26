# -*- coding: utf-8 -*-
"""Что прячет годовое окно: тот же день рождения, судимый 12 и 24 месяца.

ВОПРОС. Висяки у части ног живут 34-378 дней, то есть ДЛИННЕЕ 12-месячного окна.
Годовой марафон обязан их обрезать: корзина, которая на 11-м месяце висит в минусе,
в годовом окне закрывается ликвидацией по границе, а в двухлетнем доживает до своего
конца - хорошего или плохого. Вопрос не в том, «какое окно правильнее», а в том,
СКОЛЬКО годовое окно приписывает себе лишнего.

ПАРА ЗДЕСЬ - ЭТО ОДИН И ТОТ ЖЕ ДЕНЬ РОЖДЕНИЯ. 24-месячное окно содержит 12-месячное
своим началом, поэтому пара честная: одна и та же лестница, один и тот же вход, разное
только право дожить. Пол при этом может только углубиться (минимум по более длинному
отрезку), а доход - и вырасти, и утонуть; поэтому вердикт считается по доходу НА ГОД
(income24 / 2 против income12) и отдельно по полу, и обе половины печатаются - одна
цифра «доход/пол» тут скрыла бы ровно то, ради чего прогон затевался.

    python -X utf8 scripts/t282_window_length.py --profile cent
    python -X utf8 scripts/t282_window_length.py --self-test

table:ok - таблица парная (окно к окну по дню рождения), разложена на доход и пол и
несёт колонку сделок; verdict_table.render здесь неприменим: он сравнивает ВАРИАНТ
РЫЧАГА с контролем на ОДНОМ окне, а тут сравниваются два окна одного старта.
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: насколько ставка должна разойтись, чтобы считать её разошедшейся, а не шумом
TIE = 0.05
SYMBOLS = ["AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
           "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD"]


def pair_rows(short_rows: list, long_rows: list) -> list:
    """Пары по дню рождения. Старт, которого нет в обоих окнах, не пара и молча выпадает."""
    by_long = {r["start"]: r for r in long_rows}
    out = []
    for s in short_rows:
        l = by_long.get(s["start"])
        if l is None or not s.get("floor") or not l.get("floor"):
            continue
        out.append({"start": s["start"],
                    "inc12": s["income"], "inc24": l["income"],
                    "fl12": s["floor"], "fl24": l["floor"],
                    "tr12": s["trades"], "tr24": l["trades"]})
    return out


def judge(p: dict, tie: float = TIE) -> dict:
    """Вердикт по ОДНОЙ паре: льстит ли годовое окно, и какая половина двинулась."""
    rate12 = p["inc12"] / p["fl12"]
    rate24 = (p["inc24"] / 2.0) / p["fl24"]          # доход приведён к году
    if rate12 <= 0 and rate24 <= 0:
        word = "оба в минусе"
    elif rate12 > rate24 * (1.0 + tie):
        word = "год льстит"
    elif rate24 > rate12 * (1.0 + tie):
        word = "год занижает"
    else:
        word = "ничья"
    return {"start": p["start"], "rate12": rate12, "rate24": rate24, "word": word,
            "deeper": p["fl24"] / p["fl12"],           # во сколько раз углубился пол
            "inc_year": (p["inc24"] / 2.0) - p["inc12"],
            "tr12": p["tr12"], "tr24": p["tr24"]}


def summarize(judged: list) -> dict:
    """Счёт по ноге: вердикт - это СЧЁТ окон, медианы идут справочно."""
    if not judged:
        return {}
    n = len(judged)
    flat = sum(1 for j in judged if j["word"] == "год льстит")
    under = sum(1 for j in judged if j["word"] == "год занижает")
    tie = sum(1 for j in judged if j["word"] == "ничья")
    both_neg = sum(1 for j in judged if j["word"] == "оба в минусе")
    deep = sorted(j["deeper"] for j in judged)
    return {"n": n, "льстит": flat, "занижает": under, "ничья": tie, "оба в минусе": both_neg,
            "пол глубже медиана": deep[n // 2],
            "пол глубже худший": deep[-1],
            "полов глубже в 1.5 раза": sum(1 for d in deep if d >= 1.5),
            "сделок 12": sum(j["tr12"] for j in judged),
            "сделок 24": sum(j["tr24"] for j in judged)}


def self_test() -> int:
    # ПАРА - ТОЛЬКО ОБЩИЙ ДЕНЬ РОЖДЕНИЯ: лишние старты с любой стороны выпадают
    s = [{"start": "20220101", "income": 100.0, "floor": 50.0, "trades": 10},
         {"start": "20220108", "income": 10.0, "floor": 5.0, "trades": 2}]
    l = [{"start": "20220101", "income": 150.0, "floor": 100.0, "trades": 25}]
    pr = pair_rows(s, l)
    assert len(pr) == 1 and pr[0]["start"] == "20220101", pr
    # ГОД ЛЬСТИТ: ставка 100/50 = 2.0 против (150/2)/100 = 0.75
    j = judge(pr[0])
    assert j["word"] == "год льстит", j
    assert abs(j["deeper"] - 2.0) < 1e-9
    # ГОД ЗАНИЖАЕТ: второй год принёс больше, чем углубил пол
    j2 = judge({"start": "x", "inc12": 10.0, "inc24": 200.0, "fl12": 50.0, "fl24": 55.0,
                "tr12": 3, "tr24": 9})
    assert j2["word"] == "год занижает", j2
    # НИЧЬЯ внутри полосы: расхождение меньше TIE не называется расхождением
    j3 = judge({"start": "x", "inc12": 100.0, "inc24": 202.0, "fl12": 50.0, "fl24": 50.0,
                "tr12": 3, "tr24": 6})
    assert j3["word"] == "ничья", j3
    # ОБА В МИНУСЕ не смешивается с вердиктом: отрицательные ставки не сравнимы долями
    j4 = judge({"start": "x", "inc12": -10.0, "inc24": -40.0, "fl12": 50.0, "fl24": 90.0,
                "tr12": 3, "tr24": 6})
    assert j4["word"] == "оба в минусе", j4
    # СЧЁТ - ЭТО ВЕРДИКТ, и в нём сходятся все четыре исхода
    su = summarize([j, j2, j3, j4])
    assert su["n"] == 4 and su["льстит"] + su["занижает"] + su["ничья"] + su["оба в минусе"] == 4
    assert su["сделок 24"] > su["сделок 12"]
    # ПОЛ НЕ МОЖЕТ СТАТЬ МЕЛЬЧЕ: длинное окно содержит короткое началом
    assert su["пол глубже худший"] >= 1.0
    print("самопроверка t282: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months-long", type=int, default=24)
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    import t260_daily_runner as dr
    from provenance import stamp
    syms = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    L = ["ЧТО ПРЯЧЕТ ГОДОВОЕ ОКНО: 12 против %d МЕСЯЦЕВ НА ОДНОМ ДНЕ РОЖДЕНИЯ (T-282)"
         % a.months_long]
    total, head = [], None
    per_leg = []
    for sym in syms:
        dr.MONTHS_USED = 12
        short = dr.rows(sym, a.profile)
        dr.MONTHS_USED = a.months_long
        long = dr.rows(sym, a.profile)
        judged = [judge(p) for p in pair_rows(short, long)]
        su = summarize(judged)
        if not su:
            per_leg.append((sym, None))
            continue
        per_leg.append((sym, su))
        total += judged
    dr.MONTHS_USED = 12
    su_all = summarize(total)
    L.append(stamp(profile=a.profile,
                   units={"пар": su_all.get("n", 0), "ног": len([1 for _s, u in per_leg if u])},
                   window="12 мес против %d мес, один старт" % a.months_long))
    L += ["",
          "ВЕРДИКТ - СЧЁТ ОКОН, не медиана. 'Год льстит' значит: доход на год, делённый",
          "на пол, у годового окна выше, чем у двухлетнего, больше чем на %.0f%%." % (TIE * 100),
          "",
          "нога      пар  льстит занижает ничья оба- полглубже(мед/худш) полов>1.5x  сделок12 сделок24"]
    for sym, su in per_leg:
        if not su:
            L.append("%-9s  нет пар (карточки одного из окон отсутствуют)" % sym)
            continue
        L.append("%-9s %4d %6d %8d %6d %5d %8.2f/%6.2f %9d %9d %9d"
                 % (sym, su["n"], su["льстит"], su["занижает"], su["ничья"], su["оба в минусе"],
                    su["пол глубже медиана"], su["пол глубже худший"],
                    su["полов глубже в 1.5 раза"], su["сделок 12"], su["сделок 24"]))
    if su_all:
        L += ["", "ИТОГО по всем ногам: пар %d, льстит %d, занижает %d, ничья %d, оба в минусе %d"
              % (su_all["n"], su_all["льстит"], su_all["занижает"], su_all["ничья"],
                 su_all["оба в минусе"]),
              "пол углубляется в %.2f раза (медиана), худший случай %.2f; полов глубже в 1.5 раза: %d"
              % (su_all["пол глубже медиана"], su_all["пол глубже худший"],
                 su_all["полов глубже в 1.5 раза"]),
              "сделок: %d за 12 мес против %d за %d мес (издержки идут за оборотом)"
              % (su_all["сделок 12"], su_all["сделок 24"], a.months_long)]
    txt = "\n".join(L) + "\n"
    out = a.out or os.path.join(ROOT, "docs", "reports", "T282_window_length_%s.txt" % a.profile)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт: %s" % os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
