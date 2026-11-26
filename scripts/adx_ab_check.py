# -*- coding: utf-8 -*-
"""ADX-gate A/B on campaign finalists (user directive 2026-07-28): every
campaign so far ran use_adx_gate=True at the stock 30/25 thresholds - the
gate's contribution was never measured. Re-run the top-K configs of a
catalog with the gate ON and OFF and lay the numbers side by side.

    python -X utf8 scripts/adx_ab_check.py run_catalog/<NAME>
        <date_from> <date_to> [--top 5] [--workers 2] [--json out.json]

Full campaign recipe (kopilka, stop-out truncate, swap+commission, 1:500);
fast engine, local pool. Spearman of OFF-vs-ON rankings rides along - a
low correlation would mean the gate doesn't just shift results, it
reorders which configs look best."""
import argparse
import glob
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
# T-119: общий извлекатель списка корзин, см. его шапку
import run_payload  # noqa: E402


def _one(job):
    run_id, gate, cfg_dict, symbol, df_iso, dt_iso = job
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge.pit_profile import profile_cycles
    cfg = dict(cfg_dict)
    cfg["use_adx_gate"] = gate
    try:
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(df_iso),
                            datetime.fromisoformat(dt_iso),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                            account_leverage=500)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # T-119: список берётся ОДНИМ способом, по типу, а не по порядку
        # ключей - см. scripts/run_payload.py.
        cycles = run_payload.cycle_list(res)
        pit = profile_cycles(cycles, float(m.get("deposit") or 10000.0)).pit_score if cycles else None
        return {"run_id": run_id, "adx_gate": gate,
                "equity_recf": m.get("equity_recovery_factor"),
                # ОБЕ ВЕЛИЧИНЫ РЯДОМ (T-315, 15.09.2026): net_profit считает только
                # ЗАКРЫТЫЕ корзины, и конфиг, спрятавший убыток в незакрытую, выглядит
                # по ней лучше того, кто убыток зафиксировал (objective.py:14-21).
                # Судить ворота ADX надо по ликвидационной; закрытая оставлена, чтобы
                # расхождение было видно, а не спрятано.
                "net_profit": m.get("net_profit"),
                "net_profit_liquidation": m.get("net_profit_liquidation"),
                "trades": m.get("trades"),
                # stop_out - на уровне payload, не в metrics (найдено 14.08:
                # читалось из metrics и потому отвечало False ВСЕГДА)
                "pit_score": pit, "stopped_out": bool(((res.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")),
                "error": None}
    except Exception as e:  # noqa: BLE001
        return {"run_id": run_id, "adx_gate": gate, "error": f"{type(e).__name__}: {e}"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog")
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--workers", type=int, default=2)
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
        for gate in (True, False):
            jobs.append((rid, gate, doc["config"], doc.get("symbol", "EURUSD"),
                         args.date_from, args.date_to))
    print(f"[adx-ab] {len(jobs)} прогонов ({args.top} финалистов x ON/OFF), пул {args.workers}", flush=True)
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for r in pool.map(_one, jobs):
            rows.append(r)
            print("  ", r, flush=True)

    on = {r["run_id"]: r for r in rows if r.get("error") is None and r["adx_gate"]}
    off = {r["run_id"]: r for r in rows if r.get("error") is None and not r["adx_gate"]}
    common = sorted(set(on) & set(off))
    verdict = {}
    if common:
        import numpy as np
        d_recf = [off[r]["equity_recf"] - on[r]["equity_recf"] for r in common
                  if off[r]["equity_recf"] is not None and on[r]["equity_recf"] is not None]
        verdict["median_recf_delta_off_minus_on"] = float(np.median(d_recf)) if d_recf else None
        if len(common) >= 4:
            a = [on[r]["equity_recf"] for r in common]
            b = [off[r]["equity_recf"] for r in common]
            ra = np.argsort(np.argsort(a)).astype(float)
            rb = np.argsort(np.argsort(b)).astype(float)
            verdict["spearman_off_vs_on"] = (float(np.corrcoef(ra, rb)[0, 1])
                                             if ra.std() and rb.std() else None)
    print("\n=== вердикт ===")
    print(json.dumps(verdict, ensure_ascii=False, indent=1))
    if args.json_out:
        json.dump({"rows": rows, "verdict": verdict},
                  open(args.json_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("json:", args.json_out)


if __name__ == "__main__":
    main()
