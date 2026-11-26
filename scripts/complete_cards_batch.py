# -*- coding: utf-8 -*-
"""Brings MANY cards to M1's draft standard format in one call, with real
parallelism across this machine and an optional remote worker - the
"привести все отображаемые карточки к эталону" GUI button's backend.

Unlike scripts/complete_card.py (one card, one process, sequential -
fine for the GUI's single-row "⭐" button), this reuses the SAME
infrastructure campaigns already use for cross-machine parallel dispatch,
instead of one ssh login per card (python_bridge/loadtest/scheduler.py's
AdaptiveScheduler for local concurrency + python_bridge/remote/
batch_runner.py's single-ssh-session pool for the remote side - see that
module's docstring for why per-job logins are avoided: 28 simultaneous ssh
sessions wedged sshd/PAM on 2026-07-09).

Grouping: every card's missing passes come from standard_format.
missing_passes() - at most 3 possible (deposit, ledger_sweep) pairs
("infinite_balance"/"no_piggy_bank"/"piggy_bank"), IDENTICAL in value
across every card that needs them. Jobs are grouped by
(deposit, ledger_sweep, date_from, date_to) so remote batches share one
batch_runner invocation's symbol/date/flag arguments (that command's
positional args apply to the whole batch, not per-job).

--remote-host is a plain "user@host" string, like campaigns' own
--remote-host flag - NOT a hardcoded worker registry. Omit it to run
everything local-only; the caller decides which host (if any) is
reachable right now.

Usage:
    python scripts/complete_cards_batch.py --run-ids-file ids.json
        --catalog run_catalog/EURUSD_v5_fullcosts --symbol EURUSD
        [--remote-host worker@192.0.2.40] [--local-max-workers N]
        [--remote-max-workers N]

ids.json: {"run_ids": ["a1b2c3d4", ...]}
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import datetime

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS_DIR)

from python_bridge.catalog.standard_format import missing_passes, standard_flags  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.loadtest.scheduler import AdaptiveScheduler, Job  # noqa: E402
from python_bridge.remote.ssh_jobs import _DEFAULT_IDENTITY_FILE, _ssh_base_args  # noqa: E402
from run_fixed_pass import _existing_period  # noqa: E402

# Real bug found 2026-07-13, live, on the actual 2022-06-today batch: the
# supervisor_worker.py-calibrated 440 MB/million-ticks figure (loadtest/
# scheduler.py's own docstring - "~2x the worker.py-calibrated estimate")
# was measured on campaign-sized windows (1-24 months). At THIS window's
# scale (44.4M ticks, ~49 months) it badly OVER-estimates: real peak
# working set measured live was ~5.5GB, not the ~19.6GB the 440 figure
# predicts (90 + 440*44.4) - AdaptiveScheduler's memory-aware admission
# then (correctly, given the bad input) throttled this machine down to
# ONE concurrent local job instead of the ~6-7 the real footprint allows,
# turning what should have been a fast run into a many-hour one. Doesn't
# scale linearly with tick count the way the campaign-trial calibration
# assumed - recalibrated empirically for THIS use case (local, not
# remote/FARMNODE - see KNOWN_WORKERS discussion for why sizing that
# separately still matters).
_MEM_BASE_MB = 90.0
_MEM_PER_MILLION_TICKS_MB = 150.0


def _todo_by_card(catalog: RunCatalog, run_ids: list[str]) -> dict:
    """run_id -> list of missing pass_spec dicts (standard_format's
    missing_passes shape), skipping cards already complete."""
    flags_df = standard_flags(catalog)
    flags_by_id = {row["run_id"]: row for row in flags_df.to_dict("records")}
    out = {}
    for run_id in run_ids:
        todo = missing_passes(flags_by_id.get(run_id, {}))
        if todo:
            out[run_id] = todo
    return out


def _group_key(pass_spec: dict, period: tuple[str, str]) -> tuple:
    return (pass_spec["deposit"], pass_spec["ledger_sweep"], period[0], period[1])


def _run_local_group(catalog_dir: str, symbol: str, run_ids: list[str], deposit: float,
                      ledger_sweep: bool, date_from: str, date_to: str, grace_period_days: int,
                      max_workers: int | None, log) -> dict:
    """One AdaptiveScheduler.run() call for every card in this (deposit,
    ledger_sweep) group that's slated to run locally. Each job is its own
    scripts/run_fixed_pass.py subprocess (writes straight to the catalog
    itself, same as complete_card.py's sequential path - concurrent
    SQLite writers to one file are fine at this scale, see store.py's own
    threading.Lock precedent for the single-process case; here it's
    cross-process, relying on SQLite's own file locking + short writes).
    date_from/date_to/grace_period_days are passed EXPLICITLY to every job
    (2026-07-13 fix) - without this each subprocess would independently
    re-derive its own period via run_fixed_pass.py's _existing_period()
    fallback, which happened to agree with the group's period so far only
    because every card in this catalog shared one history window; an
    explicit --date-from/--date-to override (see complete_cards_batch's
    own date_override param) would otherwise be silently ignored per job.
    Returns {run_id: True/False} success map."""
    dt_from = datetime.strptime(date_from, "%Y-%m-%d")
    dt_to = datetime.strptime(date_to, "%Y-%m-%d")
    jobs = [
        Job(job_id=run_id,
            command=[sys.executable, "-X", "utf8", os.path.join(SCRIPTS_DIR, "run_fixed_pass.py"),
                     run_id, "--catalog", catalog_dir, "--symbol", symbol,
                     "--deposit", str(deposit), "--date-from", date_from, "--date-to", date_to,
                     "--grace-period-days", str(grace_period_days)]
                    + (["--ledger-sweep"] if ledger_sweep else []),
            date_from=dt_from, date_to=dt_to)
        for run_id in run_ids
    ]
    scheduler = AdaptiveScheduler(max_workers=max_workers, mem_base_mb=_MEM_BASE_MB,
                                   mem_per_million_ticks_mb=_MEM_PER_MILLION_TICKS_MB)
    ok = {}

    def _on_complete(result):
        ok[result.job_id] = (result.returncode == 0)
        if result.returncode != 0:
            print(f"[local] FAILED {result.job_id}: {result.stderr[-500:]}", file=log, flush=True)

    scheduler.run(jobs, on_complete=_on_complete)
    return ok


def _run_remote_group(remote_host: str, remote_repo_path: str, remote_python: str,
                       remote_cache_dir: str, symbol: str, date_from: str, date_to: str,
                       deposit: float, ledger_sweep: bool, grace_period_days: int, max_workers: int,
                       run_ids: list[str], docs_by_id: dict, identity_file: str, log) -> dict:
    """One batch_runner.py invocation, one-shot mode (no --watch: this is a
    FINITE, upfront-known batch, not a continuously-fed campaign - see
    batch_runner.py's own docstring). One-shot mode still drains through
    the SAME adaptive CPU/memory-aware admission loop watch mode uses
    (2026-07-13 fix - it used to be a bare, unthrottled ThreadPoolExecutor,
    which is what actually OOM'd FARMNODE the first time this ran on a wide
    window) for every card in this group slated to run remotely. Returns
    {run_id: metrics-dict-or-None}; the caller writes into the catalog
    (this function is compute-only, same principle as run_remote_fixed_pass
    in ssh_jobs.py - never touches the catalog itself)."""
    ssh_cmd = ["ssh", *_ssh_base_args(identity_file), remote_host]
    token = f"batch_{int(time.time())}_{deposit:.0f}_{int(ledger_sweep)}"
    remote_cfg_dir = f"{remote_repo_path}/scratch/{token}"
    remote_out_dir = remote_cfg_dir + "_out"

    with tempfile.TemporaryDirectory() as local_cfg_dir, tempfile.TemporaryDirectory() as local_out_dir:
        for run_id in run_ids:
            with open(os.path.join(local_cfg_dir, f"{run_id}.json"), "w", encoding="utf-8") as f:
                json.dump(docs_by_id[run_id].get("config", {}), f)

        subprocess.run([*ssh_cmd, f"mkdir -p {remote_cfg_dir} {remote_out_dir}"],
                       check=True, capture_output=True, text=True, timeout=60)
        subprocess.run(["scp", "-r", *_ssh_base_args(identity_file), local_cfg_dir + "/.",
                        f"{remote_host}:{remote_cfg_dir}/"], check=True, capture_output=True,
                       text=True, timeout=300)

        flags = ["--reference-deposit", str(deposit), "--grace-period-days", str(grace_period_days),
                 "--check-stop-out", "--account-leverage", "500", "--truncate-at-stop-out",
                 "--enable-swap", "--enable-commission",
                 "--delay-min-ms", "0", "--delay-max-ms", "0"]
        if ledger_sweep:
            flags.append("--use-ledger-sweep")
        # mem-per-worker override (2026-07-13, real incident - see
        # batch_runner.py's module docstring): its own 1700MB default is
        # calibrated on 1-24 month campaign trials and would badly
        # UNDER-reserve for a much wider window like this one, letting
        # --max-workers concurrent jobs demand far more RAM than the box
        # actually has. Reuses this SAME window's local estimate
        # (_MEM_BASE_MB/_MEM_PER_MILLION_TICKS_MB, itself recalibrated
        # from a real measured job - see that constant's own docstring) as
        # the best available figure for the remote side too, pending an
        # actual FARMNODE measurement of its own (Windows/Linux numpy memory
        # behavior can differ, so this is a reasonable starting point, not
        # a verified-equal one).
        est_ticks = Job(job_id="_estimate", command=[],
                        date_from=datetime.strptime(date_from, "%Y-%m-%d"),
                        date_to=datetime.strptime(date_to, "%Y-%m-%d")).estimate_ticks()
        mem_per_worker_mb = _MEM_BASE_MB + _MEM_PER_MILLION_TICKS_MB * (est_ticks / 1_000_000.0)
        remote_command = (
            f"cd {remote_repo_path} && {remote_python} -m python_bridge.remote.batch_runner "
            f"{remote_cfg_dir} {remote_out_dir} {symbol} {date_from} {date_to} "
            f"--max-workers {max_workers} --python {remote_python} --cache-dir {remote_cache_dir} "
            f"--mem-per-worker-mb {mem_per_worker_mb:.0f} "
            + " ".join(flags)
        )
        print(f"[remote] dispatching {len(run_ids)} cards ({deposit=} {ledger_sweep=}) to {remote_host}", file=log, flush=True)
        proc = subprocess.run([*ssh_cmd, remote_command], capture_output=True, text=True, timeout=3600)
        print(proc.stdout, file=log, flush=True)
        if proc.returncode != 0:
            print(f"[remote] batch_runner exit {proc.returncode}: {proc.stderr[-1000:]}", file=log, flush=True)

        subprocess.run(["scp", "-r", *_ssh_base_args(identity_file),
                        f"{remote_host}:{remote_out_dir}/.", local_out_dir + "/"],
                       check=True, capture_output=True, text=True, timeout=300)
        subprocess.run([*ssh_cmd, f"rm -rf {remote_cfg_dir} {remote_out_dir}"],
                       capture_output=True, text=True, timeout=60)

        out = {}
        for run_id in run_ids:
            result_path = os.path.join(local_out_dir, f"{run_id}.result.json")
            if not os.path.exists(result_path):
                out[run_id] = None
                continue
            try:
                with open(result_path, encoding="utf-8") as f:
                    payload = json.load(f)
                out[run_id] = None if "error" in payload else payload
            except (ValueError, OSError):
                out[run_id] = None
        return out


def complete_cards_batch(
    catalog_dir: str, symbol: str, run_ids: list[str],
    remote_host: str | None = None,
    remote_repo_path: str = "/home/worker/nevod_worker",
    remote_python: str = "/home/worker/setka/venv/bin/python3",
    remote_cache_dir: str = "/home/worker/setka/tick_cache",
    local_max_workers: int | None = None,
    remote_max_workers: int = 32,
    remote_fraction: float = 0.85,
    identity_file: str = _DEFAULT_IDENTITY_FILE,
    date_override: tuple[str, str] | None = None,
    grace_period_days: int = 21,
    log=sys.stderr,
) -> dict:
    """Real work, importable by tests/the GUI without shelling out.
    remote_fraction: share of EACH group's cards sent to remote_host when
    given - simple static split (no live-load balancing yet, see the
    KNOWN_WORKERS-was-wrong discussion this replaced), biased toward
    remote by default since FARMNODE has far more cores than this machine
    (2026-07-13: 120 vs 16) - tune per-machine via this argument, not a
    hardcoded constant.

    date_override: (date_from, date_to) as "YYYY-MM-DD" strings, applied to
    EVERY card instead of each card's own inherited period
    (run_fixed_pass._existing_period) - see ROADMAP.md §M's still-open "what
    is the эталонный window" question. grace_period_days: forwarded to
    run_one_trial/remote_worker as-is; tick_cache.py clamps the resulting
    fetch to now() if date_to+this overshoots the present (no crash, just
    no lookback runway right at the edge - see tick_cache.load_or_fetch's
    docstring). Caller is responsible for the tick_cache actually covering
    the requested window (both locally AND on remote_host, via
    python_bridge.remote.sync_cache) BEFORE calling this at scale - many
    concurrent cache-miss jobs are now safe (tick_cache.py's fetch lock,
    2026-07-13) but still serialize through one fetcher, which defeats the
    whole point of parallel dispatch for a batch this size.

    Returns {"ok": [run_id, ...], "failed": [run_id, ...]}."""
    catalog = RunCatalog(catalog_dir)
    try:
        todo = _todo_by_card(catalog, run_ids)
        if not todo:
            return {"ok": [], "failed": []}

        docs_by_id = {run_id: catalog.get_document(run_id) for run_id in todo}
        groups: dict[tuple, list[tuple[str, dict]]] = defaultdict(list)
        for run_id, passes in todo.items():
            date_from, date_to = date_override or _existing_period(docs_by_id[run_id])
            for pass_spec in passes:
                groups[_group_key(pass_spec, (date_from, date_to))].append((run_id, pass_spec))

        ok_ids: set[str] = set()
        failed_ids: set[str] = set()
        ids_lock = threading.Lock()

        def _remote_worker_thread(remote_ids, deposit, ledger_sweep, date_from, date_to):
            # real bug found 2026-07-13 (user, watching FARMNODE sit idle at
            # load average ~0 while 365 LOCAL jobs ground through first):
            # the original version ran _run_local_group() then, only after
            # it fully finished, started the remote group - sequential, not
            # concurrent, defeating the entire point of splitting work
            # across machines (FARMNODE's 120 cores sat unused for the whole
            # local phase). Local and remote now run in parallel via this
            # thread, joined before the NEXT group starts.
            try:
                remote_results = _run_remote_group(
                    remote_host, remote_repo_path, remote_python, remote_cache_dir,
                    symbol, date_from, date_to, deposit, ledger_sweep, grace_period_days,
                    remote_max_workers, remote_ids, docs_by_id, identity_file, log,
                )
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                print(f"[remote] group failed entirely: {exc}", file=log, flush=True)
                remote_results = {run_id: None for run_id in remote_ids}

            catalog2 = RunCatalog(catalog_dir)  # separate handle - own connection for this thread
            try:
                for run_id, payload in remote_results.items():
                    with ids_lock:
                        if payload is None:
                            failed_ids.add(run_id)
                            continue
                    metrics = payload["metrics"]
                    if payload.get("stop_out") is not None:
                        metrics["stop_out"] = payload["stop_out"]
                    # T-073: кривые приезжают в payload и раньше просто не
                    # переносились в карточку - пол по ней тогда не считается,
                    # и кампания обязана пересчитывать испытание заново.
                    if payload.get("hourly_curves"):
                        metrics["hourly_curves"] = payload["hourly_curves"]
                    catalog2.add_test_result(
                        run_id, engine="python", period=(date_from, date_to),
                        metrics=metrics, warnings=payload.get("warnings"),
                        deposit=deposit, ledger_sweep=ledger_sweep,
                        tick_cache_sha256=payload.get("tick_cache_sha256"),
                    )
                    with ids_lock:
                        ok_ids.add(run_id)
            finally:
                catalog2.close()

        for (deposit, ledger_sweep, date_from, date_to), items in groups.items():
            ids = [run_id for run_id, _ in items]
            if remote_host and len(ids) > 1:
                split = max(1, round(len(ids) * remote_fraction))
                remote_ids, local_ids = ids[:split], ids[split:]
            else:
                remote_ids, local_ids = [], ids

            print(f"[batch] group deposit={deposit} sweep={ledger_sweep} period={date_from}..{date_to}: "
                  f"{len(local_ids)} local, {len(remote_ids)} remote (running concurrently)", file=log, flush=True)

            remote_thread = None
            if remote_ids:
                remote_thread = threading.Thread(
                    target=_remote_worker_thread, args=(remote_ids, deposit, ledger_sweep, date_from, date_to))
                remote_thread.start()

            if local_ids:
                local_ok = _run_local_group(catalog_dir, symbol, local_ids, deposit, ledger_sweep,
                                            date_from, date_to, grace_period_days, local_max_workers, log)
                with ids_lock:
                    for run_id in local_ids:
                        (ok_ids if local_ok.get(run_id) else failed_ids).add(run_id)

            if remote_thread is not None:
                remote_thread.join()

        # promote every card that got AT LEAST one successful pass this run
        # (a card with a still-missing pass because ITS group failed stays
        # non-standard - set_visibility is safe to call again once it is)
        for run_id in ok_ids:
            if run_id not in failed_ids:
                catalog.set_visibility(run_id, "catalog")

        return {"ok": sorted(ok_ids - failed_ids), "failed": sorted(failed_ids)}
    finally:
        catalog.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-ids-file", required=True, help='JSON file: {"run_ids": [...]}')
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--remote-host", default=None, help='e.g. "worker@192.0.2.40" - omit for local-only')
    ap.add_argument("--remote-repo-path", default="/home/worker/nevod_worker")
    ap.add_argument("--remote-python", default="/home/worker/setka/venv/bin/python3")
    ap.add_argument("--remote-cache-dir", default="/home/worker/setka/tick_cache")
    ap.add_argument("--local-max-workers", type=int, default=None)
    ap.add_argument("--remote-max-workers", type=int, default=32)
    ap.add_argument("--remote-fraction", type=float, default=0.85)
    ap.add_argument("--date-from", default=None, help="YYYY-MM-DD - overrides every card's own inherited period (needs --date-to too)")
    ap.add_argument("--date-to", default=None, help="YYYY-MM-DD - overrides every card's own inherited period (needs --date-from too)")
    ap.add_argument("--grace-period-days", type=int, default=21)
    args = ap.parse_args()

    if bool(args.date_from) != bool(args.date_to):
        ap.error("--date-from and --date-to must be given together")
    date_override = (args.date_from, args.date_to) if args.date_from else None

    with open(args.run_ids_file, encoding="utf-8") as f:
        run_ids = json.load(f)["run_ids"]

    result = complete_cards_batch(
        args.catalog, args.symbol, run_ids,
        remote_host=args.remote_host, remote_repo_path=args.remote_repo_path,
        remote_python=args.remote_python, remote_cache_dir=args.remote_cache_dir,
        local_max_workers=args.local_max_workers, remote_max_workers=args.remote_max_workers,
        remote_fraction=args.remote_fraction, date_override=date_override,
        grace_period_days=args.grace_period_days,
    )
    print(f"done: {len(result['ok'])} ok, {len(result['failed'])} failed")
    if result["failed"]:
        print("failed run_ids:", ", ".join(result["failed"]))


if __name__ == "__main__":
    main()
