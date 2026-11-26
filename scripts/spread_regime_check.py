# -*- coding: utf-8 -*-
"""Triple spread-regime check of campaign finalists (user directive
2026-07-28, HYPOTHESES «спред-режимы под микроскопом»): re-run the top-K
configs of a catalog under three execution worlds and compare.

    real   - spread as recorded in the ticks (flag off) - deployable truth;
    forceA - force_max_spread with the given --ceiling-pips: every tradeable
             fill pays EXACTLY the ceiling (uniform-cost screening world);
    wide   - no force, max_spread gate raised to --wide-pips (enter always,
             pay the honest per-tick spread, spikes included).

Key falsifier (recorded in the hypothesis): if the forceA ranking of the
finalists diverges from the real ranking (Spearman), forceA screening is
illegitimate and campaigns must stay on real spread.

    python -X utf8 scripts/spread_regime_check.py run_catalog/<NAME>
        <date_from> <date_to> [--top 5] [--ceiling-pips 0.4] [--wide-pips 3.0]
        [--workers 3] [--json out.json]

Runs locally on the FAST engine via supervisor_worker.run_one_trial (the
same recipe as campaigns: kopilka, stop-out truncate, swap+commission,
1:500). 15 runs of a 4-year window ≈ 1-2h at --workers 3; run it AFTER the
campaign frees the local pool."""
import argparse
import glob
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _one(job):
    """(run_id, regime, cfg_dict, symbol, date_from_iso, date_to_iso,
    ceiling, wide) -> result row. Own process: engine state isolated."""
    run_id, regime, cfg_dict, symbol, df_iso, dt_iso, ceiling, wide = job
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge.pit_profile import profile_cycles
    cfg = dict(cfg_dict)
    if regime == "forceA":
        cfg["force_max_spread"] = True
        cfg["max_spread"] = ceiling
    elif regime == "wide":
        cfg["force_max_spread"] = False
        cfg["max_spread"] = wide
    else:
        cfg["force_max_spread"] = False
    try:
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(df_iso),
                            datetime.fromisoformat(dt_iso),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                            account_leverage=500)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        pit = None
        # the cycle LIST lives in res["cycles"]; metrics["cycles"] is the closed COUNT (an int), which is
        # truthy and made profile_cycles raise TypeError on every trial (rv-drivers-2 A2, 30.09.2026)
        cycles = res.get("cycles") if isinstance(res, dict) else None
        if cycles:
            pit = profile_cycles(cycles, float(m.get("deposit") or 10000.0)).pit_score
        return {"run_id": run_id, "regime": regime,
                "equity_recf": m.get("equity_recovery_factor"),
                # ОБЕ ВЕЛИЧИНЫ РЯДОМ (T-315, 15.09.2026): net_profit считает только
                # ЗАКРЫТЫЕ корзины (objective.py:14-21). Этим прибором сделан замер
                # 29.07, на который ссылается FINDINGS - и он судил по закрытой
                # величине, то есть его числа надо читать с той же поправкой, что и
                # замеры ворот 15.09. Ликвидационная теперь рядом.
                "net_profit": m.get("net_profit"),
                "net_profit_liquidation": m.get("net_profit_liquidation"),
                "trades": m.get("trades"), "pit_score": pit, "error": None}
    except Exception as e:  # noqa: BLE001 - one leg must not kill the matrix
        return {"run_id": run_id, "regime": regime, "error": f"{type(e).__name__}: {e}"}


def spearman(a, b):
    # AVERAGE ranks (the project's own rank_signal.spearman): ordinal ranks broke ties by list position, so
    # four tied finalists read rho 1.0 or 0.0 depending on the order alone (rv-drivers-2 A3, 30.09.2026)
    from rank_signal import spearman as _spearman
    if len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return float(_spearman(list(a), list(b)))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog")
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--ceiling-pips", type=float, default=0.4)
    ap.add_argument("--wide-pips", type=float, default=3.0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args()

    from python_bridge.catalog.store import RunCatalog
    cat = RunCatalog(args.catalog)
    df = cat.query("SELECT run_id, MAX(recovery_factor) rf FROM test_runs "
                   "WHERE recovery_factor IS NOT NULL GROUP BY run_id "
                   f"ORDER BY rf DESC LIMIT {args.top}")
    jobs = []
    for rid in list(df["run_id"]):
        card = next(iter(glob.glob(os.path.join(args.catalog, f"*_{rid}.json"))), None)
        if not card:
            continue
        doc = json.load(open(card, encoding="utf-8"))
        for regime in ("real", "forceA", "wide"):
            jobs.append((rid, regime, doc["config"], doc.get("symbol", "EURUSD"),
                         args.date_from, args.date_to, args.ceiling_pips, args.wide_pips))
    print(f"[spread-regime] {len(jobs)} прогонов ({args.top} финалистов x 3 режима), "
          f"пул {args.workers}", flush=True)
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for r in pool.map(_one, jobs):
            rows.append(r)
            print("  ", r, flush=True)

    by = {}
    for r in rows:
        if r.get("error") is None:
            by.setdefault(r["regime"], {})[r["run_id"]] = r["equity_recf"]
    rids = sorted(set.intersection(*(set(v) for v in by.values()))) if len(by) == 3 else []
    verdict = {}
    if len(rids) >= 4:
        real = [by["real"][r] for r in rids]
        verdict["spearman_forceA_vs_real"] = spearman([by["forceA"][r] for r in rids], real)
        verdict["spearman_wide_vs_real"] = spearman([by["wide"][r] for r in rids], real)
    print("\n=== вердикт ===")
    print(json.dumps(verdict, ensure_ascii=False, indent=1))
    if args.json_out:
        json.dump({"rows": rows, "verdict": verdict},
                  open(args.json_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("json:", args.json_out)


if __name__ == "__main__":
    main()
