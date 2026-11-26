# -*- coding: utf-8 -*-
"""T-360. The CEILING of the "do not be born now" family, in dollars.

A birth-timing rule can only move a birth FORWARD in time. Moving it
forward past the next rollover removes that rollover's swap from the
basket - and adds whatever rollovers the (equally shifted) tail now
crosses. So for every basket the best a birth rule can do is

    saved_i = max(0, nights_i - nights_if_born_at_next_01:00)

and the sum of that over the paying side, in lot-nights, converted with
the symbol's own swap rate, is the HARD CEILING of the whole family: what
an ORACLE would win, knowing in advance which births to delay. Anything
a real rule can buy is a fraction of it.

Printed per leg: the oracle ceiling, what three concrete blind windows
get of it, the market time each window costs, and the income at risk.

Usage:  python -X utf8 scripts/t360_entry_ceiling.py
        python -X utf8 scripts/t360_entry_ceiling.py --self-test
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from python_bridge.engine.costs import swap_nights
from scripts.t360_entry_predict import LEGS, spec, load_cycles, shifted_nights
from scripts.t360_entry_arith import trading_hours_between

WINDOWS = [
    ("20-23 ежедневно", None, [20, 21, 22, 23]),
    ("22-23 ежедневно", None, [22, 23]),
    ("23 ежедневно", None, [23]),
    ("среда 20-23", [2], [20, 21, 22, 23]),
]


def delay_hours(row, born_hour=1):
    o = row["open_time"]
    nb = o.normalize() + pd.Timedelta(hours=born_hour)
    if nb <= o:
        nb += pd.Timedelta(days=1)
    while nb.dayofweek in (5, 6):
        nb += pd.Timedelta(days=1)
    return trading_hours_between(o, nb)


def report():
    print("Единица везде - USD на депозите карточки. Своп = лот-ночи x ставка(пт) x tick_value.")
    print("Лот-ночи корзины = ночей(открытие,закрытие) x средний живой лот (лот-сек / жизнь).")
    print("")
    for sym, rel in LEGS:
        card, tr, df = load_cycles(sym, rel)
        sp = spec(sym)
        cl = df[df["closed"]].copy()
        cl["ls"] = cl["lot_seconds"].fillna(0.0)
        cl["nights"] = [swap_nights(o, c) for o, c in zip(cl["open_time"], cl["close_time"])]
        cl["nights_shift"] = cl.apply(shifted_nights, axis=1)
        life_s = (cl["lifetime_hours"] * 3600.0).clip(lower=1.0)
        cl["mlot"] = cl["ls"] / life_s
        cl["ln"] = cl["nights"] * cl["mlot"]
        cl["dln"] = (cl["nights"] - cl["nights_shift"]) * cl["mlot"]   # + = saved
        cl["delay_h"] = cl.apply(delay_hours, axis=1)
        pay = 1 if sp["swap_long"] < sp["swap_short"] else -1
        rate = abs(sp["swap_long"] if pay == 1 else sp["swap_short"]) * sp["tick_value"]
        P = cl[cl["direction"] == pay]
        R = cl[cl["direction"] != pay]
        rate_r = (sp["swap_long"] if pay == -1 else sp["swap_short"]) * sp["tick_value"]
        tot_pf = cl["profit"].sum()
        bill = P["ln"].sum() * rate
        print("=" * 76)
        print("%s  платит %s (%.1f пт) | получает %s (%+.1f пт) | корзин %d | прибыль %.0f USD"
              % (sym, "BUY" if pay == 1 else "SELL",
                 abs(sp["swap_long"] if pay == 1 else sp["swap_short"]),
                 "SELL" if pay == 1 else "BUY",
                 sp["swap_short"] if pay == 1 else sp["swap_long"], len(cl), tot_pf))
        print("  счёт платящей стороны: %.1f лот-ночей x %.4f = %.1f USD (%.1f%% прибыли ноги;"
              "  прибыль самой платящей стороны %.0f USD)"
              % (P["ln"].sum(), rate, bill, 100 * bill / tot_pf, P["profit"].sum()))
        print("  получающая сторона зарабатывает переносом %+.1f USD (%.1f%% своей прибыли %.0f)"
              % (R["ln"].sum() * rate_r, 100 * R["ln"].sum() * rate_r / R["profit"].sum()
                 if R["profit"].sum() else float("nan"), R["profit"].sum()))
        ceil_usd = P["dln"].clip(lower=0).sum() * rate
        ncand = int((P["dln"] > 0).sum())
        print("  ПОТОЛОК ОРАКУЛА (сдвинуть ТОЛЬКО выгодные рождения платящей стороны, знать какие заранее):")
        print("    %.1f USD = %.1f%% счёта за перенос = %.2f%% прибыли ноги; задето %d рождений из %d"
              % (ceil_usd, 100 * ceil_usd / bill if bill else float("nan"),
                 100 * ceil_usd / tot_pf, ncand, len(P)))
        print("  СЛЕПЫЕ ОКНА (рычаг, реализуемый полем intraday_first_order_window*):")
        span = trading_hours_between(cl["open_time"].min(), cl["close_time"].max())
        for name, days, hours in WINDOWS:
            m = P["hour"].isin(hours) & (P["dow"].isin(days) if days else True)
            sub = P[m]
            if not len(sub):
                print("    %-16s n=0" % name)
                continue
            got = sub["dln"].sum() * rate
            lost_h = sub["delay_h"].sum()
            print("    %-16s n=%4d  выигрыш %+7.1f USD (%.2f%% прибыли, %.0f%% потолка)"
                  "  рынка без позиции %+.0f ч (%.1f%% окна)  прибыль этих корзин %.0f USD (%.1f%%)"
                  % (name, len(sub), got, 100 * got / tot_pf,
                     100 * got / ceil_usd if ceil_usd else float("nan"),
                     lost_h, 100 * lost_h / span, sub["profit"].sum(),
                     100 * sub["profit"].sum() / tot_pf))
        # the same three windows applied to BOTH sides (what a global field does)
        print("  ТО ЖЕ ПОЛЕ БЕЗ РАЗДЕЛЕНИЯ ПО СТОРОНАМ (intraday_* глобальны, config.py:1630):")
        for name, days, hours in WINDOWS[:2]:
            m = R["hour"].isin(hours) & (R["dow"].isin(days) if days else True)
            sub = R[m]
            got_r = sub["dln"].sum() * rate_r          # rate_r > 0 => shifting LOSES it
            print("    %-16s получающая сторона теряет %+7.1f USD переноса на %d рождениях"
                  % (name, -got_r, len(sub)))


def self_test():
    row = {"open_time": pd.Timestamp("2026-09-16 22:00"),
           "close_time": pd.Timestamp("2026-09-17 03:00"), "closed": True}
    # born Wed 22:00, lives 5 h -> crosses Thu 00:00 (triple) = 3 nights
    assert swap_nights(row["open_time"], row["close_time"]) == 3.0
    # re-born Thu 01:00 with the same 5 h -> crosses nothing
    assert shifted_nights(pd.Series(row)) == 0.0
    r2 = {"open_time": pd.Timestamp("2026-09-14 10:00"),
          "close_time": pd.Timestamp("2026-09-18 10:00"), "closed": True}
    # a 4-day basket: the shift moves it a day on, it still pays ~the same
    assert swap_nights(r2["open_time"], r2["close_time"]) == 6.0
    assert delay_hours(pd.Series(row)) == 3.0      # Wed 22:00 -> Thu 01:00
    fri = {"open_time": pd.Timestamp("2026-09-18 22:00")}
    assert delay_hours(pd.Series(fri)) == 3.0      # Fri 22:00 -> Mon 01:00, weekend not counted
    print("t360_entry_ceiling self-test OK")


def wide(n_per_leg=6):
    """The same two headline ratios over SEVERAL cards per leg, so the
    arithmetic is not a property of one champion. Prints, per card:
    bill/profit of the leg, and the oracle birth-shift ceiling/profit."""
    import glob
    from python_bridge.catalog import cardfile
    for sym, rel in LEGS:
        d = os.path.dirname(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), rel.replace("\\", "/")))
        paths = sorted(glob.glob(os.path.join(d, "*.json.gz")))[:n_per_leg]
        sp = spec(sym)
        pay = 1 if sp["swap_long"] < sp["swap_short"] else -1
        rate = abs(sp["swap_long"] if pay == 1 else sp["swap_short"]) * sp["tick_value"]
        print("=== %s  платит %s  (карточек %d)" % (sym, "BUY" if pay == 1 else "SELL", len(paths)))
        for p in paths:
            card = cardfile.read_json(p)
            tr = card["test_runs"][0]
            cl = pd.DataFrame(tr["cycles"])
            cl = cl[cl["closed"]].copy()
            if not len(cl) or "lot_seconds" not in cl or cl["lot_seconds"].isna().all():
                print("    %-40s нет lot_seconds" % os.path.basename(p))
                continue
            cl["open_time"] = pd.to_datetime(cl["open_time"])
            cl["close_time"] = pd.to_datetime(cl["close_time"])
            cl["ls"] = cl["lot_seconds"].fillna(0.0)
            cl["nights"] = [swap_nights(o, c) for o, c in zip(cl["open_time"], cl["close_time"])]
            cl["nights_shift"] = cl.apply(shifted_nights, axis=1)
            mlot = cl["ls"] / (cl["lifetime_hours"] * 3600.0).clip(lower=1.0)
            cl["ln"] = cl["nights"] * mlot
            cl["dln"] = ((cl["nights"] - cl["nights_shift"]) * mlot).clip(lower=0)
            P = cl[cl["direction"] == pay]
            pf = cl["profit"].sum()
            bill = P["ln"].sum() * rate
            ceil = P["dln"].sum() * rate
            print("    %-40s корзин %5d  прибыль %9.0f  счёт %8.1f (%6.1f%%)  потолок %7.1f (%5.2f%%)"
                  % (os.path.basename(p)[:40], len(cl), pf, bill,
                     100 * bill / pf if pf else float("nan"), ceil,
                     100 * ceil / pf if pf else float("nan")))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--wide", type=int, default=0,
                    help="N cards per leg: repeat the two headline ratios over N cards")
    a = ap.parse_args()
    if a.self_test:
        self_test()
    elif a.wide:
        wide(a.wide)
    else:
        report()
