# -*- coding: utf-8 -*-
"""Assemble a YEAR_VERIFY baseline from FARMNODE batch_runner output dirs and
write it in the _results.<tag>.json shape sweep_summary.py reads.

The night's post-filter-source-fix rebaseline was computed on FARMNODE (local
run stopped once 38/38 overlap proved bit-identical). Its results live as
per-job <key>.result.json under one or more out dirs; this stitches them into
one baseline so the summary + before/after diff can be produced locally.
"""
import glob, json, os, sys
sys.path.insert(0, "."); sys.path.insert(0, "scripts")
from year_verify_campaign import _py_liquidation, _post_liquidation_cycles

OUT = "run_catalog/YEAR_VERIFY"
man = json.load(open(f"{OUT}/manifest.json", encoding="utf-8"))
st = json.load(open(f"{OUT}/state.json", encoding="utf-8"))
mt5 = {k: v.get("result") for k, v in st["mt5_results"].items()}

payloads = {}
for d in sys.argv[1:]:
    for p in glob.glob(os.path.join(d, "*.result.json")):
        key = os.path.basename(p)[:-len(".result.json")]
        try:
            j = json.load(open(p, encoding="utf-8"))
        except ValueError:
            continue
        if "error" not in j and (j.get("metrics") or {}).get("net_profit_liquidation") is not None:
            payloads[key] = j

rows = []
for j in man["jobs"]:
    key, sym = j["key"], j["symbol"]
    if key not in payloads:
        rows.append([key, sym, None, None, None, None, None, 0, "MISSING"]); continue
    liq = _py_liquidation(payloads[key])
    m = mt5.get(key) or {}
    real, trades = m.get("profit"), m.get("trades") or 0
    gap = (real - liq) / abs(real) * 100 if real else None
    pt = abs(real - liq) / trades if (real is not None and trades) else None
    ghost = _post_liquidation_cycles(payloads[key])
    rows.append([key, sym, liq, real, trades, gap, pt, ghost, ""])

tag = "after_ratesbars"
json.dump({"rows": rows, "errors": {}, "seconds": 0},
          open(f"{OUT}/_results.{tag}.json", "w", encoding="utf-8"))
print(f"baseline '{tag}' written: {sum(1 for r in rows if r[2] is not None)} jobs with results, "
      f"{sum(1 for r in rows if r[2] is None)} missing")
