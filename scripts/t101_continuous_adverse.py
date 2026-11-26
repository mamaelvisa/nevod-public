# -*- coding: utf-8 -*-
"""T-101, первый кандидат: adverse как НЕПРЕРЫВНАЯ величина, а не порог.

ЗАЧЕМ. 16.08 порог по признаку провалился как класс (T-025, docs/FINDINGS.md):
он срабатывает редко, поэтому его результат оказывается одним календарным днём
у всех четырёх инструментов. Величина, действующая на КАЖДОЙ корзине, этой
болезнью не страдает по построению - её вклад размазан по всей выборке, и
удаление одного дня его не уносит.

ЧТО ИМЕННО СЧИТАЕТСЯ. Корзина не запрещается, а открывается МЕНЬШИМ объёмом:
доля снятой экспозиции растёт с рангом признака.

    снято_i = budget * (p + 1) * u_i^p ,  u_i - ранг признака в [0,1]
    ценность = -(сумма снято_i * profit_i)

Показатель p задаёт форму: при p = 0 снимается поровну со всех - это и есть
БАЗИС, «просто торговать меньше»; при p = 1 линейно по рангу; при p = 3 почти
всё снимается с худшего хвоста. Множитель (p + 1) подобран так, что СРЕДНЕЕ
снятие равно budget при любом p - значит все формы стоят одинаково, и сравнение
идёт при равной цене, а не при равной агрессивности.

ПОЧЕМУ БАЗИС - РАВНОМЕРНОЕ СРЕЗАНИЕ, А НЕ НОЛЬ. На выборке, убыточной в сумме,
любое сокращение экспозиции положительно: снять 5% со всего - это 5% убытка
себе в плюс, безо всякого предсказания. Именно эта арифметика делала пороги
«прибыльными». Поэтому вопрос ставится единственно осмысленным образом:
даёт ли ГРАДУИРОВКА по adverse что-нибудь СВЕРХ равномерного срезания той же
стоимости.

НУЛЬ - БЛОЧНЫЙ, ПО ДНЯМ, и это тоже вывод 16.08: корзины внутри дня не
независимы, а поштучная тасовка занижает нуль на порядки. Плюс печатается
концентрация: в скольких днях лежит снятое и сколько даёт худший день.

ОГОВОРКА. Эффект ПЕРВОГО ПОРЯДКА: предполагается, что P&L корзины
пропорционален её объёму, а сама траектория не меняется. Для сетки это неверно
во второй раз - меньший объём меняет и просадку, и выживание. Настоящий ответ
даст только прогон.

    python -X utf8 scripts/t101_continuous_adverse.py --self-test
    python -X utf8 scripts/t101_continuous_adverse.py --cards run_catalog/T80_DEPTH_V2_VC0
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t025_filter_economics as EC                                # noqa: E402

BUDGET = 0.05                 # средняя доля снятой экспозиции
SHAPES = (1.0, 2.0, 3.0)      # p; p = 0 считается отдельно как базис
N_PERMUTATIONS = 300
ADVERSE = ("adverse_4h_atr", "adverse_4h_pips",
           "adverse_24h_atr", "adverse_24h_pips")


def rank01(x: np.ndarray) -> np.ndarray:
    """Ранг в [0, 1]. По рангу, а не по значению - масштаб признака и его
    хвосты тогда не влияют на форму снятия, а сравнивать разные признаки
    между собой становится законно."""
    n = len(x)
    r = np.empty(n, dtype=np.float64)
    r[np.argsort(x, kind="stable")] = np.arange(n, dtype=np.float64)
    return r / max(1, n - 1)


def removed(u: np.ndarray, budget: float, p: float) -> np.ndarray:
    """Доля снятой экспозиции; среднее равно budget при любом p."""
    return np.clip(budget * (p + 1.0) * u ** p, 0.0, 1.0)


def graded_value(u: np.ndarray, profit: np.ndarray, budget: float,
                 p: float) -> float:
    return -float(np.dot(removed(u, budget, p), profit))


def block_null_95(u: np.ndarray, profit: np.ndarray, day: np.ndarray,
                  budget: float, p: float, k: int, rng) -> float:
    """95-й процентиль ценности, когда связи между днём и признаком нет.

    Тасуются ДНИ целиком: корзины внутри дня - одно и то же событие, и
    поштучная тасовка занижает нуль (замерено 16.08, разница в 80 раз).
    """
    by_day = np.argsort(day, kind="stable")
    bounds = np.flatnonzero(np.diff(day[by_day])) + 1
    blocks = np.split(by_day, bounds)
    vals = [profit[b] for b in blocks]
    idx_all = np.concatenate(blocks)
    pr = np.empty_like(profit)
    best = np.empty(k, dtype=np.float64)
    w = removed(u, budget, p)
    for i in range(k):
        perm = rng.permutation(len(vals))
        pr[idx_all] = np.concatenate([vals[j] for j in perm])
        best[i] = -float(np.dot(w, pr))
    return float(np.percentile(best, 95))


def concentration(u: np.ndarray, profit: np.ndarray, day: np.ndarray,
                  budget: float, p: float, value: float):
    """(разных дней под снятием, доля ценности худшего дня).

    «Под снятием» - дни, куда попадает снятая экспозиция; чтобы величина была
    сравнима с порогом, считаем по вкладу в ЦЕННОСТЬ, а не по числу корзин.
    """
    if day is None or not value:
        return 0, 0.0
    contrib = -removed(u, budget, p) * profit
    order = np.argsort(day, kind="stable")
    d_sorted, c_sorted = day[order], contrib[order]
    bounds = np.flatnonzero(np.diff(d_sorted)) + 1
    sums = np.array([s.sum() for s in np.split(c_sorted, bounds)])
    return len(sums), float(sums.max() / value)


def judge(sym: str, d: dict, budget: float, k: int) -> dict:
    profit, day = d["profit"], d.get("_day")
    total = float(profit.sum())
    base = budget * (-total)          # p = 0: снять поровну со всех
    res = {"symbol": sym, "n": len(profit), "total": total,
           "base": base, "rows": []}
    rng = np.random.default_rng(1011)
    for name in ADVERSE:
        x = d.get(name)
        if x is None or len(np.unique(x)) < 3:
            continue
        for sign, label in ((+1.0, "растёт с adverse"), (-1.0, "падает")):
            u = rank01(sign * x)
            for p in SHAPES:
                v = graded_value(u, profit, budget, p)
                nul = block_null_95(u, profit, day, budget, p, k, rng)
                nd, top1 = concentration(u, profit, day, budget, p, v)
                res["rows"].append(
                    {"feature": name, "dir": label, "p": p, "value": v,
                     "over_base": v - base, "null95": nul, "excess": v - nul,
                     "days": nd, "top_day": top1})
    res["rows"].sort(key=lambda r: -r["over_base"])
    return res


def render(results: list, budget: float) -> str:
    out = []
    A = out.append
    A("T-101: ADVERSE КАК НЕПРЕРЫВНАЯ ВЕЛИЧИНА (объём вместо запрета входа)")
    A("=" * 78)
    A(f"Средняя снятая экспозиция {100 * budget:.0f}% при ЛЮБОЙ форме p, то есть все")
    A("варианты стоят одинаково. Базис - снять поровну со всех (p = 0): на")
    A("убыточной выборке это уже даёт плюс, без всякого предсказания. Вопрос")
    A("один: даёт ли ГРАДУИРОВКА что-нибудь СВЕРХ базиса.")
    A("")
    for r in results:
        A("-" * 78)
        A(f"{r['symbol']}: корзин {r['n']:,}, сумма {r['total']:,.0f}")
        A(f"    БАЗИС (снять {100 * budget:.0f}% поровну): {r['base']:,.0f}")
        A(f"    {'признак':<18}{'напр.':<18}{'p':>4}{'сверх базиса':>14}"
          f"{'над нулём':>12}{'дней':>7}{'худший':>8}")
        for w in r["rows"][:8]:
            A(f"    {w['feature']:<18}{w['dir']:<18}{w['p']:>4.0f}"
              f"{w['over_base']:>14,.0f}{w['excess']:>12,.0f}"
              f"{w['days']:>7}{100 * w['top_day']:>7.0f}%")
        A("")
    A("-" * 78)
    A("ОГОВОРКА. Эффект первого порядка: P&L корзины считается пропорциональным")
    A("объёму, а траектория неизменной. Для сетки это неверно во второй раз -")
    A("меньший объём меняет и просадку, и выживание. Ответ даст только прогон.")
    return "\n".join(out)


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  {'OK ' if cond else 'СБОЙ'} {name}{'  - ' + detail if detail else ''}")

    rng = np.random.default_rng(11)
    n = 20000
    x = rng.normal(0, 1, n)
    u = rank01(x)

    check("ранг покрывает [0,1]", abs(u.min()) < 1e-9 and abs(u.max() - 1) < 1e-9,
          f"{u.min():.3f}..{u.max():.3f}")
    for p in (0.0, 1.0, 3.0):
        m = removed(u, BUDGET, p).mean()
        check(f"средняя цена одна при p={p:.0f}", abs(m - BUDGET) < 2e-3,
              f"{m:.4f} против {BUDGET}")

    profit = rng.normal(-2, 20, n)
    total = profit.sum()
    v0 = graded_value(u, profit, BUDGET, 0.0)
    check("p=0 воспроизводит базис точно", abs(v0 - BUDGET * (-total)) < 1e-6,
          f"{v0:,.1f}")

    # убыток сидит в ВЕРХНЕМ хвосте признака - градуировка обязана обойти базис
    pr2 = rng.normal(5, 5, n)
    pr2[u > 0.9] = -200.0
    base2 = BUDGET * (-pr2.sum())
    v3 = graded_value(u, pr2, BUDGET, 3.0)
    check("градуировка бьёт базис, когда убыток в хвосте", v3 > base2 * 1.5,
          f"{v3:,.0f} против базиса {base2:,.0f}")

    # связи нет - градуировка НЕ должна систематически бить базис
    pr3 = rng.normal(-2, 20, n)
    base3 = BUDGET * (-pr3.sum())
    v_noise = graded_value(rank01(rng.normal(0, 1, n)), pr3, BUDGET, 3.0)
    check("на шуме градуировка базис не бьёт заметно",
          abs(v_noise - base3) < 0.5 * abs(base3) + 1e-9,
          f"{v_noise:,.0f} против базиса {base3:,.0f}")

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", default=EC.DEFAULT_CARDS)
    ap.add_argument("--budget", type=float, default=BUDGET)
    ap.add_argument("--permutations", type=int, default=N_PERMUTATIONS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    table, diag = EC.load(a.cards)
    print(f"диагностика чтения: {dict(diag)}", flush=True)
    results = [judge(s, d, a.budget, a.permutations)
               for s, d in sorted(table.items())]
    print(render(results, a.budget))
    return 0


if __name__ == "__main__":
    sys.exit(main())
