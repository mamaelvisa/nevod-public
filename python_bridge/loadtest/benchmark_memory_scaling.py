"""Sweeps history window length (1, 3, 6, 12, 24, 36 months), running each
as its own isolated subprocess (see worker.py's docstring for why), to
characterize how peak memory and wall time scale with how much tick
history a trial actually covers - the AdaptiveScheduler (scheduler.py)
fits a simple linear model off this data to estimate a job's memory
footprint before running it.

Usage:
    python -m python_bridge.loadtest.benchmark_memory_scaling
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta

SYMBOL = "EURUSD"
END = datetime(2025, 6, 1)
WINDOW_MONTHS = [1, 3, 6, 12, 24, 36]


def _months_before(end: datetime, months: int) -> datetime:
    year = end.year
    month = end.month - months
    while month <= 0:
        month += 12
        year -= 1
    return end.replace(year=year, month=month)


def main() -> None:
    results = []
    for months in WINDOW_MONTHS:
        start = _months_before(END, months)
        print(f"=== {months} month(s): {start.date()} .. {END.date()} ===", file=sys.stderr)
        proc = subprocess.run(
            [sys.executable, "-m", "python_bridge.loadtest.worker",
             SYMBOL, start.strftime("%Y-%m-%d"), END.strftime("%Y-%m-%d")],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            print(f"FAILED: {proc.stderr}", file=sys.stderr)
            continue
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        result["months"] = months
        results.append(result)
        print(json.dumps(result), file=sys.stderr)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
