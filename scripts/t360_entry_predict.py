# -*- coding: utf-8 -*-
"""T-360. Is a basket's LIFETIME predictable from what is known AT BIRTH?

Reads champion cards and H1 bars only; runs nothing. Four questions:

  1. IS THE SIDE EVER FLAT?  If a side re-opens level 1 within seconds of
     a take-profit, a "do not be born in window W" rule does not delete a
     basket - it only delays it, and the rule's arithmetic changes.
  2. DOES BIRTH-TIME PREDICT LIFETIME / EXPOSURE / HANG?  Bucket
     statistics on half A vs half B of the window, with a Spearman rho
     between the halves and an out-of-sample R^2 - the shape
     scripts/rank_signal.py demands before any ranking is used.
  3. DOES RECENT VOLATILITY AT BIRTH PREDICT THEM?  Same machinery, over
     the realized H1 range of the 24 and 120 bars before birth.
  4. WHAT DOES A CALENDAR BAN BUY?  For a birth window W: the share of
     baskets, lot-seconds, profit and swap NIGHTS it removes, and the
     nights it would save if each banned basket were re-born at the next
     01:00 with the SAME lifetime.

Usage:  python -X utf8 scripts/t360_entry_predict.py
        python -X utf8 scripts/t360_entry_predict.py --self-test
"""
import argparse
import glob
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from python_bridge.catalog import cardfile
from python_bridge.engine.costs import swap_nights

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LEGS = [
    ("AUDCAD", "run_catalog/T215_PASSPORT_AUDCAD/AUDCAD_NA_NA_NA_BS_90ca23f6.json"),
    ("EURCHF", "run_catalog/T215_PASSPORT_EURCHF/EURCHF_NA_NA_NA_BS_53e6ae2f.json"),
    ("EURGBP", "run_catalog/T215_PASSPORT_EURGBP_s7/EURGBP_NA_NA_NA_BS_91c989d4.json"),
    ("GBPCHF", "run_catalog/T215_PASSPORT_GBPCHF/GBPCHF_NA_NA_NA_BS_ac949a15.json"),
    ("NZDUSD", "run_catalog/T215_PASSPORT_NZDUSD/NZDUSD_NA_NA_NA_BS_b9557d17.json"),
]

H1 = {
    "AUDCAD": "tick_cache/AUDCAD_H1_2022-05-15_2026-07-15_3866f6aa500748df_rates.parquet",
    "EURCHF": "tick_cache/EURCHF_H1_2022-05-15_2026-07-15_849d534a9f9ac3e2_rates.parquet",
    "EURGBP": "tick_cache/EURGBP_H1_2022-05-15_2026-07-15_af86ecce290a6bd5_rates.parquet",
    "GBPCHF": "tick_cache/GBPCHF_H1_2022-05-15_2026-07-15_4c99bf36895add6b_rates.parquet",
    "NZDUSD": "tick_cache/NZDUSD_H1_2022-05-15_2026-07-15_4903fbccc2bfda48_rates.parquet",
}

# Measured 20.09.2026 and handed to this task: one round trip (tape
# spread + book pad + two commissions) costs this many NIGHTS of the
# paying side's swap.
ROUND_TRIP_IN_NIGHTS = {
    "AUDCAD": 1.55, "EURCHF": 1.02, "EURGBP": 1.00,
    "GBPCHF": 0.78, "NZDUSD": 1.82,
}

HANG_H = 168.0  # a week: the tail this project calls a hang


def spec(sym):
    with open(os.path.join(ROOT, "tick_cache", sym, "spec.json"), encoding="utf-8") as f:
        return json.load(f)


def _next_rollover(ts):
    r = ts.normalize() + pd.Timedelta(days=1)
    while r.dayofweek in (5, 6):
        r += pd.Timedelta(days=1)
    return r


def _hours_to_next_rollover(ts):
    return (_next_rollover(ts) - ts).total_seconds() / 3600.0


def _next_rollover_is_triple(ts):
    return int(_next_rollover(ts).dayofweek == 3)


def vol_frame(sym):
    df = pd.read_parquet(os.path.join(ROOT, H1[sym].replace("/", os.sep)))
    df["t"] = pd.to_datetime(df["time"], unit="s")
    pt = spec(sym)["point"]
    rng = (df["high"] - df["low"]) / pt          # bar range, in points
    df["vol24"] = rng.rolling(24, min_periods=12).mean()
    df["vol120"] = rng.rolling(120, min_periods=60).mean()
    df["volratio"] = df["vol24"] / df["vol120"]
    return df[["t", "vol24", "vol120", "volratio"]].dropna().sort_values("t")


def load_cycles(sym, rel):
    card = cardfile.read_json(os.path.join(ROOT, rel.replace("\\", "/")))
    tr = card["test_runs"][0]
    df = pd.DataFrame(tr["cycles"])
    df["open_time"] = pd.to_datetime(df["open_time"])
    df["close_time"] = pd.to_datetime(df["close_time"])
    df["hour"] = df["open_time"].dt.hour
    df["h4"] = df["hour"] // 4
    df["dow"] = df["open_time"].dt.dayofweek
    df["quarter"] = df["open_time"].dt.month.map(lambda m: (m - 1) // 3)
    df["h_to_roll"] = df["open_time"].map(_hours_to_next_rollover)
    df["roll_near"] = (df["h_to_roll"] <= 4).astype(int)
    df["pre_triple"] = df["open_time"].map(_next_rollover_is_triple)
    v = vol_frame(sym)
    df = df.sort_values("open_time")
    df = pd.merge_asof(df, v, left_on="open_time", right_on="t", direction="backward")
    for c in ("vol24", "vol120", "volratio"):
        q = df[c].rank(pct=True)
        df[c + "_q"] = np.select([q <= .2, q <= .4, q <= .6, q <= .8], [0, 1, 2, 3], 4)
    return card, tr, df


def spearman(a, b):
    if len(a) < 3:
        return float("nan")
    return float(pd.Series(a).rank().corr(pd.Series(b).rank()))


def halves(df):
    cut = df["open_time"].median()
    return df[df["open_time"] <= cut], df[df["open_time"] > cut]


def bucket_transfer(df, key, target, min_n):
    """rho between the two halves' bucket MEANS, plus out-of-sample R^2
    both directions (prediction = the other half's bucket mean)."""
    A, B = halves(df)
    ta = A.groupby(key)[target].agg(["size", "mean"])
    tb = B.groupby(key)[target].agg(["size", "mean"])
    common = [k for k in ta.index if k in tb.index
              and ta.loc[k, "size"] >= min_n and tb.loc[k, "size"] >= min_n]
    rho = spearman([ta.loc[k, "mean"] for k in common], [tb.loc[k, "mean"] for k in common])

    def oos(train, test, tt):
        gm = train[target].mean()
        big = test[key].map(tt["size"]).fillna(0) >= min_n
        pred = test[key].map(tt["mean"]).where(big, gm).fillna(gm)
        sse = ((test[target] - pred) ** 2).sum()
        sst = ((test[target] - test[target].mean()) ** 2).sum()
        return float(1 - sse / sst) if sst > 0 else float("nan")

    return rho, oos(A, B, ta), oos(B, A, tb), len(common)


def shifted_nights(row, born_hour=1):
    if not row["closed"] or pd.isna(row["close_time"]):
        return float("nan")
    o = row["open_time"]
    nb = o.normalize() + pd.Timedelta(hours=born_hour)
    if nb <= o:
        nb += pd.Timedelta(days=1)
    while nb.dayofweek in (5, 6):
        nb += pd.Timedelta(days=1)
    return swap_nights(nb, nb + (row["close_time"] - row["open_time"]))


WINDOWS = [
    ("любой день 20-23", None, [20, 21, 22, 23]),
    ("любой день 22-23", None, [22, 23]),
    ("среда 20-23", [2], [20, 21, 22, 23]),
    ("пятница 18-23", [4], [18, 19, 20, 21, 22, 23]),
]


def report():
    for sym, rel in LEGS:
        card, tr, df = load_cycles(sym, rel)
        sp = spec(sym)
        pay_buy = sp["swap_long"] < sp["swap_short"]
        print("=" * 74)
        print("%s  %s  %s..%s  cycles=%d" % (sym, os.path.basename(rel),
                                             tr["period"][0], tr["period"][1], len(df)))
        print("  swap_long=%s swap_short=%s tick_value=%.4f -> платит %s"
              % (sp["swap_long"], sp["swap_short"], sp["tick_value"], "BUY" if pay_buy else "SELL"))

        # 1. is the side ever flat
        for d, nm in ((1, "buy "), (-1, "sell")):
            s = df[df["direction"] == d].sort_values("open_time")
            if len(s) < 3:
                continue
            gap = (s["open_time"].shift(-1) - s["close_time"]).dt.total_seconds()[:-1].dropna()
            print("  простой[%s] n=%d median=%.0f s  доля<60s=%.3f  доля<1ч=%.3f  сумма=%.0f ч"
                  % (nm, len(gap), gap.median(), (gap < 60).mean(), (gap < 3600).mean(),
                     gap.clip(lower=0).sum() / 3600.0))

        cl = df[df["closed"]].copy()
        cl["y"] = np.log1p(cl["lifetime_hours"])
        cl["hang"] = (cl["lifetime_hours"] > HANG_H).astype(float)
        cl["ls"] = cl["lot_seconds"].fillna(0.0)
        cl["lsy"] = np.log1p(cl["ls"])
        print("  жизнь ч: med=%.2f p90=%.1f p99=%.1f max=%.1f  доля>168ч=%.4f  открытых=%d"
              % (cl["lifetime_hours"].median(), cl["lifetime_hours"].quantile(.9),
                 cl["lifetime_hours"].quantile(.99), cl["lifetime_hours"].max(),
                 cl["hang"].mean(), int((~df["closed"]).sum())))

        # 2+3. transfer pre-check
        min_n = max(15, len(cl) // 60)
        print("  ПРЕДПРОВЕРКА ПЕРЕНОСИМОСТИ (min_n=%d; порог рычага rho>0.4 и R2>0):" % min_n)
        for key in ("h4", "dow", "quarter", "roll_near", "pre_triple",
                    "vol24_q", "volratio_q"):
            line = "    %-11s" % key
            for tgt in ("y", "hang", "lsy"):
                rho, ab, ba, nb = bucket_transfer(cl, key, tgt, min_n)
                line += "  %s: rho=%+.2f R2=%+.3f/%+.3f" % (tgt, rho, ab, ba)
            print(line)

        # 4. calendar ban arithmetic
        cl["nights"] = [swap_nights(o, c) for o, c in zip(cl["open_time"], cl["close_time"])]
        cl["nights_shift"] = cl.apply(shifted_nights, axis=1)
        tot_ls, tot_pf, tot_nt = cl["ls"].sum(), cl["profit"].sum(), cl["nights"].sum()
        # lot-nights and swap money, per side (1 weighted night per calendar day)
        for d, nm in ((1, "buy "), (-1, "sell")):
            s = cl[cl["direction"] == d]
            if not len(s):
                continue
            ln = s["ls"].sum() / 86400.0
            pts = sp["swap_long"] if d == 1 else sp["swap_short"]
            usd = ln * pts * sp["tick_value"]
            print("  %s: лот-ночей~%.1f  ставка %+.1f пт -> своп %+.1f USD  прибыль корзин %+.1f USD"
                  % (nm, ln, pts, usd, s["profit"].sum()))
        print("  итого: лот-сек=%.0f  прибыль=%.1f  корзино-ночей=%.0f  (1 круг = %.2f ночи)"
              % (tot_ls, tot_pf, tot_nt, ROUND_TRIP_IN_NIGHTS[sym]))
        A, B = halves(cl)
        for name, days, hours in WINDOWS:
            m = cl["hour"].isin(hours) & (cl["dow"].isin(days) if days else True)
            sub = cl[m]
            if not len(sub):
                print("    %-17s n=0" % name)
                continue
            saved = (sub["nights"] - sub["nights_shift"]).sum()
            # does the window's hang-rate lift survive the split?
            lift = []
            for h in (A, B):
                mh = h["hour"].isin(hours) & (h["dow"].isin(days) if days else True)
                inn, out = h[mh], h[~mh]
                lift.append(inn["hang"].mean() - out["hang"].mean() if len(inn) else float("nan"))
            print("    %-17s n=%4d(%.3f) лот-сек=%.3f приб=%+.3f ночей=%.3f  сдвиг=%+.0f ноч(%.1f%%)"
                  "  висяк_lift A=%+.3f B=%+.3f"
                  % (name, len(sub), len(sub) / len(cl), sub["ls"].sum() / tot_ls,
                     sub["profit"].sum() / tot_pf if tot_pf else float("nan"),
                     sub["nights"].sum() / tot_nt if tot_nt else float("nan"),
                     saved, 100.0 * saved / tot_nt if tot_nt else float("nan"),
                     lift[0], lift[1]))


def self_test():
    w = pd.Timestamp("2026-09-16 23:00")           # Wednesday
    assert _next_rollover(w) == pd.Timestamp("2026-09-17 00:00")
    assert _next_rollover_is_triple(w) == 1
    f = pd.Timestamp("2026-09-18 20:00")           # Friday
    assert _next_rollover(f) == pd.Timestamp("2026-09-21 00:00")
    assert _next_rollover_is_triple(f) == 0
    assert abs(_hours_to_next_rollover(f) - 52.0) < 1e-9
    assert swap_nights(f, pd.Timestamp("2026-09-20 12:00")) == 0.0
    assert swap_nights(w, pd.Timestamp("2026-09-17 01:00")) == 3.0
    # bucket_transfer: a feature that is pure noise must not score rho ~ 1
    rs = np.random.RandomState(0)
    n = 4000
    d = pd.DataFrame({"open_time": pd.date_range("2022-01-01", periods=n, freq="h"),
                      "k": rs.randint(0, 6, n), "y": rs.randn(n)})
    rho, ab, ba, _ = bucket_transfer(d, "k", "y", 15)
    assert ab < 0.02 and ba < 0.02, (ab, ba)
    # ...and a feature that truly drives y must score rho ~ 1 and R2 > 0
    d["y2"] = d["k"] * 3.0 + rs.randn(n) * 0.2
    rho2, ab2, ba2, _ = bucket_transfer(d, "k", "y2", 15)
    assert rho2 > 0.9 and ab2 > 0.9 and ba2 > 0.9, (rho2, ab2, ba2)
    print("t360_entry_predict self-test OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    self_test() if a.self_test else report()
