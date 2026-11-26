# -*- coding: utf-8 -*-
"""T-068, ступень A: РАСПРЕДЕЛЕНИЕ ГЛУБИН по готовым карточкам, без прогонов.

ЗАЧЕМ. Ступень A объявляла две из четырёх наблюдаемых требующими счёта:
"она НЕ говорит, как часто корзина доходит до колена n (это распределение
глубин, ему нужны прогоны) и сколько циклов выйдет". Утверждение неверно для
НАБЛЮДАТЕЛЬНОЙ версии вопроса: карточка несёт массив `cycles`, а в каждом
цикле лежит `levels` - глубина этой корзины. Значит P(дойти до колена n)
считается по тому, что уже посчитано, и стоит секунды вместо прогонов.

ЧЕГО ЭТОТ ОТВЕТ НЕ ДАЁТ, и это половина честности. Карточки - ЧЕМПИОНЫ ПОИСКА,
а не спланированная сетка: мультипликатор, шаг, кап и тейк меняются вместе.
Условие на ОДИН фолд фиксирует символ и окно по построению, но не развязывает
оси между собой. Всё, что здесь видно, - СВЯЗЬ, а не доказанная причина; ось,
которая тут не разделяет, могла быть погашена соседкой.

ЧТО СЧИТАЕТСЯ:
  * P(глубина >= n) по всем корзинам каталога - хвостовая функция;
  * та же кривая, посчитанная отдельно для НИЖНЕЙ и ВЕРХНЕЙ половины
    карточек по выбранной оси (мультипликатор, шаг, кап) - разделяет ли ось;
  * число циклов на карточку по тем же половинам.

Половины делятся по МЕДИАНЕ оси внутри каталога, а не по внешнему порогу:
внешний порог на чемпионах поиска почти всегда даёт пустую половину.

    python -X utf8 scripts/t068_depth_from_cards.py --self-test
    python -X utf8 scripts/t068_depth_from_cards.py --cards run_catalog/T58_EURCHF/fold8_IS
    python -X utf8 scripts/t068_depth_from_cards.py --cards ... --axis grid_step
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)

#: ось -> поля конфига (buy/sell), по которым берётся значение карточки
AXES = {
    "mult": ("multi_lots_factor_base_buy", "multi_lots_factor_base_sell"),
    "grid_step": ("grid_step_base_pips_buy", "grid_step_base_pips_sell"),
    "cap": ("max_lot_base_buy", "max_lot_base_sell"),
    "take": ("take_proffit_base_pips_buy", "take_proffit_base_pips_sell"),
}

#: ниже этого числа корзин в хвосте отношение половин не печатается - на
#: десятке наблюдений оно шумит сильнее, чем любой измеряемый эффект
MIN_TAIL = 30


def load_cards(cards_dir: str) -> list:
    """[(значение осей, глубины корзин, число циклов)] по одному каталогу."""
    out = []
    for p in cardfile.card_paths(os.path.join(ROOT, cards_dir)) + cardfile.card_paths(os.path.join(ROOT, cards_dir, "*")):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        cfg = doc.get("config") or {}
        runs = doc.get("test_runs") or []
        if not runs:
            continue
        cyc = runs[0].get("cycles")
        if not isinstance(cyc, list) or not cyc:
            continue
        depths = [int(c["levels"]) for c in cyc
                  if isinstance(c, dict) and c.get("levels") is not None]
        if not depths:
            continue
        axes = {}
        for name, (fb, fs) in AXES.items():
            vals = [cfg.get(fb), cfg.get(fs)]
            vals = [v for v in vals if isinstance(v, (int, float))]
            axes[name] = st.mean(vals) if vals else None
        out.append({"axes": axes, "depths": depths, "cycles": len(cyc)})
    return out


def tail_curve(depths: list, upto: int = 16) -> dict:
    """P(глубина >= n) и абсолютный счёт хвоста."""
    total = len(depths)
    out = {}
    for n in range(1, upto + 1):
        cnt = sum(1 for d in depths if d >= n)
        out[n] = (cnt / total if total else 0.0, cnt)
    return out


def split_by(cards: list, axis: str):
    """(нижняя половина, верхняя половина) по медиане оси внутри каталога."""
    vals = [c["axes"].get(axis) for c in cards]
    known = [v for v in vals if v is not None]
    if len(known) < 4:
        return None, None, None
    med = st.median(known)
    lo = [c for c in cards if c["axes"].get(axis) is not None
          and c["axes"][axis] <= med]
    hi = [c for c in cards if c["axes"].get(axis) is not None
          and c["axes"][axis] > med]
    if not lo or not hi:
        return None, None, None
    return lo, hi, med


def report(cards_dir: str, axis: str) -> int:
    cards = load_cards(cards_dir)
    if not cards:
        print(f"ОТКАЗ: в {cards_dir} нет карточек с непустым cycles")
        return 2
    all_depths = [d for c in cards for d in c["depths"]]
    print("=" * 68)
    print(f"РАСПРЕДЕЛЕНИЕ ГЛУБИН, {cards_dir}")
    print("=" * 68)
    print(f"карточек {len(cards)}, корзин {len(all_depths)}, "
          f"циклов на карточку: медиана {st.median([c['cycles'] for c in cards]):.0f}")
    cur = tail_curve(all_depths)
    print("\n  n   P(>= n)      корзин")
    for n, (p, cnt) in cur.items():
        if cnt == 0:
            continue
        print(f"  {n:2d}   {p:8.4f}   {cnt:6d}")

    lo, hi, med = split_by(cards, axis)
    if lo is None:
        print(f"\nось {axis}: не делится (мало карточек или ось постоянна)")
        return 0
    dl = [d for c in lo for d in c["depths"]]
    dh = [d for c in hi for d in c["depths"]]
    cl, ch = tail_curve(dl), tail_curve(dh)
    print(f"\nРАЗДЕЛЯЕТ ЛИ ОСЬ «{axis}» (медиана {med:.3f}): "
          f"нижняя {len(lo)} карточек / верхняя {len(hi)}")
    print(f"  циклов на карточку: нижняя {st.median([c['cycles'] for c in lo]):.0f}, "
          f"верхняя {st.median([c['cycles'] for c in hi]):.0f}")
    print("\n  n   P нижняя   P верхняя   отношение   (корзин ниж/верх)")
    for n in cur:
        pl, nl = cl[n]
        ph, nh = ch[n]
        if min(nl, nh) < MIN_TAIL:
            continue
        ratio = (ph / pl) if pl else float("nan")
        print(f"  {n:2d}   {pl:8.4f}   {ph:9.4f}   {ratio:9.2f}   ({nl}/{nh})")
    print(f"\n  Отношение считается только там, где в ОБЕИХ половинах не меньше "
          f"{MIN_TAIL} корзин.")
    print("  Карточки - чемпионы поиска, оси меняются вместе: это СВЯЗЬ, а не "
          "доказанная причина.")
    return 0


def self_test() -> int:
    """Проверяется арифметика хвоста и деление пополам, а не движок."""
    cur = tail_curve([1, 1, 2, 3], upto=4)
    assert cur[1] == (1.0, 4), cur[1]
    assert cur[2] == (0.5, 2), cur[2]
    assert cur[3] == (0.25, 1), cur[3]
    assert cur[4] == (0.0, 0), cur[4]
    cards = [{"axes": {"mult": v}, "depths": [1], "cycles": 1}
             for v in (1.0, 1.2, 2.0, 2.4)]
    lo, hi, med = split_by(cards, "mult")
    assert len(lo) == 2 and len(hi) == 2 and abs(med - 1.6) < 1e-9, (lo, hi, med)
    # ОСЬ-КОНСТАНТА НЕ ДЕЛИТСЯ, И ЭТО ОТКАЗ, А НЕ ПУСТАЯ ПОЛОВИНА: половина,
    # в которой ноль карточек, дала бы деление на ноль и красивую таблицу ни о чём.
    same = [{"axes": {"mult": 1.5}, "depths": [1], "cycles": 1} for _ in range(4)]
    assert split_by(same, "mult") == (None, None, None)
    print("самопроверка t068_depth_from_cards: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cards", default="run_catalog/T58_EURCHF/fold8_IS")
    ap.add_argument("--axis", choices=sorted(AXES), default="mult")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    return report(a.cards, a.axis)


if __name__ == "__main__":
    sys.exit(main())
