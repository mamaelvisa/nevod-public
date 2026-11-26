# -*- coding: utf-8 -*-
"""A/B for core #108 UPDATE 49 (conv_mark_hourly): re-run the conversion-
sensitive flagged jobs with the HOURLY guard/stop-out mark and compare each
against (a) the dense-data OFF run already in state, (b) the verified MT5
baseline. Concurrent local runs, same YEAR_VERIFY worker surface."""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import OUT, WORKER_FLAGS, _py_liquidation, _window, manifest, load_state  # noqa: E402

KEYS = ["CHFJPY_s5", "CHFJPY_s4", "AUDJPY_s1", "AUDJPY_s2", "CADJPY_s1", "NZDJPY_s0"]
SCRATCH = os.path.join(ROOT, "scratch", "ab_hourly")


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def run_one(key, cfg, symbol, df_s, dt_s):
    os.makedirs(SCRATCH, exist_ok=True)
    p = os.path.join(SCRATCH, f"{key}.json")
    json.dump(cfg, open(p, "w"))
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           p, symbol, df_s, dt_s, *WORKER_FLAGS]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
    if res.returncode != 0:
        return {"key": key, "error": (res.stderr or "")[-300:]}
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    return {"key": key, "liq": _py_liquidation(payload),
            "trades": (payload.get("metrics") or {}).get("trades")}


def main() -> int:
    man = manifest()
    st = load_state()
    d_from, d_to, _ = _window(man)
    df_s, dt_s = d_from.strftime("%Y-%m-%d"), d_to.strftime("%Y-%m-%d")
    jobs = []
    for key in KEYS:
        j = next(x for x in man["jobs"] if x["key"] == key)
        cfg = dict(j["cfg"])
        cfg["conv_mark_hourly"] = True
        jobs.append((key, cfg, j["symbol"]))
    _log(f"A/B conv_mark_hourly ON: {len(jobs)} jobs concurrent")
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        results = [f.result() for f in
                   [pool.submit(run_one, k, c, s, df_s, dt_s) for k, c, s in jobs]]
    print(f"\n{'key':12s} {'py OFF':>12s} {'py HOURLY':>12s} {'MT5':>12s} {'gap OFF':>9s} {'gap HRLY':>9s}")
    for r in results:
        if r.get("error"):
            _log(f"{r['key']}: ERROR {r['error'][:160]}")
            continue
        off = _py_liquidation(st["python_results"][r["key"]])
        mt5 = (st["mt5_results"][r["key"]]["result"] or {}).get("profit")
        g_off = (mt5 - off) / abs(mt5) * 100 if mt5 else float("nan")
        g_on = (mt5 - r["liq"]) / abs(mt5) * 100 if mt5 else float("nan")
        print(f"{r['key']:12s} {off:>12.2f} {r['liq']:>12.2f} {mt5:>12.2f} "
              f"{g_off:>8.2f}% {g_on:>8.2f}%")
    json.dump(results, open(os.path.join(SCRATCH, "ab_results.json"), "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
