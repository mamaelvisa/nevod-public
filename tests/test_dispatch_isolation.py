# -*- coding: utf-8 -*-
"""T-210: two dispatchers must not kill each other, and a dead channel must
not smuggle farm work onto the operator's machine.

THE TWO DEFECTS, both seen 04.09.2026.

  1. A SECOND dispatcher killed the FIRST. The remote watch dir was named
     after the caller's scratch dir alone - one name per STUDY - while every
     sweep driver passes a constant study name and takes the symbol from the
     command line (scripts/t211_skim_sweep.py:223). Two dispatchers on
     different symbols therefore shared `dispatch_watch_study_<name>`, and the
     newcomer's pre-launch `pkill` + `rm -rf` reaped the incumbent's
     batch_runner: «watch session died (exit 255)», at any start delay - which
     is exactly why it never looked like a start-time race.
  2. allow_local_fallback=False did not hold on the channel-death branch. The
     flag governed only the initial routing decision, so when the channel died
     the feeder requeued the tail into LOCAL slots and three remote_worker
     processes woke up on the operator's Windows box - eight four-year
     backtests on a machine that also carries live trading.

WHY FAKES AND NOT A RUN. The farm cannot be touched to prove this: a second
watch session is the very thing that kills the first, so the reproduction IS
the incident. The fakes drive the exact geometry instead - a watch session
that dies mid-batch, a farm that answers with one result before it goes - and
every assertion here could only pass if the fix is wired in.
"""
import json
import os
import re
import subprocess
import threading

import pytest

from python_bridge import dispatch
from python_bridge.dispatch import RemoteSpec, _kill_pattern, run_jobs, watch_namespace

# T-087: guards the dispatcher, the instrument every campaign rides on.
pytestmark = pytest.mark.guard

PAYLOAD = {"metrics": {"net_profit": 1234.0}, "trades": 7}
WORKER_MODULES = ("python_bridge.remote.remote_worker",
                  "python_bridge.loadtest.supervisor_worker")


# ---------------------------------------------------------------------------
# fakes - no ssh, no scp, no farm, no worker
# ---------------------------------------------------------------------------
class _FakeCompleted:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class _FakeWatchProc:
    """The `ssh ... batch_runner --watch` session. Alive until `dies()` says
    otherwise, then it reports 255 - what ssh returns for a remote command
    killed by a signal, i.e. what the incumbent dispatcher actually saw."""

    def __init__(self, lines, dies, returncode=255):
        self.stdout = list(lines)     # the reader thread just iterates it
        self.returncode = None
        self.killed = False
        self._dies = dies
        self._rc = returncode

    def poll(self):
        if self._dies():
            self.returncode = self._rc
            return self._rc
        return None

    def kill(self):
        self.killed = True
        self.returncode = -9


class _FakeFarm:
    """Stands in for the `subprocess` module inside dispatch's namespace.

    Records every remote command, serves the result files the feeder scp's
    back, and answers a LOCAL worker launch with a payload - so a test can
    tell "the farm did it" from "the operator's box did it" by the argv alone.
    """

    DEVNULL = subprocess.DEVNULL
    STDOUT = subprocess.STDOUT
    PIPE = subprocess.PIPE
    TimeoutExpired = subprocess.TimeoutExpired
    CalledProcessError = subprocess.CalledProcessError

    def __init__(self, announce=(), die_after_results=1):
        self.commands: list[str] = []
        self.local_cmds: list[str] = []
        self.popen_argv: list[list[str]] = []
        self.results_served = 0
        self.lock = threading.Lock()
        self.proc = _FakeWatchProc(
            announce, dies=lambda: self.results_served >= die_after_results)

    # -- subprocess API ----------------------------------------------------
    def run(self, cmd, **kw):
        argv = [str(c) for c in cmd]
        text = " ".join(argv)
        with self.lock:
            self.commands.append(text)
        if any(m in argv for m in WORKER_MODULES):
            with self.lock:
                self.local_cmds.append(text)
            return _FakeCompleted(stdout=json.dumps(PAYLOAD) + "\n")
        if argv and argv[0] == "scp":
            self._scp(argv)
        return _FakeCompleted()

    def Popen(self, cmd, **kw):        # noqa: N802 - mirrors subprocess.Popen
        argv = [str(c) for c in cmd]
        with self.lock:
            self.popen_argv.append(argv)
            self.commands.append(" ".join(argv))
        return self.proc

    # -- helpers -----------------------------------------------------------
    def _scp(self, argv):
        """Only the result fetch is materialized: the feeder json.loads what
        it pulled, so a silent no-op here would read as a failed job."""
        dest = argv[-1]
        for a in argv[1:-1]:
            if a.endswith(".result.json") and ":" in a:
                os.makedirs(dest, exist_ok=True)
                with open(os.path.join(dest, a.rsplit("/", 1)[-1]), "w",
                          encoding="utf-8") as f:
                    json.dump(PAYLOAD, f)
                with self.lock:
                    self.results_served += 1

    def ssh_cmds(self) -> list[str]:
        return [c for c in self.commands if c.startswith("ssh ")]

    def watch_cmd(self) -> str:
        return " ".join(self.popen_argv[0])


def _dispatch(monkeypatch, tmp_scratch, *, symbol="XAUUSD", jobs=4,
              allow_local_fallback=True, local_workers=2, announce=("j0",)):
    """One dispatcher run against a farm whose watch session dies mid-batch."""
    farm = _FakeFarm(announce=[f"[batch] 1 ok {n}.json 12.3s\n" for n in announce])
    monkeypatch.setattr(dispatch, "subprocess", farm)
    # the incident's own branch: the live terminal owns this box, so a local
    # slot would spawn remote_worker (the process the operator counted)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")

    results, failures = run_jobs(
        jobs={f"j{i}": {"n": i} for i in range(jobs)},
        symbol=symbol, date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[], scratch=str(tmp_scratch), local_workers=local_workers,
        remote=RemoteSpec(host="worker@farm", repo_path="/home/worker/setka"),
        job_timeout=60, progress=False,
        allow_local_fallback=allow_local_fallback)
    return farm, results, failures


# ---------------------------------------------------------------------------
# defect 2: allow_local_fallback=False holds on the channel-death branch
# ---------------------------------------------------------------------------
def test_a_dead_channel_never_reaches_the_local_box(tmp_path, monkeypatch):
    """THE acceptance test of T-210: remote-only means remote-only.

    The channel dies with three of four jobs unreported. They must land in
    failures, and not one worker process may be launched on this machine.
    """
    farm, results, failures = _dispatch(monkeypatch, tmp_path / "study_t210",
                                        allow_local_fallback=False)
    assert list(results) == ["j0"], "the job the farm DID finish must survive"
    assert sorted(failures) == ["j1", "j2", "j3"], failures
    assert farm.local_cmds == [], (
        "farm work ran on the operator's machine with local fallback "
        f"disabled: {farm.local_cmds[:2]}")
    assert all("fallback is disabled" in v for v in failures.values()), failures


def test_the_never_sent_remainder_is_failed_too(tmp_path, monkeypatch):
    """The tail the feeder never got to send is farm work as well.

    Failing only the in-flight jobs would leave the rest sitting in the shared
    queue - and the post-join drain would then run them locally, which is the
    bug wearing a different hat.
    """
    # one slot, feed_ahead 4 -> the pipeline takes 5 of the 9 jobs, 4 stay queued
    farm = _FakeFarm(announce=["[batch] 1 ok j0.json 12.3s\n"])
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")

    results, failures = run_jobs(
        jobs={f"j{i}": {"n": i} for i in range(9)},
        symbol="XAUUSD", date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[], scratch=str(tmp_path / "study_t210"), local_workers=2,
        remote=RemoteSpec(host="worker@farm", repo_path="/home/worker/setka",
                          max_workers=1, feed_ahead=4),
        job_timeout=60, progress=False, allow_local_fallback=False)

    assert list(results) == ["j0"]
    assert len(failures) == 8, failures
    assert farm.local_cmds == [], farm.local_cmds


def test_the_fallback_still_works_when_the_caller_allows_it(tmp_path, monkeypatch):
    """The other half of the fix: True must behave exactly as before.

    A guard that quietly turns the fallback off for everyone would cost more
    than the bug - most callers legitimately want the tail finished locally.
    """
    farm, results, failures = _dispatch(monkeypatch, tmp_path / "study_t210",
                                        allow_local_fallback=True)
    assert failures == {}, failures
    assert sorted(results) == ["j0", "j1", "j2", "j3"]
    assert len(farm.local_cmds) == 3, farm.local_cmds
    assert all("python_bridge.remote.remote_worker" in c
               for c in farm.local_cmds), farm.local_cmds


def test_the_flag_reaches_run_jobs_from_the_study_dispatcher():
    """A flag without a caller is no flag (CLAUDE.md).

    dispatch_configs is where every sweep sets allow_local_fallback=False;
    if it stops handing it down, the fix above is dead code.
    """
    import inspect

    from python_bridge import study

    for fn in (study.dispatch_configs, study.dispatch_multi_symbol):
        src = inspect.getsource(fn)
        assert "allow_local_fallback=allow_local_fallback" in src, (
            f"{fn.__name__} no longer passes the flag to run_jobs")


# ---------------------------------------------------------------------------
# defect 1: two dispatchers coexist
# ---------------------------------------------------------------------------
def test_the_watch_namespace_is_unique_per_dispatcher():
    """Same study, same symbol, two processes - two names.

    The old namespace was the scratch basename, which is constant across
    symbols AND across runs; two callers therefore got the same remote dir.
    """
    a = watch_namespace("/repo/scratch/study_t211_skim", "EURGBP")
    b = watch_namespace("/repo/scratch/study_t211_skim", "EURGBP")
    c = watch_namespace("/repo/scratch/study_t211_skim", "CADCHF")
    assert a != b and a != c and b != c, (a, b, c)
    assert "study_t211_skim" in a and "EURGBP" in a, a
    assert re.fullmatch(r"[A-Za-z0-9_.-]+", a), a


def test_a_kill_pattern_cannot_reach_the_neighbour():
    """`pkill -f` is a SUBSTRING match, so a prefix is a loaded gun.

    The watch dir stands next to `<dir>_out` on the same command line, so the
    unanchored pattern matches anything that merely STARTS with our namespace.
    """
    mine = "/home/worker/setka/scratch/dispatch_watch_study_x_EURGBP_11_aa11bb"
    theirs = mine + "_2"
    their_cmd = f"venv/bin/python -m python_bridge.remote.batch_runner {theirs} {theirs}_out EURGBP"
    my_cmd = f"venv/bin/python -m python_bridge.remote.batch_runner {mine} {mine}_out EURGBP"

    assert re.search(_kill_pattern(mine), my_cmd), "must still reap its OWN runner"
    assert not re.search(_kill_pattern(mine), their_cmd), (
        "the pattern reaches a neighbouring namespace - this is the 04.09 kill")
    # control: the unanchored pattern this replaced DID reach it
    base = os.path.basename(mine)
    assert re.search(f"[{base[0]}]{base[1:]}", their_cmd)


def test_two_dispatchers_do_not_reap_each_other(tmp_path, monkeypatch):
    """End to end, the 04.09 pairing: same driver, same scratch, two symbols.

    Neither dispatcher's pre-launch pkill may match the other's watch command,
    and neither `rm -rf` may name the other's directory.
    """
    scratch = tmp_path / "study_t211_skim"      # ONE study name, as the driver passes it
    farm_a, _, _ = _dispatch(monkeypatch, scratch, symbol="CADCHF",
                             allow_local_fallback=False)
    farm_b, _, _ = _dispatch(monkeypatch, scratch, symbol="EURGBP",
                             allow_local_fallback=False)

    dirs = []
    for farm in (farm_a, farm_b):
        wipe = next(c for c in farm.ssh_cmds() if "rm -rf" in c)
        dirs.append(re.search(r"rm -rf (\S+) ", wipe).group(1))
    assert dirs[0] != dirs[1], dirs
    assert dirs[1] not in farm_a.watch_cmd() and dirs[0] not in farm_b.watch_cmd()

    for farm, other in ((farm_a, farm_b), (farm_b, farm_a)):
        pat = re.search(r"pkill -f '([^']+)'", next(
            c for c in farm.ssh_cmds() if "pkill" in c)).group(1)
        assert re.search(pat, farm.watch_cmd()), (
            "a dispatcher that cannot reap its own orphan is no cleanup at all")
        assert not re.search(pat, other.watch_cmd()), (
            f"pkill {pat!r} reaches the other dispatcher's runner - "
            "this is exactly the exit-255 kill of 04.09")


def test_the_local_workspace_is_per_dispatcher_too(tmp_path, monkeypatch):
    """Two dispatchers share the scratch dir, and job keys repeat across
    symbols: `feed/<key>.json` and `remote_out/<key>.result.json` sitting
    directly in it meant one dispatcher shipped the OTHER symbol's config.
    A wrong number, not a crash - the worst failure shape there is."""
    scratch = tmp_path / "study_t211_skim"
    _dispatch(monkeypatch, scratch, symbol="CADCHF", allow_local_fallback=False)
    _dispatch(monkeypatch, scratch, symbol="EURGBP", allow_local_fallback=False)

    sessions = [d for d in os.listdir(scratch) if os.path.isdir(scratch / d)]
    assert len(sessions) == 2, sessions
    for d in sessions:
        assert os.path.isdir(scratch / d / "feed"), d


# ---------------------------------------------------------------------------
# review 05.09: the LOCAL slot's config file was still in the shared study dir
# ---------------------------------------------------------------------------
def test_local_slot_configs_live_in_the_per_run_namespace(tmp_path, monkeypatch):
    """Two same-study dispatchers with equal keys must never share a cfg file.

    The T-210 fix moved feed/, remote_out/ and LEASE under the per-process
    session dir, but the local slot kept writing scratch/<key>.json - the
    study-level dir both dispatchers share. With the universal key 'control'
    dispatcher B could overwrite A's config in the window between A's write
    and its worker's json.load, and A would persist B's symbol as its own
    card: a wrong number, not a crash (night review, 05.09).
    """
    farm = _FakeFarm()
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")
    scratch = tmp_path / "study_side_lot"
    for sym in ("CADCHF", "EURGBP"):
        results, failures = run_jobs(
            jobs={"control": {"sym": sym}}, symbol=sym, date_from="2025-01-01",
            date_to="2025-06-01", worker_flags=[], scratch=str(scratch),
            local_workers=1, remote=None, job_timeout=60, progress=False)
        assert list(results) == ["control"] and not failures
    cfg_paths = [next(a for a in cmd.split() if a.endswith("control.json")) for cmd in farm.local_cmds]
    assert len(cfg_paths) == 2, farm.local_cmds
    assert cfg_paths[0] != cfg_paths[1], "оба диспетчера писали конфиг в один файл"
    for p in cfg_paths:
        rel = os.path.relpath(p, str(scratch)).replace("\\", "/")
        assert rel.startswith("dispatch_watch_") or "/local/" in rel, rel
        assert rel.endswith("/local/control.json"), rel
    # and the two configs really carried their own symbol
    assert [json.load(open(p, encoding="utf-8"))["sym"] for p in cfg_paths] == ["CADCHF", "EURGBP"]
