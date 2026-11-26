# -*- coding: utf-8 -*-
"""Shared plumbing for the Claude Code hooks that live in this directory.

These run INSIDE the operator's session, on every prompt and every edit, which
puts one requirement above whatever each of them checks: A HOOK THAT RAISES IS
A HOOK THAT BREAKS THE SESSION IT WAS MEANT TO PROTECT. So every entry point
here degrades to "proceed" on any surprise - unreadable stdin, malformed JSON,
a missing dependency, a slow subprocess - and refuses only on the single
condition it was written to catch. A guard that fails closed on its own bugs
would be uninstalled within a week, and then it protects nothing (the same
argument preflight.py makes for keeping the pre-commit set fast).

The exit code IS the protocol with the agent:

    0   proceed. stdout of a SessionStart hook is injected into the context;
        for the other events stdout is ignored.
    2   refuse. stderr goes BACK TO THE AGENT as feedback - the operator sees
        it in the transcript, but it is addressed to the model.
    other  treated as a hook malfunction: logged by the harness, ignored here.

Docs: docs/CLAUDE_HARNESS.md (what is armed, why, and how to disarm).
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROCEED = 0
REFUSE = 2


def read_event() -> dict:
    """The hook's stdin payload, or {} if anything at all is wrong with it."""
    try:
        raw = sys.stdin.read()
    except Exception:                                           # noqa: BLE001
        return {}
    if not raw or not raw.strip():
        return {}
    try:
        ev = json.loads(raw)
    except Exception:                                           # noqa: BLE001
        return {}
    return ev if isinstance(ev, dict) else {}


def read_jsonl(path: str, limit_bytes: int = 8 * 1024 * 1024) -> list[dict]:
    """Parsed JSONL, tail-limited. A transcript can be tens of megabytes and a
    hook has a few seconds; reading only the tail is what keeps it cheap.
    Malformed lines are skipped, never raised - a transcript is written by
    another process and may be mid-write at the moment we read it."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return []
    out: list[dict] = []
    try:
        with io.open(path, "rb") as fh:
            if size > limit_bytes:
                fh.seek(size - limit_bytes)
                fh.readline()               # drop the half line we landed in
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line.decode("utf-8", "replace"))
                except Exception:                               # noqa: BLE001
                    continue
                if isinstance(rec, dict):
                    out.append(rec)
    except Exception:                                           # noqa: BLE001
        return out
    return out


def refuse(message: str) -> int:
    """Say no to the agent and explain why. Returns the exit code to return."""
    sys.stderr.write(message.rstrip() + "\n")
    sys.stderr.flush()
    return REFUSE


def say(message: str) -> None:
    """Context for the agent (SessionStart) or a note nobody has to act on."""
    sys.stdout.write(message.rstrip() + "\n")
    sys.stdout.flush()


def guarded(fn) -> int:
    """Run a hook body so that its own failure can never block the session."""
    try:
        return int(fn() or PROCEED)
    except SystemExit as exc:                                   # argparse etc.
        return int(exc.code or PROCEED)
    except BaseException as exc:                                # noqa: BLE001
        # Deliberately swallowed and reported on stdout, which no event treats
        # as a refusal. A broken guard must be visible, not fatal.
        sys.stdout.write(f"[hook] {os.path.basename(sys.argv[0])} упал, "
                         f"проверка пропущена: {exc!r}\n")
        return PROCEED
