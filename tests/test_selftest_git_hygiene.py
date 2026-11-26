# -*- coding: utf-8 -*-
"""Instruments that build git state must not obey the repository a hook names (04.10.2026; the class of T-489 / T-492).

git exports GIT_DIR (and GIT_INDEX_FILE in pre-commit) into hooks, and `git -C <dir>` / cwd do NOT override them. The guard sweep runs from the post-commit hook, so a self-test that
runs `git init` / `git config user.name t` in a temp directory acted on the REAL repository: core.bare = true and the author t <t@t> in .git/config, three times (29.09 twice from
scripts/cloud_tasks.py, 04.10 twice from scripts/cloud_redgreen.py, written after the first fix and unaware of it). tests/test_cloud_redgreen_git_env.py pins that one script; this file pins
the CLASS:

* the static half: a file in scripts/ or tests/ that runs `git init` or writes a git identity / core.bare must scrub GIT_* (scripts/gitenv.clean_env or its own startswith("GIT_") filter);
* the decoy assertion inside cloud_redgreen's self-test has teeth: the mutant (its git() helper without the scrubbed environment) is KILLED, and the message names the decoy;
* scripts/repo_config_guard.py makes repositories and worktrees in its self-test: under a hook's GIT_DIR it must leave the repository that variable names alone.

    python -X utf8 -m pytest tests/test_selftest_git_hygiene.py -q -p no:cacheprovider
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

from gitenv import clean_env  # noqa: E402

pytestmark = pytest.mark.guard

#: a source that runs git ...
GIT_CALL = re.compile(r'''["']git["']|\bgit\s+(?:init|config|commit|worktree)\b''')
#: ... and builds state: a repository, an identity, the bare flag
BUILDS = re.compile(r'''["']init["']|\bgit\s+init\b|["']user\.(?:name|email)["']|["']core\.bare["']''')
#: the scrub of the variables a hook exports
SCRUB = re.compile(r'''clean_env|startswith\(\s*["']GIT_["']\s*\)|_GIT_KEEP''')


def builds_git_state(text: str) -> bool:
    """True when a source runs git AND builds state with it (a repository, an identity, the bare flag). Substring prefilter first: the regexes over 1200 files (16 MB) cost a second."""
    if "git" not in text or not ("init" in text or "user." in text or "core.bare" in text):
        return False
    return bool(GIT_CALL.search(text) and BUILDS.search(text))


def unscrubbed(sources: dict) -> list:
    """Names of the sources that build git state (init, identity, core.bare) with no scrub of GIT_* anywhere in them."""
    return sorted(n for n, t in sources.items() if builds_git_state(t) and not SCRUB.search(t))


def _tree_sources() -> dict:
    """{path relative to ROOT: text} of the .py files under scripts/ and tests/ that git tracks (a neighbour's not-yet-added file must not judge this commit, T-326); a plain walk without git."""
    names = []
    try:
        p = subprocess.run(["git", "ls-files", "--", "scripts", "tests"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=clean_env())
        if p.returncode == 0:
            names = [ln.strip() for ln in p.stdout.splitlines() if ln.strip().endswith(".py")]
    except (OSError, subprocess.SubprocessError):
        pass
    if not names:
        for base in ("scripts", "tests"):
            for dp, dn, fns in os.walk(os.path.join(ROOT, base)):
                dn[:] = [d for d in dn if d not in ("__pycache__", "mt5_shim")]
                names += [os.path.relpath(os.path.join(dp, f), ROOT).replace("\\", "/") for f in fns if f.endswith(".py")]
    out = {}
    for n in names:
        try:
            with open(os.path.join(ROOT, n), encoding="utf-8", errors="replace") as fh:
                out[n] = fh.read()
        except OSError:
            continue
    return out


def _git(args, env=None):
    return subprocess.run(["git"] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)


def test_the_static_rule_flags_a_builder_without_a_scrub_and_passes_the_others():
    naked = 'import subprocess\nsubprocess.run(["git", "init", "-q", d])\nsubprocess.run(["git", "config", "user.name", "t"])\n'
    scrubbed = naked + 'from gitenv import clean_env\n'
    own_filter = naked + 'env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}\n'
    keep_list = naked + '_GIT_KEEP = ("GIT_EXEC_PATH",)\n'
    identity_only = 'subprocess.run(["git", "-C", d, "config", "user.email", "t@t"])\n'
    unrelated = 'MODE = "init"\n'                                           # no git at all
    reader = 'subprocess.run(["git", "log", "-1"], cwd=ROOT)\n'             # reads, builds nothing
    got = unscrubbed({"naked.py": naked, "scrubbed.py": scrubbed, "own_filter.py": own_filter, "keep_list.py": keep_list,
                      "identity_only.py": identity_only, "unrelated.py": unrelated, "reader.py": reader})
    assert got == ["identity_only.py", "naked.py"], got


def test_no_instrument_builds_git_state_without_scrubbing_the_hook_environment():
    sources = _tree_sources()
    builders = sorted(n for n, t in sources.items() if builds_git_state(t))
    # the rule still recognises the builders this project knows (a rule that stopped seeing them would pass vacuously)
    for known in ("scripts/cloud_redgreen.py", "scripts/cloud_tasks.py", "scripts/repo_config_guard.py", "tests/test_verify_claims_worktree.py"):
        assert known in builders, (known, builders)
    bad = unscrubbed(sources)
    assert not bad, ("these files run `git init` or write a git identity under the environment a hook exports (GIT_DIR, GIT_INDEX_FILE): "
                     "the T-489/T-492 defect, a temp repository that is the real one. Use gitenv.clean_env() for every git call: %s" % bad)


def test_the_decoy_assertion_of_the_cloud_redgreen_self_test_has_teeth(tmp_path):
    """The mutant of the 02.10 shape: the git() helper without its scrubbed environment. The self-test must FAIL and say the decoy moved; the OUTER decoy (the hook's) stays untouched."""
    src = open(os.path.join(SCRIPTS, "cloud_redgreen.py"), encoding="utf-8").read()
    helper = 'subprocess.run(["git"] + args, cwd=cwd, capture_output=True, env=clean_env())'
    assert helper in src, "the helper line moved - update the mutant"
    mdir = tmp_path / "mutant"
    mdir.mkdir()
    with open(mdir / "cloud_redgreen.py", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(src.replace(helper, 'subprocess.run(["git"] + args, cwd=cwd, capture_output=True)'))
    shutil.copy(os.path.join(SCRIPTS, "gitenv.py"), mdir / "gitenv.py")
    outer = tmp_path / "outer"
    assert _git(["init", "-q", str(outer)], clean_env()).returncode == 0
    cfg = outer / ".git" / "config"
    before = cfg.read_text(encoding="utf-8")
    hook_env = dict(clean_env(), GIT_DIR=str(outer / ".git"), GIT_INDEX_FILE=str(outer / ".git" / "index"))      # built from the CLEAN environment: the mutant can only reach decoys
    r = subprocess.run([sys.executable, "-X", "utf8", str(mdir / "cloud_redgreen.py"), "--self-test"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=hook_env, timeout=240)
    assert r.returncode != 0 and "obeyed the hook's GIT_DIR" in r.stderr, (r.returncode, r.stdout[-300:], r.stderr[-600:])
    assert cfg.read_text(encoding="utf-8") == before


def test_the_repo_config_guard_self_test_leaves_the_repository_named_by_a_hook_alone(tmp_path):
    decoy = tmp_path / "decoy"
    assert _git(["init", "-q", str(decoy)], clean_env()).returncode == 0
    cfg = decoy / ".git" / "config"
    before = cfg.read_text(encoding="utf-8")
    refs_before = _git(["-C", str(decoy), "for-each-ref"], clean_env()).stdout
    worktrees_before = _git(["-C", str(decoy), "worktree", "list"], clean_env()).stdout
    hook_env = dict(os.environ, GIT_DIR=str(decoy / ".git"), GIT_INDEX_FILE=str(decoy / ".git" / "index"))        # what a post-commit / pre-commit hook exports
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(SCRIPTS, "repo_config_guard.py"), "--self-test"], capture_output=True, env=hook_env, timeout=240)
    assert r.returncode == 0, (r.stdout[-400:], r.stderr[-400:])
    assert cfg.read_text(encoding="utf-8") == before                                         # no core.bare, no author t
    assert _git(["-C", str(decoy), "for-each-ref"], clean_env()).stdout == refs_before       # no commit landed in it
    assert _git(["-C", str(decoy), "worktree", "list"], clean_env()).stdout == worktrees_before
