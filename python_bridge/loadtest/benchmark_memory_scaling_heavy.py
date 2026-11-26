"""Sibling to benchmark_memory_scaling.py, calibrated on the HEAVY recipe
instead - supervisor_worker.run_one_trial with the full swap+commission+
stop-out-check+truncate flags scripts/run_fixed_pass.py always uses (every
complete_card.py/complete_cards_batch.py caller), not worker.py's plain
two-sided backtest.

Why this exists (2026-07-13): scheduler.py's own docstring already
documented that the SUPERVISOR_WORKER_MEM_* constants
(optimize_supervisor_config_fast.py) were a rough "~2x the light-worker
estimate" guess, not a real fit - and PROGRESS.txt records the intended
fix: log every real run's (tick_count, peak_memory_mb) via a
"[mem-calibration]" line (now also emitted by run_fixed_pass.py, not just
the campaign driver) and eventually refit from that real data. No such
data had actually accumulated yet (checked: zero "[mem-calibration]"
lines in any tracked .log file) when a 2022-06-today window's badly
mis-estimated memory (borrowed from a 1-24 month sweep) throttled local
concurrency to 1 worker and, worse, contributed to OOM-crashing FARMNODE
(see docs/ARCHITECTURE.md §5.7/5.8). This script runs the real sweep that
should have existed before that: isolated subprocess per window length
(same Python/numpy-retained-memory reasoning as benchmark_memory_
scaling.py), --no-save so it never touches the catalog, against ONE real
representative card's config so the schedule/geometry match production
jobs exactly.

Usage:
    python -m python_bridge.loadtest.benchmark_memory_scaling_heavy
        --run-id <existing catalog run_id> --catalog run_catalog/EURUSD_v5_fullcosts

Prints a JSON array of {months, tick_count, peak_memory_mb, elapsed_sec}
plus a fitted (mem_base_mb, mem_per_million_ticks_mb) linear model.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS_DIR = os.path.join(ROOT, "scripts")

WINDOW_MONTHS = [1, 3, 6, 12, 24, 36, 49]


def _months_before(end: datetime, months: int) -> datetime:
    year = end.year
    month = end.month - months
    while month <= 0:
        month += 12
        year -= 1
    return end.replace(year=year, month=month)


def _fit_linear(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Least-squares fit of peak_mb = base + slope*ticks_millions over
    (ticks_millions, peak_mb) points - no numpy/scipy dependency needed
    for a 2-parameter fit over <10 points."""
    n = len(points)
    sx = sum(x for x, _ in points)
    sy = sum(y for _, y in points)
    sxx = sum(x * x for x, _ in points)
    sxy = sum(x * y for x, y in points)
    denom = n * sxx - sx * sx
    if abs(denom) < 1e-9:
        raise ValueError("degenerate fit - all points have the same tick count")
    slope = (n * sxy - sx * sy) / denom
    base = (sy - slope * sx) / n
    return base, slope


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", required=True, help="an existing catalog run_id to sweep (config/geometry stays fixed, only window length varies)")
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--deposit", type=float, default=1_000_000.0, help="matches the infinite_balance pass - the heaviest of the 3 standard passes")
    ap.add_argument("--end", default=None, help="YYYY-MM-DD, defaults to today")
    ap.add_argument("--months", type=int, nargs="+", default=WINDOW_MONTHS)
    args = ap.parse_args()

    end = datetime.strptime(args.end, "%Y-%m-%d") if args.end else datetime.now()

    results = []
    for months in sorted(args.months):
        start = _months_before(end, months)
        print(f"=== {months} month(s): {start.date()} .. {end.date()} ===", file=sys.stderr)
        cmd = [
            sys.executable, "-X", "utf8", os.path.join(SCRIPTS_DIR, "run_fixed_pass.py"),
            args.run_id, "--catalog", args.catalog, "--symbol", args.symbol,
            "--deposit", str(args.deposit),
            "--date-from", start.strftime("%Y-%m-%d"), "--date-to", end.strftime("%Y-%m-%d"),
            "--grace-period-days", "21", "--no-save",
        ]
        t0 = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        elapsed = time.time() - t0
        if proc.returncode != 0:
            print(f"FAILED ({elapsed:.0f}s): {proc.stderr[-1500:]}", file=sys.stderr)
            continue
        # run_fixed_pass.py prints "[mem-calibration] ..." to stderr (not
        # stdout) when tick_count/peak_memory_mb are available
        cal_line = next((l for l in proc.stderr.splitlines() if l.startswith("[mem-calibration]")), None)
        if not cal_line:
            print(f"no [mem-calibration] line in stderr ({elapsed:.0f}s) - stderr tail: {proc.stderr[-500:]}", file=sys.stderr)
            continue
        fields = dict(kv.split("=", 1) for kv in cal_line.split()[1:])
        tick_count = int(fields["tick_count"])
        peak_mb = float(fields["peak_memory_mb"])
        result = {"months": months, "tick_count": tick_count, "peak_memory_mb": peak_mb, "elapsed_sec": round(elapsed, 1)}
        results.append(result)
        print(json.dumps(result), file=sys.stderr)

    print(json.dumps(results, indent=2))

    if len(results) >= 2:
        points = [(r["tick_count"] / 1_000_000.0, r["peak_memory_mb"]) for r in results]
        base, slope = _fit_linear(points)
        print(f"\nFitted: mem_base_mb={base:.1f}  mem_per_million_ticks_mb={slope:.1f}", file=sys.stderr)
        for r in results:
            predicted = base + slope * (r["tick_count"] / 1_000_000.0)
            print(f"  {r['months']:>3}mo: real={r['peak_memory_mb']:.0f}MB predicted={predicted:.0f}MB "
                  f"error={abs(predicted - r['peak_memory_mb']) / r['peak_memory_mb'] * 100:.0f}%", file=sys.stderr)
    else:
        print("\nNot enough successful points to fit a model.", file=sys.stderr)


if __name__ == "__main__":
    main()
