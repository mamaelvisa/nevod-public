# -*- coding: utf-8 -*-
"""Брать ли эту ногу в корзину: прибавка дохода против прибавки к ХВОСТУ.

ЗАЧЕМ. Ноги-кандидаты мы отбирали по их собственной сумме net_liq, и это
ровно тот критерий, который пропустил CADJPY: девять кварталов из десяти
прибыльны (+4768), а один (-8836) перечёркивает всё. Сумма ноги ничего не
говорит о том, что она делает С КОРЗИНОЙ.

Правильный вопрос - две величины сразу:
    сколько нога ДОБАВЛЯЕТ дохода корзине;
    насколько она УТЯЖЕЛЯЕТ худшее СОВМЕСТНОЕ окно.
Нога хороша, когда первое велико, а второе мало. Считать это руками я за
ночь успел дважды, поэтому здесь оно кодом.

ЧТО ПОКАЗАЛА ЭТА МЕРА (08.08.2026, окна по 3 месяца, 30 месяцев OOS):

    корзина              доход      худшее совместное окно
    Т3 (три ноги)        +5635               -1510
    Т3 + GBPJPY         +11322               -2482     доход x2 за 972 хвоста
    Т3 + CADJPY          +1567              -10347     доход -72%, хвост x6.9

ЧЕГО ЭТА МЕРА НЕ ДЕЛАЕТ. Она ретроспективна и считает по ОДНОЙ истории:
худшее окно - это худшее из случившихся, а не худшее из возможных. Она
также не заменяет сайзинг: две ноги с одинаковым вердиктом могут требовать
разного капитала.

  python -X utf8 scripts/leg_verdict.py --basket T3_USDCAD T3_GBPUSD T3_EURCAD \
      --candidates T13R_GBPJPY T13R_CADJPY T13R_XAUUSD
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.joint_tail_census import collect                # noqa: E402


def summarise(names: list[str]) -> tuple[float, float, str] | None:
    """(суммарный доход, худшее совместное окно, имя этого окна).

    Окна берутся ОБЩИЕ для всех ног: складывать окно, где часть ног ещё не
    посчитана, значит сравнивать корзины разной длины - та же ошибка, что
    однажды дала в этом проекте несуществующий «+6649».
    """
    win = collect(names)
    common = [w for w, legs in win.items() if len(legs) == len(names)]
    if not common:
        return None
    total = sum(sum(win[w].values()) for w in common)
    worst_w = min(common, key=lambda w: sum(win[w].values()))
    return total, sum(win[worst_w].values()), worst_w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--basket", nargs="+", required=True)
    ap.add_argument("--candidates", nargs="+", required=True)
    a = ap.parse_args()

    base = summarise(a.basket)
    if not base:
        raise SystemExit("у корзины нет ни одного общего завершённого окна")
    b_tot, b_worst, b_w = base
    print(f"КОРЗИНА: {', '.join(a.basket)}")
    # b_w уже строка вида «2024-06-01..2024-09-01» (ключ из collect), а не
    # пара дат: индексировать её как кортеж давало «(2..0)».
    print(f"   доход {b_tot:+.0f}   худшее совместное окно {b_worst:+.0f} ({b_w})")
    print()
    print(f"{'кандидат':<16}{'доход корзины':>15}{'прибавка':>11}"
          f"{'худшее окно':>13}{'утяжеление':>12}   вердикт")

    rows = []
    for c in a.candidates:
        r = summarise(a.basket + [c])
        if not r:
            print(f"{c:<16}{'нет общих завершённых окон - прогон не доделан?':>60}")
            continue
        tot, worst, w = r
        d_tot, d_worst = tot - b_tot, worst - b_worst
        rows.append((d_tot, d_worst, c, tot, worst, w))

    for d_tot, d_worst, c, tot, worst, w in sorted(rows, reverse=True):
        # Вердикт по ОБОИМ числам. Нога, которая приносит доход и при этом
        # утяжеляет хвост сильнее, чем приносит, - это не диверсификация, а
        # увеличение ставки на то же самое.
        if d_tot <= 0:
            v = "НЕТ: дохода не добавляет"
        elif -d_worst >= d_tot:
            v = "НЕТ: хвост тяжелеет сильнее, чем растёт доход"
        elif -d_worst > d_tot * 0.5:
            v = "спорно: цена хвоста больше половины прибавки"
        else:
            v = "ДА"
        print(f"{c:<16}{tot:>15.0f}{d_tot:>+11.0f}{worst:>13.0f}{d_worst:>+12.0f}   {v}")

    print()
    print("ПРИБАВКА - насколько вырос доход корзины. УТЯЖЕЛЕНИЕ - насколько")
    print("просело худшее СОВМЕСТНОЕ окно (отрицательное = стало хуже).")
    print("Оговорка: мера ретроспективна, худшее окно здесь - худшее из")
    print("случившихся, а не из возможных.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
