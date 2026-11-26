# -*- coding: utf-8 -*-
"""Which SIDE is the hanging basket? (gold, T42, 2026-08-11)

The walk-forward's OOS legs record one number per run - net_profit vs
net_profit_liquidation - so a fold that ends with a huge unclosed basket
tells us the SIZE of the hang and nothing about its direction. The
question matters: if gold's hangs are all sell-side, then a rising market
is the whole story and a buy-only grid is a different animal, not a
tweak. Task #36 already gave the engine a `direction` knob; the two gold
single-direction catalogs (XAUUSD_KOPILKA_B/S) are EMPTY - every trial
was pruned by the mult_stop > max_open_orders rule that was only fixed on
2026-08-07 - so the question has never actually been measured.

This re-runs one saved config over one window and reports, per side:
closed cycles and their realized profit, cycles still OPEN at the cut,
and the floating curve's worst point. Same recipe as the walk-forward's
own OOS leg (kopilka, swap+commission, delay 0/0, 1:500, stop-out check
+ truncate), so the numbers are comparable to the fold's.

    python -X utf8 scripts/hang_side.py run_catalog/T42_XAUUSD_1M/fold7_IS \
        73730c78 XAUUSD 2025-09-01 2025-12-01 --deposit 1000000
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def load_config(catalog_dir: str, run_id: str) -> dict:
    for p in glob.glob(os.path.join(catalog_dir, "*.json")):
        if run_id in os.path.basename(p):
            return json.load(open(p, encoding="utf-8"))["config"]
    for p in glob.glob(os.path.join(catalog_dir, "*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:                               # noqa: BLE001
            continue
        if d.get("run_id") == run_id:
            return d["config"]
    raise SystemExit(f"конфиг {run_id} не найден в {catalog_dir}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--out", default=None)
    # РЕЗУЛЬТАТ СТОРОНЫ БЕЗ ЕЁ ЦЕНЫ - ПОЛОВИНА ОТВЕТА (вопрос оператора,
    # 2026-08-11). Покупающая сторона fold7 дала +634 на депозите $1M; это
    # число ничего не значит, пока не известна плавающая просадка, которую
    # она для этого держала. Считаем ту же пару, что и везде: худшая
    # плавающая + пик маржи -> капитальный пол по so50, и доход в процентах
    # ОТ ЭТОГО ПОЛА, а не от депозита прогона.
    # ЧУЖОЙ КЭШ (Т53): инвертированная лента лежит НЕ в общем tick_cache, а
    # в своём каталоге - иначе синтетика смешается с настоящей историей, и
    # однажды кто-то посчитает по ней «реальный» результат.
    ap.add_argument("--cache-dir", default=None,
                    help="каталог кэша (для синтетических лент Т53)")
    ap.add_argument("--direction", choices=["both", "buy", "sell"],
                    default="both",
                    help="считать обе стороны или изолировать одну (сторона "
                         "в двустороннем прогоне делит маржу с соседкой, "
                         "поэтому её собственный пол честнее мерить отдельно)")
    a = ap.parse_args()

    cfg = load_config(a.catalog_dir, a.run_id)
    from python_bridge.loadtest.supervisor_worker import run_one_trial

    print(f"пересчёт {a.run_id} на {a.symbol} {a.date_from}..{a.date_to} "
          f"депозит {a.deposit:,.0f} направление {a.direction}", flush=True)
    res = run_one_trial(cfg, a.symbol,
                        datetime.fromisoformat(a.date_from),
                        datetime.fromisoformat(a.date_to),
                        direction=a.direction,
                        cache_dir=a.cache_dir,
                        require_cache=bool(a.cache_dir),
                        check_stop_out=True, truncate_at_stop_out=True,
                        use_ledger_sweep=True, enable_swap=True,
                        enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                        account_leverage=500, reference_deposit=a.deposit)
    m = res.get("metrics", res) if isinstance(res, dict) else {}
    cycles = m.get("cycles") or (res.get("cycles") if isinstance(res, dict) else []) or []

    per = {}
    for c in cycles:
        d = c.get("direction")
        side = "buy" if d in (1, "1", "buy", "B") else \
               "sell" if d in (-1, "-1", "sell", "S") else str(d)
        s = per.setdefault(side, {"closed": 0, "open": 0, "realized": 0.0,
                                  "floating": 0.0, "levels_max": 0})
        if c.get("closed"):
            s["closed"] += 1
            s["realized"] += float(c.get("profit") or 0.0)
        else:
            s["open"] += 1
            s["floating"] += float(c.get("profit") or c.get("floating") or 0.0)
        s["levels_max"] = max(s["levels_max"], int(c.get("levels") or 0))

    print(f"\nИТОГ: net {m.get('net_profit')} | net_liq "
          f"{m.get('net_profit_liquidation')} | сделок {m.get('trades')}")
    print(f"\n{'сторона':8} {'закрыто':>8} {'реализовано':>14} {'ОТКРЫТО':>8} "
          f"{'плавающая':>14} {'макс колен':>11}")
    for side in sorted(per):
        s = per[side]
        print(f"{side:8} {s['closed']:>8} {s['realized']:>14,.2f} "
              f"{s['open']:>8} {s['floating']:>14,.2f} {s['levels_max']:>11}")

    hc = m.get("hourly_curves") or (res.get("hourly_curves") or {}
                                    if isinstance(res, dict) else {})
    floors = {}
    if hc:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        try:
            from capital_floor import floor_estimate
        except Exception:                               # noqa: BLE001
            floor_estimate = None
        print(f"\n{'сторона':8} {'худшая плавающая':>18} {'пик маржи':>12} "
              f"{'пол (so50)':>12} {'доход/пол':>11} {'%/квартал':>10}")
        for name, key in (("buy", "long"), ("sell", "short")):
            cur = hc.get(key) or {}
            fm = [x for x in (cur.get("floating_min") or []) if x is not None]
            mg = [x for x in (cur.get("margin_close") or []) if x is not None]
            if not fm:
                continue
            worst, peak = min(fm), (max(mg) if mg else 0.0)
            got = per.get(name, {})
            earned = got.get("realized", 0.0) + got.get("floating", 0.0)
            floor = None
            if floor_estimate is not None:
                # T-024: one window is one observation, and this tool only
                # ever sees one. Said out loud below the table.
                est = floor_estimate(fm, margin_const=peak, n_obs=1,
                                     obs_kind="окну",
                                     coverage=[a.date_from, a.date_to])
                floor = est.floor
            ratio = (earned / floor) if floor else float("nan")
            floors[name] = {"worst_floating": worst, "margin_peak": peak,
                            "floor_so50": floor, "earned": earned,
                            "return_on_floor": ratio}
            print(f"{name:8} {worst:>18,.2f} {peak:>12,.2f} "
                  f"{(floor or 0):>12,.0f} {ratio:>10.3f} {100*ratio:>9.2f}%")
        print("\nпол = (|худшая плавающая| + 0.5 x пик маржи) x 1.25 (so50, "
              "проектное умолчание 11.08); доход = реализованное + плавающее "
              "на срезе")
        print(f"ВЫБОРКА (Т-024): по 1 окну, охват {a.date_from}..{a.date_to} "
              f"- это ОДНО наблюдение, не оценка хвоста; пол символа берётся "
              f"из floor_ab по всем кварталам, не отсюда")

    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"run_id": a.run_id, "symbol": a.symbol,
                       "window": [a.date_from, a.date_to],
                       "deposit": a.deposit, "direction": a.direction,
                       "floors": floors,
                       "net_profit": m.get("net_profit"),
                       "net_profit_liquidation": m.get("net_profit_liquidation"),
                       "trades": m.get("trades"), "per_side": per},
                      f, ensure_ascii=False, indent=1)
        print(f"\nсохранено -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
