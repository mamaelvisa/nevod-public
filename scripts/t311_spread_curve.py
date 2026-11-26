# -*- coding: utf-8 -*-
"""T-311: кривая по порогу ворот спреда - где оптимум и есть ли излом.

ЗАЧЕМ ОТДЕЛЬНО ОТ ПАРНОГО СУДЬИ (t303_gate_pair). Тот отвечает на вопрос "эта рука лучше
той" по ДВУМ точкам. Здесь точек семь, и вопрос другой: как ведут себя доход и пол ВДОЛЬ
порога. T-308 показал, чем опасны две крайности - авторские 5 пипсов выигрывают 151 окно
из 163 и обнуляют убыточные окна, но срезают доход на 72.6%, а на одном независимом окне
оставляют доход 7 при поле 161. Отношение выросло, торговли не стало. Оптимум обязан
лежать между, и найти его можно только кривой.

ТРИ ПРАВИЛА, КОТОРЫЕ ЗДЕСЬ СОБЛЮДЕНЫ ЯВНО.
  ОБЩИЕ ОКНА. Все пороги судятся на ПЕРЕСЕЧЕНИИ окон всех рук, а не каждая на своих:
  иначе точка с меньшим числом посчитанных окон выглядит лучше просто потому, что ей
  достались другие окна. Число общих окон печатается в шапке.
  ПАРНЫЙ СЧЁТ. Вердикт каждой точки - счёт побед по окнам против САМОЙ ШИРОКОЙ руки
  (нынешний корпус), а не разница медиан.
  ОТНОШЕНИЕ СЧИТАЕТСЯ ПО ОКНУ, А НЕ ИЗ МЕДИАН. Медиана дохода, делённая на медиану пола,
  - это не медиана отношения; вторая и есть то, чем судят ногу.

ОДНОРОДНОСТЬ ПРОВЕРЯЕТСЯ, А НЕ ПОМНИТСЯ: пад и отпечаток ядра берутся из карточек, и
прибор ОТКАЗЫВАЕТСЯ строить кривую, если руки различаются не только порогом.

    python -X utf8 scripts/t311_spread_curve.py
    python -X utf8 scripts/t311_spread_curve.py --profile alfa --symbol AUDNZD
    python -X utf8 scripts/t311_spread_curve.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T311_spread_curve.txt")
#: пороги в пипсах советника; движок домножает на bit_mult 10
POINTS = (2.0, 3.0, 5.0, 8.0, 15.0, 30.0, 50.0)


def med(xs):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def ratio(row):
    """доход/пол ОДНОГО окна. Окно без просадки - не бесконечность, а пропуск."""
    return row[0] / row[1] if row[1] > 0 else float("nan")


def collect(symbol, profile, months, points):
    """{порог: {окно: (доход, пол, сделки, циклы)}} плюс метки однородности."""
    import t303_gate_pair as gp
    arms, marks = {}, {}
    for p in points:
        _cat, rows, mk = gp.arm(symbol, profile, months, p)
        if rows:
            arms[p], marks[p] = rows, mk
    return arms, marks


def homogeneous(marks) -> list:
    """Чем руки различаются ПОМИМО порога. Пусто - кривую строить законно."""
    bad = []
    for key, human in (("pad", "пад спреда"), ("core", "отпечаток ядра")):
        seen = set()
        for mk in marks.values():
            seen |= mk[key]
        if len(seen) > 1:
            bad.append("%s различается между руками: %s"
                       % (human, sorted(map(str, seen))))
    return bad


def curve(arms: dict, base=None) -> dict:
    """Строки кривой на ОБЩИХ окнах всех рук. base - порог-контроль."""
    if not arms:
        return {"windows": [], "rows": []}
    common = None
    for rows in arms.values():
        common = set(rows) if common is None else (common & set(rows))
    common = sorted(common or [])
    base = base if base in arms else max(arms)
    rows = []
    for p in sorted(arms):
        a = arms[p]
        inc = [a[k][0] for k in common]
        flo = [a[k][1] for k in common]
        trd = [a[k][2] for k in common]
        rat = [ratio(a[k]) for k in common]
        b = arms[base]
        won = sum(1 for k in common if ratio(a[k]) > ratio(b[k]))
        lost = sum(1 for k in common if ratio(a[k]) < ratio(b[k]))
        rows.append({"ms": p, "inc": med(inc), "flo": med(flo), "rat": med(rat),
                     "trd": med(trd), "trd_sum": sum(trd),
                     "neg": sum(1 for x in inc if x < 0),
                     "won": won, "lost": lost, "tied": len(common) - won - lost})
    return {"windows": common, "rows": rows, "base": base}


def monotone(rows, key) -> str:
    """Растёт ли величина вместе с порогом. Излом важнее оптимума: он про механизм."""
    vals = [r[key] for r in rows]
    vals = [v for v in vals if v == v]
    if len(vals) < 3:
        return "мало точек"
    up = all(b >= a for a, b in zip(vals, vals[1:]))
    down = all(b <= a for a, b in zip(vals, vals[1:]))
    return "растёт монотонно" if up else ("падает монотонно" if down else "ИЗЛОМ")


def render(sym, profile, c, bad) -> str:
    L = ["КРИВАЯ ПО ПОРОГУ ВОРОТ СПРЕДА: %s, профиль %s" % (sym, profile), ""]
    if bad:
        L += ["ОТКАЗ СТРОИТЬ КРИВУЮ - руки различаются не только порогом:"]
        L += ["  " + b for b in bad]
        return NL.join(L) + NL
    rows = c["rows"]
    L += ["общих окон у всех рук: %d%s" % (len(c["windows"]),
                                           (" (%s..%s)" % (c["windows"][0], c["windows"][-1]))
                                           if c["windows"] else ""),
          "контроль для парного счёта: порог %g пипсов" % c["base"],
          "table:ok - контроль есть, счёт парный по окнам, доход и пол разложены,",
          "колонка сделок на месте; таблица на одно окно тут не годится - точек %d."
          % len(rows), ""]
    hdr = ("%7s %10s %10s %9s %8s %9s %6s %11s"
           % ("порог", "доход", "пол", "дох/пол", "сделок", "сделок Σ", "убыт.", "счёт окон"))
    hdr = hdr.replace("Σ", "всего")
    L += [hdr, "-" * len(hdr)]
    best = max((r for r in rows if r["rat"] == r["rat"]), key=lambda r: r["rat"], default=None)
    for r in rows:
        star = " <-- максимум отношения" if best is not None and r is best else ""
        L.append("%7g %10.0f %10.0f %9.3f %8.0f %9d %6d %4d/%4d/%2d%s"
                 % (r["ms"], r["inc"], r["flo"], r["rat"], r["trd"], r["trd_sum"],
                    r["neg"], r["won"], r["lost"], r["tied"], star))
    L += ["-" * len(hdr), ""]
    L += ["ФОРМА КРИВОЙ (излом важнее оптимума - он говорит о механизме):",
          "  доход по порогу:   %s" % monotone(rows, "inc"),
          "  пол по порогу:     %s" % monotone(rows, "flo"),
          "  отношение:         %s" % monotone(rows, "rat"),
          "  сделки:            %s" % monotone(rows, "trd")]
    if best is not None:
        edge = best["ms"] in (rows[0]["ms"], rows[-1]["ms"])
        L += ["", "МАКСИМУМ ОТНОШЕНИЯ НА %s: порог %g пипсов."
              % ("КРАЮ ДИАПАЗОНА" if edge else "ВНУТРЕННЕЙ ТОЧКЕ", best["ms"])]
        if edge:
            L.append("Край - это НЕ оптимум, а граница замера: настоящий может лежать за ней.")
    return NL.join(L) + NL


def self_test() -> int:
    # ОТНОШЕНИЕ СЧИТАЕТСЯ ПО ОКНУ, А НЕ ИЗ МЕДИАН - разница не косметическая
    a = {"d1": (100.0, 10.0, 5, 1), "d2": (10.0, 100.0, 5, 1)}
    assert abs(med([ratio(a["d1"]), ratio(a["d2"])]) - 5.05) < 1e-9
    assert abs(med([100.0, 10.0]) / med([10.0, 100.0]) - 1.0) < 1e-9, \
        "медиана дохода на медиану пола дала бы 1.0 вместо 5.05"
    # ОБЩИЕ ОКНА: рука с лишним окном не получает преимущества
    arms = {50.0: {"d1": (10.0, 10.0, 4, 1), "d2": (10.0, 10.0, 4, 1)},
            5.0: {"d1": (20.0, 10.0, 2, 1), "d2": (20.0, 10.0, 2, 1),
                  "d9": (999.0, 1.0, 1, 1)}}
    c = curve(arms)
    assert c["windows"] == ["d1", "d2"], c["windows"]
    r5 = [r for r in c["rows"] if r["ms"] == 5.0][0]
    assert r5["won"] == 2 and r5["lost"] == 0, r5
    assert r5["rat"] == 2.0, r5
    # ПОЛ НОЛЬ - НЕ БЕСКОНЕЧНОСТЬ, А ПРОПУСК
    assert ratio((5.0, 0.0, 1, 1)) != ratio((5.0, 0.0, 1, 1)), "ожидался nan"
    # ИЗЛОМ ОПОЗНАЁТСЯ, А НЕ СГЛАЖИВАЕТСЯ
    rows = [{"x": 1.0}, {"x": 3.0}, {"x": 2.0}]
    assert monotone(rows, "x") == "ИЗЛОМ", monotone(rows, "x")
    assert monotone([{"x": 1.0}, {"x": 2.0}, {"x": 3.0}], "x") == "растёт монотонно"
    assert monotone([{"x": 3.0}, {"x": 2.0}, {"x": 1.0}], "x") == "падает монотонно"
    # ОТКАЗ ПРИ НЕОДНОРОДНЫХ РУКАХ
    assert homogeneous({50.0: {"pad": {0.3}, "core": {"a"}},
                        5.0: {"pad": {4.8}, "core": {"a"}}}), "разный пад обязан отказать"
    assert homogeneous({50.0: {"pad": {4.8}, "core": {"a"}},
                        5.0: {"pad": {4.8}, "core": {"a"}}}) == []
    txt = render("AUDNZD", "alfa", c, [])
    assert "table:ok" in txt and "ФОРМА КРИВОЙ" in txt, txt
    assert "КРАЮ ДИАПАЗОНА" in txt, "максимум на краю обязан быть назван краем"
    bad = render("AUDNZD", "alfa", c, ["пад спреда различается"])
    assert "ОТКАЗ СТРОИТЬ КРИВУЮ" in bad, bad
    print("самопроверка t311_spread_curve: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDNZD")
    ap.add_argument("--profile", default="alfa")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--points", default=",".join("%g" % p for p in POINTS))
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    pts = [float(x) for x in a.points.split(",") if x.strip()]
    arms, marks = collect(a.symbol, a.profile, a.months, pts)
    for p in sorted(arms):
        print("порог %-5g карточек %d" % (p, len(arms[p])))
    missing = [p for p in pts if p not in arms]
    if missing:
        print("НЕТ КАРТОЧЕК для порогов: %s - точки пропущены"
              % ", ".join("%g" % m for m in missing))
    bad = homogeneous(marks)
    c = curve(arms)
    txt = render(a.symbol, a.profile, c, bad)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps({"symbol": a.symbol, "profile": a.profile,
                                          "months": a.months, "curve": c},
                                         ensure_ascii=False, indent=1, default=str))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
