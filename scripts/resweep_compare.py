# -*- coding: utf-8 -*-
"""Full fleet re-sweep with the UPDATE 32 guard-cost fix, fast conversion.
Regenerates scratch/fast_results/ and reports before/after flagged counts."""
import concurrent.futures as cf
import json
import os
import sys

import os as _os0
ROOT = _os0.path.dirname(_os0.path.dirname(_os0.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)

from rerun_after_108 import run_one, verdict  # noqa: E402
from year_verify_campaign import _py_liquidation, TINY_BASE_USD, GAP_FLAG_PCT  # noqa: E402

# один ответ на "сколько процессов тут поднимать" - см. fleet_policy.local_slots
try:
    from python_bridge.fleet_policy import local_slots as _local_slots  # noqa: E402
except Exception:  # noqa: BLE001
    def _local_slots(per_worker_gb: float = 3.0) -> int:  # type: ignore[misc]
        return 4

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
FASTDIR = os.path.join(ROOT, "scratch", "fast_results")
PREFIX = os.path.join(ROOT, "scratch", "fast_results_prefix")  # any backup dir


def main():
    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    st = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    mt5 = {k: (v.get("result") or {}) for k, v in st["mt5_results"].items()}
    jobs = man["jobs"]
    df, dt = man["date_from"], man["date_to"]
    extra = ("--conversion-mode", "fast")

    # pre-fix values, from whatever backup dir exists
    pre = {}
    for d in os.listdir(os.path.join(ROOT, "scratch")):
        if d.startswith("fast_results_prefix"):
            for f in os.listdir(os.path.join(ROOT, "scratch", d)):
                if f.endswith(".result.json"):
                    key = f[:-len(".result.json")]
                    try:
                        pay = json.load(open(os.path.join(ROOT, "scratch", d, f), encoding="utf-8"))
                        pre[key] = _py_liquidation(pay)
                    except Exception:
                        pass
            break

    print(f"[resweep] {len(jobs)} jobs, fast conversion, window {df}..{dt}", flush=True)
    post = {}
    done = 0
    with cf.ProcessPoolExecutor(max_workers=_local_slots()) as ex:
        futs = {ex.submit(run_one, j, df, dt, extra): j["key"] for j in jobs}
        for fut in cf.as_completed(futs):
            key, payload, err, el = fut.result()
            done += 1
            if err:
                print(f"[{done}/{len(jobs)}] {key}: FAILED {err[:100]}", flush=True)
                continue
            json.dump(payload, open(os.path.join(FASTDIR, f"{key}.result.json"), "w"))
            liq = _py_liquidation(payload)
            post[key] = liq
            real = (mt5.get(key) or {}).get("profit")
            g, _, mark = verdict(liq, real, (mt5.get(key) or {}).get("trades") or 0)
            print(f"[{done}/{len(jobs)}] {key}: py={liq:+.2f} mt5="
                  f"{'n/a' if real is None else f'{real:+.2f}'} "
                  f"gap={'n/a' if g is None else f'{g:+.1f}%'} {mark} ({el:.0f}s)", flush=True)

    # tally
    def gap(k, v):
        m = (mt5.get(k) or {}).get("profit")
        if m is None or abs(m) < TINY_BASE_USD or v is None:
            return None
        return abs(m - v) / abs(m) * 100

    rows = []
    fl_pre = fl_post = 0
    for j in jobs:
        k = j["key"]
        gp = gap(k, pre.get(k))
        gq = gap(k, post.get(k))
        if gp is not None and gp > GAP_FLAG_PCT:
            fl_pre += 1
        if gq is not None and gq > GAP_FLAG_PCT:
            fl_post += 1
        if gp is not None and gq is not None:
            rows.append((k, (mt5.get(k) or {}).get("profit"), pre.get(k), post.get(k), gp, gq, gq - gp))

    print("\n===== FLEET SUMMARY (fast conversion) =====", flush=True)
    print(f"flagged >{GAP_FLAG_PCT}%:  pre-fix {fl_pre}  ->  POST-fix {fl_post}", flush=True)
    print("\nBiggest MOVERS (|delta gap%| desc):", flush=True)
    rows.sort(key=lambda r: -abs(r[6]))
    print("%-12s %10s %10s %10s %8s %8s %8s" % ("job", "MT5", "pre_py", "post_py", "pre%", "post%", "delta"))
    for k, m, pp, qp, gp, gq, dl in rows[:25]:
        if abs(dl) < 0.05:
            continue
        print("%-12s %10.2f %10.2f %10.2f %8.1f %8.1f %+8.1f" % (k, m, pp, qp, gp, gq, dl))

    json.dump({"pre": pre, "post": post, "flagged_pre": fl_pre, "flagged_post": fl_post,
               "rows": [list(r) for r in rows]},
              open(os.path.join(OUT, "_resweep_guardfix.json"), "w"), indent=1, default=str)
    print("\nsaved run_catalog/YEAR_VERIFY/_resweep_guardfix.json", flush=True)


if __name__ == "__main__":
    main()
