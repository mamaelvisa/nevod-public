# -*- coding: utf-8 -*-
"""Т15: функция риска — существует ли ТОЧКА НЕВОЗВРАТА по просадке?

Идея пользователя (05.08): вместо произвольного порога гарда («закрыть
при -40%») измерить по историческим эпохам P(слив | достигнутая
просадка) и найти ИЗЛОМ — глубину, после которой восстановление
становится маловероятным. Если излом есть, у гарда появляется
обоснованный порог; если кривая гладкая — точки невозврата нет, и гард
навсегда останется компромиссом между отсечением хвоста и убийством
корзин, которые бы выправились.

Читает карты кампании (эпохи с полями max_dd/max_depth, добавленными
2026-08-06) и строит:
  * hazard по корзинам просадки: доля эпох, закончившихся сливом;
  * то же в разрезе ГЛУБИНЫ лестницы (одна и та же просадка при 3 и при
    12 коленах — разные ситуации: во втором случае усреднять уже нечем);
  * «цену» гарда на каждом пороге: сколько прибыльных эпох он убил бы
    ради скольких предотвращённых сливов.

  python -X utf8 scripts/t15_hazard.py --cards "st80_ml4_tp95_d*_w2601"
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_KAMIKAZE")


def load(pattern: str):
    rows = []
    cards = 0
    for p in glob.glob(os.path.join(CATALOG, pattern + ".json")):
        card = json.load(open(p, encoding="utf-8"))
        eps = card.get("epochs") or []
        if not eps or "max_dd" not in eps[0]:
            continue
        cards += 1
        dep = float(card.get("deposit", 10_000.0))
        for e in eps:
            dd = e.get("max_dd")
            if dd is None or (isinstance(dd, float) and np.isnan(dd)):
                continue
            net = e["banked"] - dep + (0.0 if e["so"] else e["active_left"])
            rows.append({"dd_pct": abs(dd) / dep * 100.0,     # глубина провала, % бай-ина
                         "depth": e.get("max_depth", 0),
                         "so": bool(e["so"]),
                         "net_pct": net / dep * 100.0,
                         "dep": dep})
    return cards, rows


def hazard_table(rows, edges, title):
    print(f"\n{title}")
    print(f"{'просадка, % бай-ина':>22} {'эпох':>6} {'слилось':>8} "
          f"{'доля сливов':>12} {'средний net%':>13}")
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = [r for r in rows if lo <= r["dd_pct"] < hi]
        if not sel:
            continue
        so = sum(r["so"] for r in sel)
        net = float(np.mean([r["net_pct"] for r in sel]))
        bar = "#" * int(round(so / len(sel) * 30))
        print(f"{lo:9.0f}..{hi:<11.0f} {len(sel):6d} {so:8d} "
              f"{so / len(sel) * 100:11.1f}% {net:12.1f}  {bar}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", default="st80_ml4_tp95_d*_w2601")
    args = ap.parse_args()

    cards, rows = load(args.cards)
    if not rows:
        sys.exit(f"нет карт с телеметрией просадки по шаблону {args.cards} "
                 f"(поле max_dd появляется только у прогонов с 2026-08-06)")
    print(f"карт: {cards}, эпох с телеметрией: {len(rows)}")
    dd = np.array([r["dd_pct"] for r in rows])
    print(f"просадка: медиана {np.median(dd):.1f}%, p90 {np.percentile(dd, 90):.1f}%, "
          f"максимум {dd.max():.1f}% бай-ина")

    edges = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 1e9]
    hazard_table(rows, edges, "HAZARD: доля сливов по глубине провала (все эпохи)")

    # тот же разрез по глубине лестницы: одна просадка при мелкой и
    # глубокой лестнице - разные ситуации
    for lo_d, hi_d, name in ((0, 4, "лестница 1-3 колена"),
                             (4, 8, "лестница 4-7 колен"),
                             (8, 999, "лестница 8+ колен")):
        sub = [r for r in rows if lo_d <= r["depth"] < hi_d]
        if len(sub) >= 30:
            hazard_table(sub, edges, f"HAZARD: {name} ({len(sub)} эпох)")

    # цена гарда на каждом пороге: что он спасёт и что убьёт
    print("\nЦЕНА ГАРДА (порог = закрыть всё при этой просадке):")
    print(f"{'порог':>7} {'сработал бы':>12} {'из них слилось':>15} "
          f"{'убил бы живых':>14} {'их средний net%':>16}")
    for thr in (20, 30, 40, 50, 60, 70, 80):
        hit = [r for r in rows if r["dd_pct"] >= thr]
        if not hit:
            continue
        died = sum(r["so"] for r in hit)
        alive = [r for r in hit if not r["so"]]
        anet = float(np.mean([r["net_pct"] for r in alive])) if alive else 0.0
        print(f"{thr:6.0f}% {len(hit):12d} {died:15d} {len(alive):14d} "
              f"{anet:15.1f}")
    print("\nчитать: ИЗЛОМ в доле сливов = точка невозврата (гард на ней "
          "обоснован). Гладкий рост = точки нет, гард всегда компромисс: "
          "смотри последние две колонки - сколько выживших он убивает.")


if __name__ == "__main__":
    main()
