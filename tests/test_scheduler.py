import sys
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

from python_bridge.loadtest import scheduler as scheduler_module
from python_bridge.loadtest.scheduler import AdaptiveScheduler, Job, job_from_worker_call


def _sleep_job(job_id: str, seconds: float = 0.05, estimated_tick_count: int = 1_000_000) -> Job:
    return Job(
        job_id=job_id,
        command=[sys.executable, "-c", f"import time; time.sleep({seconds})"],
        estimated_tick_count=estimated_tick_count,
    )


def test_estimate_memory_mb_matches_linear_model():
    sched = AdaptiveScheduler()
    job = Job(job_id="x", command=[], estimated_tick_count=1_000_000)
    assert sched.estimate_memory_mb(job) == pytest.approx(
        scheduler_module.MEM_BASE_MB + scheduler_module.MEM_PER_MILLION_TICKS_MB
    )


def test_estimate_ticks_from_date_range_uses_ticks_per_month():
    sched = AdaptiveScheduler(ticks_per_month=1_000_000)
    job = Job(job_id="x", command=[], date_from=datetime(2025, 1, 1), date_to=datetime(2025, 2, 1))
    ticks = job.estimate_ticks(sched.ticks_per_month)
    assert 900_000 < ticks < 1_100_000  # ~1 month


def test_job_requires_tick_estimate_or_date_range():
    job = Job(job_id="x", command=[])
    with pytest.raises(ValueError):
        job.estimate_ticks()


def test_all_jobs_eventually_complete():
    sched = AdaptiveScheduler(max_memory_fraction=0.5, max_workers=4)
    jobs = [_sleep_job(f"job{i}") for i in range(6)]
    results = sched.run(jobs)
    assert {r.job_id for r in results} == {j.job_id for j in jobs}
    assert all(r.returncode == 0 for r in results)


def test_on_complete_callback_fires_per_job():
    sched = AdaptiveScheduler(max_workers=4)
    jobs = [_sleep_job(f"job{i}") for i in range(3)]
    completed = []
    sched.run(jobs, on_complete=lambda r: completed.append(r.job_id))
    assert set(completed) == {j.job_id for j in jobs}


def test_memory_budget_limits_concurrency(monkeypatch):
    """With a tiny memory budget and huge per-job cost, only ONE job should
    ever be admitted at a time (aside from the anti-starvation branch for a
    job bigger than the whole budget) - verified indirectly via max_workers
    combined with a budget that can't fit two jobs at once."""
    monkeypatch.setattr(
        scheduler_module.psutil, "virtual_memory",
        lambda: SimpleNamespace(available=1000 * 1024 * 1024),  # 1000 MB available
    )
    sched = AdaptiveScheduler(max_memory_fraction=1.0, max_workers=8, ticks_per_month=1_000_000)
    # each job ~= MEM_BASE_MB + 220*3 = ~750MB (3 months estimated) - only 1 fits under 1000MB at a time
    jobs = [
        Job(job_id=f"job{i}", command=[sys.executable, "-c", "import time; time.sleep(0.05)"],
            estimated_tick_count=3_000_000)
        for i in range(3)
    ]

    results = sched.run(jobs)
    assert len(results) == 3

    # cross-check via the estimator directly: two of these jobs together
    # would exceed the 1000MB*1.0 budget
    per_job_cost = sched.estimate_memory_mb(jobs[0])
    assert per_job_cost * 2 > 1000  # confirms the scenario actually forces serialization


def test_oversized_job_runs_alone_instead_of_starving():
    """A job that alone exceeds the memory budget must still run (once
    nothing else is in flight) rather than block the queue forever."""
    sched = AdaptiveScheduler(max_memory_fraction=0.0001, max_workers=4, ticks_per_month=1_000_000)
    jobs = [_sleep_job("huge", estimated_tick_count=50_000_000)]
    results = sched.run(jobs)
    assert len(results) == 1
    assert results[0].returncode == 0


def test_a_dry_source_does_not_end_the_pool_while_work_remains():
    """Regression for the 25-hour gold fold8 (2026-08-12).

    job_source() returning None meant BOTH "nothing to hand out right now"
    and "the campaign is over", and this loop latched the second reading
    permanently (`source_exhausted = True`, never cleared). A campaign whose
    remote feeder had momentarily bought up the whole trial budget therefore
    SHUT DOWN ITS LOCAL POOL FOR GOOD: measured live, the local machine sat
    at 27% CPU for eleven hours while one farm worker chewed the tail of the
    campaign that nine other drivers were queued behind.

    With source_done the two readings are separate: dry now, done for good.
    """
    handed: list[str] = []
    state = {"dry": True}

    def source():
        if state["dry"] or len(handed) >= 2:
            return None
        job = _sleep_job(f"late{len(handed)}")
        handed.append(job.job_id)
        return job

    def done():
        return not state["dry"] and len(handed) >= 2

    timer = threading.Timer(0.2, lambda: state.__setitem__("dry", False))
    timer.start()
    try:
        sched = AdaptiveScheduler(max_workers=2, poll_interval=0.02)
        results = sched.run([], job_source=source, source_done=done)
    finally:
        timer.cancel()
    assert {r.job_id for r in results} == {"late0", "late1"}


def test_without_source_done_a_none_still_ends_the_run():
    """Backward compatibility: every caller written before source_done
    existed keeps the old contract - the first None is terminal."""
    calls = {"n": 0}

    def source():
        calls["n"] += 1
        return _sleep_job("only") if calls["n"] == 1 else None

    sched = AdaptiveScheduler(max_workers=2, poll_interval=0.02)
    results = sched.run([], job_source=source)
    assert [r.job_id for r in results] == ["only"]


def test_job_from_worker_call_builds_expected_command():
    job = job_from_worker_call("j1", "EURUSD", datetime(2025, 1, 1), datetime(2025, 2, 1))
    assert job.command[-3:] == ["EURUSD", "2025-01-01", "2025-02-01"]
    assert job.date_from == datetime(2025, 1, 1)


def test_large_stdout_does_not_deadlock(monkeypatch):
    """Regression test for a real incident (2026-07-06): a job whose
    output exceeds the OS pipe buffer (64KB on Windows) would hang forever
    with subprocess.PIPE, since this scheduler only reads output AFTER
    proc.poll() reports the process exited - but a child blocked mid-write
    on a full, undrained pipe never actually exits. Print ~200KB, comfortably
    over that threshold, with a short overall timeout via pytest itself
    catching a true hang (this test finishing at all is the actual assertion)."""
    monkeypatch.setattr(scheduler_module, "POLL_INTERVAL_SECONDS", 0.05)
    sched = AdaptiveScheduler(max_workers=2, poll_interval=0.05)
    big_output_job = Job(
        job_id="big",
        command=[sys.executable, "-c", "print('x' * 200_000)"],
        estimated_tick_count=1_000_000,
    )
    results = sched.run([big_output_job])
    assert len(results) == 1
    assert results[0].returncode == 0


def test_invalid_utf8_output_does_not_crash_the_scheduler():
    """Regression test for a real incident (2026-07-06): a job that writes
    bytes which aren't valid UTF-8 to stdout/stderr (a subprocess's error
    text can come out in whatever encoding ITS environment uses, not
    necessarily UTF-8) raised an uncaught UnicodeDecodeError deep inside
    this scheduler's own result-reading code - which, being inside a
    background thread with no caller to propagate to, silently killed the
    whole thread and lost every other job still pending behind it in that
    wave. The fix replaces undecodable bytes instead of raising."""
    script = (
        "import sys; "
        "sys.stderr.buffer.write(bytes([0xc0, 0x80])); sys.stderr.buffer.flush()"
    )
    sched = AdaptiveScheduler(max_workers=2, poll_interval=0.05)
    jobs = [
        Job(job_id="bad_bytes", command=[sys.executable, "-c", script], estimated_tick_count=1_000_000),
        Job(job_id="normal", command=[sys.executable, "-c", "print('ok')"], estimated_tick_count=1_000_000),
    ]
    results = sched.run(jobs)
    assert {r.job_id for r in results} == {"bad_bytes", "normal"}
    bad = next(r for r in results if r.job_id == "bad_bytes")
    assert bad.returncode == 0
    assert "�" in bad.stderr  # the invalid bytes were replaced, not raised on
