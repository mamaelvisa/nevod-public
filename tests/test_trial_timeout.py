# -*- coding: utf-8 -*-
"""One slow trial must fail ITSELF, never the pool (T-043).

The measured incident (2026-07-31): a heavy op_stop-ladder GBPUSD config
genuinely computed for 1h48m. The campaign's stall watchdog assumes a
trial finishes in 20-60 s, so a slow-but-ALIVE pool was declared DEAD and
the master's local takeover of those same heavy trials wedged the whole
campaign - about 1.5 hours lost, twice.

Half of that was fixed then: probe the remote workers before believing the
stall timer. The half left over is here. The remote side has always had a
per-trial ceiling (batch_runner's --job-timeout, which fails one trial);
the LOCAL pool had none, so a runaway ran without bound until the watchdog
took EVERYTHING down. That asymmetry is the defect.

These tests plant a genuinely slow job and run it through the real
AdaptiveScheduler with real subprocesses - the acceptance asks for a
planted slow config, not an argument.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.loadtest.scheduler import AdaptiveScheduler, Job  # noqa: E402

PY = sys.executable
TICKS = 1_000_000          # keeps the memory estimate tiny and deterministic


def _sleeper(job_id, seconds, timeout=None):
    return Job(job_id=job_id, command=[PY, "-c", f"import time; time.sleep({seconds})"],
               estimated_tick_count=TICKS, timeout_sec=timeout)


def _quick(job_id):
    return Job(job_id=job_id, command=[PY, "-c", "print('ok')"],
               estimated_tick_count=TICKS)


def test_no_timeout_set_behaves_exactly_as_before():
    """The historical contract. A campaign that sets nothing must see the
    scheduler it has always seen."""
    sch = AdaptiveScheduler(max_workers=2, poll_interval=0.05)
    assert sch.job_timeout_sec is None
    (r,) = sch.run([_quick("a")])
    assert r.returncode == 0


def test_a_planted_slow_job_is_killed_and_the_others_finish():
    """The point of the whole task: the pool survives."""
    sch = AdaptiveScheduler(max_workers=3, poll_interval=0.05, job_timeout_sec=2.0)
    t0 = time.perf_counter()
    results = {r.job_id: r for r in sch.run(
        [_sleeper("slow", 120), _quick("fast1"), _quick("fast2")])}
    elapsed = time.perf_counter() - t0

    assert results["fast1"].returncode == 0
    assert results["fast2"].returncode == 0
    assert results["slow"].returncode != 0
    # it really was killed, not waited out
    assert elapsed < 30, elapsed
    assert results["slow"].wall_seconds < 30


def test_the_timeout_is_named_in_the_result_not_just_a_bare_failure():
    """"returncode -9, empty stderr" is indistinguishable from a crash, and
    the campaign's failure-signature ledger would bucket every timeout
    under one meaningless key."""
    sch = AdaptiveScheduler(max_workers=1, poll_interval=0.05, job_timeout_sec=1.0)
    (r,) = sch.run([_sleeper("slow", 120)])
    assert "ПОТОЛОК ИСПЫТАНИЯ" in r.stderr
    assert "пул продолжает работу" in r.stderr
    assert str(r.job_id) in r.stderr


def test_a_per_job_ceiling_overrides_the_scheduler_default():
    """A caller sizing the cap from the window and deposit (the way the
    farm's --job-timeout is sized) needs the per-job value to win."""
    sch = AdaptiveScheduler(max_workers=2, poll_interval=0.05, job_timeout_sec=120.0)
    results = {r.job_id: r for r in sch.run(
        [_sleeper("tight", 60, timeout=1.0), _quick("fast")])}
    assert results["tight"].returncode != 0
    assert results["fast"].returncode == 0


def test_a_job_finishing_just_under_the_cap_is_not_touched():
    """The cap must catch a RUNAWAY, not punish slowness - a deep op_stop
    ladder legitimately runs for hours."""
    sch = AdaptiveScheduler(max_workers=1, poll_interval=0.05, job_timeout_sec=20.0)
    (r,) = sch.run([_sleeper("ok", 1.0)])
    assert r.returncode == 0
    assert "ПОТОЛОК" not in (r.stderr or "")


def test_the_children_of_a_killed_job_die_with_it():
    """An orphan that outlives its parent keeps a core and its memory while
    the pool admits new work against a budget it already spent. That exact
    shape has cost this project real farm time."""
    import tempfile

    import psutil
    marker = os.path.join(tempfile.gettempdir(), f"t043_kid_{os.getpid()}.pid")
    # parent spawns a long-lived child, writes its pid, then sleeps forever
    code = (
        "import subprocess, sys, time\n"
        f"kid = subprocess.Popen([{PY!r}, '-c', 'import time; time.sleep(300)'])\n"
        f"open({marker!r}, 'w').write(str(kid.pid))\n"
        "time.sleep(300)\n"
    )
    sch = AdaptiveScheduler(max_workers=1, poll_interval=0.05, job_timeout_sec=3.0)
    try:
        (r,) = sch.run([Job(job_id="withkid", command=[PY, "-c", code],
                            estimated_tick_count=TICKS)])
        assert r.returncode != 0
        kid_pid = int(open(marker).read().strip())
        deadline = time.time() + 10
        while time.time() < deadline and psutil.pid_exists(kid_pid):
            time.sleep(0.2)
        assert not psutil.pid_exists(kid_pid), f"ребёнок {kid_pid} пережил родителя"
    finally:
        try:
            os.unlink(marker)
        except OSError:
            pass
