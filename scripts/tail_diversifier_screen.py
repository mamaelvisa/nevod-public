# -*- coding: utf-8 -*-
"""Отсев кандидатов в ногу корзины: кто СПОКОЕН, когда корзине плохо.

ЗАЧЕМ. Обе испытанные четвёртые ноги (CADJPY, GBPJPY) проваливаются в одном
и том же окне 2024-06..2024-09 - там же, где теряют GBPUSD и USDCAD. Мы
выбирали ногу по её собственной сумме net_liq, и обе выглядели приемлемо на
девяти кварталах из десяти. Но нога, которая приносит доход И ТОТ ЖЕ хвост,
корзину не диверсифицирует, а утяжеляет: joint_tail_census показал, что
один такой квартал у CADJPY (-8836) перечёркивает все девять остальных
(+4768).

Правильный вопрос к кандидату не «сколько он зарабатывает», а «где у него
опасные окна». Хорошая нога опасна ТОГДА, КОГДА корзина спокойна.

Ответ на него стоит копейки: направленный ход цены считается по H1-барам,
без движка и без тиков. Поэтому 29 символов кэша можно просеять за минуты и
потратить дорогое время walk-forward только на тех, кто прошёл отсев.

ЧТО СЧИТАЕТСЯ. Для каждого символа - ранг опасности каждого окна (как в
stress_windows). Затем два числа:
    В БЕДУ     средний ранг опасности кандидата В ТЕХ окнах, которые были
               худшими для корзины. Ближе к 1.00 - кандидат спокоен, когда
               корзине плохо. Это и есть диверсификация.
    СВЯЗЬ      корреляция рангов опасности кандидата и корзины по всем
               окнам. Отрицательная - опасности расходятся во времени.

ЧЕГО ЭТОТ ОТСЕВ НЕ ДЕЛАЕТ. Он не обещает прибыли: спокойный символ может
быть просто мёртвым и не заработать ничего. Это отсев ПО РИСКУ, сужающий
список для дорогой проверки, а не замена ей.

  python -X utf8 scripts/tail_diversifier_screen.py
  python -X utf8 scripts/tail_diversifier_screen.py --basket GBPUSD USDCAD EURCAD
"""
from __future__ import annotations

import argparse
import glob
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "tick_cache")

from scripts.stress_windows import (                         # noqa: E402
    _load_h1, measure, oos_results, rolling_windows)


def danger(symbol: str, anchor: str) -> dict[tuple[str, str], float]:
    """окно -> нормированный ранг опасности (0 = опаснейшее у этого символа)."""
    df = _load_h1(symbol)
    if df is None:
        return {}
    wins = {}
    for s, e in rolling_windows(df, anchor=anchor):
        m = measure(df, s, e)
        if m:
            wins[(s, e)] = m["run"]
    if len(wins) < 6:
        return {}
    order = sorted(wins, key=lambda k: wins[k], reverse=True)
    n = len(order)
    return {k: i / (n - 1) for i, k in enumerate(order)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--basket", nargs="*", default=["GBPUSD", "USDCAD", "EURCAD"])
    ap.add_argument("--anchor", default=None,
                    help="начало любого окна фолда, задаёт ФАЗУ сетки")
    a = ap.parse_args()

    res = oos_results()
    anchor = a.anchor or (sorted(s for _, s, _ in res)[0] if res
                          else "2023-12-01")

    # Опасность КОРЗИНЫ в окне = средняя опасность её ног. Именно от неё
    # кандидат должен отличаться.
    legs = [danger(s, anchor) for s in a.basket]
    legs = [d for d in legs if d]
    if not legs:
        raise SystemExit("не удалось оценить опасность корзины")
    common = set(legs[0])
    for d in legs[1:]:
        common &= set(d)
    basket = {k: statistics.fmean(d[k] for d in legs) for k in common}
    worst = sorted(basket, key=lambda k: basket[k])[:3]     # 3 худших окна

    print(f"корзина: {', '.join(a.basket)}")
    print("её худшие окна (по направленному ходу цены):")
    for w in worst:
        print(f"   {w[0]}..{w[1]}")
    print()

    syms = sorted({os.path.basename(p).split("_H1_")[0]
                   for p in glob.glob(os.path.join(CACHE, "*_H1_*_rates.parquet"))})
    rows = []
    for s in syms:
        if s in a.basket:
            continue
        d = danger(s, anchor)
        if not d:
            continue
        got = [d[w] for w in worst if w in d]
        if len(got) < len(worst):
            continue
        both = [k for k in d if k in basket]
        if len(both) < 6:
            continue
        try:
            c = statistics.correlation([d[k] for k in both],
                                       [basket[k] for k in both])
        except Exception:                                    # noqa: BLE001
            c = float("nan")
        rows.append((statistics.fmean(got), c, s))

    rows.sort(reverse=True)
    print(f"{'символ':<10} {'В БЕДУ':>8} {'СВЯЗЬ':>8}   вердикт")
    for calm, c, s in rows:
        if calm >= 0.60 and c < 0.3:
            v = "спокоен, когда корзине плохо - КАНДИДАТ"
        elif calm <= 0.35:
            v = "опасен ровно тогда же - не брать"
        else:
            v = "нейтрален"
        print(f"{s:<10} {calm:>8.2f} {c:>8.2f}   {v}")

    print()
    print("В БЕДУ: 1.00 = самое спокойное окно символа совпало с худшим окном")
    print("корзины; 0.00 = его самое опасное окно там же, где у корзины.")
    print("СВЯЗЬ: корреляция опасностей по всем окнам.")
    print()
    print("ОГОВОРКА: это отсев ПО РИСКУ, а не обещание дохода. Спокойный")
    print("символ может просто ничего не зарабатывать. Отсев сужает список")
    print("для дорогого walk-forward, но не заменяет его.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
