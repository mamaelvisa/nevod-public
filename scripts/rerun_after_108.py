# -*- coding: utf-8 -*-
"""Re-run the YEAR_VERIFY PYTHON phase against the SAME stored MT5 results,
after the two core #108 fixes (MaxSpread reaching the engine; margin recorded
in the interleaved per-tick body).

No MT5 dispatch: the 72 stored results and their agent logs are kept, so an
engine fix costs a python re-run only. Local workers only - the remote path is
deliberately avoided (see the FARMNODE code-freshness caveat in the project
memory: a stale python_bridge there would silently produce a "behavioral gap"
that is really a deployment gap).

Verdict logic is IMPORTED from year_verify_campaign, not re-implemented, so
this cannot drift from the campaign's own reporting (the previous ad-hoc
re-runs each grew their own copy of _py_liquidation and one of them shipped
the "resurrects a liquidated account" bug for a whole session).

Usage:
    python scripts/rerun_after_108.py                  # all jobs
    python scripts/rerun_after_108.py --only CHFJPY_s3,GBPAUD_s4
    python scripts/rerun_after_108.py --workers 8
"""
import argparse
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import (  # noqa: E402
    GAP_FLAG_PCT, PER_TRADE_HOT_USD, PER_TRADE_NOISE_USD, TINY_BASE_USD,
    WORKER_FLAGS, _post_liquidation_cycles, _py_liquidation,
)
from python_bridge import provenance  # noqa: E402

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
MANIFEST = os.path.join(OUT, "manifest.json")
STATE = os.path.join(OUT, "state.json")
REPORT_FMT = os.path.join(OUT, "_REPORT.{tag}.md")
RESULTS_FMT = os.path.join(OUT, "_results.{tag}.json")
SCRATCH = os.path.join(ROOT, "scratch", "rerun_after_108")


def run_one(job, date_from, date_to, extra_flags=(), expect_core=None):
    key = job["key"]
    os.makedirs(SCRATCH, exist_ok=True)
    cfg_path = os.path.join(SCRATCH, f"{key}.json")
    with open(cfg_path, "w") as fh:
        json.dump({**job["cfg"], "__symbol__": job["symbol"]}, fh)
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, job["symbol"], date_from, date_to, *WORKER_FLAGS, *extra_flags]
    # PROVENANCE PIN (2026-07-25): thread the dispatcher's engine core into the
    # worker's env so a stale worker (e.g. an out-of-date scp'd FARMNODE checkout)
    # REFUSES to run under NEVOD_STRICT_PROVENANCE instead of silently producing
    # numbers from the wrong engine. Copy os.environ so any NEVOD_* the caller
    # already set is preserved (WORKER_FLAGS travel on argv, not env).
    env = dict(os.environ)
    if expect_core:
        env["NEVOD_EXPECT_CORE"] = expect_core
        env["NEVOD_STRICT_PROVENANCE"] = "1"
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT,
                           timeout=10800, env=env)
    except subprocess.TimeoutExpired:
        return key, None, "timeout", time.time() - t0
    if r.returncode != 0:
        return key, None, (r.stderr or "")[-400:], time.time() - t0
    try:
        payload = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return key, None, "unparseable worker stdout", time.time() - t0
    return key, payload, None, time.time() - t0


def provenance_verdict(worker_core, ref_core):
    """Dispatcher-side check of a returned worker result's engine provenance.
    'accept' - core matches the dispatcher's pinned reference; 'stale' - a
    DIFFERENT engine (exclude, do not fold into the report); 'warn' - the
    worker returned no provenance (older worker) so the engine is UNVERIFIED
    but the result is not dropped (backward-safe)."""
    if worker_core is None:
        return "warn"
    return "accept" if worker_core == ref_core else "stale"


def verdict(liq, real, trades):
    """The campaign's own rule (write_report): a >3% balance gap is always
    surfaced; $/trade only RANKS it - 'acc' = noise spread thin over many
    trades, 'pt' = concentrated per trade, i.e. systematic-bug scale."""
    if real is None:
        return None, None, "no-mt5"
    gap = (real - liq) / abs(real) * 100 if real else float("inf")
    gap_usd = real - liq
    per_trade = abs(gap_usd) / trades if trades else None
    if abs(real or 0) < TINY_BASE_USD:
        return gap, per_trade, "tiny-base"
    if abs(gap) > GAP_FLAG_PCT:
        return gap, per_trade, ("INVESTIGATE-acc"
                                if (per_trade is not None and per_trade < PER_TRADE_NOISE_USD)
                                else "INVESTIGATE-pt")
    if per_trade is not None and per_trade >= PER_TRADE_HOT_USD:
        return gap, per_trade, "watch-pt"
    return gap, per_trade, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", default=None, help="comma-separated keys")
    ap.add_argument("--conversion-mode", choices=("static", "fast", "portfolio"), default="static",
                    help="passed straight to the worker. fast = per-cycle close-rate "
                         "reconversion at fast-path speed (UPDATE 27, the re-sweep default); "
                         "portfolio is ~2.4x slower (UPDATE 18). This choices list once "
                         "lagged the worker's own (fast missing) and a 10-job re-run died "
                         "at argparse - keep it in sync with supervisor_worker's parser.")
    ap.add_argument("--tag", default="after_108",
                    help="output suffix: _REPORT.<tag>.md / _results.<tag>.json. "
                         "Use a NEW tag after an engine change - the previous "
                         "baseline is what the next before/after is measured "
                         "against, and overwriting it destroys that comparison")
    args = ap.parse_args()

    global REPORT, RESULTS
    REPORT = REPORT_FMT.format(tag=args.tag)
    RESULTS = RESULTS_FMT.format(tag=args.tag)

    # CODE-STATE STAMP (2026-07-24): a sweep that outlives an engine commit
    # silently mixes two code states - each job's worker subprocess imports
    # whatever is on disk at ITS start (real incident: the convguard sweep
    # straddled the UPDATE 37 commit, and its early rows were computed by
    # different engine code than its late rows). The git hash is recorded at
    # launch and re-read at report time; a mismatch is stamped in RED into
    # the report so a mixed sweep can never again pass as one baseline.
    def _git_head():
        try:
            import subprocess as sp
            return sp.run(["C:\\Program Files\\Git\\cmd\\git.exe", "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True, cwd=ROOT, timeout=30).stdout.strip()
        except Exception:  # noqa: BLE001
            return "unknown"
    head_at_launch = _git_head()

    # PROVENANCE REFERENCE (2026-07-25): capture the local engine fingerprint
    # ONCE at launch. Its core_sha256 is pinned into every worker's env (so a
    # stale worker refuses to run) and re-checked against every returned result
    # (so a stale number can never be folded into the report). Git-independent:
    # core_sha256 hashes python_bridge/engine/*.py on disk, honest on rsync/scp
    # copies that carry no .git.
    ref = provenance.engine_fingerprint()
    ref_core = ref["core_sha256"]
    print(f"[rerun] engine core {ref_core[:12]} git_commit {ref.get('git_commit')}",
          flush=True)

    man = json.load(open(MANIFEST, encoding="utf-8"))
    st = json.load(open(STATE, encoding="utf-8"))
    mt5 = {k: v.get("result") for k, v in st["mt5_results"].items()}
    jobs = man["jobs"]
    if args.only:
        want = set(args.only.split(","))
        jobs = [j for j in jobs if j["key"] in want]
    df, dt = man["date_from"], man["date_to"]
    print(f"[rerun] {len(jobs)} jobs, {args.workers} workers, window {df}..{dt}", flush=True)

    payloads, errors, secs, stale = {}, {}, {}, {}
    done = 0
    with cf.ProcessPoolExecutor(max_workers=args.workers) as ex:
        extra = (("--conversion-mode", args.conversion_mode)
                 if args.conversion_mode != "static" else ())
        futs = {ex.submit(run_one, j, df, dt, extra, ref_core): j["key"] for j in jobs}
        for fut in cf.as_completed(futs):
            key, payload, err, el = fut.result()
            done += 1
            secs[key] = el
            if err:
                errors[key] = err
                print(f"[{done}/{len(jobs)}] {key}: FAILED {err[:120]}", flush=True)
                continue
            # PROVENANCE VERIFY: a strict worker already refuses a core mismatch
            # (surfaces above as an error), but re-check here too - defends
            # against a worker that somehow ran unpinned, and catches the older-
            # worker case. Missing field -> warn, don't crash (backward-safe).
            worker_core = (payload.get("provenance") or {}).get("core_sha256")
            pv = provenance_verdict(worker_core, ref_core)
            if pv == "warn":
                print(f"[{done}/{len(jobs)}] {key}: WARNING no provenance in worker "
                      f"result (older worker?) - accepting, engine UNVERIFIED", flush=True)
            elif pv == "stale":
                stale[key] = worker_core
                bar = "!" * 64
                print(bar, flush=True)
                print(f"[provenance] STALE RESULT EXCLUDED - job {key}", flush=True)
                print(f"[provenance]   dispatcher engine core = {ref_core}", flush=True)
                print(f"[provenance]   worker     engine core = {worker_core}", flush=True)
                print(f"[provenance]   result is from a DIFFERENT engine - NOT "
                      f"folded into the report", flush=True)
                print(bar, flush=True)
                continue
            payloads[key] = payload
            liq = _py_liquidation(payload)
            real = (mt5.get(key) or {}).get("profit")
            g, _, mark = verdict(liq, real, (mt5.get(key) or {}).get("trades") or 0)
            print(f"[{done}/{len(jobs)}] {key}: py={liq:+.2f} mt5="
                  f"{'n/a' if real is None else f'{real:+.2f}'} "
                  f"gap={'n/a' if g is None else f'{g:+.2f}%'} {mark} ({el:.0f}s)", flush=True)

    rows, flags = [], []
    for j in jobs:
        key, sym = j["key"], j["symbol"]
        if key not in payloads:
            rows.append((key, sym, None, None, None, None, None, 0,
                         "STALE-CORE" if key in stale else "FAILED"))
            continue
        liq = _py_liquidation(payloads[key])
        m = mt5.get(key) or {}
        real, trades = m.get("profit"), m.get("trades") or 0
        gap, per_trade, mark = verdict(liq, real, trades)
        ghost = _post_liquidation_cycles(payloads[key])
        if mark.startswith("INVESTIGATE") or mark == "watch-pt":
            flags.append(key)
        rows.append((key, sym, liq, real, trades, gap, per_trade, ghost, mark))

    rows.sort(key=lambda r: (abs(r[5]) if r[5] is not None else -1), reverse=True)
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump({"rows": [list(r) for r in rows], "errors": errors,
                   "seconds": secs, "ref_core_sha256": ref_core,
                   "stale_excluded": stale}, fh, indent=1, default=str)

    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(f"# YEAR_VERIFY re-run AFTER core #108 fixes ({datetime.now():%Y-%m-%d %H:%M})\n\n")
        head_now = _git_head()
        if head_now == head_at_launch:
            f.write(f"engine code state: {head_at_launch} (unchanged for the whole sweep)\n\n")
        else:
            f.write(f"**WARNING: MIXED CODE STATES** - launched at {head_at_launch}, "
                    f"finished at {head_now}. Early and late rows were computed by "
                    f"DIFFERENT engine code; do NOT use this file as a baseline.\n\n")
        f.write(f"engine core_sha256: {ref_core[:12]} (provenance-pinned; workers "
                f"refused to run on a different core)\n\n")
        f.write("python re-run only; MT5 column is the SAME stored result as the original sweep.\n")
        f.write("Fixes in effect: (1) the .set's MaxSpread now reaches EngineSettings on every\n")
        f.write("path, (2) margin/lot curves recorded in the interleaved per-tick body.\n")
        f.write("Sorted by |gap %| descending. `ghost` = post-liquidation cycles excluded.\n\n")
        f.write("| key | symbol | py liquidation | MT5 profit | trades | gap % | $/trade | ghost | verdict |\n")
        f.write("|---|---|---|---|---|---|---|---|---|\n")
        for key, sym, liq, real, trades, gap, pt, ghost, mark in rows:
            f.write(f"| {key} | {sym} | {'' if liq is None else f'{liq:+.2f}'} | "
                    f"{'' if real is None else f'{real:+.2f}'} | {trades or ''} | "
                    f"{'' if gap is None else f'{gap:+.2f}'} | "
                    f"{'' if pt is None else f'{pt:.3f}'} | {ghost or ''} | {mark} |\n")
        ok = [r for r in rows if r[5] is not None and r[8] not in ("FAILED", "no-mt5")]
        within = [r for r in ok if abs(r[5]) <= GAP_FLAG_PCT]
        f.write(f"\n- jobs compared: {len(ok)}\n")
        f.write(f"- within +/-{GAP_FLAG_PCT}%: {len(within)} ({100*len(within)/max(1,len(ok)):.0f}%)\n")
        f.write(f"- flagged: {len(flags)} -> {flags}\n")
        if errors:
            f.write(f"- FAILED: {sorted(errors)}\n")
        if stale:
            f.write(f"- STALE-CORE excluded (wrong engine, provenance mismatch): "
                    f"{len(stale)} -> {sorted(stale)}\n")
    print(f"\n[rerun] report -> {REPORT}")
    print(f"[rerun] compared {len([r for r in rows if r[5] is not None])}, "
          f"flagged {len(flags)}"
          + (f", STALE-excluded {len(stale)}" if stale else ""))


if __name__ == "__main__":
    main()
