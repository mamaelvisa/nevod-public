# -*- coding: utf-8 -*-
"""Local re-run of the YEAR_VERIFY python phase WITH the 2026-07-20 fixes
(guards/daily/intraday/pauses carried into cfg + --interleaved so account
guards actually fire), compared against the SAME stored MT5 results. No MT5
re-run (MT5 already honored the guards via the raw-kv overlay), no FARMNODE
(avoids the remote-code-freshness class the memory warns about) - a clean,
self-contained BEFORE/AFTER of the python side only.
"""
import concurrent.futures as cf
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
MANIFEST = os.path.join(OUT, "manifest.json")           # rebuilt (guard cfgs)
STATE = os.path.join(OUT, "state.before_guardfix.json")  # stored MT5 results
AFTER = os.path.join(OUT, "_REPORT.after_guardfix.md")
SCRATCH = os.path.join(ROOT, "scratch", "guardfix_rerun")
os.makedirs(SCRATCH, exist_ok=True)

WORKER_FLAGS = ["--reference-deposit", "10000", "--grace-period-days", "5",
                "--direction", "both", "--check-stop-out",
                "--account-leverage", "500", "--stop-out-level-percent", "50.0",
                "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
                "--delay-min-ms", "0", "--delay-max-ms", "0", "--interleaved"]
TINY_BASE_USD = 150.0
GAP_FLAG_PCT = 3.0
PARALLEL = 4


def _liq(payload):
    return sum(c["profit"] for c in payload.get("cycles", []))


def run_one(job, date_from, date_to):
    key = job["key"]
    cfg_path = os.path.join(SCRATCH, f"{key}.json")
    json.dump({**job["cfg"], "__symbol__": job["symbol"]}, open(cfg_path, "w"))
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, job["symbol"], date_from, date_to, *WORKER_FLAGS]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=7200)
    if r.returncode != 0:
        return key, None, r.stderr[-500:]
    payload = json.loads(r.stdout.strip().splitlines()[-1])
    return key, _liq(payload), None


def main():
    man = json.load(open(MANIFEST, encoding="utf-8"))
    st = json.load(open(STATE, encoding="utf-8"))
    mt5 = {k: v.get("result", {}).get("profit") for k, v in st["mt5_results"].items()}
    df, dt = man["date_from"], man["date_to"]

    results = {}
    with cf.ProcessPoolExecutor(max_workers=PARALLEL) as ex:
        futs = {ex.submit(run_one, j, df, dt): j["key"] for j in man["jobs"]}
        for fut in cf.as_completed(futs):
            key, liq, err = fut.result()
            results[key] = (liq, err)
            print(f"[done] {key}: liq={liq} err={err or ''}", flush=True)

    rows = []
    for j in man["jobs"]:
        key = j["key"]
        liq, err = results.get(key, (None, "missing"))
        real = mt5.get(key)
        if liq is None or real is None:
            rows.append((key, j["symbol"], liq, real, None, err or "no-mt5"))
            continue
        gap = (real - liq) / abs(real) * 100 if real else float("inf")
        tiny = abs(real or 0) < TINY_BASE_USD
        mark = "INVESTIGATE" if (abs(gap) > GAP_FLAG_PCT and not tiny) else ("tiny-base" if tiny else "")
        rows.append((key, j["symbol"], liq, real, gap, mark))

    with open(AFTER, "w", encoding="utf-8") as f:
        f.write("# YEAR_VERIFY report AFTER guard-fix (python re-run, --interleaved)\n\n")
        f.write("py = guards ENFORCED (interleaved, guards/daily/intraday/pauses carried); "
                "MT5 = same stored results.\n\n")
        f.write("| key | symbol | py liq | MT5 profit | gap % | verdict |\n|---|---|---|---|---|---|\n")
        for key, sym, liq, real, gap, mark in rows:
            f.write(f"| {key} | {sym} | {'' if liq is None else f'{liq:+.2f}'} | "
                    f"{'' if real is None else f'{real:+.2f}'} | "
                    f"{'' if gap is None else f'{gap:+.2f}'} | {mark} |\n")
        inv = [r[0] for r in rows if r[5] == "INVESTIGATE"]
        f.write(f"\nINVESTIGATE: {len(inv)} / {len(rows)}\n{inv}\n")
    print(f"AFTER report -> {AFTER}: {len(inv)} INVESTIGATE of {len(rows)}", flush=True)


if __name__ == "__main__":
    main()
