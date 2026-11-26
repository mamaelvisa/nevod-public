# -*- coding: utf-8 -*-
"""Basket-level validation of the displacement regime detector
(HYPOTHESES 2026-07-28). Zero tuned parameters:
  - detector: signed rolling 63-trading-day net displacement of D1 closes, in %;
  - per-basket threshold: the basket's OWN grid capacity from its config
    geometry (avg grid_step_pips x 6 levels, in % of price);
  - red-for-basket: displacement AGAINST the basket's direction exceeds
    its capacity at open time (buy hurt by down-moves, sell by up-moves).
Label: bad basket = not closed, or close_reason != 'tp', or lifetime >= 14d.
Split honestly: baskets opened 2022-2024 vs 2025-2026 (no threshold tuning
happens anyway - the split just shows stability).

    python -X utf8 scripts/regime_basket_validation.py [--catalog ...] [--sample 150]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
import pandas as pd

from python_bridge import tick_cache

WINDOW_D = 63  # one quarter of trading days - between the too-fast 21d probe
               # and the only-in-hindsight half-year split
LEVELS = 6.0   # nominal ladder depth for capacity; not tuned (EA default scale)


def _log(msg: str) -> None:
    print(f"[regime {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog", default="run_catalog/EURUSD_KOPILKA_V4_2022_2026")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--sample", type=int, default=150)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    bars = tick_cache.load_or_fetch_rates(args.symbol, "H1",
                                          datetime(2022, 1, 3), datetime(2026, 7, 28),
                                          require_cache=False)
    bars["time"] = pd.to_datetime(bars["time"], unit="s")
    d1 = bars.set_index("time")["close"].resample("1D").last().dropna()
    disp_pct = (d1 / d1.shift(WINDOW_D) - 1.0) * 100.0  # signed, %

    cards = sorted(glob.glob(os.path.join(args.catalog, f"{args.symbol}_*.json")))
    random.Random(args.seed).shuffle(cards)
    cards = cards[:args.sample]
    _log(f"{len(cards)} cards sampled from {args.catalog}")

    rows = []
    for i, path in enumerate(cards):
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        cfg = doc.get("config") or {}
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics", tr) or {}
        cycles = m.get("cycles")
        if not cycles:
            continue
        gs_b = float(cfg.get("grid_step_base_pips_buy") or 0)
        gs_s = float(cfg.get("grid_step_base_pips_sell") or 0)
        for c in cycles:
            try:
                ot = pd.Timestamp(c["open_time"]).floor("D")
            except (KeyError, ValueError):
                continue
            dv = disp_pct.asof(ot)
            if pd.isna(dv):
                continue
            is_buy = int(c.get("direction") or 0) > 0
            gs = gs_b if is_buy else gs_s
            if gs <= 0:
                continue
            price = float(d1.asof(ot) or 1.0)
            capacity_pct = gs * LEVELS * 0.0001 / price * 100.0
            against = (-dv) if is_buy else dv  # positive = hostile displacement
            red = against > capacity_pct
            bad = (not c.get("closed", True)
                   or (c.get("close_reason") or "tp") != "tp"
                   or float(c.get("lifetime_hours") or 0) >= 14 * 24)
            rows.append({"open": ot, "buy": is_buy, "red": bool(red), "bad": bool(bad),
                         "levels": int(c.get("levels") or 0),
                         "profit": float(c.get("profit") or 0.0)})
        if (i + 1) % 50 == 0:
            _log(f"{i+1}/{len(cards)} cards, {len(rows)} baskets")

    df = pd.DataFrame(rows)
    _log(f"total baskets: {len(df)}")

    def _stats(sub: pd.DataFrame, tag: str) -> dict:
        if not len(sub):
            return {}
        out = {}
        for red in (False, True):
            s = sub[sub["red"] == red]
            out[f"{'red' if red else 'green'}"] = {
                "n": int(len(s)), "bad_rate": round(float(s["bad"].mean()) * 100, 2) if len(s) else None,
                "mean_profit": round(float(s["profit"].mean()), 2) if len(s) else None,
                "deep_rate(levels>=5)": round(float((s["levels"] >= 5).mean()) * 100, 2) if len(s) else None,
            }
        g, r = out.get("green", {}), out.get("red", {})
        lift = (r.get("bad_rate") / g.get("bad_rate")) if (r.get("bad_rate") and g.get("bad_rate")) else None
        cov = len(sub[sub["red"]]) / len(sub) * 100
        _log(f"{tag}: green n={g.get('n')} bad {g.get('bad_rate')}% profit {g.get('mean_profit')} | "
             f"red n={r.get('n')} bad {r.get('bad_rate')}% profit {r.get('mean_profit')} | "
             f"lift x{lift and round(lift, 2)} coverage {cov:.1f}%")
        out["lift"] = lift and round(lift, 2)
        out["coverage_pct"] = round(cov, 1)
        return out

    report = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "window_days": WINDOW_D,
              "sample_cards": len(cards), "baskets": len(df)}
    report["all"] = _stats(df, "ALL")
    report["buy"] = _stats(df[df["buy"]], "BUY ")
    report["sell"] = _stats(df[~df["buy"]], "SELL")
    early = df[df["open"] < "2025-01-01"]
    late = df[df["open"] >= "2025-01-01"]
    report["2022_2024"] = _stats(early, "2022-2024")
    report["2025_2026"] = _stats(late, "2025-2026")

    out = os.path.join(args.catalog, "_regime_validation.json")
    json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    _log(f"saved: {out}")


if __name__ == "__main__":
    main()
