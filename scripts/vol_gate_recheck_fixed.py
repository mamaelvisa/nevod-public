# -*- coding: utf-8 -*-
"""Re-run the 5-symbol vol-gate study's PYTHON side on the FIXED engine
(2026-07-19 whole-second timers / gate order / truncation fixes) and diff
against the cached real MT5 results from the original run
(scripts/vol_gate_study_results.json). No new MT5 dispatches.

  python scripts/vol_gate_recheck_fixed.py
"""
import json
import os
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS_DIR)

import vol_gate_noise_study as study  # noqa: E402

OUT = os.path.join(SCRIPTS_DIR, "vol_gate_recheck_fixed_results.json")


def main():
    prior = {r["symbol"]: r for r in json.load(open(os.path.join(SCRIPTS_DIR, "vol_gate_study_results.json")))}
    results = {}
    for item in study.CANDIDATES:
        sym = item["symbol"]
        prev = prior.get(sym) or {}
        real = prev.get("real") or {}
        real_profit = real.get("profit") or (real.get("mt5_result") or {}).get("profit")
        if real_profit is None:
            print(f"[{sym}] no cached real result - skipping", flush=True)
            continue
        print(f"[{sym}] running fixed python side...", flush=True)
        py = study.run_python_side(item["set_path"], sym)
        py_profit = py["liquidation_profit"]
        gap = real_profit - py_profit
        gap_pct = 100.0 * gap / abs(real_profit) if real_profit else float("nan")
        old_py = (prev.get("python") or {}).get("liquidation_profit")
        old_gap_pct = (100.0 * (real_profit - old_py) / abs(real_profit)
                       if (real_profit and old_py is not None) else None)
        results[sym] = {"py_fixed": py, "real": real,
                        "gap_usd": round(gap, 2), "gap_pct": round(gap_pct, 2),
                        "old_gap_pct": round(old_gap_pct, 2) if old_gap_pct is not None else None}
        print(f"[{sym}] real={real_profit} py_fixed={py_profit:.2f} "
              f"gap={gap_pct:+.2f}% (old {results[sym]['old_gap_pct']}%) "
              f"cycles py={py['closed_cycles']} (old {(prev.get('python') or {}).get('closed_cycles')}, "
              f"real n_cycles={real.get('n_cycles')})", flush=True)
        json.dump(results, open(OUT, "w"), indent=1)
    print("done ->", OUT, flush=True)


if __name__ == "__main__":
    main()
