"""Run the chain stored in a one-line command file: the commands (cut at the token --then) one after another, the chain stops at the first non-zero exit code.

Why. `gated.py LABEL -- cmd1 --then cmd2 ...` waits for the heavy gate and runs the chain, but its WAITING process carries the whole chain in its command line, and the heavy gate counts a process whose command
line names a heavy script. A chain that names heavy scripts therefore blocks every self-gating driver (the t586 null-world pilot) for as long as it waits, while it waits for them: a deadlock found 14.10 04:50
(T595_W2 against the T595_W pilot). The waiter of a chain kept in a FILE names only this script and the file, so it is invisible to the gate and cannot block anyone:

    python -X utf8 scripts/detach_run.py --name T595_W2 -- python -u -X utf8 scripts/gated.py T595_W2 -- python -u -X utf8 scripts/chain_from_file.py logs/T595_W2_cmds.txt
    python -X utf8 scripts/chain_from_file.py --self-test

The commands are split on whitespace (no quoting): paths with spaces do not belong in a chain file.
"""
from __future__ import annotations

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)


def run_file(path: str, runner=None, log=print) -> int:
    """The exit code of the chain in `path` (0 when every command succeeded); 2 = the file is empty or unreadable. `runner(command list) -> int` is injectable."""
    import gated
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        log("[chain] %s: cannot read: %s" % (path, e))
        return 2
    cmd = text.split()
    runner = runner or (lambda c: subprocess.call(c, cwd=ROOT))
    return gated.gated_run(os.path.basename(path), cmd, wait=lambda *a, **k: True, runner=runner, log=log)


def self_test() -> int:
    import tempfile

    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "c.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("a 1 --then\n b --then c 2 3\n")
        calls, logs = [], []
        check(run_file(p, runner=lambda c: calls.append(c) or 0, log=logs.append) == 0 and calls == [["a", "1"], ["b"], ["c", "2", "3"]], calls)       # newlines split like spaces
        check(any("running 2 of 3: b" in x for x in logs) and not any("exited" in x for x in logs), logs)
        calls2, rcs = [], iter([0, 5, 0])
        check(run_file(p, runner=lambda c: calls2.append(c) or next(rcs), log=lambda *_: None) == 5 and calls2 == [["a", "1"], ["b"]], calls2)           # the chain stops at the first failure
        empty = os.path.join(td, "e.txt")
        with open(empty, "w", encoding="utf-8") as f:
            f.write("  \n")
        check(run_file(empty, runner=lambda c: 0, log=lambda *_: None) == 2, "an empty file is exit 2")
        check(run_file(os.path.join(td, "missing.txt"), runner=lambda c: 0, log=lambda *_: None) == 2, "a missing file is exit 2")
        exe = sys.executable.replace("\\", "/")
        with open(p, "w", encoding="utf-8") as f:
            f.write("%s -c pass --then %s -c exit(3)\n" % (exe, exe))
        check(run_file(p, log=lambda *_: None) == 3, "the real runner runs real commands and the failing second one stops the chain with its code")
        with open(p, "w", encoding="utf-8") as f:
            f.write("%s -c pass --then %s -c pass\n" % (exe, exe))
        check(run_file(p, log=lambda *_: None) == 0, "two real commands that succeed")
    print("chain_from_file self-test: OK")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--self-test"]:
        return self_test()
    if len(argv) != 1:
        print(__doc__)
        return 2
    return run_file(argv[0])


if __name__ == "__main__":
    sys.exit(main())
