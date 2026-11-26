# -*- coding: utf-8 -*-
"""T-548: the retry of the duty-session wake-up after a blackout (scripts/duty_resume_retry.ps1 and its launch inside scripts/boot_recovery.ps1).

Why it exists: after the blackout of 03.10 16:26 the only trace of the wake-up was one line in logs/claude_resume.log - "Failed to authenticate: OAuth session expired and could not be refreshed" -
the session never woke and nobody retried. These tests run the REAL helper in PowerShell against a stand-in `claude` (a .cmd file that fails a set number of times and then answers):
the retry count, the verdict by the printed text, the run that must NOT be duplicated, the exhausted case with its alert, and - through the very lines of boot_recovery.ps1 - the quoting of a
path with spaces and Cyrillic letters. Nothing here starts the real claude, the farm or a bot.
"""
import os
import re
import subprocess
import sys
import time

import pytest

from conftest import console_python, requires_exe, requires_windows  # noqa: E402

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, "scripts", "duty_resume_retry.ps1")
BOOT = os.path.join(ROOT, "scripts", "boot_recovery.ps1")
FAILURE = "Failed to authenticate: OAuth session expired and could not be refreshed"

STUB = """@echo off
echo run>>"%~dp0count.txt"
echo %*>>"%~dp0args.txt"
if not defined FAKE_FAILS set FAKE_FAILS=0
if defined FAKE_SLEEP ping -n %FAKE_SLEEP% 127.0.0.1 >nul
set /a N=0
for /f "usebackq" %%a in ("%~dp0count.txt") do set /a N+=1
if %N% LEQ %FAKE_FAILS% (
  echo """ + FAILURE + """
) else (
  echo Done. The state was checked and everything continues.
)
exit /b 0
"""

ALERT = """import sys
open(sys.argv[0] + ".args", "w", encoding="utf-8").write(" ".join(sys.argv[1:]))
"""


def _boot_text():
    return open(BOOT, encoding="utf-8-sig").read()


def _helper_text():
    return open(HELPER, encoding="utf-8-sig").read()


# --- static: the files are what PowerShell 5.1 needs, and boot_recovery wires the helper inside the dry-run gate ---

def test_the_helper_has_a_bom_and_parses():
    assert open(HELPER, "rb").read(3) == b"\xef\xbb\xbf"                        # PowerShell 5.1 reads a BOM-less file as ANSI and garbles the Russian text
    assert open(BOOT, "rb").read(3) == b"\xef\xbb\xbf"                          # and the edit of boot_recovery kept its own BOM
    for path in (HELPER, BOOT):
        script = ("$e = $null; $t = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$t, [ref]$e); "
                  "Write-Output ('ERRORS=' + $e.Count)" % path.replace("'", "''"))
        p = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, encoding="cp866", errors="replace", timeout=120)
        assert "ERRORS=0" in (p.stdout or ""), (path, p.stdout, p.stderr)


def test_boot_recovery_launches_the_helper_inside_the_gate_and_never_fails_the_boot_on_it():
    t = _boot_text()
    assert "duty_resume_retry.ps1" in t and "-PassThru" in t and "$first.Id" in t
    assert "'--resume', $duty.session_id" in t                                  # the first attempt is the old one, byte for byte
    # the FIRST attempt must hand its process back (the helper waits for exactly that pid): the -PassThru of ITS OWN lines, not of the helper's launch further down
    lines0 = t.splitlines()
    i0 = next(k for k, ln in enumerate(lines0) if "$first = Start-Process $claudeCmd.Source" in ln)
    assert "-PassThru" in " ".join(lines0[i0:i0 + 3]) and "-RedirectStandardOutput $resumeLog" in " ".join(lines0[i0:i0 + 3]), lines0[i0:i0 + 3]
    assert "повтор подъёма Claude не запущен" in t and "повтор подъёма Claude пропущен" in t      # a failing launch of the helper costs one log line
    # the lines of the helper launch lie between the 'Invoke-Real "запуск claude --resume' line and its closing brace: the dry-run invariant (tests/test_t228_resume.py) then covers them
    lines = t.splitlines()
    start = next(i for i, ln in enumerate(lines) if 'Invoke-Real "запуск claude --resume' in ln)
    depth, end = 0, None
    for j in range(start, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if depth <= 0 and j > start:
            end = j
            break
    block = "\n".join(lines[start:end + 1])
    assert "duty_resume_retry.ps1" in block and "Start-Process powershell.exe" in block and "try {" in block and "} catch {" in block, block


def test_the_helper_reads_both_streams_and_judges_by_the_text_not_by_the_exit_code():
    t = _helper_text()
    assert '"$path.err"' in t and "Get-Content" in t                              # stdout AND stderr are read
    assert "$ShortLimit = 800" in t and "$t.Length -lt $ShortLimit" in t            # a long answer is never an auth failure, whatever words it holds
    for marker in ("Failed to authenticate", "OAuth", "could not be refreshed", "ECONNRESET", "ENOTFOUND"):
        assert marker in t, marker
    assert "exit 3" in t and "--origin duty_resume_retry.ps1" in t and "--severity warn" in t


# --- the real helper against a stand-in claude -----------------------------------------------------------------

class Rig:
    def __init__(self, tmp_path):
        self.dir = tmp_path
        self.stub = tmp_path / "fake_claude.cmd"
        self.stub.write_text(STUB, encoding="ascii")
        self.prompt = tmp_path / "prompt.txt"
        self.prompt.write_text("Rabota sessii prervana blekautom. Proveri sostoyanie i prodolzhay.", encoding="utf-8")
        self.log = tmp_path / "claude_resume.log"
        self.alert = tmp_path / "fake_alert.py"
        self.alert.write_text(ALERT, encoding="utf-8")

    def count(self):
        p = self.dir / "count.txt"
        return len(p.read_text().split()) if p.exists() else 0

    def args(self):
        p = self.dir / "args.txt"
        return p.read_text().splitlines() if p.exists() else []

    def retry_log(self):
        p = self.dir / "duty_resume_retry.log"
        return p.read_text(encoding="utf-8-sig") if p.exists() else ""

    def alert_args(self):
        p = self.dir / "fake_alert.py.args"
        return p.read_text(encoding="utf-8") if p.exists() else None

    def run(self, log_text=None, err_text=None, fails=0, attempts=3, wait_pid=0, first_wait=2, turn_wait=60, sleep=None, extra=(), timeout=120):
        if log_text is not None:
            self.log.write_text(log_text, encoding="utf-8")
        if err_text is not None:
            (self.dir / "claude_resume.log.err").write_text(err_text, encoding="utf-8")
        env = dict(os.environ, FAKE_FAILS=str(fails))
        if sleep:
            env["FAKE_SLEEP"] = str(sleep)
        argv = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", HELPER, "-Claude", str(self.stub), "-SessionId", "sid-1", "-PromptFile", str(self.prompt),
                "-Log", str(self.log), "-WorkDir", str(self.dir), "-GapSec", "1", "-Attempts", str(attempts), "-FirstWaitSec", str(first_wait), "-TurnWaitSec", str(turn_wait),
                "-Alert", str(self.alert), "-Python", console_python()] + (["-WaitPid", str(wait_pid)] if wait_pid else []) + list(extra)
        return subprocess.run(argv, capture_output=True, text=True, encoding="cp866", errors="replace", env=env, timeout=timeout).returncode


@pytest.fixture()
def rig(tmp_path):
    return Rig(tmp_path)


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_two_refusals_then_an_answer_is_three_runs_and_a_clean_exit(rig):
    assert rig.run(log_text=FAILURE + "\n", fails=2, attempts=4) == 0
    assert rig.count() == 3, rig.retry_log()                                          # the first attempt was boot_recovery's (the log says so); the helper made exactly three more
    t = rig.retry_log()
    assert "первый ход не удался" in t and "попытка 3 прошла" in t and "НЕ УДАЛСЯ" not in t, t
    assert rig.alert_args() is None                                                    # a success never alerts
    # the command line the helper gave claude: the prompt quoted as ONE argument, the session id after --resume
    assert re.search(r'-p "Rabota sessii prervana blekautom\. Proveri sostoyanie i prodolzhay\." --resume sid-1', rig.args()[0]), rig.args()


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_a_first_turn_that_went_fine_is_left_alone(rig):
    assert rig.run(log_text="Everything is in order; the campaign runs, markers alive.\n") == 0
    assert rig.count() == 0 and "повтор не нужен" in rig.retry_log()


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
@pytest.mark.parametrize("log_text,err_text,why", [
    ("", None, "empty log"),                                                           # the turn printed nothing: that IS a failure
    ("", "connect ECONNRESET 1.2.3.4:443", "network error on stderr"),                 # the verdict reads stderr too
    ("API Error: Connection error.", None, "connection error text"),
    ("OAuth token has expired. Please obtain a new token.", None, "an OAuth text with none of the other markers"),     # each marker earns its place: this one carries ONLY the word OAuth
])
def test_failures_of_the_login_or_the_network_are_retried(rig, log_text, err_text, why):
    assert rig.run(log_text=log_text, err_text=err_text, fails=0, attempts=2) == 0, why
    assert rig.count() == 1 and "попытка 1 прошла" in rig.retry_log(), (why, rig.retry_log())


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_a_long_answer_that_mentions_oauth_is_not_a_failure_and_neither_is_a_short_plain_one(rig):
    long_answer = ("Checked the state. The OAuth refresh of the CLI works; the network is up. " * 20)
    assert len(long_answer) > 800
    assert rig.run(log_text=long_answer) == 0 and rig.count() == 0
    assert rig.run(log_text="Done.\n") == 0 and rig.count() == 0                       # short but no refusal marker: a turn that went fine


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_exhausted_retries_exit_3_and_say_so_aloud(rig):
    assert rig.run(log_text=FAILURE, fails=99, attempts=2) == 3
    assert rig.count() == 2
    t = rig.retry_log()
    assert "ПОДЪЁМ СЕССИИ НЕ УДАЛСЯ после 2 попыток" in t and "оповещение ассистенту: код 0" in t, t
    said = rig.alert_args()
    assert said and "--origin duty_resume_retry.ps1" in said and "--severity warn" in said and "OAuth session expired" in said and "claude" in said, said


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_a_first_turn_that_is_still_running_is_not_duplicated(rig):
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        t0 = time.time()
        assert rig.run(log_text=FAILURE, wait_pid=sleeper.pid, first_wait=2, fails=0) == 0
        assert rig.count() == 0 and "всё ещё идёт" in rig.retry_log() and time.time() - t0 < 60
    finally:
        sleeper.kill()


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_a_retry_turn_that_outlives_its_wait_is_left_working(rig):
    assert rig.run(log_text=FAILURE, fails=0, attempts=3, sleep=8, turn_wait=2) == 0
    assert rig.count() == 1                                                            # the stand-in counts at its start: ONE run was started, and nothing was started over it
    assert "ход идёт дольше" in rig.retry_log() and "попытка 2" not in rig.retry_log(), rig.retry_log()
    time.sleep(8)                                                                       # let the stand-in finish before the temp dir is removed


@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
def test_a_missing_prompt_file_is_exit_2_and_no_run(rig):
    rig.prompt.unlink()
    assert rig.run(log_text=FAILURE) == 2 and rig.count() == 0 and "нет файла промпта" in rig.retry_log()


# --- the launch line of boot_recovery.ps1, run as written, with a path that has spaces and Cyrillic letters ------------

@pytest.mark.slow
@requires_windows("cmd.exe stand-in and PowerShell")
@requires_exe("powershell")
@pytest.mark.parametrize("first_turn_alive", [False, True])
def test_the_argument_block_of_boot_recovery_survives_spaces_and_cyrillic_paths(tmp_path, first_turn_alive):
    """The block that builds $retryArgs is taken from boot_recovery.ps1 AS WRITTEN and run with stand-in values - the helper itself, the stand-in claude, the prompt, the log, the working folder
    and the alert script ALL live in a folder with spaces and Cyrillic letters: if one quote were wrong the helper would never get its parameters, and the first sign would be a blackout at which
    nothing wakes. `first_turn_alive` hands the helper the pid of a turn that is still running (it must wait for exactly that pid and start nothing) or of one that is long dead (it must retry)."""
    import shutil
    d = tmp_path / "Папка с пробелами"
    d.mkdir()
    rig = Rig(d)
    subprocess.run(["cmd", "/c", str(rig.stub)], capture_output=True, env=dict(os.environ, FAKE_FAILS="9"), timeout=60)
    if not (d / "count.txt").exists():
        pytest.skip("cmd.exe cannot address a Cyrillic path on this OEM code page: nothing to learn about the quoting here")
    (d / "count.txt").unlink()
    (d / "args.txt").unlink()
    helper_copy = d / "duty_resume_retry.ps1"
    shutil.copy(HELPER, helper_copy)
    rig.log.write_text(FAILURE, encoding="utf-8")
    first = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(%d)" % (30 if first_turn_alive else 0)])
    if not first_turn_alive:
        first.wait()
    lines = _boot_text().splitlines()
    i = next(k for k, ln in enumerate(lines) if "$retryArgs = @(" in ln and not ln.strip().startswith("#"))
    block = lines[i:i + 3]
    assert block[2].rstrip().endswith("'\"'))"), block                                  # the three lines of the array, the last one closes it
    q = lambda p: str(p).replace("'", "''")                                          # noqa: E731
    snippet = "\n".join([
        "$retryScript = '%s'" % q(helper_copy),
        "$claudeCmd = [pscustomobject]@{ Source = '%s' }" % q(rig.stub),
        "$duty = [pscustomobject]@{ session_id = 'sid-2' }",
        "$promptFile = '%s'" % q(rig.prompt),
        "$resumeLog = '%s'" % q(rig.log),
        "$wd = '%s'" % q(d),
        "$first = [pscustomobject]@{ Id = %d }" % first.pid,
        "$stanAlert = '%s'" % q(rig.alert),
    ] + block + [
        "$retryArgs += @('-GapSec', '1', '-FirstWaitSec', '2', '-Attempts', '2', '-Python', '%s')" % q(console_python()),
        "$h = Start-Process powershell.exe -ArgumentList $retryArgs -WindowStyle Hidden -PassThru",
        "$h.WaitForExit()",
        "exit $h.ExitCode",
    ])
    script = tmp_path / "snippet.ps1"
    script.write_bytes(b"\xef\xbb\xbf" + snippet.encode("utf-8"))
    env = dict(os.environ, FAKE_FAILS="0")
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], capture_output=True, text=True, encoding="cp866", errors="replace", env=env, timeout=180)
    finally:
        first.kill()
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr, rig.retry_log())
    if first_turn_alive:
        assert rig.count() == 0 and "жду конец первого хода (pid %d" % first.pid in rig.retry_log() and "всё ещё идёт" in rig.retry_log(), rig.retry_log()
    else:
        assert rig.count() == 1 and "попытка 1 прошла" in rig.retry_log(), rig.retry_log()
        assert re.search(r'-p "Rabota sessii .* --resume sid-2', rig.args()[0]), rig.args()
