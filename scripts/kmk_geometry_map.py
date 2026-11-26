# -*- coding: utf-8 -*-
"""Geometry map over kamikaze cards: what actually decides the bleed rate.

    python -X utf8 scripts/kmk_geometry_map.py                 # all w2601
    python -X utf8 scripts/kmk_geometry_map.py --cards "*w2601*" --days 181

WHY THIS EXISTS SEPARATELY from xau_kamikaze.py --report: that report ranks
every card ever written, mixing K2/K3/K4 studies with different windows and
masks, and it ranks by EV-PER-EPOCH.

EV-per-epoch is the wrong yardstick the moment an exposure cap enters the
picture, and getting this wrong nearly hid the biggest result of 2026-08-06.
A cap cuts the epoch COUNT by two orders of magnitude, so a config can look
WORSE per epoch while losing far less over the window:

    150/3 uncapped, dep 10k:  515 epochs, EV -22.8%/epoch,  -6478 $/day
    150/3 cap 3,    dep 10k:    6 epochs, EV -31.8%/epoch,   -105 $/day

The per-epoch column says the cap made things worse. The per-day column
says it cut the bleed 62-fold. Only one of those is a fact about money.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_KAMIKAZE")
NAME = re.compile(r"st(\d+)_ml([\d.]+)_tp(\d+)_d(\d+)_w(\d+)(?:_k(\d+))?")


def collect(pattern: str, days: float) -> list[dict]:
    rows = []
    for p in glob.glob(os.path.join(CATALOG, pattern + ".json")):
        m = NAME.match(os.path.basename(p)[:-5])
        if not m:
            continue
        card = json.load(open(p, encoding="utf-8"))
        eps = card.get("epochs") or []
        if not eps:
            continue
        dep = float(card.get("deposit", 10_000.0))

        def _left(e):
            # LIQUIDATION-HONEST: a survivor cut mid-ladder keeps its banked
            # profit but its open loss must count too. Without this, cap-2
            # on gold read +31.5% while holding -6590 of floating at the cut
            # (honest: -34%). Cards without end_fl (pre --dd-telemetry) fall
            # back to the overstated figure and are FLAGGED in the output.
            if e["so"]:
                return 0.0
            fl = e.get("end_fl")
            fl = fl if isinstance(fl, (int, float)) and fl == fl else 0.0
            return e.get("active_left", 0.0) + fl

        honest = all(isinstance(e.get("end_fl"), (int, float)) or e["so"]
                     for e in eps)
        net = [e["banked"] - dep + _left(e) for e in eps]
        depth = [e.get("max_depth") for e in eps
                 if isinstance(e.get("max_depth"), int)]
        hours = [e.get("hours") or 0.0 for e in eps]
        total = sum(net)
        rows.append({
            "step": int(m.group(1)), "mult": float(m.group(2)),
            "tp": int(m.group(3)), "dep": int(m.group(4)) * 100,
            "cap": m.group(6) or "-",
            "epochs": len(eps), "ruins": sum(1 for e in eps if e.get("so")),
            "total_pct": total / dep * 100.0,
            "per_day": total / days,
            "life_h": sum(hours) / len(hours),
            "depth": sum(depth) / len(depth) if depth else float("nan"),
            "honest": honest,
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", default="*w2601*")
    ap.add_argument("--days", type=float, default=181.0,
                    help="window length in days (default 181 = 27.01-27.07.2026)")
    args = ap.parse_args()

    rows = collect(args.cards, args.days)
    if not rows:
        raise SystemExit(f"нет карт по шаблону {args.cards}")
    rows.sort(key=lambda r: -r["per_day"])

    print(f"КАРТА ГЕОМЕТРИЙ ({len(rows)} карт, окно {args.days:.0f} дн)")
    print("{:>5} {:>5} {:>4} {:>7} {:>6} {:>7} {:>11} {:>11} {:>9} {:>7} {:>3}".format(
        "шаг", "мульт", "кап", "депо", "эпох", "сливов", "итог,% депо",
        "в день, $", "жизнь,ч", "глуб.", "!"))
    for r in rows:
        print("{:5d} {:5.0f} {:>4} {:7d} {:6d} {:7d} {:10.1f}% {:11.0f} "
              "{:9.1f} {:7.1f} {:>3}".format(
                  r["step"], r["mult"], r["cap"], r["dep"], r["epochs"],
                  r["ruins"], r["total_pct"], r["per_day"], r["life_h"],
                  r["depth"], "" if r["honest"] else "ЗАВ"))
    if any(not r["honest"] for r in rows):
        print("\nЗАВ = ЗАВЫШЕНО: карта снята без --dd-telemetry, поэтому у "
              "выживших эпох висящая позиция в итог НЕ входит. Разница не "
              "косметическая: та же конфигурация читалась как +31.5% вместо "
              "-34%. Перезапусти с --dd-telemetry, прежде чем делать выводы.")

    capped = [r for r in rows if r["cap"] != "-"]
    if capped:
        print("\nМАЛО ЭПОХ = МАЛО ДОВЕРИЯ: у капнутых конфигов эпох единицы "
              "(лестница живёт неделями), так что per_day у них - оценка по "
              "горстке наблюдений, а не статистика. Направление тренда "
              "надёжнее его величины.")
    print("\nчитать: сравнивать конфиги ТОЛЬКО по 'в день' / 'итог'. "
          "EV-на-эпоху обманывает: кап режет число эпох на два порядка, "
          "и худший результат на эпоху может означать в 60 раз меньший "
          "убыток за окно.")


if __name__ == "__main__":
    main()
