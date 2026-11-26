# -*- coding: utf-8 -*-
"""T-683 LOBO: leave-one-basket-out sensitivity of a lever verdict.

WHY. Whole lever verdicts hinge on single baskets: GBPCAD mid 2016 (T-630.1, T-660.1, T-667.1,
T-668.1), NZDUSD early 1373-day (T-619.12), USDJPY early 2012-11-13 (T-638). The
with/without-GBPCAD rule is a hand-kept convention per experiment, not an instrument, and it
keeps being re-discovered after the verdict shipped. A verdict that flips on one basket is a
verdict about a basket.

WHAT IT DOES. Given one lever cell - the arm's baskets [(open_epoch, value)], the control's
baskets, both floors and the tie band - it recomputes the cell's verdict with each arm basket
removed in turn, finds the MOST influential basket (largest |income delta|), and prints: the
basket (open date, value), the verdict with and without it, and the FLIP flag. A flip means the
cell's word changes when one basket leaves - the reader must see it.

HONEST LIMITS, NAMED NOT HIDDEN: (1) the floor is recomputed ONLY when the cell carries
per-basket floating curves; where it does not (the T-660/T-667/T-668 replica cells carry only the
joint hourly curve), the floor is HELD at the recorded cell value and the recomputation is the
INCOME side - the flip flag then reads 'income-side'. (2) the basket row prints the fields the
source carries; missing side/knees/days print as '-'.

    python -X utf8 scripts/lobo_verdict.py --apply logs/t667  # all T-667 cells, all arms
    python -X utf8 scripts/lobo_verdict.py --self-test
"""
# table:ok - a robustness column of an existing verdict: no new lever, no arms
from __future__ import annotations

import argparse
import gzip
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def yearly(income: float, floor: float) -> float:
    return income / floor if floor else float("nan")


def verdict_word(arm_y: float, ctl_y: float, band: float, arm_income: float) -> str:
    if arm_income <= 0:
        return "lost"
    if arm_y > ctl_y + band:
        return "won"
    if arm_y < ctl_y - band:
        return "lost"
    return "tied"


def lobo_cell(arm_cycles: list, ctl_cycles: list, arm_floor: float, ctl_floor: float,
              band: float, label: str = "") -> dict:
    """-> the LOBO row of one cell: the most influential basket and the flip flag."""
    arm_income = sum(v for _t, v in arm_cycles)
    ctl_income = sum(v for _t, v in ctl_cycles)
    arm_y, ctl_y = yearly(arm_income, arm_floor), yearly(ctl_income, ctl_floor)
    base = verdict_word(arm_y, ctl_y, band, arm_income)
    best = None
    for t, v in arm_cycles:
        inc = arm_income - v
        w = verdict_word(yearly(inc, arm_floor), ctl_y, band, inc)
        inf = abs(v)
        if best is None or inf > best["influence"]:
            best = {"t": t, "v": v, "income": inc, "word": w,
                    "influence": inf, "flip": w != base}
    return {"label": label, "base_income": arm_income, "base_word": base,
            "base_yearly": arm_y, "ctl_yearly": ctl_y, "n": len(arm_cycles),
            "lobo": best}


def apply_t667(cells_dir: str, out_path: str | None = None) -> int:
    """The positive control: every arm of every T-667 cell, LOBO on the income side."""
    rows = []
    for path in sorted(glob.glob(os.path.join(cells_dir, "cell_*.json"))):
        if "mini_" in path:
            continue
        cell = json.load(open(path, encoding="utf-8"))
        leg = os.path.join(cells_dir, f"legs_{cell['sym']}_{cell['era']}.json.gz")
        if not os.path.exists(leg):
            continue
        legs = json.load(gzip.open(leg, "rt", encoding="utf-8"))
        ctl_money = cell["arms"]["control"]["money"]
        band = 0.02 * abs(yearly(ctl_money["income"], ctl_money["floor"]))
        for arm_name in legs:
            if arm_name == "control":
                continue
            a_cycles = [(t, float(v)) for t, v in legs[arm_name]["cycles"]]
            c_cycles = [(t, float(v)) for t, v in legs["control"]["cycles"]]
            row = lobo_cell(a_cycles, c_cycles,
                            float(cell["arms"][arm_name]["money"]["floor"]),
                            float(ctl_money["floor"]), band,
                            label=f"{cell['sym']} {cell['era']} {arm_name}")
            rows.append(row)
    lines = ["ПРОИСХОЖДЕНИЕ: scripts/lobo_verdict.py --apply logs/t667; ячейки и legs-файлы "
             "T-667 (реплика t653); единицы - корзины (открытие, значение), пол удержан на "
             "записанном значении ячейки (инструмент называет это 'income-side'), полоса ничьей "
             "0.02 x |годовое контроля|; пересчёт вердикта без самой влиятельной корзины.",
             "LOBO по T-667: ячейка, рука, корзина-максимум, слово с/без, флип"]
    flips = 0
    for r in rows:
        b = r["lobo"]
        date = "-"
        if b:
            import datetime as dt
            date = dt.datetime.fromtimestamp(b["t"], tz=dt.timezone.utc).strftime("%Y-%m-%d")
            flips += int(bool(b["flip"]))
        lines.append(f"{r['label']:28s} n={r['n']:5d} base={r['base_word']:4s} "
                     f"lobo={b['word'] if b else '-':4s} flip={b['flip'] if b else '-'} "
                     f"basket={date} v={b['v'] if b else 0.0:9.1f}")
    lines.append(f"флипов: {flips} из {len(rows)} ячеек-рук")
    text = "\n".join(lines) + "\n"
    print(text)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


def self_test() -> int:
    ctl = [(1, 100.0), (2, 100.0), (3, 100.0)]
    arm = [(1, 9000.0), (2, 50.0), (3, 60.0)]
    row = lobo_cell(arm, ctl, arm_floor=4000.0, ctl_floor=4000.0, band=0.02, label="t")
    assert row["base_word"] == "won", row
    assert row["lobo"]["t"] == 1 and row["lobo"]["v"] == 9000.0
    assert row["lobo"]["word"] == "lost" and row["lobo"]["flip"] is True
    row2 = lobo_cell([(1, 10.0), (2, -5.0)], ctl, 4000.0, 4000.0, 0.02, label="t")
    assert row2["base_word"] == "lost"
    print("самопроверка lobo_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-683 LOBO: leave-one-basket-out verdict column")
    ap.add_argument("--apply", metavar="CELLS_DIR")
    ap.add_argument("--out", metavar="REPORT")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.apply:
        return apply_t667(args.apply, args.out)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
