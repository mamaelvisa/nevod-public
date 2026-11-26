# -*- coding: utf-8 -*-
"""The FARMNODE half of the post-#108 re-run: the SAME 97 YEAR_VERIFY jobs, run
through the real remote worker bot (python_bridge.remote.batch_runner), so the
box's 120 cores do the bulk and the two independent runs cross-check each
other.

Two things this buys beyond speed:
- a CROSS-PLATFORM DETERMINISM CHECK. The local run and this one execute the
  same engine on the same stored ticks; any key where they disagree is a
  nondeterminism or a deployment difference, not a market fact. That is worth
  having on record before trusting either number.
- it exercises batch_runner itself on a real year-long workload.

CODE FRESHNESS IS CHECKED, NOT ASSUMED. FARMNODE's python_bridge is shipped by
scp/tar, NOT git, so it can silently lag the working tree - the project memory
records this as a real trap ("check freshness before trusting a behavioral
gap"). This script refuses to run unless every engine file's md5 matches
local, and can ship them itself with --sync.

Usage:
    python scripts/rerun_after_108_farmnode.py --sync
    python scripts/rerun_after_108_farmnode.py --sync --workers 24
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.dispatch import SSH_OPTS, RemoteSpec  # noqa: E402
from rerun_after_108 import verdict  # noqa: E402
from year_verify_campaign import (  # noqa: E402
    GAP_FLAG_PCT, WORKER_FLAGS, _post_liquidation_cycles, _py_liquidation,
)

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
MANIFEST = os.path.join(OUT, "manifest.json")
STATE = os.path.join(OUT, "state.json")
REPORT = os.path.join(OUT, "_REPORT.after_108.farmnode.md")
RESULTS = os.path.join(OUT, "_results.after_108.farmnode.json")
SCRATCH = os.path.join(ROOT, "scratch", "rerun_108_farmnode")
RDIR = "/home/worker/setka/_rerun108"

SPEC = RemoteSpec(max_workers=24, job_timeout_sec=10800, mem_per_worker_mb=2200.0)

# every file whose content can change a number; md5-compared before any run
CRITICAL = ["python_bridge/config.py", "python_bridge/set_converter.py",
            "python_bridge/report.py", "python_bridge/engine/tick_core.py",
            "python_bridge/engine/tick_core_fast.py",
            "python_bridge/engine/tick_core_fast_interleaved.py",
            "python_bridge/engine/stop_out.py", "python_bridge/engine/hedged_margin.py",
            "python_bridge/engine/tiers.py", "python_bridge/engine/take_profit.py",
            "python_bridge/loadtest/supervisor_worker.py"]


def ssh(cmd, timeout=600, check=True):
    return subprocess.run(["ssh", *SSH_OPTS, SPEC.host, cmd], check=check,
                          capture_output=True, text=True, timeout=timeout)


def ship_code():
    print("[sync] shipping python_bridge (tar over ssh; rsync is absent locally)")
    tar = subprocess.Popen(
        ["tar", "czf", "-", "--exclude=__pycache__", "--exclude=*.pyc", "python_bridge"],
        cwd=ROOT, stdout=subprocess.PIPE)
    p = subprocess.run(["ssh", *SSH_OPTS, SPEC.host, f"cd {SPEC.repo_path} && tar xzf -"],
                       stdin=tar.stdout, capture_output=True, text=True, timeout=900)
    tar.wait()
    if p.returncode != 0:
        sys.exit(f"[sync] FAILED: {p.stderr[-500:]}")


def verify_freshness():
    want = {}
    for rel in CRITICAL:
        with open(os.path.join(ROOT, rel), "rb") as fh:
            want[rel] = hashlib.md5(fh.read()).hexdigest()
    got = ssh(f"cd {SPEC.repo_path} && md5sum " + " ".join(CRITICAL)).stdout
    have = {}
    for line in got.splitlines():
        h, _, name = line.partition(" ")
        have[name.strip()] = h.strip()
    bad = [r for r in CRITICAL if have.get(r) != want[r]]
    if bad:
        sys.exit("[freshness] REMOTE CODE DIFFERS from local - refusing to run "
                 f"(would produce a deployment gap disguised as an engine gap):\n  "
                 + "\n  ".join(bad))
    print(f"[freshness] OK - all {len(CRITICAL)} engine files match local md5")


def run_symbol(sym, jobs, date_from, date_to, workers):
    """One batch_runner invocation per symbol (its CLI is per-symbol)."""
    local_dir = os.path.join(SCRATCH, sym)
    os.makedirs(local_dir, exist_ok=True)
    for j in jobs:
        with open(os.path.join(local_dir, f"{j['key']}.json"), "w") as fh:
            json.dump({**j["cfg"], "__symbol__": j["symbol"]}, fh)
    rin, rout = f"{RDIR}/{sym}/in", f"{RDIR}/{sym}/out"
    ssh(f"rm -rf {RDIR}/{sym} && mkdir -p {rin} {rout}")
    subprocess.run(["scp", *SSH_OPTS, "-q",
                    *[os.path.join(local_dir, f"{j['key']}.json") for j in jobs],
                    f"{SPEC.host}:{rin}/"], check=True, timeout=600)
    cmd = (f"cd {SPEC.repo_path} && {SPEC.python} -m python_bridge.remote.batch_runner "
           f"{rin} {rout} {sym} {date_from} {date_to} --max-workers {workers} "
           f"--job-timeout {SPEC.job_timeout_sec} "
           f"--mem-per-worker-mb {SPEC.mem_per_worker_mb:.0f} "
           f"--python {SPEC.python} -- " + " ".join(WORKER_FLAGS)
           + f" --cache-dir {SPEC.cache()}")
    t0 = time.time()
    p = ssh(cmd, timeout=SPEC.job_timeout_sec + 1200, check=False)
    el = time.time() - t0
    if p.returncode != 0:
        return sym, {}, f"batch_runner rc={p.returncode}: {(p.stderr or '')[-300:]}", el
    os.makedirs(os.path.join(local_dir, "out"), exist_ok=True)
    subprocess.run(["scp", *SSH_OPTS, "-q", "-r", f"{SPEC.host}:{rout}/.",
                    os.path.join(local_dir, "out")], check=False, timeout=900)
    payloads = {}
    odir = os.path.join(local_dir, "out")
    for name in os.listdir(odir) if os.path.isdir(odir) else []:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(odir, name), encoding="utf-8") as fh:
                payloads[name[:-5].replace(".result", "")] = json.load(fh)
        except (ValueError, OSError):
            pass
    return sym, payloads, None, el


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sync", action="store_true", help="ship python_bridge before running")
    ap.add_argument("--workers", type=int, default=12,
                    help="TOTAL concurrent jobs across all symbol batches. The ceiling is "
                         "RAM, not cores: 3.1GB measured per year-long job against FARMNODE's "
                         "40GB available -> ~12. Raising this past the ceiling swaps.")
    ap.add_argument("--symbol-workers", type=int, default=6,
                    help="how many per-symbol batch_runner instances run at once; --workers "
                         "is divided among them. More instances keep the slots busy when a "
                         "symbol's own 1-6 jobs run out (the tail stall this fixes)")
    ap.add_argument("--mem-ceiling", type=int, default=12,
                    help="documented RAM ceiling, printed for the record")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()

    os.makedirs(SCRATCH, exist_ok=True)
    if args.sync:
        ship_code()
    verify_freshness()

    man = json.load(open(MANIFEST, encoding="utf-8"))
    st = json.load(open(STATE, encoding="utf-8"))
    mt5 = {k: v.get("result") for k, v in st["mt5_results"].items()}
    jobs = man["jobs"]
    if args.only:
        want = set(args.only.split(","))
        jobs = [j for j in jobs if j["key"] in want]
    by_sym = {}
    for j in jobs:
        by_sym.setdefault(j["symbol"], []).append(j)
    df, dt = man["date_from"], man["date_to"]
    print(f"[farmnode] {len(jobs)} jobs over {len(by_sym)} symbols, {args.workers} workers")

    payloads, errors = {}, {}
    # SCHEDULING (fixed 2026-07-22 after a real 2x waste). batch_runner's CLI
    # is per-symbol, so each invocation can only parallelise the jobs of ONE
    # symbol - and these symbols hold 1..6 jobs each. Running 2 symbols at a
    # time therefore peaked at ~12 concurrent jobs but collapsed to 2-3
    # whenever a batch drained, and to 2 for the whole tail: 5.9h wall where
    # the work needed ~2.9h.
    #
    # The binding constraint is NOT the 120 cores - it is RAM. A year-long
    # job's remote_worker measured 3.1GB RSS against 40GB available, i.e.
    # ~12 concurrent jobs, full stop. So the fix is not "more workers", it is
    # keeping those ~12 slots BUSY across symbol boundaries: run many symbol
    # batches concurrently with a small per-batch worker count whose product
    # stays under the memory ceiling.
    per_batch = max(1, args.workers // max(1, args.symbol_workers))
    print(f"[farmnode] {args.symbol_workers} symbol batches in flight x {per_batch} "
          f"workers = {args.symbol_workers * per_batch} concurrent jobs "
          f"(RAM ceiling ~{args.mem_ceiling} at 3.1GB/job)")
    with cf.ThreadPoolExecutor(max_workers=args.symbol_workers) as ex:
        futs = {ex.submit(run_symbol, s, js, df, dt, per_batch): s
                for s, js in by_sym.items()}
        for n, fut in enumerate(cf.as_completed(futs), 1):
            sym, got, err, el = fut.result()
            if err:
                errors[sym] = err
                print(f"[{n}/{len(by_sym)}] {sym}: FAILED {err[:150]}", flush=True)
                continue
            payloads.update(got)
            print(f"[{n}/{len(by_sym)}] {sym}: {len(got)} results ({el:.0f}s)", flush=True)

    rows, flags = [], []
    for j in jobs:
        key, sym = j["key"], j["symbol"]
        if key not in payloads:
            rows.append((key, sym, None, None, None, None, None, 0, "MISSING"))
            continue
        liq = _py_liquidation(payloads[key])
        m = mt5.get(key) or {}
        real, trades = m.get("profit"), m.get("trades") or 0
        gap, per_trade, mark = verdict(liq, real, trades)
        if mark.startswith("INVESTIGATE") or mark == "watch-pt":
            flags.append(key)
        rows.append((key, sym, liq, real, trades, gap, per_trade,
                     _post_liquidation_cycles(payloads[key]), mark))
    rows.sort(key=lambda r: (abs(r[5]) if r[5] is not None else -1), reverse=True)

    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump({"rows": [list(r) for r in rows], "errors": errors}, fh, indent=1, default=str)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(f"# YEAR_VERIFY re-run AFTER #108 - FARMNODE ({datetime.now():%Y-%m-%d %H:%M})\n\n")
        f.write("Run through python_bridge.remote.batch_runner on FARMNODE (120 cores).\n")
        f.write("Engine files md5-verified identical to the local working tree before running.\n\n")
        f.write("| key | symbol | py liquidation | MT5 profit | trades | gap % | $/trade | ghost | verdict |\n")
        f.write("|---|---|---|---|---|---|---|---|---|\n")
        for key, sym, liq, real, trades, gap, pt, ghost, mark in rows:
            f.write(f"| {key} | {sym} | {'' if liq is None else f'{liq:+.2f}'} | "
                    f"{'' if real is None else f'{real:+.2f}'} | {trades or ''} | "
                    f"{'' if gap is None else f'{gap:+.2f}'} | "
                    f"{'' if pt is None else f'{pt:.3f}'} | {ghost or ''} | {mark} |\n")
        ok = [r for r in rows if r[5] is not None and r[8] not in ("MISSING", "no-mt5")]
        within = [r for r in ok if abs(r[5]) <= GAP_FLAG_PCT]
        f.write(f"\n- compared: {len(ok)}; within +/-{GAP_FLAG_PCT}%: {len(within)}\n")
        f.write(f"- flagged: {len(flags)} -> {flags}\n")
        if errors:
            f.write(f"- symbol batches FAILED: {errors}\n")
    print(f"[farmnode] report -> {REPORT}")


if __name__ == "__main__":
    main()
