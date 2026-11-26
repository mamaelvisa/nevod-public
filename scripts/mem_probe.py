# -*- coding: utf-8 -*-
"""Peak PRIVATE memory of a child process, sampled once a second.

Why not the worker's own `peak_memory_mb` (supervisor_worker.py:894): that
number is `peak_wset`, the peak WORKING SET, which counts the mmap'd tick
sidecars every worker on the box shares. The question T-222 asks is the
opposite one - how much of a worker is PRIVATE, i.e. multiplied by the
number of slots on a farm box - so the sampler here reports the private
bytes (Windows: psutil `memory_info().private`, the private commit;
POSIX: `memory_full_info().uss`) and, for reference, the peak working set
psutil sees from outside.

Usage:
    python -X utf8 scripts/mem_probe.py [--ticks N] [--out FILE] -- <argv...>

Prints one JSON line: peak_private_mb, peak_wset_mb, bytes_per_tick (when
--ticks is given), elapsed_sec, rc.

The child's stdout goes STRAIGHT TO A FILE, never to a pipe this process
reads only at the end: supervisor_worker's payload is megabytes (cycles +
hourly curves), a 64 KB pipe fills long before that, and the child then
blocks on its last print forever while the sampler happily keeps sampling.
That is exactly what happened on the first T-222 measurement - the run had
finished in ~90 s and sat wedged for 18 minutes at
`print(json.dumps(result))`, with a flat private-memory reading that looked
like a live engine. `--out` therefore has a default, and there is no
stdout=PIPE anywhere here.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

import psutil


def _private(proc: psutil.Process) -> int:
    mi = proc.memory_info()
    v = getattr(mi, "private", None)
    if v is not None:
        return int(v)
    try:
        return int(proc.memory_full_info().uss)
    except (psutil.Error, OSError):
        return int(mi.rss)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticks", type=float, default=None,
                    help="tick count of the window, for the bytes-per-tick line")
    ap.add_argument("--out", default="mem_probe_child.out",
                    help="file the child's stdout is written to (never a pipe)")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--trace", action="store_true",
                    help="also print the per-sample private-MB series - a peak "
                         "alone cannot say WHICH phase owns the memory")
    ap.add_argument("argv", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    argv = args.argv
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        print("nothing to run", file=sys.stderr)
        return 2

    t0 = time.perf_counter()
    err_path = args.out + ".err"
    with open(args.out, "wb") as fo, open(err_path, "wb") as fe:
        child = subprocess.Popen(argv, stdout=fo, stderr=fe)
        proc = psutil.Process(child.pid)
        peak_priv = 0
        peak_wset = 0
        samples = 0
        series = []
        while child.poll() is None:
            try:
                cur = _private(proc)
                peak_priv = max(peak_priv, cur)
                series.append(round(cur / (1024 * 1024), 1))
                mi = proc.memory_info()
                peak_wset = max(peak_wset, int(getattr(mi, "peak_wset", None) or mi.rss))
                samples += 1
            except (psutil.Error, OSError):
                break
            time.sleep(args.interval)
        child.wait()
    elapsed = time.perf_counter() - t0

    res = {
        "rc": child.returncode,
        "elapsed_sec": round(elapsed, 1),
        "samples": samples,
        "peak_private_mb": round(peak_priv / (1024 * 1024), 1),
        "peak_wset_mb": round(peak_wset / (1024 * 1024), 1),
    }
    if args.ticks:
        res["private_bytes_per_tick"] = round(peak_priv / float(args.ticks), 2)
    res["stdout_file"] = args.out
    res["stderr_file"] = err_path
    if args.trace:
        res["private_mb_series"] = series
    print(json.dumps(res, ensure_ascii=False))
    if child.returncode != 0:
        with open(err_path, "rb") as fe:
            sys.stderr.write(fe.read()[-3000:].decode("utf-8", "replace"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
