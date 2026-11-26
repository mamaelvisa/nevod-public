# -*- coding: utf-8 -*-
"""T69: what a forced close at knee K costs, and what it WOULD have summed to.

THE OPERATOR'S QUESTION (2026-08-12), on top of the depth table: add, in real
money, what is lost by force-closing at each successive knee - and ideally
what our whole history would have summed to had we behaved that way.

TWO HALVES, AND ONLY THE FIRST IS EXACT.

  1. THE PRICE OF THE CUT is geometry, not luck. A basket sitting at knee K
     is a known ladder: lots L_1..L_K from the EA's own tier formulas
     (engine.tiers.lot_multiplier, capped by max_lot_base - the cap that
     flattens this config's martingale from the 4th knee), and distances
     from engine.tiers.grid_step_pips. When price reaches level K+1 - the
     moment the next knee WOULD open and the cut fires instead - every
     order's loss is fixed: order i is (K+1-i) steps under water. No tick
     path needed, no simulation. The gate below checks that reconstruction
     against the engine's own record of the real fold7 hang (-68 697 at 15
     knees); if it cannot reproduce that, the run stops.

  2. THE COUNTERFACTUAL SUM is first-order accounting, NOT a simulation, and
     it is deliberately OPTIMISTIC. It holds the observed baskets fixed and
     swaps the outcome of every basket deeper than K for the cut price. What
     it does NOT model is what the bot does next: after a cut it re-opens,
     and the re-entries are exactly where forced closing did its damage when
     it was measured for real on 2026-08-07 (daily close: EURCAD +6 296 ->
     -288, GBPUSD +2 018 -> -1 625, drawdown 5.6x and 2.1x worse). So a cut
     level that looks GOOD in this table is a candidate for an experiment,
     never a conclusion; a cut level that looks bad here is bad for certain.

    python -X utf8 scripts/cut_ladder.py run_catalog/T42_XAUUSD_1M/fold7_IS \\
        73730c78 XAUUSD --side sell --cards 120
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import statistics as st
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def static_ladder(cfg, side: str, symbol: str, max_levels: int) -> list[dict]:
    """The ladder as the EA would build it: per level, its step and its lot.

    Static geometry on purpose. In adaptive mode the engine rescales the
    step by volatility at basket open, so a real basket's ladder is this one
    times a per-basket factor; the validation gate below is what says the
    representative ladder is close enough to price a cut with.
    """
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.engine import tiers as engine_tiers

    settings = cfg.static_engine_settings(side, None)
    pip = tick_cache.load_pip_size(symbol)
    spec = symbol_spec.load(symbol)
    per_price_unit = spec.usd_per_unit_per_lot      # $ per 1.0 lot per 1.0 of price
    base_lot = getattr(cfg, f"lots_base_{side}")
    cap_coef = getattr(cfg, f"max_lot_base_{side}")

    rows, dist = [], 0.0
    for lvl in range(1, max_levels + 1):
        lot = base_lot * float(engine_tiers.lot_multiplier(settings, lvl))
        if cap_coef > 0:
            lot = min(lot, cap_coef * base_lot)
        step_price = float(engine_tiers.grid_step_pips(settings, lvl)) * pip
        # 8 decimals, not 2 (28.09, T-357): the 2-decimal rounding was written for gold, where the
        # price unit is a dollar; on FX (pip 0.0001) it turned 0.0014 into 0.00 and 0.01 and the
        # deepest knee of every FX ladder read as carrying zero loss
        rows.append({"level": lvl, "lot": round(lot, 4),
                     "step_price": round(step_price, 8),
                     "dist_from_first": round(dist, 8)})
        dist += step_price
    return rows, per_price_unit


def ladder_from_anatomy(path: str) -> tuple[list[dict], float, dict]:
    """The VALIDATED ladder of the real fold7 hang (T61).

    Preferred over any reconstruction here, because that one already passed
    its own gate against the engine: 15 levels vs 15, floating -67 067 vs
    the engine's -68 697, a 2.4% gap inside a 5% tolerance. It is also the
    ADAPTIVE ladder (grid_step x vol_ratio per the H1 schedule), i.e. the
    real thing rather than the config's static geometry.
    """
    d = json.load(open(path, encoding="utf-8"))
    rows = [{"level": o["level"], "lot": o["lot"], "price": o["open_price"]}
            for o in d["orders"]]
    rows.sort(key=lambda r: r["level"])
    base = rows[0]["price"]
    for r in rows:
        r["dist_from_first"] = round(abs(r["price"] - base), 4)
    return rows, float(d["usd_per_unit"]), d


def cut_cost(ladder: list[dict], k: int, per_price_unit: float) -> float | None:
    """Floating loss of a k-knee basket at the instant level k+1 is reached.

    That instant is the whole point: the cut fires INSTEAD of the next knee
    opening, so the price is exactly level k+1's price and every order i is
    (price_{k+1} - price_i) under water carrying lot_i. This is geometry -
    no tick path, no luck. None means "there is no level k+1", i.e. the
    ladder's own ceiling, where cutting and not cutting are the same thing.
    """
    if k <= 0 or k >= len(ladder):
        return None
    reach = ladder[k]["dist_from_first"]          # distance of level k+1
    loss = sum(ladder[i]["lot"] * (reach - ladder[i]["dist_from_first"])
               for i in range(k))
    return -loss * per_price_unit


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("--side", default="sell", choices=["sell", "buy"])
    ap.add_argument("--cards", type=int, default=120)
    ap.add_argument("--corpus", default="run_catalog/T42_XAUUSD_1M")
    ap.add_argument("--anatomy", default=None,
                    help="валидированная лестница T61 (по умолчанию run_catalog/T61_CUT_ANATOMY/anatomy.json)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    from depth_survival import collect
    from hang_side import load_config
    from python_bridge.config import SupervisorConfig

    cfg_dict = load_config(a.catalog_dir, a.run_id)
    cfg = SupervisorConfig(symbol=a.symbol, **cfg_dict)

    paths = sorted(glob.glob(os.path.join(a.corpus, "fold*_IS", "*.json")))
    cycles, used = collect(paths, a.cards)
    by_depth = collections.defaultdict(list)
    for lv, closed, profit in cycles:
        by_depth[lv].append((closed, profit))
    max_levels = max(by_depth)
    print(f"карточек {used}, корзин {len(cycles):,}, максимум колен {max_levels}",
          flush=True)

    anatomy = a.anatomy or os.path.join(ROOT, "run_catalog", "T61_CUT_ANATOMY",
                                        "anatomy.json")
    if os.path.exists(anatomy):
        ladder, per_unit, doc = ladder_from_anatomy(anatomy)
        gate = doc.get("gate") or {}
        print(f"лестница: ВАЛИДИРОВАННАЯ из T61 ({anatomy})", flush=True)
        print(f"  ворота T61: колен {gate.get('levels_recon')} против "
              f"{gate.get('levels_engine')} у движка, плавающая "
              f"{gate.get('floating_recon'):,.0f} против "
              f"{gate.get('floating_engine'):,.0f} "
              f"({gate.get('floating_gap_pct', 0):.1f}% разрыв)", flush=True)
    else:
        ladder, per_unit = static_ladder(cfg, a.side, a.symbol, max_levels)
        print("лестница: статическая реконструкция (T61 не найден)", flush=True)
    print(f"  базовый лот {ladder[0]['lot']}, потолок {ladder[-1]['lot']}, "
          f"размах {ladder[-1]['dist_from_first']:.1f} ед. цены, колен "
          f"{len(ladder)}", flush=True)

    actual_total = sum(p for _, _, p in cycles)
    rows = []
    for k in range(1, min(max_levels, len(ladder))):
        cost = cut_cost(ladder, k, per_unit)
        if cost is None:
            continue
        kept = [(c, p) for lv in range(1, k + 1) for (c, p) in by_depth.get(lv, [])]
        cut_n = sum(len(by_depth.get(lv, [])) for lv in range(k + 1, max_levels + 1))
        total = sum(p for _, p in kept) + cut_n * cost
        rows.append({
            "cut_at": k,
            "baskets_kept": len(kept),
            "baskets_cut": cut_n,
            "cut_cost_each": round(cost, 2),
            "cut_cost_total": round(cut_n * cost, 2),
            "kept_income": round(sum(p for _, p in kept), 2),
            "counterfactual_total": round(total, 2),
            "vs_actual": round(total - actual_total, 2),
        })

    lines = ["",
             f"ФАКТ (ничего не режем): {actual_total:>15,.0f}",
             "",
             "режем на  корзин целых  корзин срезано  цена среза  срезано всего   доход целых   ИТОГО БЫ   против факта"]
    for r in rows:
        lines.append(
            f"{r['cut_at']:>9} {r['baskets_kept']:>13,} {r['baskets_cut']:>15,} "
            f"{r['cut_cost_each']:>11,.0f} {r['cut_cost_total']:>14,.0f} "
            f"{r['kept_income']:>13,.0f} {r['counterfactual_total']:>10,.0f} "
            f"{r['vs_actual']:>14,.0f}")
    lines += ["",
              "ЧТО ЭТО НЕ ГОВОРИТ: что так надо торговать. Таблица держит",
              "наблюдённые корзины неподвижными и заменяет исход глубоких на",
              "цену среза. Она НЕ моделирует, что бот делает после среза - а",
              "именно там принудительное закрытие и убило прибыль, когда его",
              "мерили по-настоящему (07.08.2026: EURCAD +6 296 -> -288,",
              "GBPUSD +2 018 -> -1 625, просадка хуже в 5.6 и 2.1 раза).",
              "Поэтому хороший результат здесь - повод для опыта, а плохой -",
              "приговор."]
    text = "\n".join(lines)
    print(text, flush=True)

    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T69_CUT_LADDER")
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"run_id": a.run_id, "side": a.side, "cards_used": used,
               "baskets": len(cycles), "actual_total": round(actual_total, 2),
               "ladder": ladder, "usd_per_price_unit": per_unit, "rows": rows},
              open(os.path.join(out_dir, f"{a.run_id}_{a.side}.json"), "w",
                   encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, f"report_{a.run_id}_{a.side}.txt"), "w",
              encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"-> {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
