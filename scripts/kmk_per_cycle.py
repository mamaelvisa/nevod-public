# -*- coding: utf-8 -*-
"""Compare kamikaze cards PER CYCLE, not per day.

    python -X utf8 scripts/kmk_per_cycle.py --cards "*w2303*"

WHY (2026-08-06). Per-day is the right yardstick between configs that trade
the same way - it was built for exactly that in kmk_geometry_map. It is the
WRONG yardstick the moment a CALENDAR MASK enters, and reading it that way
produced a conclusion that was backwards for half an hour:

    per day:    no mask -1.21   Europe mask -14.21   -> "masks are 12x worse"
    per cycle:  no mask -0.530  Europe mask -0.223   -> masks are 2x BETTER

Both numbers are true. A mask cuts the epoch at every session boundary, so
a masked run restarts ~880 times over 3.4 years where the unmasked one runs
one continuous epoch - and, less obviously, it TRADES SEVEN TIMES MORE
(21002 cycles vs 2837). Losing less per trade while taking seven times as
many is losing more in total.

The seven-fold gap is itself the finding: unmasked, a cycle hangs and
blocks new entries, so the strategy manages 2 trades a day over 3.4 years.
The mask is not filtering entries at all - it is forcing periodic
liquidation, which unblocks trading and halves the per-trade loss. That is
the T22 question (how to end a cycle that will not close) answered from an
unexpected direction.

So: use per-day to compare geometries, per-cycle to compare anything that
changes HOW OFTEN you trade. Quoting one without the other misleads.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_KAMIKAZE")


def _leftover(e: dict) -> float:
    """Liquidation-honest leftover: balance plus whatever is still hanging."""
    if e["so"]:
        return 0.0
    fl = e.get("end_fl")
    fl = fl if isinstance(fl, (int, float)) and fl == fl else 0.0
    return e.get("active_left", 0.0) + fl


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", default="*")
    args = ap.parse_args()

    rows = []
    for p in glob.glob(os.path.join(CATALOG, args.cards + ".json")):
        d = json.load(open(p, encoding="utf-8"))
        eps = d.get("epochs") or []
        if not eps:
            continue
        dep = float(d.get("deposit", 10_000.0))
        net = sum(e["banked"] - dep + _leftover(e) for e in eps)
        cyc = sum(e.get("cycles") or 0 for e in eps)
        hours = sum(e.get("hours") or 0.0 for e in eps)
        rows.append({
            "card": os.path.basename(p)[:-5], "epochs": len(eps),
            "cycles": cyc, "net": net,
            "per_cycle": net / cyc if cyc else float("nan"),
            "per_day": net / (hours / 24.0) if hours else float("nan"),
            "no_end_fl": any(not e["so"] and not isinstance(e.get("end_fl"),
                                                            (int, float))
                             for e in eps),
        })
    if not rows:
        sys.exit(f"нет карт по шаблону {args.cards}")
    rows.sort(key=lambda r: -(r["per_cycle"] if r["per_cycle"] == r["per_cycle"]
                              else -9e9))

    print(f"{'карта':46} {'эпох':>6} {'циклов':>8} {'итог':>10} "
          f"{'НА ЦИКЛ':>9} {'в день':>9} {'!':>3}")
    for r in rows:
        print(f"{r['card']:46} {r['epochs']:6d} {r['cycles']:8d} "
              f"{r['net']:10.0f} {r['per_cycle']:9.3f} {r['per_day']:9.2f} "
              f"{'ЗАВ' if r['no_end_fl'] else '':>3}")
    if any(r["no_end_fl"] for r in rows):
        print("\nЗАВ = карта снята без --dd-telemetry: висящая позиция в итог "
              "не входит, число ЗАВЫШЕНО.")
    print("\nчитать: 'в день' сравнивает геометрии, торгующие одинаково часто. "
          "Как только меняется ЧАСТОТА (маска, кап, гард) - сравнивать надо "
          "'НА ЦИКЛ', иначе разница в числе сделок выдаёт себя за разницу в "
          "качестве.")


if __name__ == "__main__":
    main()
