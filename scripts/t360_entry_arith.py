# -*- coding: utf-8 -*-
"""T-360. ARITHMETIC SCREEN for the "do not start what will hang" family.

Companion to scripts/t360_entry_predict.py (which asks whether birth-time
predicts lifetime). This one asks the prior question: how big is the prize?

  A. THE SWAP BILL against the basket income, per side. If the whole
     carry bill of four years is a few percent of income, no birth-window
     rule can matter, whatever it predicts.
  B. CONCENTRATION. What share of the bill the worst 1% / 5% of baskets
     carry. A rule that hits a random 3-10% of births cannot touch a bill
     that lives in ten baskets.
  C. IN-MARKET TIME. Idle measured in TRADING hours (weekends removed),
     so "ban a birth window" can be priced in market time actually lost.
  D. BIRTH-HOUR TABLE with the magnitudes behind the transfer pre-check,
     both halves side by side.
  E. PREVIOUS-BASKET and SPREAD features - the two ex-ante signals the
     calendar does not carry.

Usage:  python -X utf8 scripts/t360_entry_arith.py
        python -X utf8 scripts/t360_entry_arith.py --self-test
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from python_bridge.engine.costs import swap_nights
from scripts.t360_entry_predict import (LEGS, ROUND_TRIP_IN_NIGHTS, HANG_H, spec,
                                        load_cycles, bucket_transfer, halves, spearman)


def trading_hours_between(a, b):
    """Hours between a and b that fall Mon-Fri (the symbol trades
    00:05-23:55 Mon-Fri, tick_cache/<SYM>/spec.json sessions)."""
    if b <= a:
        return 0.0
    total = 0.0
    cur = a
    while cur < b:
        nxt = min(b, cur.normalize() + pd.Timedelta(days=1))
        if cur.dayofweek < 5:
            total += (nxt - cur).total_seconds() / 3600.0
        cur = nxt
    return total


def report():
    for sym, rel in LEGS:
        card, tr, df = load_cycles(sym, rel)
        sp = spec(sym)
        cl = df[df["closed"]].copy()
        cl["ls"] = cl["lot_seconds"].fillna(0.0)
        cl["y"] = np.log1p(cl["lifetime_hours"])
        cl["hang"] = (cl["lifetime_hours"] > HANG_H).astype(float)
        cl["nights"] = [swap_nights(o, c) for o, c in zip(cl["open_time"], cl["close_time"])]
        # lot-nights: two estimators that bracket the truth
        cl["ln_a"] = cl["ls"] / 86400.0                       # 1 weighted night per calendar day
        life_s = (cl["lifetime_hours"] * 3600.0).clip(lower=1.0)
        cl["ln_b"] = cl["nights"] * cl["ls"] / life_s          # nights x time-average lot
        print("=" * 74)
        print("%s  cycles=%d  период %s..%s" % (sym, len(df), tr["period"][0], tr["period"][1]))

        # ---- A. the swap bill
        tot_pf = cl["profit"].sum()
        bill = 0.0
        for d, nm in ((1, "buy "), (-1, "sell")):
            s = cl[cl["direction"] == d]
            if not len(s):
                continue
            pts = sp["swap_long"] if d == 1 else sp["swap_short"]
            ua, ub = (s["ln_a"].sum() * pts * sp["tick_value"],
                      s["ln_b"].sum() * pts * sp["tick_value"])
            bill += min(ua, ub) if pts < 0 else 0.0
            print("  %s ставка %+6.1f пт  лот-ночей %7.1f..%7.1f  своп %+9.1f..%+9.1f USD"
                  "  прибыль корзин %+9.1f USD  своп/прибыль %s"
                  % (nm, pts, s["ln_b"].sum(), s["ln_a"].sum(), ub, ua, s["profit"].sum(),
                     ("%+.1f%%..%+.1f%%" % (100 * ub / s["profit"].sum(), 100 * ua / s["profit"].sum()))
                     if abs(s["profit"].sum()) > 1e-9 else "n/a"))
        print("  СЧЁТ ЗА ПЕРЕНОС (только платящая сторона) %.1f USD против прибыли %.1f USD = %.1f%%"
              % (-bill, tot_pf, -100.0 * bill / tot_pf))

        # ---- B. concentration
        for col, nm in (("ln_a", "лот-ночи"), ("ls", "лот-сек")):
            v = cl[col].sort_values(ascending=False)
            tot = v.sum()
            k1, k5 = max(1, int(0.01 * len(v))), max(1, int(0.05 * len(v)))
            print("  концентрация %s: топ-1%%(%d корз)=%.3f  топ-5%%(%d)=%.3f  топ-10 корзин=%.3f"
                  % (nm, k1, v.iloc[:k1].sum() / tot, k5, v.iloc[:k5].sum() / tot,
                     v.iloc[:10].sum() / tot))
        # the same, split-half: does the worst decile's SHARE reproduce?
        A, B = halves(cl)
        sh = []
        for h in (A, B):
            v = h["ln_a"].sort_values(ascending=False)
            sh.append(v.iloc[:max(1, int(0.01 * len(v)))].sum() / v.sum())
        print("  доля топ-1%% по лот-ночам: половина A=%.3f  половина B=%.3f" % (sh[0], sh[1]))

        # ---- C. in-market time, weekends removed
        span_h = trading_hours_between(cl["open_time"].min(), cl["close_time"].max())
        for d, nm in ((1, "buy "), (-1, "sell")):
            s = cl[cl["direction"] == d].sort_values("open_time")
            if len(s) < 3:
                continue
            idle = 0.0
            prev_close = None
            for o, c in zip(s["open_time"], s["close_time"]):
                if prev_close is not None and o > prev_close:
                    idle += trading_hours_between(prev_close, o)
                prev_close = max(prev_close, c) if prev_close is not None else c
            print("  %s торговых часов окна %.0f  простой (без выходных) %.0f ч = %.1f%%"
                  % (nm, span_h, idle, 100.0 * idle / span_h))

        # ---- D. birth-hour magnitudes
        print("  ЧАС РОЖДЕНИЯ (4-часовые корзины), медиана жизни / доля висяков / средн. лот-ночи:")
        hdr = "    полос  " + "".join("  %-16s" % ("%02d-%02d" % (4 * k, 4 * k + 3)) for k in range(6))
        print(hdr)
        for h, nm in ((A, "A"), (B, "B")):
            g = h.groupby("h4")
            row = "    %s      " % nm
            for k in range(6):
                if k in g.groups:
                    q = g.get_group(k)
                    row += "  %5.1f/%.3f/%4.1f" % (q["lifetime_hours"].median(),
                                                   q["hang"].mean(), q["ln_a"].mean())
                else:
                    row += "  %16s" % "-"
            print(row)

        # ---- E. previous basket and spread
        cl = cl.sort_values("open_time")
        parts = []
        for d in (1, -1):
            s = cl[cl["direction"] == d].sort_values("open_time").copy()
            s["prev_y"] = s["y"].shift(1)
            s["prev_lv"] = s["levels"].shift(1)
            parts.append(s)
        cl2 = pd.concat(parts).dropna(subset=["prev_y"]).sort_values("open_time")
        cl2["prev_q"] = pd.qcut(cl2["prev_y"].rank(method="first"), 5, labels=False)
        cl2["prev_deep"] = (cl2["prev_lv"] >= 3).astype(int)
        min_n = max(15, len(cl2) // 60)
        for key in ("prev_q", "prev_deep"):
            line = "  %-10s" % key
            for tgt in ("y", "hang"):
                rho, ab, ba, nb = bucket_transfer(cl2, key, tgt, min_n)
                line += "  %s: rho=%+.2f R2=%+.3f/%+.3f" % (tgt, rho, ab, ba)
            print(line)
        # persistence of the hang state itself
        for d, nm in ((1, "buy "), (-1, "sell")):
            s = cl[cl["direction"] == d].sort_values("open_time")
            if len(s) < 30:
                continue
            prev = s["hang"].shift(1)
            p1 = s.loc[prev == 1, "hang"].mean()
            p0 = s.loc[prev == 0, "hang"].mean()
            print("  %s P(висяк | прошлый висяк)=%.3f  P(висяк | прошлый нет)=%.3f  база=%.3f  n_прошлых_висяков=%d"
                  % (nm, p1, p0, s["hang"].mean(), int((prev == 1).sum())))


def self_test():
    a = pd.Timestamp("2026-09-18 22:00")   # Friday 22:00
    b = pd.Timestamp("2026-09-21 02:00")   # Monday 02:00
    assert abs(trading_hours_between(a, b) - 4.0) < 1e-9, trading_hours_between(a, b)
    assert trading_hours_between(b, a) == 0.0
    c = pd.Timestamp("2026-09-16 10:00")
    assert abs(trading_hours_between(c, c + pd.Timedelta(hours=5)) - 5.0) < 1e-9
    print("t360_entry_arith self-test OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    self_test() if a.self_test else report()
