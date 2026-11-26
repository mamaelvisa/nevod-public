# -*- coding: utf-8 -*-
"""Is the champion's LOSING side a persistent loser, or one bad episode?

WHERE THE QUESTION COMES FROM. The side-lot sweep (T-208, scripts/
side_lot_sweep.py) doubles one side's lot and reports the delta. Read as a
decomposition it says which side earns the champion's money over four years:
on GBPJPY buy earns +16.5k while sell loses about -10.6k; on CADJPY the sell
side loses about -10.6k; on AUDNZD sell loses about -5.7k; on NZDUSD buy
loses about -24k. A side that loses money over the whole window and does
not even set the equity floor looks like a knob to turn off. But the
excursion tail here is alpha ~1.35: a four-year SUM is painted by a handful
of episodes, and the earlier drift study found one-sided grids unselectable
(sign persistence 46.7 percent). So the honest question is not "which side
lost" but "did it lose EVERY year, and is the loss from closed cycles or
from the one basket still open when the run stopped".

WHAT THIS DOES. For every T4_SIDELOT_* catalog it takes the CONTROL card
(the champion at the sweep's deposit) and tabulates income per calendar
year per side from CLOSED cycles, and separately the profit of the cycle
left open at termination (the "failure" of the V9 cards - it is an open
basket, not a loss taken). Per symbol it reports the weaker side, in how
many years that side was negative, and whether the sign is carried by
closed cycles or by the terminal basket. No engine run, thirteen JSON
files, seconds.

READ IT PAIRED: the verdict is the count of years, per symbol - a side that
is negative in 4 of 4 years is a candidate for a follow-up sweep (lot x0.5
or off, judged on the same windows); a side negative in 1 of 4 years with a
big terminal basket is the tail wearing a lever's clothes.

Usage:
    python -X utf8 scripts/side_income_by_year.py
    python -X utf8 scripts/side_income_by_year.py --catalogs T4_SIDELOT_GBPJPY_x2_d100000
"""
import argparse
import glob
import io
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIDE = {1: "buy", -1: "sell"}


def load_control(cat_dir: str):
    p = os.path.join(cat_dir, "control.json")
    if not os.path.exists(p):
        return None
    d = json.load(io.open(p, encoding="utf-8"))
    pl = d.get("payload") or {}
    runs = pl.get("test_runs") or d.get("test_runs") or []
    cyc = (runs[0].get("cycles") if runs else None) or pl.get("cycles") or []
    return d.get("symbol") or pl.get("symbol"), cyc


def tabulate(cycles):
    """year -> side -> income from CLOSED cycles; plus the open terminal basket."""
    inc = defaultdict(lambda: {"buy": 0.0, "sell": 0.0})
    n = defaultdict(lambda: {"buy": 0, "sell": 0})
    terminal = []                       # (side, profit, open_year, levels)
    for c in cycles:
        side = SIDE.get(c.get("direction"))
        pr = c.get("profit")
        if side is None or not isinstance(pr, (int, float)):
            continue
        if not c.get("closed") or not c.get("close_time"):
            terminal.append((side, pr, str(c.get("open_time") or "")[:4], c.get("levels")))
            continue
        y = str(c["close_time"])[:4]
        inc[y][side] += pr
        n[y][side] += 1
    return inc, n, terminal


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalogs", default="",
                    help="через запятую; по умолчанию все run_catalog/T4_SIDELOT_*")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "side_income_by_year.txt"))
    a = ap.parse_args()

    if a.catalogs:
        cats = [os.path.join(ROOT, "run_catalog", c) for c in a.catalogs.split(",") if c]
    else:
        cats = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T4_SIDELOT_*")))
    # один каталог на символ: предпочесть депозит 100000 (у него нет стоп-аута),
    # иначе первый попавшийся
    by_sym = {}
    for c in cats:
        r = load_control(c)
        if not r or not r[1]:
            continue
        sym, cyc = r
        key = (0 if "d100000" in c else 1, c)
        if sym not in by_sym or key < by_sym[sym][0]:
            by_sym[sym] = (key, c, cyc)

    L = ["ДОХОД ПО СТОРОНАМ ПО ГОДАМ (контрольная карточка чемпиона из свипа свободной стороны)", ""]
    L.append("Закрытые циклы - по году закрытия; незакрытая на момент остановки корзина -")
    L.append("отдельной строкой, она в годовые суммы НЕ входит (это открытая позиция, а не")
    L.append("взятый убыток). Слабая сторона = меньшая сумма за окно.")
    L.append("")
    verdicts = []
    for sym in sorted(by_sym):
        _, c, cyc = by_sym[sym]
        inc, n, term = tabulate(cyc)
        years = sorted(inc)
        tot = {"buy": sum(inc[y]["buy"] for y in years), "sell": sum(inc[y]["sell"] for y in years)}
        weak = "buy" if tot["buy"] < tot["sell"] else "sell"
        neg_years = sum(1 for y in years if inc[y][weak] < 0)
        term_weak = sum(pr for s, pr, _, _ in term if s == weak)
        L.append("%s  (%s)" % (sym, os.path.basename(c)))
        L.append("  %-6s %10s %6s %10s %6s" % ("год", "buy", "цикл", "sell", "цикл"))
        for y in years:
            L.append("  %-6s %10.0f %6d %10.0f %6d" % (y, inc[y]["buy"], n[y]["buy"], inc[y]["sell"], n[y]["sell"]))
        L.append("  %-6s %10.0f %6d %10.0f %6d" % ("итого", tot["buy"], sum(n[y]["buy"] for y in years),
                                                 tot["sell"], sum(n[y]["sell"] for y in years)))
        if term:
            L.append("  незакрытые на остановке: " + "; ".join(
                "%s %+.0f (открыта %s, колен %s)" % (s, pr, oy, lv) for s, pr, oy, lv in term))
        persistent = neg_years >= max(3, len(years) - 1) and tot[weak] < 0
        tag = ("СТОЙКИЙ УБЫТОЧНИК" if persistent else
               ("убыток в %d из %d лет - эпизод, не рычаг" % (neg_years, len(years)) if tot[weak] < 0
                else "обе стороны в плюсе"))
        L.append("  слабая сторона %s: сумма %+.0f, минус в %d из %d лет, на остановке %+.0f  ->  %s"
                 % (weak, tot[weak], neg_years, len(years), term_weak, tag))
        L.append("")
        verdicts.append((sym, weak, tot[weak], neg_years, len(years), term_weak, tag))

    L.append("СВОДКА (парная, по символам):")
    L.append("  %-7s %-5s %9s %8s %10s  %s" % ("символ", "слаб.", "сумма", "минус", "остановка", "вердикт"))
    for sym, weak, t, ny, ty, tw, tag in verdicts:
        L.append("  %-7s %-5s %9.0f %5d/%-2d %10.0f  %s" % (sym, weak, t, ny, ty, tw, tag))
    n_p = sum(1 for v in verdicts if v[6] == "СТОЙКИЙ УБЫТОЧНИК")
    L.append("")
    L.append("Стойких убыточников: %d из %d символов." % (n_p, len(verdicts)))
    L.append("ЧИТАТЬ ТАК: стойкий - минус во всех годах кроме одного и не за счёт")
    L.append("незакрытой корзины; только такой сторона заслуживает свипа x0.5/выкл на")
    L.append("тех же окнах. Всё остальное - хвост (alpha ~1.35), а не рычаг.")
    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
