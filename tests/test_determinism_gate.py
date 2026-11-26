# -*- coding: utf-8 -*-
"""T-241 p.3 (07.09.2026): the engine determinism gate is CALLED, not only run by hand.

scripts/verify_engine_determinism.py replays the reference config over EURUSD
2025-01-01..2025-06-01 (14 984 349 ticks, ~45 s from the local cache) and
compares eight numbers with the anchored reference. It went red for three hours
on 07.09 on a truncated tape while everybody suspected the engine; since then it
checks the tape's tick count first. A gate nobody calls is the same failure as
no gate - this test is the caller. Marked slow: the pre-commit guard set skips
it, the nightly full sweep runs it."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "scripts", "verify_engine_determinism.py")


@pytest.mark.slow
def test_determinism_gate_is_green_on_the_reference_tape():
    r = subprocess.run([sys.executable, "-X", "utf8", GATE], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=ROOT, timeout=1800)
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode == 3:
        pytest.skip("ворота не судят движок: " + out.strip().splitlines()[-1][:200])
    assert r.returncode == 0, out[-2000:]
    assert "DETERMINISM GATE PASSED" in out, out[-2000:]
    assert "tick_count=14984349" in out, out[-1500:]
