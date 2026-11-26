"""T-594: run a command AFTER the heavy gate is free - a launcher for the drivers that do not wait for the gate themselves.

scripts/heavy_gate.py holds ONE heavy tick driver on this machine (T-540). The pilot drivers of the null worlds (t586) and the foreign runs (t588) call wait_until_free() by themselves;
scripts/t514_lever_tournament.py does not: started beside a running driver it makes three heavy processes at once (22:25 on 12.10, stopped by hand after a minute). This launcher is the
missing wait: it blocks until nobody else is counting, then runs the command with the same console and returns its exit code.

    python -X utf8 scripts/gated.py LABEL [--poll 60] [--max-wait-h 48] -- COMMAND ARGS... [--then COMMAND ARGS...]...
    python -X utf8 scripts/detach_run.py --name T594_x -- python -u -X utf8 scripts/gated.py T594_x -- python -u -X utf8 scripts/t514_lever_tournament.py --run EURCAD --arms noop,age365 --eras early

`--then` chains commands: the gate is awaited ONCE, the commands run one after another, the chain stops at the first non-zero exit code (every driver of the chain resumes by itself, so a stopped
chain is started again with the same line).
Two launchers that both wait for the same gate can start together when it frees (the gate has no queue): start them one at a time or chain the commands in one wrapper.
Exit codes: the command's own; 3 = the gate did not free within --max-wait-h; 2 = no command.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def split_chain(cmd: list) -> list:
    """[[command], [command]...] out of one argument list cut at the token --then; empty parts are dropped."""
    parts, cur = [], []
    for x in cmd:
        if x == "--then":
            parts.append(cur)
            cur = []
        else:
            cur.append(x)
    parts.append(cur)
    return [p for p in parts if p]


def gated_run(label: str, cmd: list, poll: float = 60.0, max_wait_h: float = 48.0, wait=None, runner=None, log=print) -> int:
    """Wait for the heavy gate (injectable) ONCE, run the commands of `cmd` (one command, or several cut at --then; injectable runner returning the exit code) one after another, return the exit code
    of the first command that fails or 0. 2 = empty command, 3 = the gate did not free."""
    chain = split_chain(cmd)
    if not chain:
        log("[gated] %s: no command after --" % label)
        return 2
    if wait is None:
        import heavy_gate as HG
        wait = HG.wait_until_free
    if not wait(label, poll=poll, max_wait_h=max_wait_h, log=log):
        return 3
    runner = runner or (lambda c: subprocess.call(c))
    for i, one in enumerate(chain, 1):
        log("[gated] %s: running %d of %d: %s" % (label, i, len(chain), " ".join(one)))
        rc = int(runner(one))
        if rc != 0:
            log("[gated] %s: command %d of %d exited %d - the chain stops" % (label, i, len(chain), rc))
            return rc
    return 0


def self_test() -> int:
    calls = []
    waits = []

    def fake_wait_ok(label, poll=60.0, max_wait_h=48.0, log=print):
        waits.append((label, poll, max_wait_h))
        return True

    def fake_wait_no(label, poll=60.0, max_wait_h=48.0, log=print):
        waits.append((label, poll, max_wait_h))
        return False
    logs = []
    assert gated_run("L", ["echo", "x"], poll=5.0, max_wait_h=2.0, wait=fake_wait_ok, runner=lambda c: calls.append(c) or 7, log=logs.append) == 7, "the exit code of the command comes back"
    assert calls == [["echo", "x"]] and waits == [("L", 5.0, 2.0)] and any("running 1 of 1: echo x" in x for x in logs), (calls, waits, logs)
    # a chain: one wait, the commands in order, the first failure stops it and its code comes back
    calls.clear()
    waits.clear()
    rcs = iter([0, 4, 0])
    assert gated_run("C", ["a", "1", "--then", "b", "--then", "c"], wait=fake_wait_ok, runner=lambda c: calls.append(c) or next(rcs), log=logs.append) == 4
    assert calls == [["a", "1"], ["b"]] and len(waits) == 1 and any("command 2 of 3 exited 4" in x for x in logs), (calls, waits, logs)
    calls.clear()
    assert gated_run("C", ["a", "--then", "b"], wait=fake_wait_ok, runner=lambda c: calls.append(c) or 0, log=logs.append) == 0 and calls == [["a"], ["b"]]
    assert split_chain(["--then", "a", "--then", "--then", "b", "x", "--then"]) == [["a"], ["b", "x"]] and split_chain([]) == [] and split_chain(["--then"]) == []
    calls.clear()
    calls.clear()
    assert gated_run("L", ["echo"], wait=fake_wait_no, runner=lambda c: calls.append(c) or 0, log=logs.append) == 3 and calls == [], "the gate did not free: nothing runs, exit 3"
    assert gated_run("L", [], wait=fake_wait_ok, runner=lambda c: calls.append(c) or 0, log=logs.append) == 2 and calls == [], "no command: exit 2"
    # a real process through the real runner, the gate faked as free
    rc = gated_run("L", [sys.executable, "-c", "import sys; sys.exit(5)"], wait=fake_wait_ok, log=lambda *_a: None)
    assert rc == 5, rc
    ns, cmd = parse(["T1", "--poll", "7", "--max-wait-h", "3", "--", "python", "-c", "pass", "--poll", "9"])
    assert ns.label == "T1" and ns.poll == 7.0 and ns.max_wait_h == 3.0 and cmd == ["python", "-c", "pass", "--poll", "9"], (ns, cmd)
    import inspect
    dflt = inspect.signature(gated_run).parameters
    assert dflt["poll"].default == 60.0 and dflt["max_wait_h"].default == 48.0 and parse(["X"])[0].poll == 60.0 and parse(["X"])[0].max_wait_h == 48.0, "the defaults: poll a minute, ceiling two days"
    ns2, cmd2 = parse(["--self-test"])
    assert ns2.self_test and cmd2 == [] and ns2.label == "gated" and parse(["X"])[1] == []
    print("gated self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("label", nargs="?", default="gated")
    ap.add_argument("--poll", type=float, default=60.0)
    ap.add_argument("--max-wait-h", type=float, default=48.0)
    ap.add_argument("--self-test", action="store_true")
    return ap


def parse(argv):
    """(options, command): everything after the first `--` is the command and is never read as an option of this launcher."""
    argv = list(argv)
    cut = argv.index("--") if "--" in argv else len(argv)
    return build_parser().parse_args(argv[:cut]), argv[cut + 1:]


def main(argv=None) -> int:
    a, cmd = parse(sys.argv[1:] if argv is None else argv)
    if a.self_test:
        return self_test()
    return gated_run(a.label, cmd, poll=a.poll, max_wait_h=a.max_wait_h)


if __name__ == "__main__":
    sys.exit(main())
