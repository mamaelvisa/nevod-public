# -*- coding: utf-8 -*-
"""The pre-commit gate must hold when the READER of its output leaves early (T-560, 2026-10-06).

`git commit ... | head -50` made a commit with a RED preflight: commit 513eb283 (T-558) went in with the provenance check red. The mechanism, reproduced on a
scratch repository: the reader closes the pipe the hook prints into, the hook's shell is killed by SIGPIPE on its first `echo` after the preflight's red status,
BEFORE its `exit 1`, and git counts a hook killed by SIGPIPE as a pass. The versioned hook (scripts/hooks/pre-commit) now starts with `trap '' PIPE`, so the
`echo` merely fails and the script reaches its exit status.

What is pinned here:

* a red preflight refuses the commit when the reader reads to the end (the baseline);
* the same when the reader closes the pipe after 50 lines (what `| head -50` does) - proved against a NEGATIVE CONTROL: the identical hook without the trap must be
  defeated on this platform, otherwise a pass here would prove nothing and the test skips instead of passing;
* the trap sits before the preflight call (moving it below turns the protection off).

Every git call runs in a scrubbed environment (scripts/gitenv.py): the guard tests run from the post-commit hook, where GIT_DIR names the REAL repository.
"""
import os
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from gitenv import clean_env  # noqa: E402

HOOK = os.path.join(ROOT, "scripts", "hooks", "pre-commit")
TRAP = "trap '' PIPE\n"

#: a preflight that is always red and keeps writing after a reader has gone (the late block meets a closed pipe)
FAKE_PREFLIGHT = """import sys, time
for i in range(60):
    print("[OK ] early check %d" % i)
sys.stdout.flush()
time.sleep(2.5)
for i in range(60):
    try:
        print("[OK ] late check %d" % i)
        sys.stdout.flush()
    except Exception:
        break
sys.exit(1)
"""

needs_sh = pytest.mark.skipif(shutil.which("sh") is None or shutil.which("git") is None, reason="the hook is a POSIX sh script run by git")


def _hook_text() -> str:
    with open(HOOK, encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def _git(repo: str, *args: str):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, env=clean_env())


def _scratch(base, hook_text: str) -> str:
    """A scratch repository with one commit, the given hook installed and one staged file waiting to be committed."""
    repo = str(base)
    os.makedirs(os.path.join(repo, "scripts"))
    subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True, env=clean_env())
    for key, val in (("user.email", "t@example.com"), ("user.name", "tester"), ("core.autocrlf", "false")):
        assert _git(repo, "config", key, val).returncode == 0
    with open(os.path.join(repo, "scripts", "preflight.py"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(FAKE_PREFLIGHT)
    with open(os.path.join(repo, "a.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("a\n")
    assert _git(repo, "add", "a.txt").returncode == 0
    first = _git(repo, "commit", "-q", "-m", "init")                       # no hook yet
    assert first.returncode == 0, first.stderr
    hook = os.path.join(repo, ".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(hook_text)
    os.chmod(hook, 0o755)
    with open(os.path.join(repo, "b.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("b\n")
    assert _git(repo, "add", "b.txt").returncode == 0
    return repo


def _commits(repo: str) -> int:
    return int(_git(repo, "rev-list", "--count", "HEAD").stdout.strip())


def _try_commit(repo: str, reader: str) -> int:
    """Commit and say how many commits the repository has afterwards. reader 'all' reads the output to the end;
    reader 'head' reads 50 lines and closes the pipe (what `| head -50` does)."""
    proc = subprocess.Popen(["git", "-C", repo, "commit", "-q", "-m", "second"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=clean_env(), text=True, encoding="utf-8", errors="replace")
    try:
        if reader == "head":
            for _ in range(50):
                if not proc.stdout.readline():
                    break
            proc.stdout.close()
            proc.wait(timeout=120)
        else:
            proc.communicate(timeout=120)
    finally:
        if proc.poll() is None:
            proc.kill()
    return _commits(repo)


def test_the_trap_comes_before_the_preflight_call():
    text = _hook_text()
    assert text.count(TRAP) == 1, "the versioned hook must carry exactly one `trap '' PIPE` line"
    call = text.index('/scripts/preflight.py"')                            # the invocation line (the comments name the file without the closing quote)
    assert text.index(TRAP) < call, "the trap must sit BEFORE the preflight call"


@needs_sh
def test_a_red_gate_refuses_when_the_reader_reads_to_the_end(tmp_path):
    repo = _scratch(tmp_path / "all", _hook_text())
    assert _try_commit(repo, "all") == 1, "a red preflight made a commit"


@needs_sh
def test_a_red_gate_refuses_when_the_reader_leaves_early(tmp_path):
    unarmed = _hook_text().replace(TRAP, "")
    assert unarmed != _hook_text(), "the negative control must differ from the real hook"
    broken = _scratch(tmp_path / "unarmed", unarmed)
    if _try_commit(broken, "head") == 1:
        pytest.skip("this platform does not reproduce the SIGPIPE hole (the hook without the trap still refused), so a pass here would prove nothing")
    repo = _scratch(tmp_path / "armed", _hook_text())
    assert _try_commit(repo, "head") == 1, "a reader that closed the pipe early let a red preflight make a commit"
