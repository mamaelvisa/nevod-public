# -*- coding: utf-8 -*-
"""Перепись СОВМЕСТНОГО хвоста: где ноги корзины теряют разом.

ЗАЧЕМ. Корзину Т3 мы приняли, посмотрев на корреляции ног по фолдам:
+0.05, -0.33, +0.25 - то есть «ноги независимы, диверсификация работает».
Это чтение неверно, и неверно оно классическим образом: СРЕДНЯЯ корреляция
обязана быть низкой, потому что её считают в основном по спокойным
кварталам, которых большинство. А решает судьбу счёта не средний квартал, а
тот единственный, в котором всё сходится.

Инструмент считает не среднее, а совпадения в хвосте: для каждого OOS-окна -
сколько ног ушло в минус ОДНОВРЕМЕННО и во сколько это обошлось. Плюс
сравнение двух корреляций: по спокойным окнам против худшего окна. Если
вторая заметно выше первой, «диверсификация» существует ровно там, где она
не нужна.

Найдено этим инструментом 08.08.2026: окно 2024-06..2024-09 (разворот
керри-трейда по иене - повышение ставки Банком Японии 31.07 и риск-офф
05.08) забрало 4 ноги из 5 и -11483. У CADJPY девять прибыльных кварталов
дают +4768, а этот один -8836.

  python -X utf8 scripts/joint_tail_census.py
  python -X utf8 scripts/joint_tail_census.py --dirs T3_USDCAD T3_GBPUSD T3_EURCAD
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")


def collect(names: list[str]) -> dict[str, dict[str, float]]:
    """окно -> {нога: net_liq чемпиона}."""
    out: dict[str, dict[str, float]] = {}
    for name in names:
        p = os.path.join(CATALOG, name, "wf_state.json")
        try:
            raw = open(p, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue
            d = json.loads(raw.decode("utf-8"))
        except Exception:                                    # noqa: BLE001
            continue
        for v in (d.get("folds") or {}).values():
            oos = v.get("oos") or []
            rows = v.get("oos_rows") or []
            if len(oos) != 2 or not rows:
                continue
            # ЧЕМПИОН, а не лучшая строка: разворачивать в бой будут его.
            top = (v.get("is_top") or [{}])[0].get("run_id")
            r = next((x for x in rows if x.get("run_id") == top), None) or rows[0]
            val = r.get("oos_net_liq")
            if val is None:
                continue
            out.setdefault(f"{oos[0][:10]}..{oos[1][:10]}", {})[name] = float(val)
    return out


def _corr(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    try:
        return statistics.correlation(a, b)
    except Exception:                                        # noqa: BLE001
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="*", default=None)
    a = ap.parse_args()

    names = a.dirs or sorted(
        os.path.basename(os.path.dirname(p))
        for p in glob.glob(os.path.join(CATALOG, "*", "wf_state.json"))
        if os.path.basename(os.path.dirname(p)).startswith(("T3_", "T13R_")))
    if not names:
        raise SystemExit("нечего сравнивать")

    win = collect(names)
    if not win:
        raise SystemExit("ни одного завершённого OOS-окна")

    print(f"ноги: {', '.join(names)}\n")
    print(f"{'OOS-окно':<26} {'ног':>4} {'в минусе':>9} {'сумма':>10} {'худшая':>10}")
    worst_w, worst_sum = None, 0.0
    for w in sorted(win):
        legs = win[w]
        bad = {k: v for k, v in legs.items() if v < 0}
        s = sum(legs.values())
        mark = ""
        if len(bad) >= 2:
            mark = "  <-- СОВМЕСТНАЯ ПОТЕРЯ"
        if s < worst_sum:
            worst_sum, worst_w = s, w
        print(f"{w:<26} {len(legs):>4} {len(bad):>9} {s:>10.0f} "
              f"{min(legs.values()):>10.0f}{mark}")

    print()
    if worst_w is None:
        print("ни одного убыточного окна по корзине - хвоста в данных нет.")
        return 0

    legs = win[worst_w]
    print(f"ХУДШЕЕ ОКНО КОРЗИНЫ: {worst_w}, суммарно {worst_sum:+.0f}")
    for k, v in sorted(legs.items(), key=lambda t: t[1]):
        print(f"      {k:<18} {v:+10.0f}")

    # Вклад худшего окна в итог каждой ноги: вот ради чего всё считалось.
    print("\nЦЕНА ОДНОГО ОКНА для каждой ноги:")
    for name in names:
        vals = [win[w][name] for w in win if name in win[w]]
        if not vals or name not in legs:
            continue
        tot = sum(vals)
        rest = tot - legs[name]
        print(f"   {name:<18} итог {tot:+8.0f} = остальные окна {rest:+8.0f} "
              f"{'+' if legs[name] >= 0 else '-'} это окно {abs(legs[name]):8.0f}")
        if rest > 0 and tot < 0:
            print(f"      {'':<15}одно окно перечеркнуло все остальные вместе взятые")

    # Корреляция «в спокойное время» против «в худшем окне». Смысл не в
    # числе, а в разнице: если ноги расходятся только когда это неважно,
    # диверсификация - иллюзия ровно там, где на неё рассчитывают.
    pairs = [(x, y) for i, x in enumerate(names) for y in names[i + 1:]]
    calm = [w for w in win if w != worst_w]
    print("\nКОРРЕЛЯЦИЯ ПО СПОКОЙНЫМ ОКНАМ (без худшего):")
    any_pair = False
    for x, y in pairs:
        ax = [win[w][x] for w in calm if x in win[w] and y in win[w]]
        ay = [win[w][y] for w in calm if x in win[w] and y in win[w]]
        c = _corr(ax, ay)
        if c is None:
            continue
        any_pair = True
        both_bad = x in legs and y in legs and legs[x] < 0 and legs[y] < 0
        print(f"   {x} / {y}: {c:+.2f}"
              + ("   а в худшем окне ОБЕ в минусе" if both_bad else ""))
    if not any_pair:
        print("   (мало общих окон для оценки)")

    print("\nКАК ЧИТАТЬ. Низкая средняя корреляция НЕ означает, что корзина")
    print("защищена: она считается в основном по спокойным окнам, которых")
    print("большинство. Если в худшем окне ноги в минусе одновременно, то")
    print("именно тогда, когда диверсификация нужна, её нет.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
