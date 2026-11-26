# -*- coding: utf-8 -*-
"""WAIT FOR A DETACHED JOB TO FINISH, THEN RUN THE NEXT ONES - the night's queue as a file, not as my memory.

The detached runs of scripts/detach_run.py leave a marker (logs/detached/<name>.marker.json) that the wrapper deletes ONLY when the run ended with code 0. So 'the marker is gone' means 'finished
clean'; a marker that stays while no process is alive means 'died or failed' and the queue does NOT go on (it says so in its log). The plan is a JSON file so that no quoting of nested command
lines is needed: {"job": "T531_full", "then": [{"cmd": ["python", "-X", "utf8", "scripts/x.py", "--report"], "name": "report", "needs": ["logs/T536_mini.log:ПУТЬ СРАБОТАЛ"]}, ...]}.
`needs` = 'file:text' conditions checked right before the step (the step is SKIPPED, loudly, when the text is not in the file): a long run waits for the judged mini-run, not for my good intentions.
The wait for the JOB has a ceiling: 14 h by default, `"max_wait_h"` in the plan changes it, and the queue says the ceiling once when it starts to wait (06.10: a queue behind a 17-hour campaign was written with the default and would have
given up at 14 h without running a step; a queue that must outlast a long job waits on the heavy gate instead, `"job"` of a marker that does not exist and `"heavy": true` on the steps).
`heavy: true` (T-540) = the step first waits until no OTHER heavy lab driver or worker is computing here (scripts/heavy_gate.py): the machine holds one at a time, 80 GB do not cover two tape loads.

    python -X utf8 scripts/detach_run.py --name T531_after -- python -u -X utf8 scripts/after_job.py --plan logs/chains/T531_after.json
    python -X utf8 scripts/after_job.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKERS = os.path.join(ROOT, "logs", "detached")


def marker_path(job: str, markers: str = MARKERS) -> str:
    return os.path.join(markers, "%s.marker.json" % job)


def job_state(job: str, markers: str = MARKERS, alive=None) -> str:
    """'done' (no marker: the wrapper deleted it after a clean exit), 'running' (marker and a live process), 'failed' (marker and no live process). `alive(marker_dict) -> bool` is injectable."""
    p = marker_path(job, markers)
    if not os.path.exists(p):
        return "done"
    try:
        with io.open(p, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return "running"
    check = alive or _alive
    return "running" if check(m) else "failed"


def _alive(marker: dict) -> bool:
    """The liveness of detach_run itself (its marker_alive looks for the command line among the live processes: a marker whose pid is still unknown is judged by its argv)."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import detach_run
        return bool(detach_run.marker_alive(marker, detach_run.live_cmdlines()))
    except Exception:                                  # noqa: BLE001
        return True                                    # when in doubt the job is still running: a queue that goes on too early is worse than one that waits


def needs_ok(needs: list, root: str = ROOT) -> tuple:
    """(ok, why) for 'file:text' conditions: every file exists and holds the text."""
    for n in needs or []:
        path, _, text = n.partition(":")
        full = path if os.path.isabs(path) else os.path.join(root, path)
        try:
            with io.open(full, encoding="utf-8", errors="replace") as f:
                if text not in f.read():
                    return False, "в %s нет текста %r" % (path, text)
        except OSError:
            return False, "нет файла %s" % path
    return True, ""


def _default_gate(log):
    """T-540: a step with "heavy": true waits until no OTHER heavy lab driver or worker is computing on this machine (scripts/heavy_gate.py)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import heavy_gate
    return lambda label: heavy_gate.wait_until_free(label, log=log)


DEFAULT_MAX_WAIT_H = 14.0


def run_plan(plan: dict, log=print, sleep=time.sleep, poll: float = 30.0, max_wait: float | None = None, runner=None, state=job_state, root: str = ROOT, gate=None) -> int:
    """Wait for plan['job'], then run plan['then'] one after another. 0 = all steps ran (skipped ones are reported), 2 = the job failed or a step returned non-zero, 3 = waited too long.
    A step with "heavy": true first passes the gate (T-540); a gate that never frees the machine skips the step loudly and counts it as failed."""
    runner = runner or (lambda cmd: subprocess.run(cmd, cwd=root).returncode)
    if max_wait is None:
        max_wait = float(plan.get("max_wait_h", DEFAULT_MAX_WAIT_H)) * 3600.0
    waited = 0.0
    said = False
    while True:
        st = state(plan["job"])
        if st == "done":
            break
        if st == "failed":
            log("[after_job] %s не закончилась чисто (маркер есть, процесса нет): очередь НЕ идёт" % plan["job"])
            return 2
        if not said:
            log("[after_job] жду %s (маркер есть); потолок ожидания %.1f ч, потом очередь останавливается (ключ плана max_wait_h)" % (plan["job"], max_wait / 3600.0))
            said = True
        if waited >= max_wait:
            log("[after_job] ждали %s дольше %.0f с - стоп" % (plan["job"], max_wait))
            return 3
        sleep(poll)
        waited += poll
    log("[after_job] %s закончилась чисто, очередь из %d шагов" % (plan["job"], len(plan.get("then", []))))
    bad = 0
    for step in plan.get("then", []):
        name = step.get("name") or " ".join(step["cmd"][:4])
        ok, why = needs_ok(step.get("needs"), root)
        if not ok:
            log("[after_job] шаг '%s' ПРОПУЩЕН: %s" % (name, why))
            bad += 1
            continue
        if step.get("heavy"):
            gate = gate or _default_gate(log)
            if not gate(name):
                log("[after_job] шаг '%s' ПРОПУЩЕН: машина занята другим тяжёлым счётом" % name)
                bad += 1
                continue
        t0 = time.time()
        rc = runner(step["cmd"])
        log("[after_job] шаг '%s': код %s, %.1f мин" % (name, rc, (time.time() - t0) / 60.0))
        bad += 0 if rc == 0 else 1
    return 0 if bad == 0 else 2


def self_test() -> int:
    import tempfile

    def no_gate(label):                                # a step without "heavy" must never reach the gate (a gate here would wait on the real machine)
        raise AssertionError("a light step touched the gate: %s" % label)

    d = tempfile.mkdtemp(prefix="after_job_")
    mk = os.path.join(d, "detached")
    os.makedirs(mk)
    # job_state: no marker = done; a marker with a live pid = running; with a dead pid = failed; an unknown pid is not 'failed'
    assert job_state("J", mk) == "done"
    with io.open(marker_path("J", mk), "w", encoding="utf-8") as f:
        json.dump({"pid": 111}, f)
    assert job_state("J", mk, alive=lambda m: True) == "running" and job_state("J", mk, alive=lambda m: False) == "failed"
    with io.open(marker_path("J", mk), "w", encoding="utf-8") as f:
        json.dump({"pid": None}, f)
    assert job_state("J", mk) == "running"
    # needs_ok: file and text conditions
    nf = os.path.join(d, "mini.log")
    with io.open(nf, "w", encoding="utf-8") as f:
        f.write("мини-прогон: ПУТЬ СРАБОТАЛ\n")
    assert needs_ok(["mini.log:ПУТЬ СРАБОТАЛ"], d)[0] and not needs_ok(["mini.log:ЕСТЬ ПРОВАЛЫ"], d)[0] and not needs_ok(["none.log:x"], d)[0] and needs_ok([], d)[0] and needs_ok(None, d)[0]
    # run_plan: waits while running, then runs the steps in order, skips a step whose condition fails, counts a failing step
    states = iter(["running", "running", "done"])
    ran, logs = [], []
    plan = {"job": "J", "then": [{"cmd": ["a"], "name": "first"}, {"cmd": ["b"], "needs": ["mini.log:ЕСТЬ ПРОВАЛЫ"], "name": "guarded"}, {"cmd": ["c"], "name": "third"}]}
    slept = []
    rc = run_plan(plan, log=logs.append, sleep=lambda s: slept.append(s), poll=5.0, runner=lambda cmd: ran.append(cmd[0]) or (1 if cmd[0] == "c" else 0), state=lambda j: next(states), root=d, gate=no_gate)
    assert ran == ["a", "c"] and rc == 2 and slept == [5.0, 5.0], (ran, rc, slept)
    assert any("ПРОПУЩЕН" in x and "guarded" in x for x in logs)
    # a failed job stops the queue; a clean queue returns 0; waiting too long returns 3
    ran2 = []
    assert run_plan(plan, log=lambda *a: None, state=lambda j: "failed", runner=lambda c: ran2.append(c) or 0, root=d, gate=no_gate) == 2 and ran2 == []
    ok_plan = {"job": "J", "then": [{"cmd": ["a"]}]}
    assert run_plan(ok_plan, log=lambda *a: None, state=lambda j: "done", runner=lambda c: 0, root=d, gate=no_gate) == 0
    assert run_plan(ok_plan, log=lambda *a: None, state=lambda j: "running", sleep=lambda s: None, poll=10.0, max_wait=30.0, runner=lambda c: 0, root=d, gate=no_gate) == 3
    # the ceiling of the wait: 14 h unless the plan says otherwise ("max_wait_h"), said once when the wait begins
    sl, lg = [], []
    assert run_plan(ok_plan, log=lg.append, state=lambda j: "running", sleep=sl.append, poll=25200.0, runner=lambda c: 0, root=d, gate=no_gate) == 3 and sl == [25200.0, 25200.0], sl
    assert sum("потолок ожидания 14.0 ч" in x for x in lg) == 1 and sum("жду J" in x for x in lg) == 1, lg
    sl, lg = [], []
    assert run_plan(dict(ok_plan, max_wait_h=1), log=lg.append, state=lambda j: "running", sleep=sl.append, poll=1800.0, runner=lambda c: 0, root=d, gate=no_gate) == 3 and sl == [1800.0, 1800.0], sl
    assert any("потолок ожидания 1.0 ч" in x for x in lg), lg
    sl = []
    assert run_plan(dict(ok_plan, max_wait_h=20), log=lambda *a: None, state=lambda j: "running", sleep=sl.append, poll=18000.0, runner=lambda c: 0, root=d, gate=no_gate) == 3 and sl == [18000.0] * 4, sl
    assert run_plan(ok_plan, log=lg.append, state=lambda j: "done", runner=lambda c: 0, root=d, gate=no_gate) == 0 and sum("потолок ожидания" in x for x in lg) == 1, "a finished job says nothing about a ceiling"
    st3 = iter(["running", "running", "running", "done"])
    assert run_plan(ok_plan, log=lambda *a: None, state=lambda j: next(st3), sleep=lambda s: None, poll=10.0, max_wait=5.0, runner=lambda c: 0, root=d, gate=no_gate) == 3, "an explicit max_wait beats the plan and the default"
    # T-540 gate: a heavy step passes the gate BEFORE it runs, a light step never touches the gate, a gate that gives up skips the step loudly and the queue counts it as failed
    order, logs3 = [], []
    hv = {"job": "J", "then": [{"cmd": ["h"], "name": "heavy step", "heavy": True}, {"cmd": ["l"], "name": "light step"}]}
    rc = run_plan(hv, log=logs3.append, state=lambda j: "done", runner=lambda c: order.append(("run", c[0])) or 0, root=d, gate=lambda label: order.append(("gate", label)) or True)
    assert rc == 0 and order == [("gate", "heavy step"), ("run", "h"), ("run", "l")], order
    order.clear()
    rc = run_plan(hv, log=logs3.append, state=lambda j: "done", runner=lambda c: order.append(("run", c[0])) or 0, root=d, gate=lambda label: order.append(("gate", label)) or False)
    assert rc == 2 and order == [("gate", "heavy step"), ("run", "l")], order
    assert any("ПРОПУЩЕН" in x and "heavy step" in x and "занята" in x for x in logs3), logs3
    print("after_job self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", help="JSON file: {job, then: [{cmd, name, needs}]}")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        with io.open(a.plan, encoding="utf-8") as f:
            return run_plan(json.load(f))
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
