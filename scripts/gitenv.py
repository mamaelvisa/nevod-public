# -*- coding: utf-8 -*-
"""ONE SCRUBBED ENVIRONMENT FOR THE GIT CALLS OF TOOLS THAT ANSWER ABOUT THIS REPOSITORY (cloud audit of the self-tests, 29.09, row 23).

git exports GIT_DIR / GIT_INDEX_FILE / GIT_WORK_TREE into hooks, and `git -C <root>` does NOT override them: a tool run from a hook
(or from a test under one) that asks `git -C ROOT log` is answered about WHATEVER repository the inherited variables name. Reproduced in
the audit: under a decoy GIT_DIR the read-only audits (worktree_debt, provenance_gate, cost_world_audit, t352_attribute) all still
returned 0 - they had answered about the decoy without noticing. The same defect had already turned the main repository's config bare
twice in one hour (T-489, scripts/repo_config_guard.py).

    from gitenv import clean_env
    subprocess.run(["git", "-C", ROOT, "log", ...], env=clean_env())

    python -X utf8 scripts/gitenv.py --self-test
"""
# table:ok - an environment helper, no run results
import os
import sys

#: transport and tooling variables that must survive: a scrubbed git still has to find its helpers, its CA bundle and its ssh
KEEP = ("GIT_EXEC_PATH", "GIT_SSL_CAINFO", "GIT_ASKPASS", "GIT_SSH", "GIT_SSH_COMMAND", "GIT_TERMINAL_PROMPT")


def clean_env(base: dict = None) -> dict:
    """The process environment WITHOUT the GIT_* variables that select a repository or an index (everything GIT_* except KEEP)."""
    env = os.environ if base is None else base
    return {k: v for k, v in env.items() if not k.startswith("GIT_") or k in KEEP}


def self_test() -> int:
    fake = {"PATH": "p", "HOME": "h", "GIT_DIR": "/decoy/.git", "GIT_INDEX_FILE": "/decoy/index", "GIT_WORK_TREE": "/decoy",
            "GIT_SSH_COMMAND": "ssh -i k", "GIT_EXEC_PATH": "/x", "GIT_AUTHOR_NAME": "t"}
    got = clean_env(fake)
    assert got == {"PATH": "p", "HOME": "h", "GIT_SSH_COMMAND": "ssh -i k", "GIT_EXEC_PATH": "/x"}, got
    assert clean_env({}) == {}
    # the point of it, end to end: under a decoy GIT_DIR a scrubbed call still answers about the repository named by -C
    import subprocess
    import tempfile
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    decoy = tempfile.mkdtemp(prefix="gitenv_decoy_")
    subprocess.run(["git", "init", "-q", decoy], capture_output=True, env=clean_env())
    poisoned = dict(os.environ, GIT_DIR=os.path.join(decoy, ".git"))
    want = subprocess.run(["git", "-C", root, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                          env=clean_env()).stdout.strip()
    lied = subprocess.run(["git", "-C", root, "rev-parse", "--git-dir"], capture_output=True, text=True,
                          env=poisoned).stdout.strip()
    ok = subprocess.run(["git", "-C", root, "rev-parse", "--git-dir"], capture_output=True, text=True,
                        env=clean_env(poisoned)).stdout.strip()
    if want:                                    # a checkout without git (an export) cannot say more than that
        assert os.path.normcase(os.path.abspath(lied)) == os.path.normcase(os.path.abspath(os.path.join(decoy, ".git"))), lied
        assert os.path.normcase(os.path.abspath(ok)) != os.path.normcase(os.path.abspath(os.path.join(decoy, ".git"))), ok
    print("gitenv self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else 0)
