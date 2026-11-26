# -*- coding: utf-8 -*-
"""A campaign whose circuit breaker trips must FINISH, not hang.

The incident (2026-08-11, ticket 20260811_100341_dc6236, T42 gold fold9):
the cache volume filled up, 30 trials failed back-to-back on
"OSError: [Errno 28] No space left on device", the mass-fail circuit
breaker tripped - and the process then stayed alive and idle for 71
minutes (0% CPU, one child: the ssh --watch session, log frozen) until an
operator cancelled the ticket. The manager treats a live owner_pid as a
running ticket, so four queued tickets - two of them re-queued
walk-forward folds - waited 3.5h behind a campaign that had already
decided to do nothing.

The blocking cause was that the breaker's ONLY propagation channel was
"_ask_next() now returns None": the remote feeder hears that only when it
CALLS _ask_next(), and it parks in its backpressure branch
(len(inflight) >= remote_max_workers + 4) until the poller retires
in-flight run_ids - which needs the remote box to deliver results that,
on a full local disk, never land. The master then sat in the unbounded
`for t in remote_threads: t.join()`.

These tests drive that exact geometry with fakes - no optimization, no
MT5, no farm, no ssh - and pin the four properties the fix must keep:
the campaign returns, it returns FAST, it tears down even when a teardown
step raises, and the watchdog belt fires only on a real stall.
"""

import io
import json
import re
import subprocess
import tarfile
import threading
import time
from datetime import datetime

import pytest

import python_bridge.optimize_supervisor_config_fast as of

from python_bridge.loadtest import scheduler as sched_mod
from python_bridge.loadtest.scheduler import AdaptiveScheduler, Job, JobResult
# GUARD (T-203, 03.09.2026). Этот файл стерёг выход кампании и ГОД стоял вне
# набора, который гоняется на коммит: маркера не было, preflight его не звал,
# и test_healthy_campaign_is_untouched краснел неизвестно сколько - его нашёл
# только полный ночной прогон. Маркер выдан ПОСЛЕ починки: красный файл в
# guard-наборе заблокировал бы все коммиты.
pytestmark = pytest.mark.guard


# A campaign that cannot decide to quit inside this budget is the bug.
# Generous vs. what the fixed path needs (the poller wakes from its 4s
# sleep the moment the abort event is set), tight vs. the 71-minute wedge.
CAMPAIGN_TIMEOUT_SEC = 25.0

ENOSPC = "OSError: [Errno 28] No space left on device"


# ---------------------------------------------------------------------------
# fakes
# ---------------------------------------------------------------------------
class _FakeCompleted:
    def __init__(self, stdout="", returncode=0):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = ""


class _FakeSsh:
    """Records every remote command the campaign issues; never touches a
    network. `fail_on` makes matching commands raise, to prove a teardown
    step that dies does not take the rest of the teardown with it."""

    def __init__(self, fail_on=None):
        self.commands: list[str] = []
        self.fail_on = fail_on

    def run(self, cmd, **kwargs):
        text = " ".join(str(c) for c in cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
        self.commands.append(text)
        if self.fail_on and self.fail_on in text:
            raise RuntimeError(f"fake ssh exploded on {self.fail_on!r}")
        return _FakeCompleted(stdout="")

    def saw(self, needle: str) -> bool:
        return any(needle in c for c in self.commands)


class _FakeFarm(_FakeSsh):
    """A FARMNODE that actually ANSWERS: it remembers every config the feeder
    publishes and hands the finished result back on the next poll, tar and
    all. Needed to prove the HEALTHY remote loop still terminates the way it
    did before the abort plumbing landed."""

    def __init__(self, payload):
        super().__init__()
        self.payload = payload
        self.published: list[str] = []

    def run(self, cmd, **kwargs):
        text = " ".join(str(c) for c in cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
        self.commands.append(text)
        m = re.search(r"cat > \S+/([^/\s]+)\.json\.tmp", text)
        if m:
            self.published.append(m.group(1))
            return _FakeCompleted("")
        if " ls " in text:
            return _FakeCompleted(" ".join(f"{r}.result.json" for r in self.published))
        if "tar cf - " in text:
            names = text.split("tar cf - ", 1)[1].split()
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tf:
                blob = json.dumps(self.payload).encode("utf-8")
                for name in names:
                    info = tarfile.TarInfo(name)
                    info.size = len(blob)
                    tf.addfile(info, io.BytesIO(blob))
            return _FakeCompleted(buf.getvalue())
        return _FakeCompleted("")


class _FakeProc:
    """The ssh --watch session. Alive until killed; wait() times out exactly
    like a session that is still holding the remote batch_runner."""

    def __init__(self):
        self.killed = False
        self.waited_with = None
        self._alive = True

    def poll(self):
        return None if self._alive else -9

    def kill(self):
        self.killed = True
        self._alive = False

    def wait(self, timeout=None):
        self.waited_with = timeout
        if self._alive:
            raise subprocess.TimeoutExpired(cmd="ssh", timeout=timeout)
        return 0


class _FakeSubprocess:
    """Drop-in for the `subprocess` module inside the campaign's namespace."""

    DEVNULL = subprocess.DEVNULL
    STDOUT = subprocess.STDOUT
    PIPE = subprocess.PIPE
    TimeoutExpired = subprocess.TimeoutExpired
    CalledProcessError = subprocess.CalledProcessError

    def __init__(self, ssh: _FakeSsh, watch_proc: _FakeProc):
        self.ssh = ssh
        self.watch_proc = watch_proc
        self.popen_calls: list[list[str]] = []

    def run(self, cmd, **kwargs):
        return self.ssh.run(cmd, **kwargs)

    def Popen(self, cmd, **kwargs):  # noqa: N802 - mirrors subprocess.Popen
        self.popen_calls.append(cmd)
        return self.watch_proc


class _ScriptedScheduler:
    """Stands in for AdaptiveScheduler. Pulls trials from job_source and
    resolves each one immediately: `failures` of them the way the incident's
    trials died (rc=1, ENOSPC), the rest as clean successes."""

    def __init__(self, returncode=1, payload=None):
        self.returncode = returncode
        self.payload = payload
        self.saw_should_abort = False
        self.dispatched: list[str] = []

    def run(self, jobs, on_complete=None, job_source=None, should_abort=None,
            source_done=None):
        # source_done (2026-08-12): the real scheduler keeps polling a DRY
        # source until the campaign says it is finished - a double that stops
        # on the first empty hand would hide the very bug it was added for.
        self.saw_should_abort = self.saw_should_abort or should_abort is not None
        self.saw_source_done = source_done is not None
        while job_source is not None:
            if should_abort is not None and should_abort():
                break
            nxt = job_source()
            if nxt is None:
                if source_done is None or source_done():
                    break
                continue
            self.dispatched.append(nxt.job_id)
            if on_complete is not None:
                on_complete(JobResult(
                    job_id=nxt.job_id, returncode=self.returncode,
                    stdout=json.dumps(self.payload) if self.payload else "",
                    stderr="" if self.returncode == 0 else ENOSPC,
                    wall_seconds=0.01, estimated_memory_mb=1.0))
        return []


_GOOD_PAYLOAD = {"metrics": {"trades": 12, "equity_recovery_factor": 1.5,
                             "net_profit": 100.0}}


def _no_calibration(*args, **kwargs):
    raise RuntimeError("no mem-calibration history in tests")


def _patch_campaign_env(monkeypatch, ssh, watch, scheduler):
    """Everything that would otherwise reach MT5, git, the farm or the
    network. What stays REAL: optuna, the RunCatalog, the search space and
    the whole of optimize()'s own control flow - the thing under test."""
    monkeypatch.setattr(of, "subprocess", _FakeSubprocess(ssh, watch))
    monkeypatch.setattr(of, "_remote_preflight", lambda *a, **k: True)
    monkeypatch.setattr(of, "load_mem_calibration", _no_calibration)
    monkeypatch.setattr(of, "AdaptiveScheduler", lambda **kwargs: scheduler)
    monkeypatch.setattr(of.provenance, "engine_fingerprint", lambda **k: {"engine": "test"})
    monkeypatch.setattr(of.mt5_feed, "connect", lambda *a, **k: None)
    monkeypatch.setattr(of.mt5_feed, "shutdown", lambda *a, **k: None)
    monkeypatch.setattr(of.mt5_feed, "representative_price", lambda *a, **k: 1.1)


def _run_campaign(tmp_path, monkeypatch, *, scheduler, n_trials=60,
                  remote_max_workers=1, stall_timeout_min=0.0, ssh=None):
    """Run the REAL optimize() on a background daemon thread and refuse to
    wait forever for it - a hang must fail the test, not freeze the suite."""
    ssh = ssh or _FakeSsh()
    watch = _FakeProc()
    _patch_campaign_env(monkeypatch, ssh, watch, scheduler)

    out: dict = {}

    def _go():
        try:
            out["study"], out["catalog"] = of.optimize(
                symbol="EURUSD",
                date_from=datetime(2024, 1, 1),
                date_to=datetime(2024, 3, 1),
                n_trials=n_trials,
                catalog_dir=str(tmp_path / "cat"),
                scratch_dir=str(tmp_path / "scratch"),
                max_workers=2,
                active_fields=("grid_step_base_pips_buy",),
                skip_validate=True,
                skip_margin_check=True,
                skip_dedup=True,
                remote_host="worker@203.0.113.9",
                remote_repo_path="/home/worker/setka",
                remote_max_workers=remote_max_workers,
                stall_timeout_min=stall_timeout_min,
            )
        except BaseException as e:  # noqa: BLE001 - reported by the assertions below
            out["error"] = e

    t = threading.Thread(target=_go, daemon=True, name="campaign-under-test")
    started = time.monotonic()
    t.start()
    t.join(timeout=CAMPAIGN_TIMEOUT_SEC)
    out["alive"] = t.is_alive()
    out["seconds"] = time.monotonic() - started
    out["ssh"] = ssh
    out["watch"] = watch
    return out


# ---------------------------------------------------------------------------
# (a)+(b) the breaker path returns, nonzero, without blocking
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def breaker_run(tmp_path_factory):
    """ONE real campaign driven into the circuit breaker, shared by every
    assertion below - the run is identical for all of them and re-doing it
    per test only burns suite time.

    THE incident, reproduced: remote_max_workers=1 parks the feeder at 5
    in-flight configs the fake farm never answers, exactly as on 11.08, and
    the local pool fails trial after trial on ENOSPC. Before the fix the
    join() inside optimize() never returned and this fixture would time out.
    """
    sched = _ScriptedScheduler(returncode=1)
    with pytest.MonkeyPatch.context() as mp:
        out = _run_campaign(tmp_path_factory.mktemp("breaker"), mp,
                            scheduler=sched, n_trials=200)
    out["scheduler"] = sched
    return out


def test_breaker_campaign_finishes_instead_of_hanging(breaker_run):
    assert not breaker_run["alive"], (
        f"campaign still running {breaker_run['seconds']:.0f}s after the circuit "
        f"breaker - this is the 3.5h queue wedge")
    assert "error" not in breaker_run, \
        f"campaign raised instead of finishing: {breaker_run.get('error')!r}"
    assert breaker_run["seconds"] < CAMPAIGN_TIMEOUT_SEC


def test_breaker_campaign_exits_nonzero(breaker_run):
    """The manager marks rc!=0 tickets failed and the walk-forward driver
    knows how to retry a campaign_failed fold - so the breaker MUST reach
    main()'s failure arm, i.e. the study must carry abort_reason."""
    study = breaker_run["study"]
    reason = study.user_attrs.get("abort_reason")
    assert reason and "consecutive trial failures" in reason
    assert ENOSPC in reason  # the dominant signature is named, not just counted
    n_completed = len([t for t in study.trials if t.state.name == "COMPLETE"])
    assert of._failure_reason(reason, n_completed, len(study.trials)) == reason


def test_breaker_stops_issuing_trials_well_before_the_budget(breaker_run):
    """A tripped breaker must not keep grinding the budget into FAIL cards:
    30 local failures + at most the handful the parked feeder swallowed,
    out of a 200-trial budget."""
    assert len(breaker_run["scheduler"].dispatched) < 60, \
        "breaker did not stop the dispatch loop"


def test_breaker_tears_down_the_remote_session_it_owns(breaker_run):
    """Abandoning the farm is not optional: the watch session is killed and
    the per-campaign remote workspace is wiped, or the FARMNODE keeps chewing
    on trials whose results nobody will ever record."""
    assert breaker_run["watch"].killed, "ssh --watch session left alive after the abort"
    assert breaker_run["ssh"].saw("pkill -f 'campaign_watch_")
    assert breaker_run["ssh"].saw("rm -rf ")


def test_local_pool_gets_an_abort_signal(breaker_run):
    """_ask_next() returning None can only stop NEW work; a campaign that has
    already failed must also be able to abandon jobs that are RUNNING."""
    assert breaker_run["scheduler"].saw_should_abort


# ---------------------------------------------------------------------------
# backward compatibility: a campaign that never trips the breaker
# ---------------------------------------------------------------------------
def test_healthy_campaign_is_untouched(tmp_path, monkeypatch):
    """Local pool AND a farm that answers: every trial completes, no abort
    reason, no failure exit - and the watch session is DRAINED (the 120s
    wait), not force-killed. The pre-2026-08-11 shutdown, unchanged."""
    sched = _ScriptedScheduler(returncode=0, payload=_GOOD_PAYLOAD)
    out = _run_campaign(tmp_path, monkeypatch, scheduler=sched, n_trials=6,
                        ssh=_FakeFarm(_GOOD_PAYLOAD))

    assert not out["alive"], "healthy campaign did not finish"
    assert "error" not in out, f"healthy campaign raised: {out.get('error')!r}"
    study = out["study"]
    assert study.user_attrs.get("abort_reason") is None
    n_completed = len([t for t in study.trials if t.state.name == "COMPLETE"])
    assert n_completed == 6, f"only {n_completed}/6 trials completed"
    assert of._failure_reason(None, n_completed, len(study.trials)) is None
    # the remote side really was exercised: the farm was fed and answered
    assert out["ssh"].published
    assert out["ssh"].saw("touch ") and out["ssh"].saw("/STOP")
    # drained, not force-killed: wait(120) first, kill only because this
    # fake ssh session never exits on its own
    assert out["watch"].waited_with == 120


def test_a_dead_poller_degrades_the_campaign_instead_of_wedging_it(tmp_path, monkeypatch):
    """Nothing except the poller ever discards a run_id from `inflight`, so a
    poller killed by an unhandled exception (a full disk under
    _record_result, an ssh raising past its own handler) used to leave the
    feeder parked on backpressure forever - and the master in t.join()
    forever. It must now cost the remote trials, not the process."""
    sched = _ScriptedScheduler(returncode=0, payload=_GOOD_PAYLOAD)
    out = _run_campaign(tmp_path, monkeypatch, scheduler=sched, n_trials=8,
                        ssh=_FakeSsh(fail_on=" ls "))

    assert not out["alive"], "a dead poller wedged the campaign"
    assert "error" not in out, f"campaign raised: {out.get('error')!r}"
    assert sched.dispatched, "the local pool never got to spend the budget"


# ---------------------------------------------------------------------------
# (c) teardown survives a step that raises
# ---------------------------------------------------------------------------
def test_teardown_continues_when_a_step_raises():
    """Before 2026-08-11 the pkill and the rm -rf shared one try block, so an
    ssh that died on the pkill silently skipped the workspace wipe."""
    ssh = _FakeSsh(fail_on="pkill")
    watch = _FakeProc()
    log = _RecordingLog()

    gave_up = of._teardown_remote(
        ssh_cmd=["ssh", "worker@203.0.113.9"], campaign_token="T42_XAUUSD_fold9_IS",
        remote_cfg_dir="/tmp/campaign_watch_T42", remote_out_dir="/tmp/campaign_watch_T42_out",
        watch_proc=watch, watch_log=_FakeLog(), force=True, runner=ssh.run, log=log)

    assert gave_up == ["remote pkill"]
    assert ssh.saw("rm -rf /tmp/campaign_watch_T42"), "wipe skipped because pkill raised"
    assert watch.killed
    assert any("gave up" in m for m in log.messages)


def test_teardown_survives_a_watch_session_that_cannot_be_killed():
    """Even the FIRST step dying must not stop the remote reap."""
    class _Unkillable(_FakeProc):
        def kill(self):
            raise OSError("access denied")

    ssh = _FakeSsh()
    watch_log = _FakeLog()
    gave_up = of._teardown_remote(
        ssh_cmd=["ssh", "worker@203.0.113.9"], campaign_token="T42",
        remote_cfg_dir="/tmp/cw", remote_out_dir="/tmp/cw_out",
        watch_proc=_Unkillable(), watch_log=watch_log, force=True,
        runner=ssh.run, log=lambda m: None)

    assert "watch-session shutdown" in gave_up
    assert ssh.saw("pkill") and ssh.saw("rm -rf")
    assert watch_log.closed


def test_teardown_without_a_remote_does_nothing_and_says_nothing():
    """A local-only campaign must not grow a teardown it never had."""
    assert of._teardown_remote(ssh_cmd=None, campaign_token=None,
                               remote_cfg_dir=None, remote_out_dir=None,
                               force=False, log=lambda m: None) == []


class _FakeLog:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _RecordingLog:
    def __init__(self):
        self.messages: list[str] = []

    def __call__(self, message):
        self.messages.append(message)


# ---------------------------------------------------------------------------
# (d) the watchdog belt
# ---------------------------------------------------------------------------
def _watchdog(stall_sec, grace_sec=0.15):
    """reap_children is stubbed out on purpose: the real one kills THIS
    process's children, and in a test that process is pytest."""
    fired: list[str] = []
    exits: list[int] = []
    wd = of._StallWatchdog(
        stall_sec=stall_sec, poll_sec=0.02, grace_sec=grace_sec,
        on_stall=fired.append, hard_exit=exits.append, log=lambda m: None,
        reap_children=lambda: 0)
    return wd, fired, exits


def _wait_for(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_watchdog_never_fires_while_trials_keep_resolving():
    """The false-positive that would be worse than the bug: killing a healthy
    campaign. Progress here is reported for 4x the stall threshold."""
    wd, fired, exits = _watchdog(stall_sec=0.3)
    wd.start()
    try:
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            wd.note_progress()
            time.sleep(0.03)
    finally:
        wd.stop()
    assert fired == [] and exits == []


def test_watchdog_fires_only_after_the_threshold():
    wd, fired, exits = _watchdog(stall_sec=0.5)
    wd.start()
    try:
        time.sleep(0.2)
        assert fired == [], "watchdog fired before its own threshold"
        assert _wait_for(lambda: fired, timeout=3.0), "watchdog never fired on a real stall"
    finally:
        wd.stop()
    assert "no trial resolved" in fired[0]


def test_watchdog_hard_exits_when_the_cooperative_abort_is_ignored():
    """The whole point of the belt: the wedge it guards against is a main
    thread no cooperative signal can reach."""
    wd, fired, exits = _watchdog(stall_sec=0.2, grace_sec=0.1)
    wd.start()
    try:
        assert _wait_for(lambda: exits, timeout=3.0), "no hard exit after the grace window"
    finally:
        wd.stop()
    assert exits == [of._WATCHDOG_EXIT_CODE] and of._WATCHDOG_EXIT_CODE != 0


def test_watchdog_does_not_hard_exit_when_the_campaign_shuts_down_in_time():
    """A cooperative teardown that finishes inside the grace window must be
    left alone - main() still gets to print its summary and exit 2."""
    exits: list[int] = []
    holder = {}

    def _on_stall(reason):
        holder["wd"].stop()   # the campaign got the message and is leaving

    wd = of._StallWatchdog(stall_sec=0.15, poll_sec=0.02, grace_sec=0.5,
                           on_stall=_on_stall, hard_exit=exits.append,
                           log=lambda m: None, reap_children=lambda: 0)
    holder["wd"] = wd
    wd.start()
    assert _wait_for(lambda: wd.fired, timeout=3.0)
    time.sleep(0.7)  # longer than the grace window
    assert exits == []


def test_watchdog_reaps_its_workers_before_the_hard_exit():
    """os._exit() leaves children running, and the wedge this belt catches is
    exactly the one where a local worker still holds cores and RAM."""
    order: list[str] = []
    wd = of._StallWatchdog(stall_sec=0.1, poll_sec=0.02, grace_sec=0.05,
                           on_stall=lambda r: order.append("abort"),
                           hard_exit=lambda code: order.append("exit"),
                           log=lambda m: None,
                           reap_children=lambda: order.append("reap"))
    wd.start()
    try:
        assert _wait_for(lambda: "exit" in order, timeout=3.0)
    finally:
        wd.stop()
    assert order == ["abort", "reap", "exit"]


def test_watchdog_is_disarmed_when_the_flag_is_zero():
    """--stall-timeout-min 0 is a real off switch (no thread, no belt)."""
    parser = of._build_parser()
    args = parser.parse_args(["EURUSD", "2024-01-01", "2024-03-01", "--stall-timeout-min", "0"])
    assert args.stall_timeout_min == 0.0


def test_watchdog_default_is_far_above_the_slowest_real_trial():
    """1h48m is the slowest legitimate single trial on record (GBPUSD
    op_stop ladder, 2026-07-31); the default must not be able to shoot it."""
    parser = of._build_parser()
    args = parser.parse_args(["EURUSD", "2024-01-01", "2024-03-01"])
    assert args.stall_timeout_min == of._STALL_TIMEOUT_MIN_DEFAULT
    assert args.stall_timeout_min >= 2 * 108


# ---------------------------------------------------------------------------
# the scheduler's own abandon path
# ---------------------------------------------------------------------------
def test_scheduler_should_abort_kills_running_jobs(monkeypatch):
    """should_abort must reach jobs that have ALREADY started - the ones a
    job_source returning None can never stop."""
    killed: list[str] = []

    class _Proc:
        def __init__(self, job_id):
            self.job_id = job_id
            self.pid = 424242
            self.returncode = None

        def poll(self):
            return None  # never finishes on its own - the wedge

        def kill(self):
            killed.append(self.job_id)

    class _Sub:
        DEVNULL = subprocess.DEVNULL

        def Popen(self, command, **kwargs):  # noqa: N802
            return _Proc(command[-1])

    monkeypatch.setattr(sched_mod, "subprocess", _Sub())
    monkeypatch.setattr(sched_mod.AdaptiveScheduler, "_live_memory_mb",
                        staticmethod(lambda proc: 1.0))

    ticks = {"n": 0}

    def _should_abort():
        ticks["n"] += 1
        return ticks["n"] > 1  # let one job start, then abandon everything

    sched = AdaptiveScheduler(max_workers=1, poll_interval=0.01, max_memory_fraction=1.0)
    started = time.monotonic()
    results = sched.run([Job(job_id="j1", command=["python", "-c", "j1"],
                             estimated_tick_count=1)],
                        should_abort=_should_abort)
    assert time.monotonic() - started < 5.0
    assert killed == ["j1"]
    assert results == []


def test_scheduler_without_should_abort_is_unchanged():
    """The default stays exactly the pre-2026-08-11 behavior."""
    sched = AdaptiveScheduler(max_workers=1, poll_interval=0.01)
    assert sched.run([]) == []


# ---------------------------------------------------------------------------
# the exit-code contract
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("abort_reason,n_completed,n_trials,expected_failure", [
    ("30 consecutive trial failures; dominant error: ENOSPC", 0, 31, True),
    ("stall watchdog: no trial resolved for 245 min (limit 240 min)", 12, 40, True),
    (None, 0, 12, True),      # everything failed/pruned - still a failed ticket
    (None, 12, 40, False),    # a normal campaign
    (None, 0, 0, False),      # nothing ever asked (n_trials=0) - not a failure
])
def test_failure_reason_contract(abort_reason, n_completed, n_trials, expected_failure):
    assert bool(of._failure_reason(abort_reason, n_completed, n_trials)) is expected_failure
