# -*- coding: utf-8 -*-
"""Recompute the top-N catalog configs on the CURRENT (fixed) engine across
the local box + the FARMNODE, with CONTINUOUS per-slot dispatch: every local
slot pulls the next pending config the moment it frees up, and the remote
share runs through ONE ssh session driving python_bridge/remote/
batch_runner.py's own 28-slot pool on the FARMNODE itself (per-job ssh
sessions - 28 simultaneous logins - wedged sshd/PAM on the first attempt:
authenticated sessions sat 11+ minutes without ever exec'ing; see
batch_runner's docstring).

The local/remote SPLIT is static (proportional to slot counts) - true
cross-machine work stealing would need a persistent control channel; within
each machine dispatch is fully continuous. Results go to a SIDE FILE
(scripts/_recompute_<catalog>_topN.json), NOT into the catalog - appending
second test_runs rows would double every run in the SQL index that
seismo_report/sensitivity_analysis scan.

Usage:
    python scripts/recompute_top.py run_catalog/EURUSD_v5_fullcosts --top 50
        [--local-workers 14] [--remote-workers 28] [--no-remote]
"""
import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.store import RunCatalog  # noqa: E402

IDENTITY = os.path.join(os.path.expanduser("~"), ".ssh", "remote_ed25519")
SSH_OPTS = ["-i", IDENTITY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
WORKER_FLAGS = [
    "--reference-deposit", "10000", "--grace-period-days", "21",
    "--direction", "both", "--check-stop-out", "--account-leverage", "500",
    "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
    "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
]


def parse_payload_metrics(payload: dict) -> dict:
    m = payload["metrics"]
    return {
        "recf": m.get("equity_recovery_factor"), "profit": m.get("net_profit"),
        "liq": m.get("net_profit_liquidation"), "eq_dd": m.get("equity_max_drawdown"),
        "trades": m.get("trades"),
        "stopped_out": (payload.get("stop_out") or {}).get("outcome", {}).get("stopped_out"),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog_dir")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--local-workers", type=int, default=14)
    ap.add_argument("--remote-workers", type=int, default=28)
    ap.add_argument("--remote-host", default="worker@192.0.2.40")
    ap.add_argument("--remote-repo-path", default="/home/worker/setka")
    ap.add_argument("--remote-python", default="./venv/bin/python")
    ap.add_argument("--no-remote", action="store_true")
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog_dir)
    df = catalog.query(
        "SELECT r.run_id, t.recovery_factor AS recf, t.profit, t.equity_dd "
        "FROM runs r JOIN test_runs t ON t.run_id = r.run_id "
        f"WHERE t.recovery_factor IS NOT NULL ORDER BY t.recovery_factor DESC LIMIT {args.top}"
    )
    old = {row.run_id: {"recf": row.recf, "profit": row.profit, "eq_dd": row.equity_dd}
           for row in df.itertuples()}
    configs = {rid: catalog.get_document(rid)["config"] for rid in old}
    catalog.close()

    rids = list(old)
    if args.no_remote:
        remote_share: list[str] = []
    else:
        n_remote = round(len(rids) * args.remote_workers / (args.remote_workers + args.local_workers))
        remote_share = rids[:n_remote]
    local_share = [r for r in rids if r not in remote_share]

    scratch = os.path.join(ROOT, "scratch", "recompute")
    os.makedirs(scratch, exist_ok=True)
    results: dict[str, dict] = {}
    failures: dict[str, str] = {}
    lock = threading.Lock()
    done_count = [0]
    total = len(rids)
    t0 = time.time()

    def note_done(rid: str, entry: dict | None, err: str | None, where: str, secs: float | None) -> None:
        with lock:
            done_count[0] += 1
            n = done_count[0]
            if entry is not None:
                results[rid] = {**entry, "where": where}
                print(f"  [{n}/{total}] done {rid} ({where}, {secs if secs is not None else '?'}s) "
                      f"recF {old[rid]['recf']:.2f}->{(entry['recf'] or 0):.2f}", flush=True)
            else:
                failures[rid] = err or "?"
                print(f"  [{n}/{total}] FAIL {rid} ({where})", flush=True)

    # ----- local: continuous per-slot threads --------------------------------
    pending: "queue.Queue[str]" = queue.Queue()
    for rid in local_share:
        pending.put(rid)

    def local_slot() -> None:
        while True:
            try:
                rid = pending.get_nowait()
            except queue.Empty:
                return
            cfg_path = os.path.join(scratch, f"{rid}.json")
            with open(cfg_path, "w") as f:
                json.dump(configs[rid], f)
            cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
                   cfg_path, "EURUSD", "2025-01-01", "2025-06-01", *WORKER_FLAGS]
            t = time.time()
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
                if res.returncode != 0:
                    note_done(rid, None, (res.stderr or "")[-500:], "local", None)
                    continue
                payload = json.loads(res.stdout.strip().splitlines()[-1])
                note_done(rid, parse_payload_metrics(payload), None, "local", round(time.time() - t))
            except Exception as e:  # noqa: BLE001
                note_done(rid, None, repr(e), "local", None)

    # ----- remote: one ssh session, batch_runner's own pool ------------------
    def remote_batch() -> None:
        rdir = f"{args.remote_repo_path}/scratch/recompute_batch"
        try:
            batch_dir = os.path.join(scratch, "remote_batch")
            os.makedirs(batch_dir, exist_ok=True)
            for f_old in os.listdir(batch_dir):
                os.remove(os.path.join(batch_dir, f_old))
            for rid in remote_share:
                with open(os.path.join(batch_dir, f"{rid}.json"), "w") as f:
                    json.dump(configs[rid], f)
            subprocess.run(["ssh", *SSH_OPTS, args.remote_host,
                            f"rm -rf {rdir} {rdir}_out && mkdir -p {rdir}"],
                           check=True, capture_output=True, text=True, timeout=120)
            subprocess.run(["scp", *SSH_OPTS, "-q", "-r", batch_dir + "/.",
                            f"{args.remote_host}:{rdir}/"],
                           check=True, capture_output=True, text=True, timeout=300)
            remote_cmd = (
                f"cd {args.remote_repo_path} && {args.remote_python} -m python_bridge.remote.batch_runner "
                f"{rdir} {rdir}_out EURUSD 2025-01-01 2025-06-01 --max-workers {args.remote_workers} "
                f"--python {args.remote_python} -- " + " ".join(WORKER_FLAGS)
                + f" --cache-dir {args.remote_repo_path}/tick_cache"
            )
            proc = subprocess.Popen(["ssh", *SSH_OPTS, args.remote_host, remote_cmd],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                print(f"  {line.rstrip()}", flush=True)
            proc.wait(timeout=60)
            out_dir = os.path.join(scratch, "remote_out")
            os.makedirs(out_dir, exist_ok=True)
            for f_old in os.listdir(out_dir):
                os.remove(os.path.join(out_dir, f_old))
            subprocess.run(["scp", *SSH_OPTS, "-q", "-r",
                            f"{args.remote_host}:{rdir}_out/.", out_dir + "/"],
                           check=True, capture_output=True, text=True, timeout=300)
            for rid in remote_share:
                rp = os.path.join(out_dir, f"{rid}.result.json")
                if not os.path.exists(rp):
                    note_done(rid, None, "no result file", "remote", None)
                    continue
                payload = json.load(open(rp, encoding="utf-8"))
                if "error" in payload:
                    note_done(rid, None, payload["error"][-500:], "remote", None)
                else:
                    note_done(rid, parse_payload_metrics(payload), None, "remote", None)
        except Exception as e:  # noqa: BLE001
            with lock:
                for rid in remote_share:
                    if rid not in results and rid not in failures:
                        failures[rid] = f"remote batch: {e!r}"
            print(f"  REMOTE BATCH FAILED: {e!r}", flush=True)

    print(f"recomputing {total} configs: {len(local_share)} local ({args.local_workers} slots) + "
          f"{len(remote_share)} remote ({args.remote_workers} slots, one ssh session)", flush=True)
    threads = [threading.Thread(target=local_slot, daemon=True) for _ in range(args.local_workers)]
    if remote_share:
        threads.append(threading.Thread(target=remote_batch, daemon=True))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"\nall done in {time.time() - t0:.0f}s ({len(results)} ok, {len(failures)} failed)")

    cat_name = os.path.basename(args.catalog_dir.rstrip("/\\"))
    out_path = os.path.join(ROOT, "scripts", f"_recompute_{cat_name}_top{args.top}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.utcnow().isoformat() + "Z",
                   "engine_note": "post 2026-07-09 fixes: MaxSpread units, same-tick reopen, swap calendar",
                   "old": old, "new": results, "failures": failures}, f, indent=1)
    print(f"saved -> {out_path}\n")

    old_rank = {rid: i + 1 for i, rid in enumerate(old)}
    new_sorted = sorted(results.items(), key=lambda kv: -(kv[1]["recf"] or -99))
    hdr = (f"{'#new':>4} {'#old':>4} {'run_id':<9}{'recF old':>9}{'recF new':>9}"
           f"{'profit old':>11}{'profit new':>11}{'liq new':>10}{'dd old':>9}{'dd new':>9}{'SO':>4}")
    print(hdr)
    print("-" * len(hdr))
    for i, (rid, n) in enumerate(new_sorted, 1):
        o = old[rid]
        so = "!" if n.get("stopped_out") else ""
        print(f"{i:>4} {old_rank[rid]:>4} {rid:<9}{o['recf']:>9.2f}{(n['recf'] or 0):>9.2f}"
              f"{o['profit']:>11.2f}{n['profit']:>11.2f}{(n['liq'] or 0):>10.2f}"
              f"{o['eq_dd']:>9.2f}{n['eq_dd']:>9.2f}{so:>4}")


if __name__ == "__main__":
    main()
