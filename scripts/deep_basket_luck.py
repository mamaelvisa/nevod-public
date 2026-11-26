# -*- coding: utf-8 -*-
"""Is the deep basket a coin flip, or does the config decide it?

THE QUESTION (operator, 2026-09-03): the 03.09 measurement showed winners and
losers are indistinguishable on baskets of 1..6 knees and differ only in the
7+ bucket (+91.77 vs -160.73 per cycle), at almost the same frequency (10.5 vs
9.0 percent of cycles). Read one way that says a champion is a card that got
LUCKY in its deep baskets. Read the other way, the config decides whether a
deep basket can close at all. Those are different worlds and the answer is
measurable, so it should not be argued.

THE TEST - SPLIT-HALF RELIABILITY. For each card, take only its DEEP baskets,
split them in TIME at the card's own midpoint, and compute the share that
closed at take-profit in each half. Then correlate the halves across cards.

  luck            -> a card's first-half deep record says nothing about its
                     second-half record; correlation ~ 0
  the config      -> the two halves agree; correlation well above 0

SECOND, INDEPENDENT CHECK - OVERDISPERSION. If every card's deep basket were
the same coin, the spread of per-card win rates would be the binomial spread
around one shared p. Observed spread far wider than binomial means the cards
are NOT the same coin - i.e. the config sets the odds. This one does not rely
on the split and catches the case where both halves are short.

Usage:
    python -X utf8 scripts/deep_basket_luck.py
    python -X utf8 scripts/deep_basket_luck.py --deep 5 --min-half 6
"""
import argparse
import glob
import io
import json
import math
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYMS = ["EURGBP", "EURCHF", "EURCAD", "EURUSD", "GBPJPY", "AUDCAD", "CADCHF", "USDCAD"]


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(SYMS))
    ap.add_argument("--cards", type=int, default=400)
    ap.add_argument("--deep", type=int, default=7, help="knees that count as deep")
    ap.add_argument("--min-half", type=int, default=5,
                    help="deep baskets required in EACH half")
    ap.add_argument("--seed", type=int, default=204)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T199_deep_luck.txt"))
    a = ap.parse_args()
    random.seed(a.seed)

    rows, pooled_hit, pooled_n, per_card = [], 0, 0, []
    for sym in [s for s in a.symbols.split(",") if s]:
        files = sorted(glob.glob(os.path.join(ROOT, "run_catalog",
                                              "V9_%s_CONS" % sym, "*.json")))
        if not files:
            continue
        random.shuffle(files)
        xs, ys = [], []
        for f in files[:a.cards]:
            try:
                d = json.load(io.open(f, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            runs = d.get("test_runs") or []
            if not runs:
                continue
            deep = []
            for c in (runs[0].get("cycles") or []):
                lv, t = c.get("levels"), c.get("open_time")
                if isinstance(lv, int) and lv >= a.deep and isinstance(t, str):
                    deep.append((t, 1 if (c.get("close_reason") == "tp") else 0))
            if not deep:
                continue
            deep.sort()
            hit = sum(h for _t, h in deep)
            pooled_hit += hit
            pooled_n += len(deep)
            per_card.append((hit, len(deep)))
            k = len(deep) // 2
            if k < a.min_half or len(deep) - k < a.min_half:
                continue
            xs.append(sum(h for _t, h in deep[:k]) / float(k))
            ys.append(sum(h for _t, h in deep[k:]) / float(len(deep) - k))
        r = pearson(xs, ys)
        rows.append((sym, len(xs), r,
                     statistics.mean(xs) if xs else 0.0,
                     statistics.mean(ys) if ys else 0.0))

    p_all = pooled_hit / float(pooled_n) if pooled_n else 0.0
    big = [(h, n) for h, n in per_card if n >= 10]
    obs_sd = statistics.pstdev([h / float(n) for h, n in big]) if len(big) > 2 else 0.0
    exp_sd = (statistics.mean([math.sqrt(p_all * (1 - p_all) / n) for _h, n in big])
              if big else 0.0)

    L = []
    L.append("МОНЕТКА ИЛИ КОНФИГ: решает ли параметр судьбу ГЛУБОКОЙ корзины")
    L.append("")
    L.append("Вопрос оператора 03.09: чемпиона от проигравшего отделяет бросок")
    L.append("монетки на глубокой корзине - или всё-таки параметры сетки?")
    L.append("Проверка: у каждой карточки берутся ТОЛЬКО корзины от %d колен," % a.deep)
    L.append("делятся по времени пополам, и считается доля закрытых по тейку в")
    L.append("каждой половине. Монетка - половины не связаны (корреляция ~ 0).")
    L.append("Решает конфиг - половины согласны (корреляция заметно выше нуля).")
    L.append("")
    L.append("%-8s %7s %9s %9s %9s" % ("символ", "карт", "корр", "доля 1-я", "доля 2-я"))
    for sym, n, r, m1, m2 in rows:
        L.append("%-8s %7d %9s %9.3f %9.3f"
                 % (sym, n, ("%.3f" % r) if r is not None else "  -  ", m1, m2))
    rr = [r for _s, _n, r, _a, _b in rows if r is not None]
    if rr:
        L.append("")
        L.append("  медиана корреляции по символам: %.3f" % statistics.median(rr))
        L.append("  положительна на %d символах из %d"
                 % (sum(1 for r in rr if r > 0), len(rr)))
    L.append("")
    L.append("ПЕРЕРАССЕЯНИЕ (не зависит от деления пополам): если бы у всех")
    L.append("карточек была ОДНА монета, разброс их долей равнялся бы биномиальному.")
    L.append("  общая доля закрытых по тейку среди глубоких корзин: %.3f (%d из %d)"
             % (p_all, pooled_hit, pooled_n))
    L.append("  карточек с >= 10 глубокими корзинами: %d" % len(big))
    L.append("  наблюдаемый разброс долей: %.3f" % obs_sd)
    L.append("  ожидаемый при одной монете: %.3f" % exp_sd)
    if exp_sd > 0:
        L.append("  отношение: %.2f  (1.0 = чистая монетка, больше = решает конфиг)"
                 % (obs_sd / exp_sd))
    L.append("")
    L.append("ЧИТАТЬ ТАК: обе проверки независимы и должны согласиться. Если")
    L.append("корреляция около нуля И отношение около единицы - глубокая корзина")
    L.append("действительно монетка, и чемпион это выживший, а не построенный.")
    L.append("Если корреляция положительна И отношение заметно больше единицы -")
    L.append("исход глубокой корзины задаётся конфигом, а разброс между вёдрами")
    L.append("из замера 03.09 не удача, а следствие геометрии.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
