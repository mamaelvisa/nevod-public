# -*- coding: utf-8 -*-
"""T-360. The two ex-ante signals the calendar does not carry, plus the
decomposition that says WHY a birth rule cannot reach the swap bill.

  S1. WHERE THE BILL LIVES. The paying side's lot-nights split by how
      many nights the basket paid (1 / 2-4 / 5-20 / 21-100 / >100), and
      the share of the oracle birth-shift ceiling each bucket supplies.
      A birth shift can only ever remove the FIRST rollover.
  S2. THE OTHER SIDE'S AGE AT BIRTH. Known ex ante (the other side's
      basket open_time is in the past), never used by the engine, and a
      cross-side gate would be a new engine coupling. Does it predict
      this basket's lifetime / hang, and does it transfer between halves?
  S3. HANG PERSISTENCE, split-half. P(hang | the same side's previous
      basket hung) computed on half A and half B separately, per side.

Usage:  python -X utf8 scripts/t360_entry_signals.py
        python -X utf8 scripts/t360_entry_signals.py --self-test
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from python_bridge.engine.costs import swap_nights
from scripts.t360_entry_predict import (LEGS, HANG_H, spec, load_cycles,
                                        shifted_nights, bucket_transfer, halves)

BUCKETS = [(0, 0.5, "0 ночей"), (0.5, 1.5, "1 ночь"), (1.5, 4.5, "2-4"),
           (4.5, 20.5, "5-20"), (20.5, 100.5, "21-100"), (100.5, 1e9, ">100")]


def other_side_age(df):
    """For every basket, the age in hours of the OTHER side's basket that
    was alive at this basket's birth (0 if that side was flat). Uses only
    the other basket's open_time, which is in the past - ex ante."""
    out = []
    by = {d: df[df["direction"] == d].sort_values("open_time").reset_index(drop=True)
          for d in (1, -1)}
    for d in (1, -1):
        o = by[-d]
        ot, ct = o["open_time"].values, o["close_time"].values
        for t in by[d]["open_time"].values:
            i = np.searchsorted(ot, t, side="right") - 1
            if i < 0 or (ct[i] == ct[i]) and ct[i] < t:
                out.append((d, t, 0.0))
            else:
                out.append((d, t, (t - ot[i]) / np.timedelta64(1, "h")))
    return pd.DataFrame(out, columns=["direction", "open_time", "other_age_h"])


def report():
    for sym, rel in LEGS:
        card, tr, df = load_cycles(sym, rel)
        sp = spec(sym)
        cl = df[df["closed"]].copy()
        cl["ls"] = cl["lot_seconds"].fillna(0.0)
        cl["y"] = np.log1p(cl["lifetime_hours"])
        cl["hang"] = (cl["lifetime_hours"] > HANG_H).astype(float)
        cl["nights"] = [swap_nights(o, c) for o, c in zip(cl["open_time"], cl["close_time"])]
        cl["nights_shift"] = cl.apply(shifted_nights, axis=1)
        life_s = (cl["lifetime_hours"] * 3600.0).clip(lower=1.0)
        cl["mlot"] = cl["ls"] / life_s
        cl["ln"] = cl["nights"] * cl["mlot"]
        cl["dln"] = ((cl["nights"] - cl["nights_shift"]) * cl["mlot"]).clip(lower=0)
        pay = 1 if sp["swap_long"] < sp["swap_short"] else -1
        rate = abs(sp["swap_long"] if pay == 1 else sp["swap_short"]) * sp["tick_value"]
        P = cl[cl["direction"] == pay]
        print("=" * 76)
        print("%s  платящая сторона %s, корзин %d, счёт %.1f USD, потолок сдвига %.1f USD"
              % (sym, "BUY" if pay == 1 else "SELL", len(P), P["ln"].sum() * rate,
                 P["dln"].sum() * rate))
        print("  S1. ГДЕ ЖИВЁТ СЧЁТ (платящая сторона, по числу оплаченных ночей):")
        for lo, hi, nm in BUCKETS:
            s = P[(P["nights"] > lo) & (P["nights"] <= hi)]
            if not len(s):
                continue
            print("      %-8s корзин %4d (%.3f)  счёт %7.1f USD (%.3f)  потолок %6.1f USD (%.3f)"
                  % (nm, len(s), len(s) / len(P), s["ln"].sum() * rate,
                     s["ln"].sum() / P["ln"].sum() if P["ln"].sum() else float("nan"),
                     s["dln"].sum() * rate,
                     s["dln"].sum() / P["dln"].sum() if P["dln"].sum() else float("nan")))

        # S2. other side's age at birth
        oa = other_side_age(cl)
        cl2 = cl.merge(oa, on=["direction", "open_time"], how="left")
        cl2 = cl2.dropna(subset=["other_age_h"])
        q = cl2["other_age_h"].rank(pct=True, method="first")
        cl2["oa_q"] = np.select([cl2["other_age_h"] <= 0, q <= .4, q <= .7, q <= .9], [0, 1, 2, 3], 4)
        min_n = max(15, len(cl2) // 60)
        line = "  S2. возраст ЧУЖОЙ стороны при рождении (min_n=%d):" % min_n
        for tgt in ("y", "hang"):
            rho, ab, ba, nb = bucket_transfer(cl2, "oa_q", tgt, min_n)
            line += "  %s: rho=%+.2f R2=%+.3f/%+.3f (полос %d)" % (tgt, rho, ab, ba, nb)
        print(line)
        g = cl2.groupby("oa_q").agg(n=("y", "size"), med=("lifetime_hours", "median"),
                                    hang=("hang", "mean"))
        print("      " + "  ".join("q%d:n=%d med=%.1f hang=%.3f" % (k, r["n"], r["med"], r["hang"])
                                   for k, r in g.iterrows()))
        # S2b: the top decile's hang lift, computed separately on each half
        # (the pre-check R2 is a poor instrument for a 5%-base binary)
        # the quantile is re-cut INSIDE each half, otherwise a global cut
        # puts 530 rows in one half and 64 in the other and the two
        # numbers are not the same statistic (seen on AUDCAD/GBPCHF)
        row = "      верхний дециль возраста чужой стороны (порог свой в каждой половине):"
        A2, B2 = halves(cl2)
        for h, hn in ((A2, "A"), (B2, "B")):
            thr = h["other_age_h"].quantile(0.9)
            top, rest = h[h["other_age_h"] > thr], h[h["other_age_h"] <= thr]
            row += "  %s: %.3f(n=%d) против %.3f (порог %.0f ч)" % (
                hn, top["hang"].mean(), len(top), rest["hang"].mean(), thr)
        print(row)
        # how much of the PAYING side's bill is carried by births in the
        # top decile of the other side's age - the direct screen for a
        # cross-side birth gate
        Pp = cl2[cl2["direction"] == pay]
        if len(Pp):
            thr = Pp["other_age_h"].quantile(0.9)
            t = Pp[Pp["other_age_h"] > thr]
            print("      счёт платящей стороны, рождённый в верхнем дециле: %.1f USD из %.1f "
                  "(%.3f) на %d рождениях из %d (%.3f)"
                  % (t["ln"].sum() * rate, Pp["ln"].sum() * rate,
                     t["ln"].sum() / Pp["ln"].sum() if Pp["ln"].sum() else float("nan"),
                     len(t), len(Pp), len(t) / len(Pp)))

        # S3. hang persistence, split-half
        A, B = halves(cl)
        for d, nm in ((1, "buy "), (-1, "sell")):
            row = "  S3. %s" % nm
            for h, hn in ((A, "A"), (B, "B")):
                s = h[h["direction"] == d].sort_values("open_time")
                if len(s) < 30:
                    row += "  %s: мало" % hn
                    continue
                prev = s["hang"].shift(1)
                n1 = int((prev == 1).sum())
                p1 = s.loc[prev == 1, "hang"].mean() if n1 else float("nan")
                p0 = s.loc[prev == 0, "hang"].mean()
                row += "  %s: P(в|в)=%.3f(n=%d) P(в|нет)=%.3f" % (hn, p1, n1, p0)
            print(row)


def self_test():
    df = pd.DataFrame({
        "direction": [1, -1, 1],
        "open_time": pd.to_datetime(["2026-01-01 00:00", "2026-01-01 05:00", "2026-01-02 00:00"]),
        "close_time": pd.to_datetime(["2026-01-01 10:00", "2026-01-01 06:00", "2026-01-02 01:00"]),
    })
    oa = other_side_age(df)
    # the sell born at 05:00 saw a buy opened at 00:00 -> age 5 h
    v = oa[(oa["direction"] == -1)]["other_age_h"].iloc[0]
    assert abs(v - 5.0) < 1e-9, v
    # the buy born on 01-02 saw the sell already closed -> 0
    v2 = oa[(oa["direction"] == 1)]["other_age_h"].iloc[1]
    assert v2 == 0.0, v2
    print("t360_entry_signals self-test OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    self_test() if a.self_test else report()
