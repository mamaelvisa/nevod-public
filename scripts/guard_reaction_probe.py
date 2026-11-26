# -*- coding: utf-8 -*-
"""Reactive-protection probe (user directive 2026-07-29: «поподбирать
close all orders by drawdown» + «менять логику сетки — проверь прогонами»).

Two experiment families over the finished EURUSD WF folds' stored top-5
configs, judged on their OOS windows (the honest judge per the multicur
direction):

  A) guard sweep - guard_close_all_by_drawdown_money in {0, 500, 1000,
     1500, 2500, 4000} on the $10k deposit. Fold1 (the dead fold: liq
     -2.4k..-3.2k) measures rescue power; fold3 (the best fold) measures
     the COST of protection on a good regime; fold0 as a second control.
  B) per-side derisk (the "менять логику" candidates from the basket
     asymmetry finding - buy side of the tops is the fragile one):
     b_lot05  = max_lot_base_buy x0.5
     b_step15 = grid_step_base_pips_buy x1.5 (wider buy grid)
     b_mult-  = multi_lots_factor_base_buy -0.15 (gentler martingale)
     applied to fold1's five only.

Output: <out>/guard_reaction.json + a printed verdict table. Local pool
(default 3) - light 6-month OOS legs, safe alongside a running campaign.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

GUARD_GRID = (0, 500, 1000, 1500, 2500, 4000)
FOLDS_A = ("fold0", "fold1", "fold3")


def _log(msg: str) -> None:
    print(f"[guard {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _leg(job):
    tag, run_id, cfg, oos_from, oos_to = job
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    try:
        res = run_one_trial(cfg, "EURUSD", datetime.fromisoformat(oos_from),
                            datetime.fromisoformat(oos_to),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                            account_leverage=500,
                            # ACCOUNT guards live ONLY in the interleaved
                            # driver (guard-drop lesson: the standard path
                            # runs sides independently and never enforces
                            # them) - without this flag the whole guard
                            # sweep is a silent no-op (caught live
                            # 2026-07-29: fold1 guard1000 == guard0 while
                            # riding a -2400 floating).
                            use_interleaved=True)
        m = res.get("metrics", res)
        return {"tag": tag, "run_id": run_id,
                "net": m.get("net_profit"), "liq": m.get("net_profit_liquidation"),
                "recf": m.get("equity_recovery_factor"), "trades": m.get("trades"),
                "error": None}
    except Exception as e:  # noqa: BLE001
        return {"tag": tag, "run_id": run_id, "error": f"{type(e).__name__}: {e}"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default="run_catalog/WF_EURUSD_KOPILKA")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()

    state = json.load(open(os.path.join(args.out_dir, "wf_state.json"), encoding="utf-8"))
    jobs = []
    for key in FOLDS_A:
        f = state["folds"].get(key)
        if not f or f.get("phase") != "done":
            continue
        for t in f.get("is_top", []):
            rid = t["run_id"]
            card = next(iter(glob.glob(os.path.join(f["catalog"], f"*_{rid}.json"))), None)
            if not card:
                continue
            cfg0 = json.load(open(card, encoding="utf-8"))["config"]
            for g in GUARD_GRID:
                cfg = dict(cfg0)
                cfg["guard_close_all_by_drawdown_money"] = float(g)
                jobs.append((f"{key}|guard{g}", rid, cfg, f["oos"][0], f["oos"][1]))
            if key == "fold1":
                for tag, field, mul, add in (
                        ("b_lot05", "max_lot_base_buy", 0.5, 0.0),
                        ("b_step15", "grid_step_base_pips_buy", 1.5, 0.0),
                        ("b_mult-", "multi_lots_factor_base_buy", 1.0, -0.15)):
                    cfg = dict(cfg0)
                    v = cfg.get(field)
                    if v is None:
                        continue
                    nv = v * mul + add
                    cfg[field] = int(round(nv)) if isinstance(v, int) else round(nv, 4)
                    jobs.append((f"{key}|{tag}", rid, cfg, f["oos"][0], f["oos"][1]))
    _log(f"{len(jobs)} legs queued (pool {args.workers})")

    from concurrent.futures import ProcessPoolExecutor
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for r in pool.map(_leg, jobs):
            rows.append(r)
            _log(str(r))

    out = os.path.join(args.out_dir, "guard_reaction.json")
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # verdict table: per tag - mean net, worst liq, n errors
    from collections import defaultdict
    agg = defaultdict(list)
    for r in rows:
        if not r.get("error"):
            agg[r["tag"]].append(r)
    _log("=== VERDICT (tag: mean_net / worst_liq / mean_recf / n) ===")
    for tag in sorted(agg):
        rs = agg[tag]
        mn = sum(x["net"] or 0 for x in rs) / len(rs)
        wl = min((x["liq"] if x["liq"] is not None else 0) for x in rs)
        mr = sum(x["recf"] or 0 for x in rs) / len(rs)
        _log(f"{tag:18} net {mn:8.0f} | worst_liq {wl:8.0f} | recf {mr:5.2f} | n={len(rs)}")
    _log(f"saved: {out}")


if __name__ == "__main__":
    main()
