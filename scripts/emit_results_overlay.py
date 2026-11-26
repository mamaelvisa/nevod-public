# -*- coding: utf-8 -*-
"""Emit a _results.<tag>.json overlay (merge_flagged_map input) straight from
the CURRENT campaign state - the dense-data py numbers vs the (verified)
MT5 baselines. Rows: [key, symbol, py, mt5, trades, gap_pct, dollar_per_trade,
ghost, verdict], the exact shape rerun_after_108 emitted.

Usage:
  python scripts/emit_results_overlay.py densedata
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import OUT, _py_liquidation, load_state, manifest  # noqa: E402


def main() -> int:
    tag = sys.argv[1] if len(sys.argv) > 1 else "densedata"
    man = manifest()
    st = load_state()
    rows, skipped = [], []
    for j in man["jobs"]:
        key = j["key"]
        py = st["python_results"].get(key)
        mt = (st["mt5_results"].get(key, {}) or {}).get("result") or {}
        real, trades = mt.get("profit"), mt.get("trades") or 0
        if py is None or real is None:
            skipped.append(key)
            continue
        liq = _py_liquidation(py)
        gap = (real - liq) / abs(real) * 100 if real else float("inf")
        dpt = abs(real - liq) / trades if trades else 0.0
        rows.append([key, j["symbol"], round(liq, 2), real, trades,
                     gap, dpt, 0, ""])
    out = os.path.join(OUT, f"_results.{tag}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"rows": rows, "errors": [], "seconds": 0}, f, indent=1)
    print(f"wrote {out}: {len(rows)} rows ({len(skipped)} without a py+mt5 pair)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
