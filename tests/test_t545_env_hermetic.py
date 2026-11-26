# -*- coding: utf-8 -*-
"""T-545: a driver's process-wide NEVOD_* switch does not outlive the test that flipped it.

04.10: ten tests of tests/test_tick_cache.py and tests/test_tick_gc.py failed in every full
run since 03.10 because four tests of tests/test_dw11_run_store.py, earlier in file order,
call scripts/t485_reserve.run_history, which sets NEVOD_NO_SLICE_CACHE=1 for the whole
process. With the switch on, a served slice is held in memory and never written, and those
ten tests assert that it IS written. They passed alone, so the nightly sweep forgave them on
the rerun and nobody saw the cause for two nights. The fix is conftest's autouse fixture;
these tests pin it in the shape of the incident: two files in the same order, an inner pytest
run that is RED without the fixture and GREEN with it (an instrument that cannot show the
red arm proves nothing about the green one).
"""
import os
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import conftest as C                                  # noqa: E402

POLLUTER = (
    "import os\n"
    "def test_driver_flips_the_switch():\n"
    "    os.environ['NEVOD_NO_SLICE_CACHE'] = '1'\n"
)
VICTIM = (
    "import os\n"
    "def test_next_file_sees_the_switch_unset():\n"
    "    assert 'NEVOD_NO_SLICE_CACHE' not in os.environ\n"
)


def _inner_run(folder, with_fixture: bool) -> subprocess.CompletedProcess:
    folder.mkdir(exist_ok=True)
    (folder / "test_a_polluter.py").write_text(POLLUTER, encoding="utf-8")
    (folder / "test_b_victim.py").write_text(VICTIM, encoding="utf-8")
    if with_fixture:
        shutil.copy(os.path.join(ROOT, "tests", "conftest.py"), str(folder / "conftest.py"))
    env = {k: v for k, v in os.environ.items() if k != "NEVOD_NO_SLICE_CACHE"}
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(folder)],
                          cwd=str(folder), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=240)


def test_without_the_fixture_a_leaked_switch_reddens_the_next_file(tmp_path):
    """The red arm: the instrument CAN see the leak. Without it the green arm below is just a run that did not fail."""
    r = _inner_run(tmp_path / "bare", with_fixture=False)
    assert r.returncode == 1, r.stdout[-600:] + r.stderr[-600:]
    assert "1 failed" in r.stdout and "1 passed" in r.stdout, r.stdout[-600:]


def test_with_the_fixture_the_switch_dies_with_the_test_that_flipped_it(tmp_path):
    r = _inner_run(tmp_path / "guarded", with_fixture=True)
    assert r.returncode == 0, r.stdout[-600:] + r.stderr[-600:]
    assert "2 passed" in r.stdout, r.stdout[-600:]


def test_restore_removes_what_a_driver_added_and_puts_back_what_it_changed(monkeypatch):
    monkeypatch.setenv("NEVOD_T545_KEPT", "a")
    monkeypatch.setenv("NEVOD_T545_CHANGED", "old")
    monkeypatch.delenv("NEVOD_T545_ADDED", raising=False)
    snap = C.nevod_env_snapshot()
    os.environ["NEVOD_T545_ADDED"] = "1"              # a driver adds a switch...
    os.environ["NEVOD_T545_CHANGED"] = "new"          # ...and flips another one
    drifted = C.nevod_env_restore(snap)
    assert sorted(drifted) == ["NEVOD_T545_ADDED", "NEVOD_T545_CHANGED"]
    assert "NEVOD_T545_ADDED" not in os.environ
    assert os.environ["NEVOD_T545_CHANGED"] == "old" and os.environ["NEVOD_T545_KEPT"] == "a"


def test_restore_is_silent_when_nothing_moved_and_leaves_foreign_variables_alone(monkeypatch):
    monkeypatch.setenv("NEVOD_T545_KEPT", "a")
    monkeypatch.setenv("T545_NOT_OURS", "x")
    snap = C.nevod_env_snapshot()
    os.environ["T545_NOT_OURS"] = "y"                 # outside the NEVOD_ namespace: not this fixture's business
    assert C.nevod_env_restore(snap) == []
    assert os.environ["T545_NOT_OURS"] == "y"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
