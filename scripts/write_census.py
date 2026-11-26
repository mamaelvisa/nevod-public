# -*- coding: utf-8 -*-
"""T-568: WHO WRITES TO THE SYSTEM DISK - a census of the bytes written by every process, sampled every minute for a day, against the disk's own counter.

WHY. The SMART counter of the system SSD says 6.1 TB a day (scripts/disk_wear.py); the 14 bot snapshots explain about 4.8 of it (scripts/snapshot_growth.py: 1679 MB every 30 s); the remaining ~1.3 TB a day is
the DIFFERENCE OF TWO MEASURES and attributed to nothing. After T-557 it would be the biggest writer by far (13 times the 0.1 TB a day that spreads the 180 TB rating over five years). A one-minute look at the
counters misleads (writes are bursty: five samples of 2 s said 13 MB/s, a minute said 62.8), so this takes a sample every minute for a day and sums the DELTAS per process.

    python -X utf8 scripts/write_census.py --sample --hours 36 [--interval 60] [--out logs/write_census.jsonl]    # the long run (start it detached: scripts/detach_run.py --name write_census -- ...)
    python -X utf8 scripts/write_census.py --report [--top 12]                                                    # sources, TB a day, share of the disk counter
    python -X utf8 scripts/write_census.py --brief                                                                # one or two lines for the session briefing
    python -X utf8 scripts/write_census.py --self-test

WHAT IT MEASURES AND WHAT IT DOES NOT. The per-process counter is the Windows I/O transfer count: it includes writes that went to a pipe or the network and writes that the file cache absorbed, so a process sum can
fall short of or exceed the disk's counter; the report prints the ratio and never claims more than 'bytes the process wrote'. A process is a (pid, creation time) pair (a pid is reused); a process seen for the first
time contributes nothing for the time before it was seen; a process that ended contributes what it wrote until its last sample. The disk counter is psutil's per-drive write_bytes (the host writes since boot)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(ROOT, "logs", "write_census.jsonl")
DAY = 86400.0


def group_key(name: str, cmdline) -> str:
    """The source a process is counted under: for python the script it runs, otherwise the program name."""
    nm = (name or "?").lower()
    if nm.startswith("python") or nm.startswith("pythonw"):
        for a in (cmdline or []):
            a = str(a).strip('"')
            if a.lower().endswith(".py"):
                return "python:" + os.path.basename(a.replace("\\", "/"))
        return "python:(interactive or -c)"
    return nm


# ------------------------------------------------------------------ sampling
def take_sample(psutil_mod=None, now=None) -> dict:
    """One sample: the time, the per-drive write counters and every process whose write counter is positive (pid, creation time, group, cumulative bytes)."""
    ps = psutil_mod or __import__("psutil")
    now = time.time() if now is None else now
    procs = []
    for p in ps.process_iter(["pid", "name", "create_time", "cmdline"]):
        try:
            wb = p.io_counters().write_bytes
        except Exception:                                    # noqa: BLE001 - a process that vanished or refused is not a row
            continue
        if wb > 0:
            procs.append([p.info["pid"], round(p.info["create_time"], 1), group_key(p.info.get("name"), p.info.get("cmdline")), int(wb)])
    disks = {k: int(v.write_bytes) for k, v in ps.disk_io_counters(perdisk=True).items()}
    return {"t": round(now, 1), "disks": disks, "procs": procs}


def drive_names() -> dict:
    """{'PhysicalDrive1': 'Apacer AS350 256GB', ...} from Windows, once at the start of a run (empty when it cannot be asked)."""
    import subprocess
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-PhysicalDisk | ForEach-Object { '{0}|{1}' -f $_.DeviceId, $_.FriendlyName }"], capture_output=True, text=True, timeout=60)
        out = {}
        for ln in (r.stdout or "").splitlines():
            if "|" in ln:
                dev, name = ln.strip().split("|", 1)
                out["PhysicalDrive" + dev.strip()] = name.strip()
        return out
    except Exception:                                        # noqa: BLE001
        return {}


def run_sampler(out: str, hours: float, interval: float, sleep=time.sleep, sampler=take_sample) -> int:
    os.makedirs(os.path.dirname(out), exist_ok=True)
    end = time.time() + hours * 3600.0
    names = drive_names()
    n = 0
    with open(out, "a", encoding="utf-8") as f:
        f.write(json.dumps({"start": time.time(), "interval": interval, "hours": hours, "drives": names}) + "\n")
        f.flush()
        while time.time() < end:
            f.write(json.dumps(sampler(), separators=(",", ":")) + "\n")
            f.flush()
            n += 1
            sleep(interval)
    return n


# ------------------------------------------------------------------ the sum of deltas
def read_samples(path: str) -> tuple:
    """(header dicts, sample dicts) of a census file; a half-written last line is dropped."""
    heads, samples = [], []
    if not os.path.exists(path):
        return heads, samples
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            (samples if "procs" in d else heads).append(d)
    samples.sort(key=lambda d: d["t"])
    return heads, samples


def summarize(samples: list) -> dict:
    """Per source and per drive: bytes written between the first and the last sample, summed from the deltas of every (pid, creation time) between consecutive samples.
    A process absent from a sample keeps its previous value (the sampler lists only processes with a positive counter, and a counter does not fall); a counter that FALLS is a reused pid with a creation time
    rounded alike - counted as new."""
    if len(samples) < 2:
        return {"span_s": 0.0, "sources": {}, "disks": {}, "n": len(samples)}
    last = {}                                               # (pid, ct) -> cumulative bytes at the previous sample
    total = {}                                              # group -> bytes
    first = samples[0]
    for pid, ct, grp, wb in first["procs"]:
        last[(pid, ct)] = wb
    for s in samples[1:]:
        for pid, ct, grp, wb in s["procs"]:
            key = (pid, ct)
            prev = last.get(key)
            if prev is None:
                last[key] = wb                              # first seen: its past is not ours
                continue
            if wb >= prev:
                total[grp] = total.get(grp, 0) + (wb - prev)
            last[key] = wb
    disks = {}
    for k in samples[-1]["disks"]:
        a, b = first["disks"].get(k), samples[-1]["disks"][k]
        if a is not None and b >= a:
            disks[k] = b - a
    return {"span_s": samples[-1]["t"] - first["t"], "sources": total, "disks": disks, "n": len(samples)}


def render(res: dict, heads: list, top: int = 12) -> list:
    span = res["span_s"]
    if span <= 0:
        return ["перепись записи: меньше двух отсчётов, ждать"]
    names = {}
    for h in heads:
        names.update(h.get("drives") or {})
    scale = DAY / span
    L = ["ПЕРЕПИСЬ ЗАПИСИ (T-568): %.1f ч, %d отсчётов" % (span / 3600.0, res["n"])]
    for k, v in sorted(res["disks"].items()):
        L.append("  диск %s (%s): %.2f ТБ в сутки по счётчику системы" % (k, names.get(k, "?"), v * scale / 1e12))
    tot_proc = sum(res["sources"].values())
    L.append("  процессы суммой: %.2f ТБ в сутки (счётчик процесса включает трубы, сеть и кэш: к диску сходится не обязана)" % (tot_proc * scale / 1e12))
    L.append("  %-34s %10s %7s" % ("источник", "ТБ в сутки", "доля"))
    for grp, b in sorted(res["sources"].items(), key=lambda kv: -kv[1])[:top]:
        L.append("  %-34s %10.3f %6.0f%%" % (grp[:34], b * scale / 1e12, 100.0 * b / tot_proc if tot_proc else 0.0))
    return L


# ------------------------------------------------------------------ self-test
def self_test() -> int:
    import tempfile
    n = 0

    def check(c, m):
        nonlocal n
        n += 1
        assert c, m
    check(group_key("python.exe", ["python", "-X", "utf8", "C:\\x\\scripts\\live_bot_demo.py", "--config", "a.json"]) == "python:live_bot_demo.py", "python by script")
    check(group_key("Python.exe", ["python", "-c", "print(1)"]) == "python:(interactive or -c)", "python -c")
    check(group_key("chrome.exe", ["chrome.exe", "--type=renderer"]) == "chrome.exe", "other programs by name")
    GB = 10 ** 9
    s = [
        {"t": 0.0, "disks": {"D1": 100 * GB}, "procs": [[1, 10.0, "python:a.py", 5 * GB], [2, 11.0, "x.exe", 1 * GB]]},
        {"t": 600.0, "disks": {"D1": 110 * GB}, "procs": [[1, 10.0, "python:a.py", 8 * GB], [2, 11.0, "x.exe", 1 * GB], [3, 12.0, "y.exe", 4 * GB]]},
        # pid 3 first seen above (its 4 GB are not ours), now +2 GB; pid 2 is silent (unchanged, and omitted); pid 1 +1 GB;
        # pid 1 is then REUSED by a new process (another creation time) that starts at 0.5 GB: its first sighting counts for nothing
        {"t": 1200.0, "disks": {"D1": 125 * GB}, "procs": [[1, 10.0, "python:a.py", 9 * GB], [3, 12.0, "y.exe", 6 * GB], [1, 20.0, "python:b.py", GB // 2]]},
        {"t": 1800.0, "disks": {"D1": 130 * GB}, "procs": [[1, 20.0, "python:b.py", 2 * GB], [3, 12.0, "y.exe", 6 * GB]]},
    ]
    r = summarize(s)
    check(abs(r["span_s"] - 1800.0) < 1e-9 and r["n"] == 4, r)
    check(r["sources"].get("python:a.py") == 4 * GB, "a.py: +3 then +1 GB, got %r" % r["sources"].get("python:a.py"))
    check(r["sources"].get("y.exe") == 2 * GB, "y.exe: first sighting free, then +2 GB, got %r" % r["sources"].get("y.exe"))
    check(r["sources"].get("python:b.py") == int(1.5 * GB), "a reused pid is a new process: its first sighting free, then +1.5 GB, got %r" % r["sources"].get("python:b.py"))
    check("x.exe" not in r["sources"] or r["sources"]["x.exe"] == 0, "a silent process adds nothing")
    check(r["disks"]["D1"] == 30 * GB, r["disks"])
    lines = render(r, [{"drives": {"D1": "Test SSD"}}], top=3)
    check("1.0 ч" not in lines[0] and "0.5 ч" in lines[0] and "4 отсчётов" in lines[0], lines[0])
    per_day = 30 * GB * DAY / 1800.0 / 1e12
    check("%.2f ТБ в сутки по счётчику системы" % per_day in lines[1] and "Test SSD" in lines[1], lines[1])
    check(lines[4].split()[0] == "источник" or lines[5].split()[0].startswith("python:a.py") or any("python:a.py" in x for x in lines), lines)
    check(render({"span_s": 0.0, "sources": {}, "disks": {}, "n": 1}, []) == ["перепись записи: меньше двух отсчётов, ждать"], "too few samples")
    # a counter that FALLS inside one (pid, ct) is not counted as a negative delta
    s2 = [{"t": 0.0, "disks": {}, "procs": [[7, 1.0, "z.exe", 5 * GB]]}, {"t": 60.0, "disks": {}, "procs": [[7, 1.0, "z.exe", 1 * GB]]}, {"t": 120.0, "disks": {}, "procs": [[7, 1.0, "z.exe", 3 * GB]]}]
    check(summarize(s2)["sources"].get("z.exe") == 2 * GB, summarize(s2)["sources"])
    # the sampler and the file: a half-written last line is dropped, headers and samples are told apart
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "census.jsonl")
        calls = []

        def fake_sampler():
            calls.append(1)
            return {"t": 1000.0 + 60.0 * len(calls), "disks": {"D1": GB * len(calls)}, "procs": [[1, 1.0, "q.exe", GB * len(calls)]]}
        ticks = {"n": 0}

        def fake_sleep(sec):
            ticks["n"] += 1
        t_end = time.time() + 0.0
        # run for a fixed number of fake samples by shrinking the window: hours tiny and a sampler that burns the window after 3 calls
        import types
        real_time = time.time
        state = {"i": 0}

        def fake_time():
            state["i"] += 1
            return real_time() if state["i"] == 1 else real_time() + (0 if len(calls) < 3 else 10 ** 6)
        mod_time = time.time
        time.time = fake_time
        try:
            cnt = run_sampler(path, 1.0, 60.0, sleep=fake_sleep, sampler=fake_sampler)
        finally:
            time.time = mod_time
        check(cnt == 3 and len(calls) == 3, (cnt, len(calls)))
        with open(path, "a", encoding="utf-8") as f:
            f.write('{"t": 5000.0, "procs": [[1, 1.0, "q.exe", ')            # a torn last line
        heads, samples = read_samples(path)
        check(len(heads) == 1 and len(samples) == 3 and heads[0]["interval"] == 60.0, (len(heads), len(samples)))
        check(summarize(samples)["sources"].get("q.exe") == 2 * GB, summarize(samples)["sources"])
    # the real counters answer: one sample of this very machine has this process in it
    try:
        smp = take_sample()
        check(any(p[0] == os.getpid() for p in smp["procs"]) or smp["procs"], "a real sample lists processes")
        check(isinstance(smp["disks"], dict), "a real sample has the per-drive counters")
    except ImportError:
        pass
    print("write_census self-test: OK (%d checks)" % n)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--hours", type=float, default=36.0)
    ap.add_argument("--interval", type=float, default=60.0)
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.sample:
        run_sampler(a.out, a.hours, a.interval)
        return 0
    heads, samples = read_samples(a.out)
    lines = render(summarize(samples), heads, a.top)
    print("\n".join(lines[:3] if a.brief else lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
