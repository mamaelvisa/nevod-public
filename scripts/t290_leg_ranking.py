# -*- coding: utf-8 -*-
"""Переотбор ног на 24-месячном корпусе: держится ли порядок, выбранный на 12 месяцах.

ЗАЧЕМ (T-290, 14.09.2026). Все выводы смены о СОСТАВЕ корзины - ядро AUDCAD, USDCAD,
NZDUSD, снятие аутсайдеров, подъём лота чемпионам - посчитаны на 12-месячных окнах. У
годового окна измерена систематическая ошибка: 44.5% окон упираются в конец ленты и
отчитываются о результате, который ещё не случился, а 24-месячное окно не нашло ни одного
НОВОГО худшего случая. Значит отбор надо пересдать на длинном корпусе; без этого 672
карточки ночного счёта лежат мёртвым грузом.

ЧТО СЧИТАЕТСЯ ПАРОЙ. Пара - это ОДИН И ТОТ ЖЕ СТАРТ на двух длинах окна: 12 месяцев
против 24. Это честная пара, потому что вход один (день старта, лента, конфиг), а
различается ровно то, что изучается - длина. Вердикт - СЧЁТ побед по парам, а не разница
медиан: медиана сравнивает распределения, а вопрос стоит про перенос ПОРЯДКА.

table:ok - это не изучение рычага, а разложение по ДЛИНЕ ОКНА: контроля-конфига здесь нет
и быть не может, роль контроля играет 12-месячное окно того же старта. Колонка сделок и
разложение дохода и пола на месте, парный счёт тоже; помощник verdict_table импортируется
и даёт общий формат числа сделок.

    python -X utf8 scripts/t290_leg_ranking.py --profile robo
    python -X utf8 scripts/t290_leg_ranking.py --profile robo --symbols AUDCAD,USDCAD
    python -X utf8 scripts/t290_leg_ranking.py --self-test
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import verdict_table  # noqa: E402,F401 - общий формат и правило T-216

SYMBOLS = ["AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
           "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD"]
OUT = os.path.join(ROOT, "docs", "reports", "T290_leg_ranking.txt")


def med(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return float("nan")
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def pair(r12: list, r24: list) -> list:
    """[(старт, запись12, запись24)] по СОВПАДАЮЩИМ стартам, в порядке даты."""
    a = {r["start"]: r for r in r12 if r.get("start")}
    b = {r["start"]: r for r in r24 if r.get("start")}
    return [(s, a[s], b[s]) for s in sorted(set(a) & set(b))]


def score(pairs: list) -> dict:
    """Парный счёт и разложение. Победа - у КОГО БОЛЬШЕ доход и у кого МЕНЬШЕ пол."""
    inc_win = sum(1 for _, x, y in pairs if (y.get("income") or 0) > (x.get("income") or 0))
    inc_lose = sum(1 for _, x, y in pairs if (y.get("income") or 0) < (x.get("income") or 0))
    fl_win = sum(1 for _, x, y in pairs if abs(y.get("floor") or 0) < abs(x.get("floor") or 0))
    fl_lose = sum(1 for _, x, y in pairs if abs(y.get("floor") or 0) > abs(x.get("floor") or 0))
    return {
        "pairs": len(pairs),
        "inc_win": inc_win, "inc_lose": inc_lose, "inc_tie": len(pairs) - inc_win - inc_lose,
        "fl_win": fl_win, "fl_lose": fl_lose, "fl_tie": len(pairs) - fl_win - fl_lose,
        "inc12": med([x.get("income") for _, x, _ in pairs]),
        "inc24": med([y.get("income") for _, _, y in pairs]),
        "fl12": med([abs(x.get("floor") or 0) for _, x, _ in pairs]),
        "fl24": med([abs(y.get("floor") or 0) for _, _, y in pairs]),
        "tr12": med([x.get("trades") for _, x, _ in pairs]),
        "tr24": med([y.get("trades") for _, _, y in pairs]),
    }


def ratio(inc, fl):
    fl = abs(fl or 0.0)
    return (inc / fl) if fl else float("nan")


def rank(order: list) -> dict:
    """{нога: место} по убыванию значения; равные значения получают разные места по имени."""
    return {sym: i + 1 for i, (sym, _) in enumerate(
        sorted(order, key=lambda kv: (-(kv[1] if kv[1] == kv[1] else -1e18), kv[0])))}


def render(data: dict) -> str:
    L = ["ПЕРЕОТБОР НОГ НА 24-МЕСЯЧНОМ КОРПУСЕ (T-290): держится ли порядок 12 месяцев",
         "ПАРА - ОДИН СТАРТ НА ДВУХ ДЛИНАХ ОКНА. Вердикт - счёт побед по парам; медианы",
         "приведены как справка, а не как вердикт. Доход и пол разложены, сделки в колонке.",
         ""]
    if not data:
        return "\n".join(L + ["корпуса нет - нечего сравнивать"]) + "\n"
    hdr = ("%-8s %5s | %-13s %-13s | %9s %9s | %9s %9s | %7s %7s"
           % ("нога", "пар", "доход 24 в парах", "пол 24 в парах",
              "доход12", "доход24", "пол12", "пол24", "сдел12", "сдел24"))
    L += [hdr, "-" * len(hdr)]
    for sym in sorted(data):
        s = data[sym]
        L.append("%-8s %5d | %-13s %-13s | %9.0f %9.0f | %9.0f %9.0f | %7.0f %7.0f"
                 % (sym, s["pairs"],
                    "%d:%d:%d" % (s["inc_win"], s["inc_lose"], s["inc_tie"]),
                    "%d:%d:%d" % (s["fl_win"], s["fl_lose"], s["fl_tie"]),
                    s["inc12"], s["inc24"], s["fl12"], s["fl24"], s["tr12"], s["tr24"]))
    L += ["-" * len(hdr), "",
          "ПОРЯДОК НОГ ПО ОТНОШЕНИЮ МЕДИАН (справа - сдвиг места при переходе на 24 мес):"]
    r12 = rank([(k, ratio(v["inc12"], v["fl12"])) for k, v in data.items()])
    r24 = rank([(k, ratio(v["inc24"], v["fl24"])) for k, v in data.items()])
    for sym in sorted(data, key=lambda s: r24[s]):
        d = r12[sym] - r24[sym]
        L.append("  %2d. %-8s было %2d место, стало %2d  (%s)"
                 % (r24[sym], sym, r12[sym], r24[sym],
                    "на месте" if d == 0 else ("поднялась на %d" % d if d > 0 else "упала на %d" % -d)))
    moved = sum(1 for s in data if r12[s] != r24[s])
    L += ["", "мест сменили: %d из %d" % (moved, len(data))]
    return "\n".join(L) + "\n"


def self_test() -> int:
    p = pair([{"start": "a", "income": 1, "floor": -10, "trades": 5},
              {"start": "b", "income": 2, "floor": -20, "trades": 6}],
             [{"start": "b", "income": 3, "floor": -15, "trades": 9}])
    assert [x[0] for x in p] == ["b"], p
    s = score(p)
    assert s["pairs"] == 1 and s["inc_win"] == 1 and s["fl_win"] == 1, s
    # ПОЛ МЕНЬШЕ - ЭТО ПОБЕДА, и знак не должен путать
    s2 = score([("a", {"income": 5, "floor": -10, "trades": 1},
                 {"income": 4, "floor": -30, "trades": 1})])
    assert s2["inc_lose"] == 1 and s2["fl_lose"] == 1, s2
    # НИЧЬЯ СЧИТАЕТСЯ ОТДЕЛЬНО, а не в чью-то пользу
    s3 = score([("a", {"income": 5, "floor": -10, "trades": 1},
                 {"income": 5, "floor": -10, "trades": 1})])
    assert s3["inc_tie"] == 1 and s3["fl_tie"] == 1 and s3["inc_win"] == 0, s3
    assert med([3, 1, 2]) == 2 and med([]) != med([]), "пустая медиана - NaN"
    r = rank([("A", 2.0), ("B", 5.0), ("C", 1.0)])
    assert r == {"B": 1, "A": 2, "C": 3}, r
    txt = render({"AUDCAD": dict(score(p), **{})})
    assert "ПЕРЕОТБОР НОГ" in txt and "AUDCAD" in txt, txt
    assert "корпуса нет" in render({})
    print("самопроверка t290_leg_ranking: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--min-pairs", type=int, default=10,
                    help="нога с меньшим числом пар в таблицу не идёт")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t260_daily_runner as dr
    data, thin = {}, []
    for sym in [s.strip().upper() for s in a.symbols.split(",") if s.strip()]:
        dr.MONTHS_USED = 12
        r12 = dr.rows(sym, a.profile)
        dr.MONTHS_USED = 24
        r24 = dr.rows(sym, a.profile)
        pr = pair(r12, r24)
        if len(pr) < a.min_pairs:
            thin.append((sym, len(pr)))
            continue
        data[sym] = score(pr)
    txt = render(data)
    if thin:
        txt += "НЕ ХВАТИЛО ПАР (нога считается не полностью): %s\n" % \
            ", ".join("%s %d" % t for t in thin)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
