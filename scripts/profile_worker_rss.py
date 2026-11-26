# -*- coding: utf-8 -*-
"""RSS-over-time profile of one supervisor_worker run (task A, 2026-07-20).

Launches the EXACT worker CLI the campaign uses and samples the child's
current RSS + peak every 0.5s, printing a timeline. Purpose: locate WHERE
the ~3.3GB/yr peak lives - in the derived-array prep (spread_points +
compute_running_bar_range_pips's pandas groupby, first seconds) or in the
engine's main interval walk (grows over minutes). The answer decides how
much of the multi-year memory problem a streaming rewrite of the prep
actually solves.

  python scripts/profile_worker_rss.py <cfg.json> <symbol> <from> <to> [worker flags...]
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> None:
    cfg, symbol, d_from, d_to = sys.argv[1:5]
    flags = sys.argv[5:]
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg, symbol, d_from, d_to, *flags]
    print(f"[profile] {' '.join(cmd)}", flush=True)
    t0 = time.time()
    child = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
    # drain stdout in a thread - with a bare PIPE the worker BLOCKS once its
    # result json fills the pipe buffer and never exits (first run of this
    # profiler deadlocked exactly so; the sampling loop then waits forever)
    captured: list[str] = []
    import threading
    drain = threading.Thread(target=lambda: captured.extend(child.stdout), daemon=True)
    drain.start()
    proc = psutil.Process(child.pid)
    peak = 0.0
    peak_at = 0.0
    samples: list[tuple[float, float]] = []
    last_print = 0.0
    try:
        while child.poll() is None:
            try:
                rss = proc.memory_info().rss / 1e6
            except psutil.NoSuchProcess:
                break
            t = time.time() - t0
            samples.append((t, rss))
            if rss > peak:
                peak, peak_at = rss, t
            if t - last_print >= 5.0:
                print(f"[profile] t={t:7.1f}s rss={rss:8.1f}MB peak={peak:8.1f}MB", flush=True)
                last_print = t
            time.sleep(0.5)
    finally:
        drain.join(timeout=10)
        out = "".join(captured)
    dur = time.time() - t0
    print(f"[profile] done in {dur:.1f}s, exit={child.returncode}")
    print(f"[profile] PEAK {peak:.1f}MB at t={peak_at:.1f}s "
          f"({100 * peak_at / max(dur, 1e-9):.1f}% into the run)")
    # compact shape summary: max rss per decile of the run
    if samples:
        print("[profile] rss by decile of runtime:")
        for d in range(10):
            lo, hi = dur * d / 10, dur * (d + 1) / 10
            sl = [r for (t, r) in samples if lo <= t < hi]
            if sl:
                print(f"  {d * 10:3d}-{d * 10 + 10:3d}%: max {max(sl):8.1f}MB")
    tail = "\n".join(out.strip().splitlines()[-3:])
    print(f"[profile] worker tail:\n{tail}")


if __name__ == "__main__":
    main()
