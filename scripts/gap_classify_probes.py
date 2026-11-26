# -*- coding: utf-8 -*-
"""Gap classification probes (2026-07-26, user: "отловить гэпы и точно
установить, где неизбежный коинфлип, а где неверная логика ядра").

Runs the surgical py-side experiments that separate the two, all concurrent:

1. GBPCAD_s0/s1 with per-set touch_epsilon=True (the cure VALIDATED 2026-07-25
   on the old data) - re-validated on DENSE data; expected ~0.5% gaps. Results
   go to _results.toucheps_dense.json for the map merge.
2. CHFJPY_s5 guard-threshold ladder: guard_close_all_by_drawdown_money in
   {2445, 2449, 2451, 2455} (baseline 2450). If the year flips between the
   ~+2700 (no fire) and ~-1200 (fires) regimes across a few dollars, the set
   is a certified GUARD-CLIFF COIN-FLIP; the ladder also LOCALIZES py's true
   peak drawdown (it lies between the last non-firing and first firing
   threshold), which is the number to compare against MT5's own logged peak.

Everything runs the exact YEAR_VERIFY worker surface (same flags/window) so
numbers are comparable with the campaign rows.
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import OUT, WORKER_FLAGS, _py_liquidation, _window, manifest  # noqa: E402

SCRATCH = os.path.join(ROOT, "scratch", "gap_probes")


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def run_probe(tag: str, key: str, cfg: dict, symbol: str, d_from: str, d_to: str) -> dict:
    os.makedirs(SCRATCH, exist_ok=True)
    cfg_path = os.path.join(SCRATCH, f"{tag}.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, symbol, d_from, d_to, *WORKER_FLAGS]
    t0 = time.time()
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
    if res.returncode != 0:
        return {"tag": tag, "key": key, "error": (res.stderr or "")[-400:]}
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    m = payload.get("metrics") or {}
    return {"tag": tag, "key": key, "symbol": symbol,
            "liq": _py_liquidation(payload), "trades": m.get("trades"),
            "stopped_out": bool((payload.get("stop_out") or {}).get("stopped_out")),
            "seconds": round(time.time() - t0, 1)}


def main() -> int:
    man = manifest()
    d_from, d_to, _ = _window(man)
    df_s, dt_s = d_from.strftime("%Y-%m-%d"), d_to.strftime("%Y-%m-%d")
    jobs = []

    # 1) GBPCAD per-set epsilon-touch (dense-data re-validation of the cure)
    for key in ("GBPCAD_s0", "GBPCAD_s1"):
        j = next(x for x in man["jobs"] if x["key"] == key)
        cfg = dict(j["cfg"])
        cfg["touch_epsilon"] = True
        jobs.append(("eps_" + key, key, cfg, j["symbol"]))

    # 2) CHFJPY_s5 guard-threshold ladder
    j5 = next(x for x in man["jobs"] if x["key"] == "CHFJPY_s5")
    for thr in (2445.0, 2449.0, 2451.0, 2455.0):
        cfg = dict(j5["cfg"])
        cfg["guard_close_all_by_drawdown_money"] = thr
        jobs.append((f"thr{int(thr)}_CHFJPY_s5", "CHFJPY_s5", cfg, j5["symbol"]))

    _log(f"running {len(jobs)} probes concurrently (window {df_s}..{dt_s})")
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futs = [pool.submit(run_probe, tag, key, cfg, sym, df_s, dt_s)
                for tag, key, cfg, sym in jobs]
        results = [f.result() for f in futs]

    for r in sorted(results, key=lambda x: x["tag"]):
        if r.get("error"):
            _log(f"{r['tag']}: ERROR {r['error'][:160]}")
        else:
            _log(f"{r['tag']}: liq={r['liq']:+.2f} trades={r['trades']} "
                 f"stopped_out={r['stopped_out']} ({r['seconds']:.0f}s)")

    with open(os.path.join(SCRATCH, "probe_results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1, ensure_ascii=False)

    # overlay for the map merge: the two GBPCAD eps rows in _results format
    st_rows = []
    st = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    for r in results:
        if not r["tag"].startswith("eps_") or r.get("error"):
            continue
        mt5 = (st["mt5_results"].get(r["key"], {}).get("result") or {}).get("profit")
        if mt5:
            gap = (mt5 - r["liq"]) / abs(mt5) * 100
            dpt = abs(mt5 - r["liq"]) / max(r["trades"] or 1, 1)
            st_rows.append([r["key"], r["symbol"], round(r["liq"], 2), mt5,
                            r["trades"], gap, dpt, 0, "toucheps-dense"])
    with open(os.path.join(OUT, "_results.toucheps_dense.json"), "w", encoding="utf-8") as f:
        json.dump({"rows": st_rows, "errors": [], "seconds": 0}, f, indent=1)
    _log(f"wrote _results.toucheps_dense.json ({len(st_rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
