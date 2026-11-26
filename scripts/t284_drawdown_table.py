# -*- coding: utf-8 -*-
"""Максимальная просадка по ногам: распределение пола, а не одно число.

ЗАЧЕМ. Пол задаёт депозит - сколько денег обязано лежать, чтобы корзина дожила. Одна
цифра "максимум" тут обманчива в обе стороны: максимум по 56 окнам и максимум по 163 -
это разные величины даже при одном и том же процессе, потому что максимум растёт с
числом наблюдений. Поэтому таблица печатает РАСПРЕДЕЛЕНИЕ (медиана, p90, p99, худший) и
рядом - число окон, по которым оно построено.

Пол берётся так же, как везде в марафоне: почасовая кривая floating_min обеих сторон,
сложенная по часам, и модуль минимума (t260_daily_runner.rows). Считается по ОБОИМ
окнам - 12 и 24 месяца - потому что 12.09 замерено: у половины ног примерно каждое
второе окно прячет пол глубже как минимум в полтора раза.

    python -X utf8 scripts/t284_drawdown_table.py --profile cent
    python -X utf8 scripts/t284_drawdown_table.py --self-test

table:ok - таблица описательная (распределение одной величины по ногам), а не сравнение
рычага с контролем; колонка окон несёт то же, что колонка сделок в вердиктной таблице -
цену, за которую куплено число.
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SYMBOLS = ["AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
           "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD"]


def q(vals: list, f: float):
    if not vals:
        return None
    v = sorted(vals)
    return v[min(len(v) - 1, int(len(v) * f))]


def stats(floors: list) -> dict:
    """Распределение пола. Пустой список - это НЕ ноль, а отсутствие ответа."""
    fl = [f for f in floors if f]
    if not fl:
        return {}
    return {"n": len(fl), "p50": q(fl, .5), "p90": q(fl, .9), "p99": q(fl, .99),
            "max": max(fl)}


def self_test() -> int:
    # РАСПРЕДЕЛЕНИЕ, а не одно число: медиана и хвост считаются раздельно
    s = stats([100.0, 200.0, 300.0, 400.0, 5000.0])
    assert s["n"] == 5 and s["max"] == 5000.0 and s["p50"] == 300.0, s
    # ОТСУТСТВИЕ ПОЛА - НЕ НОЛЬ: нога без карточек не должна выглядеть безрисковой
    assert stats([]) == {} and stats([None, 0.0]) == {}, "пустое прочитано как ноль"
    # None среди чисел не топит выборку
    s2 = stats([None, 10.0, 20.0])
    assert s2["n"] == 2 and s2["max"] == 20.0, s2
    print("самопроверка t284: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    import t260_daily_runner as dr
    from provenance import stamp
    syms = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    rows, worst12, worst24 = [], 0.0, 0.0
    n12 = n24 = 0
    for sym in syms:
        dr.MONTHS_USED = 12
        s12 = stats([r["floor"] for r in dr.rows(sym, a.profile)])
        dr.MONTHS_USED = 24
        s24 = stats([r["floor"] for r in dr.rows(sym, a.profile)])
        rows.append((sym, s12, s24))
        if s12:
            worst12 += s12["max"]; n12 += s12["n"]
        if s24:
            worst24 += s24["max"]; n24 += s24["n"]
    dr.MONTHS_USED = 12

    L = ["МАКСИМАЛЬНАЯ ПРОСАДКА ПО НОГАМ (T-284): распределение пола, обе длины окна",
         stamp(profile=a.profile, units={"ног": len(rows), "окон 12 мес": n12,
                                         "окон 24 мес": n24},
               window="пол = |min| почасовой floating_min обеих сторон"),
         "",
         "МАКСИМУМ РАСТЁТ С ЧИСЛОМ НАБЛЮДЕНИЙ: 56 окон и 163 окна дают разный максимум",
         "даже у одного и того же процесса. Сравнивать честно можно p50 и p90; максимум",
         "читать как 'что уже видели', а не как 'что бывает'.",
         "",
         "нога      | окон12  p50    p90    p99    ХУДШИЙ | окон24  p50    p90    p99    ХУДШИЙ",
         "-" * 88]
    for sym, s12, s24 in rows:
        def cell(s):
            if not s:
                return "%6s %6s %6s %6s %8s" % ("-", "-", "-", "-", "-")
            return "%6d %6.0f %6.0f %6.0f %8.0f" % (s["n"], s["p50"], s["p90"],
                                                    s["p99"], s["max"])
        L.append("%-9s | %s | %s" % (sym, cell(s12), cell(s24)))
    L += ["-" * 88,
          "СУММА ХУДШИХ ПО НОГАМ: %.0f (12 мес) против %.0f (24 мес)" % (worst12, worst24),
          "",
          "ЧИТАТЬ ТАК: сумма худших - это НЕ требуемый депозит корзины, а верхняя оценка",
          "сверху: она предполагает, что все ноги провалятся в своё худшее окно",
          "одновременно. Настоящий совместный пол считает портфельный прогон."]
    txt = "\n".join(L) + "\n"
    out = a.out or os.path.join(ROOT, "docs", "reports", "T284_drawdown_%s.txt" % a.profile)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
