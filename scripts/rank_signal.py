# -*- coding: utf-8 -*-
"""ШАГ ПЕРЕД ОТБОРОМ: сколько сигнала в самом ранжировании.

ЗАЧЕМ (17.09.2026, куплено измерением). Проект месяцами отбирал лучшее по одной
половине ленты и проверял на другой. Впервые измерено, сколько сигнала в самом этом
шаге, и ответ оказался хуже нуля: медиана СЛУЧАЙНО взятых кандидатов на чужой половине
била медиану отобранных как лучшие на трёх ногах из пяти, а отобранный лучшим
проигрывал чемпиону у пяти из пяти. Механизм известный - проклятие победителя: когда
двадцать четыре шумные оценки ранжируют, наверх всплывает не лучшая геометрия, а самая
удачливая ошибка измерения.

ЧТО СЧИТАЕТ ЭТОТ ПРИБОР, и всё это по УЖЕ посчитанным числам, то есть бесплатно:

  rho    - ранговая связь метрики на ОТБОРОЧНОЙ половине с той же метрикой на
           СУДЕБНОЙ по тем же кандидатам. Это и есть "переносится ли порядок".
           Около нуля - ранг не несёт ничего; ОТРИЦАТЕЛЬНАЯ - антисигнал;
  spread - межквартильный разброс метрики МЕЖДУ кандидатами на отборочной половине;
  drift  - медиана |b - a| у ОДНОГО кандидата, то есть цена переноса;
  ratio  = drift / spread. Если цена переноса больше разброса между кандидатами,
           верх списка набран ошибкой измерения, даже когда rho высока.

ПОРОГИ НАЗВАНЫ ЯВНО И ВЗЯТЫ ИЗ ЗАМЕРА 17.09, а не из учебника: на пяти ногах
предпроверка совпала с исходом ПЯТЬ раз из пяти - единственная нога, где отбор помог
(AUDCAD, rho +0.561, ratio 0.72), это единственная нога, где предпроверка его
разрешает; у EURCHF, EURGBP и NZDUSD rho отрицательна, у GBPCHF rho высока (+0.717),
но ratio 2.46.

КАК ЭТИМ ПОЛЬЗОВАТЬСЯ. Драйвер, который СОБИРАЕТСЯ ранжировать кандидатов, зовёт
`check()` ДО отбора. Если ранжирование не разрешено - выход поиска НЕ ГОДИТСЯ вовсе:
ни вершина, ни среднее (замер 17.09: срединный конфиг всего набора обыграл простой выбор
лишь на 2 ногах из 5, конституция CLAUDE.md), остаётся действующий конфиг.

    python -X utf8 scripts/rank_signal.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: ранг ниже этого не несёт ничего (замер 17.09: три ноги из пяти имели rho < 0)
RHO_MIN = 0.4
#: цена переноса не смеет достигать разброса между кандидатами
RATIO_MAX = 1.0


def _rank(v):
    """Average ranks: tied values share the mean of the positions they occupy.

    Ordinal ranks (the first edition) broke ties by index order - the SAME order in both vectors -
    so two columns that merely tie at the same candidates got a correlation manufactured by the
    tie-breaker: [5, 5, 5, 5] against [5, 5, 5, 5] read as rho +1. Invisible on continuous money
    metrics, decisive on integer ones such as a knee boundary (found 28.09, T-340)."""
    order = sorted(range(len(v)), key=lambda i: v[i])
    out = [0.0] * len(v)
    k = 0
    while k < len(order):
        j = k
        while j + 1 < len(order) and v[order[j + 1]] == v[order[k]]:
            j += 1
        for m in range(k, j + 1):
            out[order[m]] = (k + j) / 2.0
        k = j + 1
    return out


def spearman(a, b) -> float:
    """Ранговая связь. Своя, а не из scipy: зависимость ради одной формулы не нужна."""
    n = len(a)
    if n < 3 or n != len(b):
        return 0.0
    ra, rb = _rank(a), _rank(b)
    mu = (n - 1) / 2.0
    num = sum((ra[i] - mu) * (rb[i] - mu) for i in range(n))
    den = (sum((ra[i] - mu) ** 2 for i in range(n))
           * sum((rb[i] - mu) ** 2 for i in range(n))) ** 0.5
    return (num / den) if den else 0.0


def _q(v, p):
    v = sorted(v)
    k = max(0, min(len(v) - 1, int(round(p * (len(v) - 1)))))
    return v[k]


def _median(v):
    """The TRUE median: the mean of the two middle values for an even count (cloud review 29.09: `sorted(v)[n // 2]` is the
    UPPER median, so at even n the drift was overstated and a transferable ranking could be refused)."""
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def signal(a, b, name: str = "") -> dict:
    """Мера пригодности ранжирования по парам (метрика на отборе, метрика на суде)."""
    n = min(len(a), len(b))
    a, b = list(a[:n]), list(b[:n])
    if n < 4:
        return {"name": name, "n": n, "verdict": "мало кандидатов", "allowed": False}
    rho = spearman(a, b)
    spread = _q(a, 0.75) - _q(a, 0.25)
    drift = _median([abs(b[i] - a[i]) for i in range(n)])
    ratio = (drift / spread) if spread else float("inf")
    ok = (rho > RHO_MIN) and (ratio < RATIO_MAX)
    verdict = ("ранг пригоден" if ok else
               "ранжировать НЕЛЬЗЯ: порядок не переносится" if rho <= 0.1 else
               "ранжировать НЕЛЬЗЯ: цена переноса больше разброса" if ratio >= RATIO_MAX
               else "ранг слаб - вершину не брать: выход поиска не годится, остаётся действующий конфиг")
    return {"name": name, "n": n, "rho": round(rho, 3),
            "spread": round(spread, 4), "drift": round(drift, 4),
            "ratio": round(ratio, 2) if ratio != float("inf") else None,
            "verdict": verdict, "allowed": bool(ok)}


def check(a, b, name: str = "", mode: str = "warn") -> dict:
    """ВЫЗОВ ДЛЯ ДРАЙВЕРА: печатает вердикт и, в режиме refuse, запрещает отбор.

    warn   - печатает и возвращает (драйвер решает сам, но молча отобрать уже нельзя);
    refuse - SystemExit(2), если ранжировать не разрешено.
    """
    r = signal(a, b, name)
    print("[ранг] %s: кандидатов %d, rho %s, drift/spread %s -> %s"
          % (name or "-", r.get("n", 0),
             ("%+.3f" % r["rho"]) if "rho" in r else "-",
             ("%.2f" % r["ratio"]) if r.get("ratio") is not None else "-",
             r["verdict"]), flush=True)
    if mode == "refuse" and not r["allowed"]:
        raise SystemExit(2)
    return r


def render(rows: list) -> str:
    """table:ok - таблица ОПИСАТЕЛЬНАЯ про пригодность ранжирования, а не сравнение
    двух рук одного прогона; парного счёта и столбца сделок у неё не бывает по
    построению - это мера, считанная по уже готовым числам."""
    L = ["ПРИГОДНОСТЬ РАНЖИРОВАНИЯ (шаг ПЕРЕД отбором)",
         "rho - переносится ли порядок кандидатов с отборочной половины на судебную",
         "drift/spread - цена переноса против разброса между кандидатами",
         "пороги: rho > %.1f И drift/spread < %.1f" % (RHO_MIN, RATIO_MAX),
         "",
         "%-16s %6s %9s %9s %8s  %s" % (
             "набор", "канд", "rho", "spread", "drift", "вердикт"),
         "-" * 84]
    for r in rows:
        L.append("%-16s %6d %+9.3f %9.4f %8.4f  %s" % (
            (r.get("name") or "-")[:16], r.get("n", 0), r.get("rho", 0.0),
            r.get("spread", 0.0), r.get("drift", 0.0), r["verdict"]))
    bad = [r for r in rows if not r.get("allowed")]
    L += ["-" * 84, "",
          "РАНЖИРОВАТЬ НЕЛЬЗЯ на %d наборах из %d" % (len(bad), len(rows)),
          "",
          "ЧИТАТЬ ТАК: это шаг ПЕРЕД отбором, а не после. Там, где ранжировать нельзя, выход поиска",
          "не годится вовсе - ни вершина, ни среднее набора (замер 17.09: срединный конфиг набора",
          "обыграл простой выбор лишь на 2 ногах из 5); остаётся действующий конфиг."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    # ИДЕАЛЬНЫЙ ПЕРЕНОС: b это a плюс крошечный шум - ранжировать можно
    a = [float(i) for i in range(20)]
    b = [x + (0.01 if i % 2 else -0.01) for i, x in enumerate(a)]
    r = signal(a, b, "идеальный")
    assert r["allowed"] and r["rho"] > 0.9, r
    # ЧИСТЫЙ ШУМ: порядок не переносится
    b2 = [float((i * 7) % 20) for i in range(20)]
    r2 = signal(a, b2, "шум")
    assert not r2["allowed"], r2
    # АНТИСИГНАЛ: порядок переворачивается
    b3 = [-x for x in a]
    r3 = signal(a, b3, "антисигнал")
    assert not r3["allowed"] and r3["rho"] < -0.9, r3
    # ВЫСОКАЯ RHO, НО ОГРОМНЫЙ ДРЕЙФ: ранжировать всё равно нельзя
    a4 = [1.0 + i * 0.001 for i in range(20)]
    b4 = [x + 5.0 for x in a4]
    r4 = signal(a4, b4, "дрейф")
    assert r4["rho"] > 0.9 and not r4["allowed"], r4
    # ЧЁТНОЕ n: медиана дрейфа настоящая, а не верхняя (облачное ревью 29.09): a=[0,1,2,3], b=[0,1,3,4] - дрейфы 0, 0, 1, 1,
    # верхняя медиана 1.0 давала ratio 1.0 и отказ, настоящая 0.5 - ratio 0.5 и rho +1.0: ранжировать можно
    assert _median([0.0, 0.0, 1.0, 1.0]) == 0.5 and _median([3.0, 1.0, 2.0]) == 2.0
    r5 = signal([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 3.0, 4.0], "чёт")
    assert abs(r5["drift"] - 0.5) < 1e-9 and r5["allowed"], r5
    # МАЛО КАНДИДАТОВ - НЕ РАЗРЕШАЕМ
    assert not signal([1.0, 2.0], [1.0, 2.0], "мало")["allowed"]
    # НИЧЬИ НЕ РОЖДАЮТ СВЯЗИ: одинаковые столбцы целых чисел не коррелируют сами по себе (T-340, 28.09)
    assert spearman([5, 5, 5, 5, 5], [5, 5, 5, 5, 5]) == 0.0
    assert abs(spearman([4, 4, 6, 6, 8, 8], [6, 6, 4, 4, 8, 8]) - 0.5) < 1e-9
    assert _rank([7, 3, 7, 1]) == [2.5, 1.0, 2.5, 0.0]
    txt = render([r, r2, r3, r4])
    assert "РАНЖИРОВАТЬ НЕЛЬЗЯ на 3 наборах из 4" in txt, txt
    # РЕЖИМ ОТКАЗА ДЕЙСТВИТЕЛЬНО ОТКАЗЫВАЕТ
    try:
        check(a, b2, "шум", mode="refuse")
        raise AssertionError("refuse не отказал")
    except SystemExit as exc:
        assert exc.code == 2, exc
    check(a, b, "идеальный", mode="refuse")     # разрешённый не падает
    print("самопроверка rank_signal: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", default="", help="файл с {name: [[a, b], ...]}")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.json:
        print("нечего мерить: дайте --json {имя: [[a, b], ...]} или --self-test")
        return 1
    d = json.load(io.open(a.json, encoding="utf-8"))
    rows = [signal([p[0] for p in v], [p[1] for p in v], k) for k, v in sorted(d.items())]
    txt = render(rows)
    print(txt, end="")
    if a.out:
        io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("отчёт:", a.out)
    return 0 if all(r.get("allowed") for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
