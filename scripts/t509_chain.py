# -*- coding: utf-8 -*-
"""T-509 CHAIN FOR ONE LEG: wait until the Dukascopy data of the leg is READY, then the judged mini-run, then the local early/mid runs - one step at a time, resumable, no babysitting.

WHY. The rank-transfer pipeline of a new leg (scripts/t509_rank_transfer.py) is four commands, two of which wait for data that arrives hours later (the download of EURUSD takes about a day).
Done by hand at the pace of a download that is a vigil, and the mini-run (the constitution: after any new path a mini-run BEFORE the long one) would be forgotten or run late. This chain does the
waiting and the order: candidates and the farm run on our tape do not need the old data and are launched by hand first (--candidates, --farm); the chain starts at the moment the orchestrator
(scripts/t508_extra_legs.py) reports the leg READY (nothing to download, nothing to glue or sign, no run of its own left, the common mid window present) and then runs
    --mini LEG            the judged mini-run: the no-op patch must reproduce the champion's own numbers to the unit (rc 0 or the chain stops)
    --run LEG --workers 2 all candidate runs on early and mid (rc 3 = some run failed: asked once more, the finished runs are kept)
It does NOT write the report: the report is the last command and belongs with the finding (`--report`).

    python -X utf8 scripts/detach_run.py --name T509_EURUSD_chain -- python -u -X utf8 scripts/t509_chain.py EURUSD
    python -X utf8 scripts/t509_chain.py --self-test
"""
# table:ok - an orchestrator, no run results
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
STATUS_RE = re.compile(r"^\s*(?P<leg>\w+)\s+не хватает\s+(?P<missing>\d+)\s+мес\.;\s+склеить/подписать шагов\s+(?P<glue>\d+);\s+прогонов осталось\s+(?P<runs>\d+).*?общий mid\s+(?P<mid>есть|ещё нет)", re.M)


def leg_ready(status_text: str, leg: str) -> bool:
    """True when the orchestrator's status line of `leg` says: no month missing, no step to glue or sign, no run left, the common mid window present."""
    for m in STATUS_RE.finditer(status_text):
        if m.group("leg") == leg:
            return m.group("missing") == "0" and m.group("glue") == "0" and m.group("runs") == "0" and m.group("mid") == "есть"
    return False


def _sh(args: list, log) -> int:
    log("[chain] $ %s" % " ".join(args))
    return subprocess.call([PY, "-X", "utf8"] + args, cwd=ROOT)


def chain(leg: str, poll: float = 600.0, status=None, sh=None, sleep=time.sleep, log=print, max_wait_h: float = 72.0, clock=time.time, gate=None) -> int:
    """0 = the runs of the leg are complete (the report is next, by hand); 2 = the mini-run refused; 3 = runs still failing after the retry; 4 = the data never became ready in max_wait_h;
    5 = another heavy lab job never freed the machine (T-540: before the mini-run and before every --run attempt the chain waits on scripts/heavy_gate.py - one heavy driver at a time)."""
    status = status or (lambda: subprocess.run([PY, "-X", "utf8", os.path.join("scripts", "t508_extra_legs.py"), "--status"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout)
    sh = sh or (lambda a: _sh(a, log))
    if gate is None:
        import heavy_gate
        gate = lambda label: heavy_gate.wait_until_free(label, log=log)      # noqa: E731
    t0, last = clock(), None
    while not leg_ready(status(), leg):
        msg = "[chain] %s: данные ещё не готовы" % leg
        if msg != last:
            log(msg)
            last = msg
        if clock() - t0 > max_wait_h * 3600.0:
            log("[chain] %s: данные не стали готовы за %.0f ч" % (leg, max_wait_h))
            return 4
        sleep(poll)
    log("[chain] %s: ДАННЫЕ ГОТОВЫ, мини-прогон" % leg)
    if not gate("T509 %s мини-прогон" % leg):
        return 5
    if sh([os.path.join("scripts", "t509_rank_transfer.py"), "--mini", leg]) != 0:
        log("[chain] %s: мини-прогон не принят, длинные прогоны не запускаются" % leg)
        return 2
    for attempt in (1, 2):
        if not gate("T509 %s прогоны early и mid, попытка %d" % (leg, attempt)):
            return 5
        rc = sh([os.path.join("scripts", "t509_rank_transfer.py"), "--run", leg, "--workers", "2"])
        log("[chain] %s: прогоны early и mid, попытка %d, код %d" % (leg, attempt, rc))
        if rc == 0:
            log("[chain] %s: ПРОГОНЫ ГОТОВЫ. Дальше (руками, вместе с выводом): scripts/t509_rank_transfer.py --report <десять пар> --write docs/reports/T509_rank_transfer.txt" % leg)
            return 0
    return 3


def self_test() -> int:
    ready = "  EURUSD  не хватает 0 мес.; склеить/подписать шагов 0; прогонов осталось 0 (готовых к запуску 0); общий mid есть\n"
    waiting = "  EURUSD  не хватает 118 мес.; склеить/подписать шагов 6; прогонов осталось 3 (готовых к запуску 0); общий mid ещё нет\n"
    assert leg_ready(ready, "EURUSD") and not leg_ready(waiting, "EURUSD") and not leg_ready(ready, "AUDCAD") and not leg_ready("", "EURUSD")
    for part in (ready.replace("мес.; склеить/подписать шагов 0", "мес.; склеить/подписать шагов 2"), ready.replace("осталось 0", "осталось 1"), ready.replace("есть", "ещё нет"), ready.replace("не хватает 0", "не хватает 5")):
        assert not leg_ready(part, "EURUSD"), part
    logs, calls = [], []
    # waits two polls, then the mini-run and the runs
    seq = iter([waiting, waiting, ready])
    rc = chain("EURUSD", status=lambda: next(seq), sh=lambda a: (calls.append(a) or 0), sleep=lambda s: None, log=logs.append, gate=lambda label: True)
    assert rc == 0 and len(calls) == 2 and calls[0][1:] == ["--mini", "EURUSD"] and calls[1][1:] == ["--run", "EURUSD", "--workers", "2"], (rc, calls)
    assert sum(1 for x in logs if "ещё не готовы" in x) == 1, logs                    # the waiting line is printed once, not at every poll
    # a refused mini-run stops the chain before any long run
    calls.clear()
    rc = chain("EURUSD", status=lambda: ready, sh=lambda a: (calls.append(a) or (1 if "--mini" in a else 0)), sleep=lambda s: None, log=lambda m: None, gate=lambda label: True)
    assert rc == 2 and len(calls) == 1, (rc, calls)
    # a failing run is asked once more, a second failure is reported
    calls.clear()
    rc = chain("EURUSD", status=lambda: ready, sh=lambda a: (calls.append(a) or (3 if "--run" in a else 0)), sleep=lambda s: None, log=lambda m: None, gate=lambda label: True)
    assert rc == 3 and sum(1 for a in calls if "--run" in a) == 2, (rc, calls)
    calls.clear()
    results = iter([0, 3, 0])                                                         # mini ok, first run fails, the retry succeeds
    rc = chain("EURUSD", status=lambda: ready, sh=lambda a: (calls.append(a) or next(results)), sleep=lambda s: None, log=lambda m: None, gate=lambda label: True)
    assert rc == 0 and len(calls) == 3, (rc, calls)
    # data that never becomes ready ends the wait
    t = [0.0]
    rc = chain("EURUSD", status=lambda: waiting, sh=lambda a: 0, sleep=lambda s: t.__setitem__(0, t[0] + s), log=lambda m: None, max_wait_h=1.0, poll=600.0, clock=lambda: t[0], gate=lambda label: True)
    assert rc == 4, rc
    # T-540: the gate is passed BEFORE the mini-run and before EVERY --run attempt; a gate that gives up stops the chain with 5 and nothing is started
    order = []
    results = iter([0, 3, 0])
    rc = chain("EURUSD", status=lambda: ready, sh=lambda a: (order.append(a[1]) or next(results)), sleep=lambda s: None, log=lambda m: None, gate=lambda label: (order.append("gate") or True))
    assert rc == 0 and order == ["gate", "--mini", "gate", "--run", "gate", "--run"], order
    order.clear()
    rc = chain("EURUSD", status=lambda: ready, sh=lambda a: (order.append(a[1]) or 0), sleep=lambda s: None, log=lambda m: None, gate=lambda label: (order.append("gate") or False))
    assert rc == 5 and order == ["gate"], (rc, order)
    order.clear()
    verdicts = iter([True, True, False])                                              # mini passes the gate, the first run passes, the retry is refused
    rc = chain("EURUSD", status=lambda: ready, sh=lambda a: (order.append(a[1]) or (3 if "--run" in a else 0)), sleep=lambda s: None, log=lambda m: None, gate=lambda label: next(verdicts))
    assert rc == 5 and order == ["--mini", "--run"], (rc, order)
    print("самопроверка t509_chain: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("leg", nargs="?")
    ap.add_argument("--poll", type=float, default=600.0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.leg:
        ap.error("the leg is required")
    return chain(a.leg, poll=a.poll)


if __name__ == "__main__":
    sys.exit(main())
