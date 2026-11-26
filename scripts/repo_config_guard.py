# -*- coding: utf-8 -*-
"""THE REPOSITORY'S OWN CONFIG MUST STAY SANE: core.bare = false, and no test identity left in it.

WHY. 29.09 the guard tests (scripts/test_sweep.py, run detached by the post-commit hook) twice left the main repository unusable:
its .git/config got `core.bare = true` and the author `t <t@t>`, after which EVERY git command in the working tree failed with
"this operation must be run in a work tree". The cause was a self-test that ran `git init` / `git config` in a temp directory
while git had exported GIT_DIR (hooks get it): the "temp repo" was the real one (scripts/cloud_tasks.py; the second time the same
old copy, run from a git worktree branched before the fix). The root is fixed (its _git scrubs GIT_DIR and friends), and this is
the belt over it: a check anyone can call and a repair that touches ONLY the two known poisons (core.bare true on a tree that
has a working directory; a local user.name "t" with user.email "t@t"), never anything else.

LINKED WORKTREES (04.10). The config is ONE file shared by the main tree and every worktree made from it, so a poison written by a
commit in a worktree sits in the main repository's .git/config. A worktree's own .git is a FILE; the guard used to return "nothing
to see" there, so a sweep started by a commit made in a worktree could never heal what it had broken, and only a sweep in the main
tree did. Now the config is found with `git rev-parse --git-common-dir` (GIT_* scrubbed) and the same two poisons are repaired from
any tree. Measured on decoy pairs (git 2.47.1): with the shared config poisoned the MAIN tree fails 6 of 9 commands (status, add,
commit, diff, rev-parse --show-toplevel, checkout -b: rc 128), and a linked worktree fails the same 6 when the repository has
extensions.worktreeConfig on (this one does) - while without that extension it keeps working and commits as `t <t@t>`. A repair that
did not take (a stale config.lock) is reported as NOT REPAIRED, never as repaired. A bare repository's own worktrees (the shared
directory is not named `.git`) keep their legitimate core.bare = true.

    python -X utf8 scripts/repo_config_guard.py            # check; exit 1 when the config is poisoned
    python -X utf8 scripts/repo_config_guard.py --repair   # fix it (prints what was changed; exit 1 when a poison is left)
    python -X utf8 scripts/repo_config_guard.py --self-test

Callers: scripts/test_sweep.py (before and after every run, quietly repairing), scripts/session_start.py (a loud line).
"""
from __future__ import annotations

import argparse
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POISON_IDENTITY = ("t", "t@t")


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}      # never obey a hook's repository choice


def _run(*argv: str) -> tuple:
    """(returncode, stripped stdout) of one git call with the hook's repository choice scrubbed; (127, '') when git cannot be run in time (a loaded machine must not make the guard crash its caller)."""
    try:
        p = subprocess.run(["git", *argv], capture_output=True, text=True, encoding="utf-8", errors="replace", env=_clean_env(), timeout=30)
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return p.returncode, (p.stdout or "").strip()


def _git(git_dir: str, *args: str) -> tuple:
    return _run("--git-dir", git_dir, "config", *args)


def common_git_dir(root: str = ROOT) -> str:
    """The git directory whose `config` this tree reads, '' when `root` is not a working tree: root/.git for a plain tree; for a LINKED worktree
    (its .git is a FILE) the main repository's directory, which `git rev-parse --git-common-dir` names."""
    dot = os.path.join(root, ".git")
    if os.path.isdir(dot):
        return dot
    if not os.path.isfile(dot):
        return ""
    rc, out = _run("-C", root, "rev-parse", "--git-common-dir")
    if rc != 0 or not out:
        return ""
    path = out if os.path.isabs(out) else os.path.join(root, out)
    return path if os.path.isfile(os.path.join(path, "config")) else ""


def _values(git_dir: str) -> dict:
    """{key: value} of core.bare, user.name and user.email in git_dir/config from ONE git call (the last value of a repeated key wins, as with --get)."""
    _rc, text = _run("--git-dir", git_dir, "config", "--local", "--get-regexp", r"^(core\.bare|user\.name|user\.email)$")
    out = {}
    for line in text.splitlines():
        key, _sep, value = line.partition(" ")
        out[key] = value.strip()
    return out


def _poisons_in(git_dir: str) -> list:
    """[(what, fix-args)] of the poisons present in git_dir/config."""
    if not git_dir:
        return []
    out, v = [], _values(git_dir)
    # the main tree of a bare repository keeps its legitimate `bare = true`: only a shared directory named `.git` belongs to a tree with a working directory
    if v.get("core.bare", "").lower() == "true" and os.path.basename(os.path.normpath(git_dir)) == ".git":
        out.append(("core.bare = true on a tree that has a working directory", ("core.bare", "false")))
    if (v.get("user.name"), v.get("user.email")) == POISON_IDENTITY:
        out.append(("local author %s <%s> (a self-test's identity)" % POISON_IDENTITY, None))
    return out


def poisons(root: str = ROOT) -> list:
    """[(what, fix-args)] of the poisons present in the config `root` reads (its own .git/config, or the main repository's for a linked worktree)."""
    return _poisons_in(common_git_dir(root))


def repair(root: str = ROOT) -> list:
    """Fix exactly the poisons found; returns what was REALLY changed (a poison that is still there afterwards, a stale config.lock say, is not listed)."""
    git_dir = common_git_dir(root)
    found = _poisons_in(git_dir)
    for _what, fix in found:
        if fix:
            _git(git_dir, "--local", fix[0], fix[1])
        else:
            _git(git_dir, "--local", "--unset", "user.name")
            _git(git_dir, "--local", "--unset", "user.email")
    left = {w for w, _f in _poisons_in(git_dir)}
    return [w for w, _f in found if w not in left]


def _where(root: str = ROOT) -> str:
    """' (the shared config of the main repository: <path>)' when `root` is a linked worktree, so a repair from one says whose file it touched."""
    git_dir = common_git_dir(root)
    if not git_dir or os.path.isdir(os.path.join(root, ".git")):
        return ""
    return " (the shared config of the main repository: %s)" % os.path.normpath(os.path.join(git_dir, "config"))


@contextlib.contextmanager
def _env_set(**kv: str):
    """Set variables for a block and put each one back as it was (a self-test may itself run under a hook's GIT_DIR)."""
    saved = {k: os.environ.get(k) for k in kv}
    os.environ.update(kv)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _sh(cwd: str, *args: str) -> tuple:
    """git in `cwd` with the hook's repository choice scrubbed: (returncode, stdout)."""
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=_clean_env(), timeout=60)
    return p.returncode, (p.stdout or "").strip()


def _self_test_in(tmp: str) -> None:
    d = os.path.join(tmp, "plain")
    os.makedirs(d)
    assert _sh(d, "init", "-q")[0] == 0
    assert poisons(d) == []
    g = os.path.join(d, ".git")
    _git(g, "--local", "core.bare", "true")
    _git(g, "--local", "user.name", "t")
    _git(g, "--local", "user.email", "t@t")
    found = [w for w, _f in poisons(d)]
    assert len(found) == 2 and "core.bare" in found[0] and "author" in found[1], found
    assert len(repair(d)) == 2 and poisons(d) == []
    # a real identity is NOT touched, and neither is a bare setting that is already false
    _git(g, "--local", "user.name", "Real Person")
    _git(g, "--local", "user.email", "real@example.org")
    assert poisons(d) == [] and repair(d) == []
    assert _git(g, "--local", "--get", "user.name")[1] == "Real Person"
    # not a working tree at all: nothing to see, nothing raised
    assert poisons(tmp) == [] and repair(tmp) == [] and common_git_dir(tmp) == ""
    # ---- a LINKED worktree: its .git is a FILE and the config it reads is the main repository's
    assert _sh(d, "-c", "user.name=Seed", "-c", "user.email=seed@example.org", "commit", "--allow-empty", "-q", "-m", "seed")[0] == 0
    _git(g, "--local", "extensions.worktreeConfig", "true")        # the shape of this repository: with it a poisoned shared config breaks the linked worktrees too
    wt = os.path.join(tmp, "wt")
    assert _sh(d, "worktree", "add", "-q", "-b", "side", wt)[0] == 0 and os.path.isfile(os.path.join(wt, ".git"))
    assert os.path.samefile(common_git_dir(d), g) and os.path.samefile(common_git_dir(wt), g)
    assert poisons(wt) == [] and _where(d) == "" and "main repository" in _where(wt)
    _git(g, "--local", "core.bare", "true")
    _git(g, "--local", "user.name", "t")
    _git(g, "--local", "user.email", "t@t")
    assert _sh(d, "status", "--short")[0] != 0                      # the incident itself: the main tree is unusable ("must be run in a work tree")
    decoy = os.path.join(tmp, "decoy")
    os.makedirs(decoy)
    assert _sh(decoy, "init", "-q")[0] == 0
    with _env_set(GIT_DIR=os.path.join(decoy, ".git")):             # a hook's GIT_DIR must not redirect the lookup of the shared directory to another repository
        in_hook = poisons(wt)
    assert len(in_hook) == 2, in_hook
    assert len(repair(wt)) == 2 and poisons(wt) == [] and poisons(d) == []      # a sweep started by a commit in the worktree heals the MAIN repository
    assert _sh(d, "status", "--short")[0] == 0 and _sh(wt, "status", "--short")[0] == 0     # both trees usable again, the proof that matters
    # a repair that did not take (a stale config.lock) is not reported as done
    _git(g, "--local", "core.bare", "true")
    lock = os.path.join(g, "config.lock")
    open(lock, "w").close()
    try:
        assert repair(wt) == [] and len(poisons(wt)) == 1
    finally:
        os.remove(lock)
    assert len(repair(wt)) == 1 and poisons(wt) == []
    # a bare repository's own worktree: core.bare = true is LEGITIMATE there (the rule is "a tree that has a working directory") and stays
    bare = os.path.join(tmp, "legit.git")
    assert _sh(tmp, "clone", "--bare", "-q", d, bare)[0] == 0
    bwt = os.path.join(tmp, "bwt")
    assert _sh(bare, "worktree", "add", "-q", "-b", "side2", bwt)[0] == 0
    assert _git(bare, "--local", "--get", "core.bare")[1] == "true"
    assert poisons(bwt) == [] and repair(bwt) == []
    assert _git(bare, "--local", "--get", "core.bare")[1] == "true"


def _rmtree(path: str) -> None:
    """rmtree that also removes git's read-only object files (Windows keeps them read-only, plain rmtree leaves the repositories behind)."""
    for dp, dn, fn in os.walk(path):
        for n in dn + fn:
            with contextlib.suppress(OSError):
                os.chmod(os.path.join(dp, n), 0o700)
    shutil.rmtree(path, ignore_errors=True)


def self_test() -> int:
    tmp = tempfile.mkdtemp(prefix="repo_guard_")
    try:
        _self_test_in(tmp)
    finally:
        _rmtree(tmp)
    print("repo_config_guard self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repair", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.repair:
        done = repair()
        left = poisons()
        where = _where() if done or left else ""
        for w in done:
            print("[repo_config_guard] REPAIRED: %s%s" % (w, where))
        for w, _f in left:
            print("[repo_config_guard] NOT REPAIRED: %s%s - is a config.lock left over, or the file read-only?" % (w, where))
        if not done and not left and not a.quiet:
            print("[repo_config_guard] the repository config is sane")
        return 1 if left else 0
    bad = poisons()
    where = _where() if bad else ""
    for w, _f in bad:
        print("[repo_config_guard] POISONED: %s%s - run scripts/repo_config_guard.py --repair" % (w, where))
    if not bad and not a.quiet:
        print("[repo_config_guard] the repository config is sane")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
