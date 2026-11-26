"""Sweeps worker-process count (1, 2, 4, 8, 12, 16, 24) running the SAME
fixed-size job concurrently via subprocess, measuring aggregate throughput
(completed jobs / total wall time) at each level - finds the "knee" where
adding more workers stops paying off (memory bandwidth / OS scheduling
contention, not raw CPU count, is often the real ceiling for a numpy-heavy
workload like this one).

Usage:
    python -m python_bridge.loadtest.benchmark_parallel_throughput
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime

SYMBOL = "EURUSD"
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 2, 1)  # 1-month job, ~2.5M ticks - a representative single-trial size
WORKER_COUNTS = [1, 2, 4, 8, 12, 16, 24]


def _launch(n: int) -> list[subprocess.Popen]:
    return [
        subprocess.Popen(
            [sys.executable, "-m", "python_bridge.loadtest.worker",
             SYMBOL, DATE_FROM.strftime("%Y-%m-%d"), DATE_TO.strftime("%Y-%m-%d")],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for _ in range(n)
    ]


def main() -> None:
    results = []
    for n in WORKER_COUNTS:
        print(f"=== {n} concurrent worker(s) ===", file=sys.stderr)
        t0 = time.perf_counter()
        procs = _launch(n)
        outputs = [p.communicate() for p in procs]
        elapsed = time.perf_counter() - t0

        peaks = []
        failures = 0
        for stdout, stderr in outputs:
            try:
                peaks.append(json.loads(stdout.strip().splitlines()[-1])["peak_memory_mb"])
            except (IndexError, json.JSONDecodeError, KeyError):
                failures += 1

        throughput = n / elapsed if elapsed > 0 else float("nan")
        row = {
            "workers": n,
            "wall_seconds": round(elapsed, 2),
            "throughput_jobs_per_sec": round(throughput, 4),
            "failures": failures,
            "max_peak_memory_mb_seen": max(peaks) if peaks else None,
            "sum_peak_memory_mb_seen": round(sum(peaks), 1) if peaks else None,
        }
        results.append(row)
        print(json.dumps(row), file=sys.stderr)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
