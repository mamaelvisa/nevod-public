# -*- coding: utf-8 -*-
"""PUBLIC MIRROR STUB.

The real alert channel (the operator's voice-assistant hub) stays in the
private workspace. This stub keeps imports in the published lab instruments
working: notify() is a no-op and the CLI answers --self-test honestly.
"""
from __future__ import annotations

import subprocess  # kept so instrument tests that patch it keep working

LOG_PATH = ""


def notify(origin: str = "", severity: str = "info", text: str = "", **kwargs) -> None:
    """No-op in the public mirror (the private hub is not reachable here)."""
    return None


def main(argv=None) -> int:
    if argv and "--self-test" in argv:
        print("stub: self-test ok (no hub in the public mirror)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(__import__("sys").argv[1:]))
