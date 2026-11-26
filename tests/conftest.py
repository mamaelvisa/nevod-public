import functools
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# T-174: WHY THESE HELPERS EXIST.
#
# Fifteen tests of the fast set read data that git does not carry -
# tick_cache/, run_catalog/, the .set library. In the main tree they are
# green; in a fresh worktree the data is absent and they FAIL, so pre-commit
# (which runs the fast set as a guard) refuses every commit from a worktree.
# On 30.08 that cost two --no-verify commits in one night, and a bypassed
# check is exactly how a guard goes quiet for months.
#
# The fix is NOT "skip when it fails" - that would hide real breakage. It is
# "skip only when the DATA IS PROVABLY ABSENT": the condition is a property
# of the tree, checked before the test runs, never of the outcome. In the
# main tree nothing is skipped and behaviour is unchanged.
_NEEDS = {
    "ticks": ("tick_cache", 3),
    "catalog": ("run_catalog", 20),
    "sets": ("sets_tlap_2738", 10),
}


def data_present(kind: str) -> bool:
    """True when this tree carries enough of the named gitignored corpus.

    kind may also be "path:<relative/path>" - present only when that EXACT
    file/dir exists. Instruments that need a SPECIFIC corpus artifact (a
    walk-forward state, a named window) are not saved by a coarse entry
    count: a tree with SOME tick_cache but not THAT window would pass the
    count and still fail the test (T-174 tail, the two gold instruments).
    """
    if "&" in kind:
        # several gates on one instrument (cloud audit of the self-tests, 29.09, finding 17: t130/t138 need the catalog AND the
        # machine-local live config): "catalog&path:C:/MT5Live/live_demo.json" - every part must be present
        return all(data_present(part) for part in kind.split("&"))
    if kind.startswith("path:"):
        return os.path.exists(os.path.join(ROOT, kind[5:]))
    if kind.startswith("glob:"):
        # a hash-suffixed window (tick_cache/XAUUSD_H1_<from>_<to>_<hash>_rates.parquet)
        # has no fixed name - present when at least one file matches (05.09)
        import glob as _glob
        return bool(_glob.glob(os.path.join(ROOT, kind[5:])))
    name, need = _NEEDS[kind]
    d = os.path.join(ROOT, name)
    try:
        return len(os.listdir(d)) >= need
    except OSError:
        return False


def requires_data(kind: str):
    """Skip marker with the reason spelled out - a silent skip is its own
    failure mode, so the message names the corpus and the tree."""
    if kind.startswith("path:") or kind.startswith("glob:"):
        what = kind[5:]
        need_txt = f"артефакта {what}"
    else:
        name, need = _NEEDS[kind]
        need_txt = f"корпуса {name}/ (нужно >= {need} записей)"
    return pytest.mark.skipif(
        not data_present(kind),
        reason=(f"в этом дереве нет {need_txt} - "
                f"он в .gitignore и в worktree отсутствует; тест пропущен, а не "
                f"провален, чтобы pre-commit не блокировал коммиты из worktree "
                f"(T-174). В основном дереве тест выполняется как обычно."))


def requires_windows(what: str):
    """Skip marker for tests that exercise a Windows-only API (ctypes.windll,
    subprocess creationflags, NTFS junctions, case-folding os.path.normcase).
    Names the API, so a skip on Linux is explained and not silent."""
    return pytest.mark.skipif(
        sys.platform != "win32",
        reason=f"needs Windows-only {what}; skipped on {sys.platform}, "
               f"runs as usual on the Windows dev machine")


def requires_exe(name: str):
    """Skip marker for tests that shell out to an executable that is absent
    from PATH (powershell on a Linux box)."""
    return pytest.mark.skipif(
        shutil.which(name) is None,
        reason=f"needs the '{name}' executable on PATH (absent here); "
               f"runs as usual where it is installed")


def console_python() -> str:
    """The interpreter to hand to a PowerShell script that must read its output: python.exe, never pythonw.exe.
    The nightly sweep (task NevodTestSweep) runs under pythonw, so sys.executable THERE is a GUI-subsystem program: PowerShell neither waits for it
    nor captures what it prints (05.10: seven reds in the first night that ran the T-548 and T-550 PowerShell tests, each green by hand)."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        cand = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(cand):
            return cand
    return exe


_GIT_BASH_FIXED = (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe")


def _bash_runs(path: str) -> bool:
    """True when `path -c "echo ok"` prints ok. Bytes, not text: the WSL launcher answers in UTF-16."""
    try:
        r = subprocess.run([path, "-c", "echo ok"], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip() == b"ok"


@functools.lru_cache(maxsize=None)
def git_bash():
    """A bash that WORKS (Git for Windows first), or None. Never a bare `shutil.which("bash")` alone.
    On this machine a bare `bash` is C:\\Windows\\System32\\bash.exe, the WSL launcher with no distribution, in every session that was not started from
    Git Bash. The nightly sweep (task NevodTestSweep) is one: 18.10 its first full run holding the T-597 tests failed nine of them (all eight of
    tests/test_farm_cciss_session.py and the samba parse of tests/test_backup_to_nas_script.py), each green by hand from Git Bash. A candidate counts
    only if it prints ok, so the launcher is refused whatever its place on PATH (tests/test_git_bash_helper.py pins this under a stripped PATH)."""
    cands = []
    git = shutil.which("git")
    if git:
        root = os.path.dirname(os.path.dirname(git))      # ...\Git\cmd\git.exe -> ...\Git
        cands += [os.path.join(root, "bin", "bash.exe"), os.path.join(root, "usr", "bin", "bash.exe")]
    cands += list(_GIT_BASH_FIXED)
    cands.append(shutil.which("bash"))
    seen = set()
    for c in cands:
        if not c or c.lower() in seen or not os.path.exists(c):
            continue
        seen.add(c.lower())
        if _bash_runs(c):
            return c
    return None


# T-545: A DRIVER'S PROCESS-WIDE SWITCH MUST NOT OUTLIVE THE TEST THAT FLIPPED IT.
#
# Several drivers set a NEVOD_* switch on the WHOLE process: right when the driver is the
# process, wrong inside pytest. scripts/t485_reserve.run_history writes
# os.environ["NEVOD_NO_SLICE_CACHE"] = "1" (t260_daily_runner.run, t443_gate_pair.one_arm and
# t485_cut_chain.restart_leg do the same), so the first test that calls one of them leaves the
# switch on for every later test of the run. 04.10: four tests of tests/test_dw11_run_store.py
# (through run_history) sit before tests/test_tick_cache.py and tests/test_tick_gc.py in file
# order, and ten of THEIR tests - the ones asserting that a served slice is written as a file -
# failed in every full run since 03.10 and passed alone. The nightly sweep forgave each of them
# on the rerun, so the cause stayed unseen for two nights. One command reproduces it:
# `pytest tests/test_dw11_run_store.py tests/test_tick_cache.py tests/test_tick_gc.py`
# (10 failed, 92 passed before this fixture).
#
# The fix is NOT in the polluters: the next driver would pollute the same way. Every test gets
# the NEVOD_* switches back as it found them (tests/test_t545_env_hermetic.py pins this).
def nevod_env_snapshot() -> dict:
    return {k: v for k, v in os.environ.items() if k.startswith("NEVOD_")}


def nevod_env_restore(snap: dict) -> list:
    """Put the NEVOD_* switches back as `snap` had them; return the names that had drifted."""
    drifted = []
    for k in [k for k in os.environ if k.startswith("NEVOD_") and k not in snap]:
        drifted.append(k)
        del os.environ[k]
    for k, v in snap.items():
        if os.environ.get(k) != v:
            drifted.append(k)
            os.environ[k] = v
    return drifted


@pytest.fixture(autouse=True)
def _nevod_switches_do_not_leak():
    snap = nevod_env_snapshot()
    yield
    nevod_env_restore(snap)
