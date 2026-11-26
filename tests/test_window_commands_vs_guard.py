# -*- coding: utf-8 -*-
"""The literal commands of docs/WINDOW_RUNBOOK_1010.md must not be commands the live-code guard refuses once the bots are up.

The guard (scripts/claude_hooks/live_code_guard.py) refuses a Bash/PowerShell command that names `python_bridge` together with a write hint (`>`, `cp `, `git apply`, ...) while a process
that imports the package is alive - and after the resume of a window the 14 bots are exactly that. The first text of the runbook ended with `git commit -F msg -- python_bridge/live/driver.py
... > out 2>&1`: the independent review of 07.10 found that the guard would refuse it at the one moment nobody is there to rewrite it. The commit goes through `--pathspec-from-file`, whose command
line carries no `python_bridge`. This test pins that: every code span of the runbook that is a command is fed to the guard's own matcher (placeholders `<...>` replaced as the executor would
replace them), the old form is pinned as a command the guard DOES see (so a blind guard fails here too), and the old form may not come back into the runbook.
"""
from __future__ import annotations

import os
import re
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "claude_hooks"))

import live_code_guard as G  # noqa: E402

RUNBOOK = os.path.join(ROOT, "docs", "WINDOW_RUNBOOK_1010.md")
POWERSHELL_STARTS = ("Copy-Item ", "Remove-Item ", "$f = ")
COMMAND_STARTS = ("python -X utf8 scripts/", "python -X utf8 -m pytest", "git ", "Copy-Item ", "Remove-Item ", "$f = ")


def _spans() -> list:
    with open(RUNBOOK, encoding="utf-8") as fh:
        text = fh.read()
    return [m.group(1) for m in re.finditer(r"`([^`\n]+)`", text)]


def _commands() -> list:
    """[(tool, command)] - the code spans that are commands, placeholders filled in."""
    out = []
    for sp in _spans():
        if not sp.startswith(COMMAND_STARTS):
            continue
        cmd = re.sub(r"<[^<>]*>", "X", sp)
        out.append(("PowerShell" if sp.startswith(POWERSHELL_STARTS) else "Bash", cmd))
    return out


def _seen(tool: str, cmd: str):
    return G.bash_touches_watched({"tool_name": tool, "tool_input": {"command": cmd}})


def test_the_runbook_has_commands_to_check():
    cmds = _commands()
    assert len(cmds) >= 14, [c for _t, c in cmds]
    joined = "\n".join(c for _t, c in cmds)
    for needle in ("live_window_check.py", "live_pause.py --pause", "live_window_verify.py --paused", "git -c core.autocrlf=false apply", "detach_run.py --name window_resume",
                   "live_window_verify.py --resumed --since-from t_resume --wrapper window_resume", "--pathspec-from-file=docs/patches/T561/commit_paths.txt", "git rm --cached --ignore-unmatch",
                   "live_window_tests.py --bundle tests/test_t561_preflight_freeze_clear.py", "window_state.py --start", "window_state.py --finish rolled_back", "--record sha0", "--record sha1",
                   "--expect-from sha1", "--expect-from sha0", "live_pause.py --deadman-off",
                   "detach_run.py --name window_run -- python -X utf8 scripts/window_run.py --window T561-2026-10-10 --patch docs/patches/T561/live_preflight_freeze_autoclear.patch"):
        assert needle in joined, needle


def test_the_runbook_never_tells_to_git_revert_and_never_splits_the_test_command():
    """git revert refuses while any other staged change sits in the shared index (reproduced 07.10: this tree's index is never empty), and the old step 6 was two spans (`$f = ...` and `... @f`): the
    PowerShell tool keeps no variable between calls, `@f` splatted nothing and pytest ran 3 files of 23."""
    for sp in _spans():
        assert not sp.startswith("git revert"), sp
        assert not sp.startswith("$f = "), sp
        assert "@f" not in sp, sp


def test_no_literal_command_of_the_runbook_is_one_the_guard_would_refuse():
    refused = [(tool, cmd, _seen(tool, cmd)) for tool, cmd in _commands() if _seen(tool, cmd)]
    assert not refused, "the guard reads these as writes into python_bridge while the bots are up: %r" % (refused,)


def test_the_old_commit_form_is_one_the_guard_sees_so_the_pin_is_not_blind():
    old = "git commit -F msg -- python_bridge/live/driver.py tests/test_t561_preflight_freeze_clear.py > out.txt 2>&1"
    assert _seen("Bash", old), "the guard no longer reads the word python_bridge with a redirection: the reason for --pathspec-from-file is gone or the guard is blind"
    assert _seen("Bash", "cp x python_bridge/live/driver.py")


def test_the_old_commit_form_does_not_come_back_into_the_runbook():
    for sp in _spans():
        assert not ("git commit" in sp and "python_bridge" in sp), sp


def test_the_paths_file_names_the_driver_and_the_copied_test_and_nothing_else():
    with open(os.path.join(ROOT, "docs", "patches", "T561", "commit_paths.txt"), encoding="utf-8") as fh:
        lines = [ln.strip() for ln in fh.read().splitlines() if ln.strip()]
    assert lines == ["python_bridge/live/driver.py", "tests/test_t561_preflight_freeze_clear.py"], lines
