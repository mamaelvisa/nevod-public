# -*- coding: utf-8 -*-
"""T-614 farm side: ONE history-era run (--job) and the memory-admission queue that feeds it (--sched).

This file is shipped to the farm by scripts/t614_farm_hist.py (it never runs on the lab machine except
its pure functions under that script's --self-test).  It is a THIN wrapper: the run itself is
scripts/run_fixed_pass.run_fixed_pass called with EXACTLY the arguments scripts/t485_reserve.run_history
passes (require_cache=True, cache_dir = the farm copy of the Dukascopy history tapes, deposit 1e7, ledger
mode "none", config_patch / enable_swap / force_static / use_interleaved of the job), on a code tree that
the driver has hashed against the lab machine's HEAD.  Nothing is re-implemented: no engine file, no
champion, no config is edited here.

    python3 scripts/t614_farm_worker.py --job JOB.json
    python3 scripts/t614_farm_worker.py --sched --root /home/worker/t614 [--max-workers 6] [--reserve-mb 20480]

A job file is JSON: key, sym, d0, d1, catalog, run_id, card_file (a file name under run_catalog/<catalog>/ of
the farm tree), card_sha (the canonical-JSON sha256 of the card document on the lab machine), config_patch,
arm, static, interleaved, swap ("on"|"off"), deposit, cache_dir, est_mb.  The result of a job is
out/<key>.result.pkl.gz (a pickle of what run_history consumes: the hourly curves, the cycles, the stop-out
record, the tick count, the peak memory, the risk-off stats, plus the files the tick cache resolver chose)
and out/<key>.meta.json; a job that raised leaves out/<key>.failed.json instead.  The lab machine turns the
pickle into the document with the SAME functions run_history uses (leg_of, min_leg, sides_of, cycles_raw).

ADMISSION (--sched).  The farm is shared with home video services, and its ceiling is MEMORY, not the 120
cores (python_bridge/remote/batch_runner.py header: a wide-window fleet swapped the box until sshd died).  A
job starts only when MemAvailable minus the not-yet-grown headroom of the jobs already running, minus its own
estimate, still leaves RESERVE_MB for the system; the estimate of a job is the larger of its est_mb and 1.15 x
the highest peak already seen for its (era-sized) family.  A job is started with a hard MemoryMax of its own
(systemd-run --user --scope, MemorySwapMax=0, no MemoryHigh: a throttled worker crawls silently, see
python_bridge/remote/memcap.py), so a runaway kills one worker, not the machine.  Ramp: one start per
RAMP_S seconds, because a history worker takes tens of seconds to grow to its plateau.  Emergency: if
MemAvailable falls under PANIC_MB the newest job is killed and queued again (twice at most).

Provenance: written 18.10.2026 night session, task T-614; no engine file touched.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import pickle
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
import traceback

FARM_ROOT = "/home/worker/t614"
RESERVE_MB = 20480.0                 # what the system (frigate, go2rtc, docker, sshd) keeps
PANIC_MB = 6144.0                    # MemAvailable under this: kill the newest job
RAMP_S = 45.0                        # one job start per this many seconds
DEFAULT_EST_MB = 25000.0             # a history worker peaks at 10-30 GB (T-509 header); used until one is measured
PEAK_MARGIN = 1.15
MAX_RETRIES = 2


# ------------------------------------------------------------------ pure functions (also run by the driver's --self-test)

def canon(x) -> str:
    """The canonical JSON of a value: sorted keys, no spaces.  Floats go through repr, so equal strings mean equal bits."""
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=str)


def card_digest(doc) -> str:
    return hashlib.sha256(canon(doc).encode("utf-8")).hexdigest()


def effective_patch(config_patch, arm, static):
    """The (config_patch, arm) pair run_history computes before it calls run_fixed_pass (t485_reserve.py lines 608-614): the static twin adds
    use_adx_gate=False and defaults its arm to "static"; an arm and its patch must come together.  Idempotent on a document that already carries both."""
    patch = dict(config_patch or {})
    arm = arm or ""
    if static:
        patch = dict(patch, use_adx_gate=False)
        arm = arm or "static"
    if bool(patch) != bool(arm):
        raise ValueError("arm and its config patch are given together (arm=%r, config_patch=%r)" % (arm, patch))
    return patch, arm


def estimate_mb(est_mb, family_peaks_mb) -> float:
    """The memory price of one job: its own estimate, raised to 1.15 x the highest peak already seen in its family."""
    e = float(est_mb or DEFAULT_EST_MB)
    seen = [float(p) for p in (family_peaks_mb or []) if p]
    return max(e, PEAK_MARGIN * max(seen)) if seen else e


def headroom_mb(est_mb, rss_mb) -> float:
    """What a running job may still grow by: its price minus what it holds now (never negative)."""
    return max(0.0, float(est_mb) - float(rss_mb))


def admit(avail_mb, running_headroom_mb, est_mb, reserve_mb, n_running, max_workers) -> bool:
    """May one more job start?  The free memory, less the growth the running jobs are still owed, less this job's price, must leave the reserve."""
    if n_running >= max_workers:
        return False
    return (float(avail_mb) - float(running_headroom_mb) - float(est_mb)) >= float(reserve_mb)


def fleet_size(avail_mb, est_mb, reserve_mb=RESERVE_MB, cap=48) -> int:
    """How many equal jobs of est_mb fit in avail_mb with reserve_mb left over (at least 1 when one fits, else 0)."""
    n = int((float(avail_mb) - float(reserve_mb)) // float(est_mb)) if est_mb else 0
    return max(0, min(int(cap), n))


def memory_max_mb(est_mb) -> int:
    """The hard cgroup limit of one worker: 1.6 x its price, never under 16 GB."""
    return int(max(16384.0, 1.6 * float(est_mb)))


def mem_available_mb(path="/proc/meminfo") -> float:
    with open(path) as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return float(line.split()[1]) / 1024.0
    return 0.0


def rss_mb(pid) -> float:
    try:
        with open("/proc/%d/status" % pid) as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return float(line.split()[1]) / 1024.0
    except OSError:
        pass
    return 0.0


# ------------------------------------------------------------------ one job

class _OneCard:
    """The catalog run_fixed_pass asks for the card document: exactly one card, read from the shipped gz file (run_fixed_pass with save=False touches nothing else)."""

    def __init__(self, path, cardfile):
        self.path, self.cardfile = path, cardfile

    def get_document(self, run_id):
        doc = self.cardfile.read_json(self.path)
        if str(doc.get("run_id", ""))[:8] != str(run_id)[:8]:
            raise KeyError("card file %s is run %s, not %s" % (self.path, doc.get("run_id"), run_id))
        return doc

    def close(self):
        pass


def _atomic_write(path, data: bytes):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def run_job(job_path: str) -> int:
    t_wall0 = time.time()
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)
    root = job.get("root") or FARM_ROOT
    out_dir = os.path.join(root, "out")
    os.makedirs(out_dir, exist_ok=True)
    key = job["key"]
    for p in (root, os.path.join(root, "scripts")):
        if p in sys.path:
            sys.path.remove(p)
    sys.path.insert(0, root)
    sys.path.insert(0, os.path.join(root, "scripts"))
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"          # run_history sets it: the slice stays in memory, no file per run
    try:
        import resource
        import numpy
        import pandas
        import pyarrow
        import python_bridge
        from python_bridge import tick_cache as TC
        from python_bridge.catalog import cardfile
        import run_fixed_pass as RFP
        if not os.path.abspath(python_bridge.__file__).startswith(os.path.abspath(root)):
            raise RuntimeError("python_bridge imported from %s, not from the tree %s" % (python_bridge.__file__, root))
        chosen = []

        def _wrap(name, kind):
            orig = getattr(TC, name)

            def f(*a, **k):
                r = orig(*a, **k)
                chosen.append((kind, os.path.basename(r) if r else None, a[0] if a else None))
                return r
            f.__name__ = name
            setattr(TC, name, f)
        _wrap("_find_covering_window", "ticks")           # records the choice of the tape; returns the original answer untouched
        _wrap("_find_covering_rate_window", "rates")
        card_path = os.path.join(root, "run_catalog", job["catalog"], job["card_file"])
        card = _OneCard(card_path, cardfile)
        got = card_digest(card.get_document(job["run_id"]))
        if job.get("card_sha") and got != job["card_sha"]:
            raise RuntimeError("the card document on the farm (%s) is not the lab machine's (%s)" % (got[:12], str(job["card_sha"])[:12]))
        patch, arm = effective_patch(job.get("config_patch"), job.get("arm"), job.get("static"))
        sink = {}
        t0 = time.time()
        m = RFP.run_fixed_pass(card, job["run_id"], job["sym"], float(job.get("deposit", 1.0e7)), "none",
                               date_from=job["d0"], date_to=job["d1"], save=False, require_cache=True,
                               cache_dir=job["cache_dir"], sink=sink, config_patch=patch or None,
                               enable_swap=(job.get("swap", "on") == "on"), force_static=bool(job.get("static")),
                               use_interleaved=bool(job.get("interleaved")))
        seconds = round(time.time() - t0, 1)
        curves = sink.get("hourly_curves") or m.get("hourly_curves")
        cycles = sink.get("cycles") if isinstance(sink.get("cycles"), list) else m.get("cycles")
        maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        payload = {"schema": 1, "job": job, "effective": {"config_patch": patch, "arm": arm},
                   "curves": curves, "cycles": cycles, "stop_out": sink.get("stop_out"),
                   "tick_count": sink.get("tick_count"), "peak_memory_mb": sink.get("peak_memory_mb"),
                   "riskoff_stats": sink.get("riskoff_stats"), "seconds": seconds, "maxrss_mb": round(maxrss, 1),
                   "chosen": chosen, "card_sha": got,
                   "types": {"curves": type(curves).__name__, "cycles": type(cycles).__name__,
                             "cycle0": sorted({"%s:%s" % (k, type(v).__name__) for k, v in (cycles[0].items() if cycles and isinstance(cycles[0], dict) else [])})},
                   "versions": {"python": platform.python_version(), "numpy": numpy.__version__, "pandas": pandas.__version__,
                                "pyarrow": pyarrow.__version__}}
        blob = gzip.compress(pickle.dumps(payload, protocol=4), compresslevel=3)
        _atomic_write(os.path.join(out_dir, key + ".result.pkl.gz"), blob)
        meta = {"key": key, "rc": 0, "seconds": seconds, "wall_s": round(time.time() - t_wall0, 1), "maxrss_mb": round(maxrss, 1),
                "peak_memory_mb": sink.get("peak_memory_mb"), "ticks": sink.get("tick_count"), "chosen": chosen,
                "cycles_n": len(cycles or []), "host": socket.gethostname(), "python_bridge": python_bridge.__file__,
                "result_sha256": hashlib.sha256(blob).hexdigest(), "result_bytes": len(blob), "versions": payload["versions"],
                "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
        _atomic_write(os.path.join(out_dir, key + ".meta.json"), json.dumps(meta, indent=1).encode("utf-8"))
        print("[t614] %s done: %s s run, maxrss %.0f MB, %s cycles" % (key, seconds, maxrss, len(cycles or [])), flush=True)
        return 0
    except BaseException as e:                                  # noqa: BLE001 - every failure leaves a record the driver can read
        info = {"key": key, "rc": 1, "error": "%s: %s" % (type(e).__name__, str(e)[:500]),
                "trace": traceback.format_exc()[-3000:], "wall_s": round(time.time() - t_wall0, 1),
                "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
        _atomic_write(os.path.join(out_dir, key + ".failed.json"), json.dumps(info, indent=1).encode("utf-8"))
        print("[t614] %s FAILED: %s" % (key, info["error"]), flush=True)
        return 1


# ------------------------------------------------------------------ the queue

def _family(job) -> str:
    return "%s|%s|%s" % (job.get("d0"), job.get("d1"), "il" if job.get("interleaved") else "ps")


def _systemd_ok(env=os.environ) -> bool:
    return bool(env.get("XDG_RUNTIME_DIR")) and bool(shutil.which("systemd-run"))


def job_command(job_path, job, root, est_mb, use_systemd=None):
    cmd = ["nice", "-n", "5", sys.executable, os.path.join(root, "scripts", "t614_farm_worker.py"), "--job", job_path]
    if _systemd_ok() if use_systemd is None else use_systemd:
        cmd = ["systemd-run", "--user", "--scope", "--quiet", "--slice=nevod-workers.slice",
               "--property=MemoryMax=%dM" % memory_max_mb(est_mb), "--property=MemorySwapMax=0"] + cmd
    return cmd


def next_start(todo, running, peaks, avail_mb, reserve_mb, max_workers, now, last_start, job_of, ramp_s=RAMP_S):
    """The next job to start now as (file name, job, price in MB), or None.  todo: pending job file names in order; running: {key: {"est", "rss"}}; peaks: {family: [observed peak RSS]};
    job_of(name) -> the job dict.  At most one start per ramp_s seconds (a history worker takes tens of seconds to grow to its plateau)."""
    if not todo or now - last_start < ramp_s:
        return None
    job = job_of(todo[0])
    est = estimate_mb(job.get("est_mb"), peaks.get(_family(job)))
    head = sum(headroom_mb(r["est"], r.get("rss", 0.0)) for r in running.values())
    if admit(avail_mb, head, est, reserve_mb, len(running), max_workers):
        return todo[0], job, est
    return None


def panic_victim(running, avail_mb, panic_mb=PANIC_MB):
    """The key of the job to kill when MemAvailable is under panic_mb: the newest one (the least work lost); None when memory is fine or nothing runs."""
    if avail_mb < panic_mb and running:
        return max(running, key=lambda k: running[k]["started"])
    return None


def sched(root, max_workers, reserve_mb, poll_s=5.0) -> int:
    jobs_dir, out_dir, log_dir = (os.path.join(root, d) for d in ("jobs", "out", "logs"))
    for d in (jobs_dir, out_dir, log_dir):
        os.makedirs(d, exist_ok=True)
    lock = os.path.join(root, "sched.lock")
    if os.path.exists(lock):
        try:
            other = int(open(lock).read().strip() or 0)
            os.kill(other, 0)
            print("[t614] a scheduler (pid %d) is already running" % other, flush=True)
            return 3
        except (OSError, ValueError):
            pass
    with open(lock, "w") as f:
        f.write(str(os.getpid()))
    running = {}                     # key -> dict(proc, job, est, started, rss)
    peaks = {}                       # family -> [observed peaks]
    retries = {}
    last_start = 0.0
    state_path = os.path.join(out_dir, "sched_state.json")
    print("[t614] scheduler pid %d, max_workers %d, reserve %.0f MB" % (os.getpid(), max_workers, reserve_mb), flush=True)

    def pending():
        out = []
        for name in sorted(os.listdir(jobs_dir)):
            if not name.endswith(".json"):
                continue
            key = name[:-5]
            if key in running or retries.get(key, 0) > MAX_RETRIES:
                continue
            if any(os.path.exists(os.path.join(out_dir, key + s)) for s in (".result.pkl.gz", ".failed.json")):
                continue
            out.append(name)
        return out

    try:
        while True:
            for key in list(running):
                r = running[key]
                rc = r["proc"].poll()
                if rc is None:
                    r["rss"] = rss_mb(r["proc"].pid)
                    r["max_rss"] = max(r.get("max_rss", 0.0), r["rss"])
                    continue
                peaks.setdefault(_family(r["job"]), []).append(r["max_rss"])
                done = os.path.exists(os.path.join(out_dir, key + ".result.pkl.gz")) or os.path.exists(os.path.join(out_dir, key + ".failed.json"))
                if not done:                     # killed from outside (cgroup, panic): queue again
                    retries[key] = retries.get(key, 0) + 1
                    print("[t614] %s ended rc=%s with no result (retry %d)" % (key, rc, retries[key]), flush=True)
                else:
                    print("[t614] %s finished rc=%s, seen peak %.0f MB" % (key, rc, r["max_rss"]), flush=True)
                del running[key]
            avail = mem_available_mb()
            victim = panic_victim(running, avail)
            if victim:
                print("[t614] PANIC: MemAvailable %.0f MB < %.0f, killing %s" % (avail, PANIC_MB, victim), flush=True)
                running[victim]["proc"].kill()
                retries[victim] = retries.get(victim, 0) + 1
            stop = os.path.exists(os.path.join(out_dir, "STOP"))
            todo = [] if stop else pending()

            def job_of(name):
                with open(os.path.join(jobs_dir, name), encoding="utf-8") as f:
                    return json.load(f)
            go = next_start(todo, running, peaks, avail, reserve_mb, max_workers, time.time(), last_start, job_of)
            if go:
                name, job, est = go
                key = name[:-5]
                job_path = os.path.join(jobs_dir, name)
                head = sum(headroom_mb(r["est"], r.get("rss", 0.0)) for r in running.values())
                logf = open(os.path.join(log_dir, key + ".log"), "ab")
                proc = subprocess.Popen(job_command(job_path, job, root, est), stdout=logf, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, cwd=root)
                running[key] = {"proc": proc, "job": job, "est": est, "started": time.time(), "rss": 0.0, "max_rss": 0.0}
                last_start = time.time()
                print("[t614] start %s est %.0f MB avail %.0f MB headroom %.0f MB running %d" % (key, est, avail, head, len(running)), flush=True)
            state = {"pid": os.getpid(), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "avail_mb": round(avail),
                     "running": {k: {"est": round(r["est"]), "rss": round(r.get("rss", 0.0)), "max_rss": round(r.get("max_rss", 0.0)),
                                     "age_s": round(time.time() - r["started"])} for k, r in running.items()},
                     "pending": len(todo), "retries": retries, "stop": stop, "max_workers": max_workers}
            _atomic_write(state_path, json.dumps(state).encode("utf-8"))
            if not running and not todo:
                print("[t614] queue empty, scheduler exits", flush=True)
                break
            time.sleep(poll_s)
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass
    return 0


def selftest_checks(check):
    """The checks of the farm side's pure functions; scripts/t614_farm_hist.py --self-test runs them too."""
    check(canon({"b": 1, "a": [1.0, 2]}) == '{"a":[1.0,2],"b":1}' and card_digest({"a": 1}) == hashlib.sha256(b'{"a":1}').hexdigest(), "canon: sorted keys, no spaces, repr floats; card_digest hashes it")
    check(effective_patch({"a": 1}, "x", False) == ({"a": 1}, "x") and effective_patch(None, "", True) == ({"use_adx_gate": False}, "static")
          and effective_patch({"use_adx_gate": False, "a": 2}, "f_1", True) == ({"use_adx_gate": False, "a": 2}, "f_1") and effective_patch(None, "", False) == ({}, ""),
          "effective_patch: the static twin adds the ADX switch and the arm 'static', idempotent on a saved document")
    for args in (({"a": 1}, "", False), (None, "x", False)):
        try:
            effective_patch(*args)
            check(False, "an arm and its patch come together: %r must be refused" % (args,))
        except ValueError:
            pass
    check(fleet_size(183459, 25000) == 6 and fleet_size(183459, 12000) == 13 and fleet_size(30000, 25000) == 0 and fleet_size(183459, 25000, cap=4) == 4 and fleet_size(45480, 25000) == 1 and fleet_size(45479, 25000) == 0,
          "fleet_size = floor((available - reserve) / price): 183459 MB at 25000 -> 6, at 12000 -> 13, 30000 -> 0, the cap, exactly price + reserve -> 1, one MB short -> 0")
    check(admit(100000, 0, 25000, 20480, 0, 6) and not admit(100000, 60000, 25000, 20480, 2, 6) and not admit(100000, 0, 25000, 20480, 6, 6) and admit(45480, 0, 25000, 20480, 0, 6) and not admit(45479, 0, 25000, 20480, 0, 6)
          and admit(100000, 0, 25000, 20480, 5, 6),
          "admit: free - running headroom - own price >= reserve (both edges), and fewer than max_workers running (5 of 6 admits, 6 of 6 does not)")
    check(headroom_mb(25000, 9000) == 16000 and headroom_mb(25000, 30000) == 0.0, "headroom: price minus RSS, never negative")
    check(estimate_mb(0, []) == DEFAULT_EST_MB and estimate_mb(10000, [20000]) == 23000.0 and estimate_mb(30000, [20000]) == 30000.0 and abs(estimate_mb(10000, [0, 8000]) - 10000) < 1e-9 and abs(estimate_mb(10000, [8000, 20000]) - 23000.0) < 1e-9,
          "estimate: the job's own price raised to 1.15 x the highest peak seen, never lowered; zeros ignored")
    check(memory_max_mb(5000) == 16384 and memory_max_mb(25000) == 40000, "memory_max: 1.6 x price, never under 16 GB")
    jobs = {"a.json": {"est_mb": 20000, "d0": "x", "d1": "y"}, "b.json": {"est_mb": 20000, "d0": "x", "d1": "y", "interleaved": True}}
    run1 = {"k1": {"est": 20000, "rss": 5000.0}}
    g = next_start(["a.json", "b.json"], {}, {}, 100000, 20480, 6, 100.0, 0.0, jobs.get)
    check(g and g[0] == "a.json" and g[2] == 20000, "next_start: the first pending job at its price when memory allows")
    check(next_start(["a.json"], {}, {}, 100000, 20480, 6, 44.0, 0.0, jobs.get, ramp_s=45.0) is None and next_start(["a.json"], {}, {}, 100000, 20480, 6, 45.0, 0.0, jobs.get, ramp_s=45.0),
          "next_start: one start per ramp interval (44 s no, 45 s yes at ramp 45)")
    check(next_start([], {}, {}, 100000, 20480, 6, 100.0, 0.0, jobs.get) is None, "next_start: nothing pending, nothing starts")
    check(next_start(["a.json"], run1, {}, 50000, 20480, 6, 100.0, 0.0, jobs.get) is None and next_start(["a.json"], run1, {}, 56000, 20480, 6, 100.0, 0.0, jobs.get),
          "next_start: the running job's unspent headroom (15000 MB) is held back: 50000 - 15000 - 20000 < 20480 no, 56000 - 15000 - 20000 >= 20480 yes")
    check(next_start(["a.json"], {}, {"x|y|ps": [30000.0]}, 40000, 20480, 6, 100.0, 0.0, jobs.get) is None and next_start(["b.json"], {}, {"x|y|ps": [30000.0]}, 60000, 20480, 6, 100.0, 0.0, jobs.get)[2] == 20000,
          "next_start: a peak seen in the SAME family (1.15 x 30000 = 34500) raises the price; the interleaved family is separate")
    check(panic_victim({"k1": {"started": 10.0}, "k2": {"started": 30.0}, "k3": {"started": 20.0}}, 5000.0) == "k2" and panic_victim({"k1": {"started": 10.0}}, 6144.0) is None
          and panic_victim({"k1": {"started": 10.0}}, 6143.0) == "k1" and panic_victim({}, 100.0) is None, "panic_victim: the newest job dies under 6144 MB, not at 6144, nothing running -> None")
    plain = job_command("/r/jobs/x.json", {}, "/r", 20000, use_systemd=False)
    check(plain[:3] == ["nice", "-n", "5"] and plain[-2:] == ["--job", "/r/jobs/x.json"] and ("t614_farm_worker.py" in " ".join(plain)), "job_command without systemd: niced, ends with --job <file>, runs the worker")
    scoped = job_command("/r/jobs/x.json", {}, "/r", 20000, use_systemd=True)
    check(scoped[:4] == ["systemd-run", "--user", "--scope", "--quiet"] and scoped[-len(plain):] == plain, "job_command under systemd-run: a user scope wrapped around the same command")
    check("--slice=nevod-workers.slice" in scoped and "--property=MemoryMax=32000M" in scoped and "--property=MemorySwapMax=0" in scoped and not any("MemoryHigh" in c for c in scoped),
          "job_command: the workers' slice, MemoryMax 1.6 x price, no swap, NO MemoryHigh (a throttled worker crawls silently)")
    check(_family({"d0": "a", "d1": "b"}) != _family({"d0": "a", "d1": "b", "interleaved": True}) and _family({"d0": "a", "d1": "b"}) != _family({"d0": "a", "d1": "c"}), "families: the window and the driver separate the peaks")
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        mi = os.path.join(td, "meminfo")
        with open(mi, "w") as f:
            f.write("MemTotal:  1000 kB\nMemFree:  10 kB\nMemAvailable:  2097152 kB\n")
        check(mem_available_mb(mi) == 2048.0, "mem_available_mb reads MemAvailable in MB")
    check(RESERVE_MB == 20480.0 and PANIC_MB < RESERVE_MB and RAMP_S > 0 and MAX_RETRIES == 2, "constants: the reserve is 20 GB, the panic line is under it")


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)
    t0 = time.time()
    selftest_checks(check)
    if bad:
        for m in bad:
            print("  - " + m)
        print("t614_farm_worker self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t614_farm_worker: OK (%.1f s: canon, the static twin's patch, fleet sizing and admission at their edges, the start rule with ramp and unspent headroom, the panic victim, the worker command)" % (time.time() - t0))
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--job")
    ap.add_argument("--sched", action="store_true")
    ap.add_argument("--root", default=FARM_ROOT)
    ap.add_argument("--max-workers", type=int, default=6)
    ap.add_argument("--reserve-mb", type=float, default=RESERVE_MB)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.job:
        return run_job(a.job)
    if a.sched:
        return sched(a.root, a.max_workers, a.reserve_mb)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
