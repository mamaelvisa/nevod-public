"""tests/conftest.py git_bash(): the bash that the shell-script tests run is Git Bash by its full path, whatever PATH the session has.

18.10.2026, the first nightly full run that held the T-597 tests: nine of them (all eight of tests/test_farm_cciss_session.py and the samba parse in
tests/test_backup_to_nas_script.py) failed and passed by hand. The nightly task has no Git Bash on PATH, so a bare `bash` there is
C:\\Windows\\System32\\bash.exe, the WSL launcher with no distribution, which answers in UTF-16 and exits non-zero. Here the probe runs under exactly that PATH.
"""
import os
import subprocess
import sys

import pytest

from conftest import ROOT, _bash_runs, requires_windows

pytestmark = pytest.mark.guard

PROBE = (
    "import shutil, sys\n"
    "sys.path.insert(0, %r)\n"
    "import conftest\n"
    "print(conftest.git_bash())\n"
    "print(shutil.which('bash'))\n"
) % os.path.join(ROOT, "tests")


def probe(path_value):
    env = dict(os.environ, PATH=path_value)
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", PROBE], env=env, cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    lines = r.stdout.splitlines()
    return lines[0].strip(), lines[1].strip()


@requires_windows("the WSL launcher in System32")
@pytest.mark.skipif(not os.path.exists(r"C:\Program Files\Git\bin\bash.exe"), reason="needs Git for Windows")
def test_git_bash_is_found_under_the_nightly_path_where_bare_bash_is_the_wsl_launcher():
    chosen, bare = probe(r"C:\Windows\system32;C:\Windows")
    low = chosen.lower()
    assert chosen != "None", "no working bash found although Git for Windows is installed"
    assert "\\windows\\" not in low and "windowsapps" not in low, chosen
    assert os.path.exists(chosen) and low.endswith("bash.exe"), chosen
    assert _bash_runs(chosen)
    # the premise of the incident: under this PATH the bare lookup is the launcher, which the helper must have refused
    if bare != "None":
        assert chosen.lower() != bare.lower(), (chosen, bare)


def test_a_missing_file_and_a_program_that_prints_no_ok_are_not_a_working_bash():
    assert _bash_runs(os.path.join(ROOT, "no", "such", "bash.exe")) is False
    assert _bash_runs(sys.executable) is False       # it runs, but `python -c "echo ok"` is a NameError: no ok, non-zero exit
