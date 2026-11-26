# -*- coding: utf-8 -*-
"""T10: WHY does the edge half-life come out under 6 months? (user priority
2026-08-05, after T1 measured the decay curve but not its cause.)

T1 measured: annual re-optimization -43$/mo, semiannual -125$/mo, quarterly
+16$/mo (EURUSD, IS 18m). This script attacks the MECHANISM by measuring how
fast the market statistics a grid depends on actually drift, and whether the
drift timeline matches the decay timeline.

Four candidate mechanisms and what each predicts:
  (a) VOLATILITY drift - the grid's capacity (step x knees) is fixed in pips
      while the market's daily range is not. Predicts: ATR%-of-price drifts
      materially within 3-6 months, and folds that fail are the ones whose
      OOS ATR% is far from their IS ATR%.
  (b) REGIME averaging - an 18-month IS blends 2-3 regimes, the 3-month OOS
      lands in exactly one. Predicts: OOS failure correlates with the fold's
      directional drift (net price move over the OOS window), not with
      volatility.
  (c) OVERFIT to noise - the optimizer fits the IS realization. Predicts:
      decay scales with the number of trials, and a SHORTER IS is worse.
  (d) STRUCTURAL change - spread/liquidity shifts. Predicts: median spread
      trends over the years.

This script measures (a), (b) and (d) directly from the tick cache, per
calendar quarter, and joins them to the T1 fold outcomes. (c) needs a
separate run (IS length sweep) - see --emit-is-sweep.

  python -X utf8 scripts/edge_decay_theory.py --symbol EURUSD
  python -X utf8 scripts/edge_decay_theory.py --symbol EURUSD --wf run_catalog/REOPT_CADENCE_EURUSD_O3
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "tick_cache")


def quarterly_stats(symbol: str) -> pd.DataFrame:
    """Per-quarter market statistics a grid actually depends on."""
    # any start year: the FX legs begin 2022, but instruments added later
    # (metals/crypto, T16 2026-08-06) have their own earliest history
    paths = [p for p in glob.glob(os.path.join(CACHE, f"{symbol}_*.parquet"))
             if not p.endswith("_rates.parquet")]
    if not paths:
        sys.exit(f"{symbol}: нет окна в кэше")
    # pick the WIDEST window, not the last alphabetically: WF campaigns leave
    # 18-month IS slices with the same 2022- prefix, and sorted()[-1] happily
    # picked one of those, silently truncating the analysis at 2024Q2
    def span(p: str) -> int:
        b = os.path.basename(p).split("_")
        return (datetime.fromisoformat(b[2]) - datetime.fromisoformat(b[1])).days
    full = max(paths, key=span)
    print(f"(окно: {os.path.basename(full)})")
    df = pd.read_parquet(full, columns=["time", "bid", "ask"])
    df["q"] = df["time"].dt.to_period("Q")
    rows = []
    for q, g in df.groupby("q", sort=True):
        mid = (g["bid"].values + g["ask"].values) / 2.0
        spread = g["ask"].values - g["bid"].values
        # daily range in % of price: the grid's capacity is spent on this
        day = g["time"].dt.floor("D").values
        d_hi = pd.Series(mid).groupby(day).max().values
        d_lo = pd.Series(mid).groupby(day).min().values
        d_mid = pd.Series(mid).groupby(day).mean().values
        rng_pct = float(np.median((d_hi - d_lo) / d_mid * 100.0))
        rows.append({
            "quarter": str(q),
            "price": float(np.median(mid)),
            "range_pct": rng_pct,                       # (a) volatility
            "drift_pct": float((mid[-1] - mid[0]) / mid[0] * 100.0),  # (b)
            # (d) structural: spread in % OF PRICE is the only measure
            # comparable across instruments - "pips" assumes the 4-digit FX
            # scale and silently lies on a 3-digit metal or 2-digit crypto
            # (T16, 2026-08-06). The pip column stays for FX continuity.
            "spread_pct": float(np.median(spread) / np.median(mid) * 100.0),
            "spread_pips": float(np.median(spread) * 1e4),
            "ticks": len(g),
        })
    return pd.DataFrame(rows)


def join_folds(stats: pd.DataFrame, wf_dir: str) -> None:
    """Match T1 fold outcomes to the quarter each OOS window covers."""
    p = os.path.join(wf_dir, "wf_state.json")
    if not os.path.exists(p):
        print(f"(нет {p} - пропускаю сопоставление с фолдами)")
        return
    folds = json.load(open(p, encoding="utf-8"))["folds"]
    print(f"\nСОПОСТАВЛЕНИЕ с фолдами {os.path.basename(wf_dir)}:")
    print(f"{'фолд':6} {'OOS':24} {'net':>9} {'range%':>7} {'drift%':>7} "
          f"{'spread':>7} {'IS range%':>10} {'сдвиг vol':>10}")
    for k in sorted(folds, key=lambda x: int(x.replace("fold", ""))):
        f = folds[k]
        rows = f.get("oos_rows") or []
        top = (f.get("is_top") or [{}])[0].get("run_id")
        r = next((x for x in rows if x.get("run_id") == top), {})
        net = r.get("oos_net_liq")
        o0, o1 = pd.Timestamp(f["oos"][0]), pd.Timestamp(f["oos"][1])
        i0, i1 = pd.Timestamp(f["is"][0]), pd.Timestamp(f["is"][1])
        oos_q = stats[(pd.PeriodIndex(stats["quarter"], freq="Q").start_time >= o0) &
                      (pd.PeriodIndex(stats["quarter"], freq="Q").start_time < o1)]
        is_q = stats[(pd.PeriodIndex(stats["quarter"], freq="Q").start_time >= i0) &
                     (pd.PeriodIndex(stats["quarter"], freq="Q").start_time < i1)]
        if oos_q.empty or is_q.empty:
            continue
        rp, dp = oos_q["range_pct"].mean(), oos_q["drift_pct"].sum()
        sp = oos_q["spread_pips"].mean()
        is_rp = is_q["range_pct"].mean()
        shift = (rp / is_rp - 1.0) * 100.0 if is_rp else float("nan")
        nets = f"{net:9.0f}" if isinstance(net, (int, float)) else f"{'нет':>9}"
        print(f"{k:6} {f['oos'][0]}..{f['oos'][1]} {nets} {rp:7.2f} "
              f"{dp:7.2f} {sp:7.2f} {is_rp:10.2f} {shift:9.1f}%")
    print("\nчитать: если провальные фолды имеют БОЛЬШОЙ |сдвиг vol| - работает "
          "механизм (a) дрейф волатильности; если большой |drift%| при обычной "
          "волатильности - механизм (b) режим; если spread растёт по годам - (d).")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--wf", default=None, help="walk_forward out-dir для сопоставления")
    args = ap.parse_args()

    stats = quarterly_stats(args.symbol)
    print(f"{args.symbol}: поквартальные статистики (то, на что опирается сетка)")
    print(f"{'квартал':9} {'цена':>10} {'дневной ход %':>14} {'дрейф %':>9} "
          f"{'спред % цены':>13} {'спред/ход':>10}")
    for _, r in stats.iterrows():
        # спред/ход = какую долю дневного хода съедает вход-выход. Это и
        # есть барьер частой торговли, одинаково читаемый на FX, металле
        # и крипте (T16)
        cost = r["spread_pct"] / r["range_pct"] * 100.0 if r["range_pct"] else float("nan")
        print(f"{r['quarter']:9} {r['price']:10.3f} {r['range_pct']:14.3f} "
              f"{r['drift_pct']:9.2f} {r['spread_pct']:13.4f} {cost:9.1f}%")

    # how fast do these drift? half-life style summary
    rp = stats["range_pct"].values
    print(f"\nДРЕЙФ ВОЛАТИЛЬНОСТИ: медиана дневного хода {np.median(rp):.3f}%, "
          f"размах {rp.min():.3f}..{rp.max():.3f}% "
          f"({(rp.max() / rp.min() - 1) * 100:.0f}% между кварталами)")
    q_shift = np.abs(np.diff(rp) / rp[:-1]) * 100
    print(f"  типичный сдвиг ЗА КВАРТАЛ: медиана {np.median(q_shift):.1f}%, "
          f"максимум {q_shift.max():.1f}%")
    half = [i for i, v in enumerate(np.cumsum(q_shift)) if v >= 50]
    if half:
        print(f"  накопленный сдвиг 50% достигается за ~{half[0] + 1} кварт. "
              f"- ЭТО и есть масштаб, на котором геометрия перестаёт подходить")
    sp = stats["spread_pct"].values
    rp_ = stats["range_pct"].values
    print(f"СПРЕД: {sp[0]:.4f}% -> {sp[-1]:.4f}% цены "
          f"({(sp[-1] / sp[0] - 1) * 100:+.0f}% за окно)")
    # ГЛАВНОЕ ЧИСЛО ДЛЯ СРАВНЕНИЯ ИНСТРУМЕНТОВ (T16): сколько дневного хода
    # съедает один вход-выход. Сетка живёт с того, что цена ходит ТУДА-СЮДА
    # внутри дня; если барьер сопоставим с ходом, частая торговля мертва
    # независимо от того, как красиво выглядит волатильность.
    cost = sp / rp_ * 100.0
    print(f"БАРЬЕР ЧАСТОЙ ТОРГОВЛИ (спред / дневной ход): медиана "
          f"{np.median(cost):.2f}% хода, размах {cost.min():.2f}..{cost.max():.2f}%")

    if args.wf:
        join_folds(stats, args.wf)


if __name__ == "__main__":
    main()
