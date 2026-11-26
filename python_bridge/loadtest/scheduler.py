"""Adaptive job queue for running many Python-engine trials in parallel
without exhausting system memory - the exact "MT5 Tester just freezes
instead of queuing sanely" failure mode the user wants avoided on the
Python side (and empirically confirmed to be real: benchmark_memory_
scaling.py's 36-month sweep made the MT5 TERMINAL itself fail with
"Terminal: Out of memory" trying to fetch that much tick history in one
call - see mt5_feed.fetch_ticks_range's chunking note).

Each job is run as its own subprocess (matches worker.py's own reasoning:
Python/numpy retain freed memory in the allocator rather than returning it
to the OS, so measuring - or bounding - memory for many trials run
back-to-back in ONE long-lived process would be measuring the wrong
thing). Memory per job is ESTIMATED from its date range using a linear
model fit off benchmark_memory_scaling.py's real measurements on this
machine:

    months  ticks        peak_mb
    1       2,594,494    622.4
    3       8,947,131    2008.2
    6       15,555,507   3344.8
    12      30,704,085   6591.3
    24      55,051,365   11737.6

~213 MB per million ticks, ~75 MB fixed base (numpy/pandas/interpreter
overhead) - MEM_PER_MILLION_TICKS_MB below rounds up slightly for a safety
margin, since UNDERestimating is what causes the OOM freeze this exists to
prevent; overestimating just under-utilizes available RAM a bit.

The admission loop re-evaluates available RAM every poll tick (not just
once at start) - so if the job MIX varies (some jobs cover a week, others
2 years), a run of small jobs can pack in tighter than a fixed worker-count
pool would allow, while a run of huge jobs backs off automatically instead
of firing them all at once.

benchmark_parallel_throughput.py's own sweep on this machine (16 physical
cores, 86GB RAM) found the real ceiling is CPU/memory-bandwidth, not RAM
capacity: one 1-month job used ~600-800MB regardless of concurrency level,
so 86GB alone would have allowed far more than 16 concurrent jobs. First
run had every worker independently re-fetch the same ticks from MT5
(caught by the user, 2026-07-06 - "why does the Python side compete for
MT5 connections at all, the engine is supposed to run offline against
cached tick data"); after adding tick_cache.py so workers load from a
local parquet file instead, throughput at 8-16 workers rose ~20% across
the board - confirming MT5 IPC contention WAS a real, avoidable
component - but scaling still plateaus well short of linear (8.4x, not
16x, at 16 workers; 24 workers gains only ~4% more) - so a genuine
CPU/memory-bandwidth ceiling in the engine's own numpy computation remains
even with MT5 fully out of the picture. max_workers defaults to
os.cpu_count() as a reasonable cap given that knee sits around 12-16 here;
re-run the throughput sweep (with tick caching, which is worker.py's
default) on a different machine before assuming that default transfers.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime

import psutil

from .mem_calibration import CalibrationStore

MEM_BASE_MB = 90.0
MEM_PER_MILLION_TICKS_MB = 220.0
DEFAULT_TICKS_PER_MONTH = 2_700_000  # rounded up from the ~2.3-3.0M/month observed range - see module docstring

POLL_INTERVAL_SECONDS = 1.0


def _months_between(date_from: datetime, date_to: datetime) -> float:
    return (date_to - date_from).days / 30.4375  # average Gregorian month length


@dataclass
class Job:
    job_id: str
    command: list[str]
    estimated_tick_count: int | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    metadata: dict = field(default_factory=dict)
    # Config-geometry-aware calibration (2026-07-17, see mem_calibration.py's
    # module docstring for the analysis behind this): OPTIONAL - a caller
    # that doesn't supply these gets EXACTLY the old tick-count-only
    # estimate, no behavior change. symbol is required for a calibration
    # lookup to fire at all (the store indexes strictly per-symbol); the
    # 4 geometry fields refine a same-symbol lookup further when given,
    # matching mem_calibration.CalibrationRecord's own field names.
    symbol: str | None = None
    grid_step_pips: float | None = None
    take_proffit_pips: float | None = None
    mult_stop: float | None = None
    multi_lots_factor: float | None = None
    # Wall-clock ceiling for THIS job (T-043). None = the scheduler's own
    # default, which is None too unless a caller sets one. See
    # AdaptiveScheduler.__init__'s job_timeout_sec for why this exists.
    timeout_sec: float | None = None

    def estimate_ticks(self, ticks_per_month: float = DEFAULT_TICKS_PER_MONTH) -> int:
        if self.estimated_tick_count is not None:
            return self.estimated_tick_count
        if self.date_from is not None and self.date_to is not None:
            return int(_months_between(self.date_from, self.date_to) * ticks_per_month)
        raise ValueError(f"job {self.job_id!r} has neither estimated_tick_count nor a date range to derive it from")


@dataclass
class JobResult:
    job_id: str
    returncode: int
    stdout: str
    stderr: str
    wall_seconds: float
    estimated_memory_mb: float


class AdaptiveScheduler:
    def __init__(
        self,
        max_memory_fraction: float = 0.7,
        max_workers: int | None = None,
        ticks_per_month: float = DEFAULT_TICKS_PER_MONTH,
        poll_interval: float = POLL_INTERVAL_SECONDS,
        mem_base_mb: float = MEM_BASE_MB,
        mem_per_million_ticks_mb: float = MEM_PER_MILLION_TICKS_MB,
        calibration: CalibrationStore | None = None,
        job_timeout_sec: float | None = None,
    ):
        """max_memory_fraction: cap concurrent memory usage at this fraction
        of psutil's CURRENTLY AVAILABLE RAM (not total) - re-checked every
        poll, so other processes on the machine (or a previous batch's
        OS-level caching) are accounted for, not just a number computed
        once at startup. max_workers: hard cap on concurrent jobs regardless
        of memory headroom - default is os.cpu_count(); override with
        whatever the parallel-throughput benchmark's own measured "knee"
        turns out to be on this machine if it's lower than raw core count
        (memory-bandwidth-bound numpy workloads often plateau before using
        every core).

        mem_base_mb/mem_per_million_ticks_mb: override the module-level
        defaults (calibrated on loadtest/worker.py's plain two-sided
        backtest - see benchmark_memory_scaling.py) for callers whose job
        is a heavier per-tick workload. Found 2026-07-07: supervisor_worker.py
        (schedule replay + swap/commission + stop-out curves, tracked as a
        Python list of one (time, float) tuple PER TICK for both floating
        P&L and margin - see tick_core_fast.py) measured live at ~2x the
        worker.py-calibrated estimate for jobs of the same tick count -
        a caller dispatching that workload should pass bumped constants
        here rather than silently under-budgeting every admission decision.

        CPU-AWARE ADMISSION (task 2026-07-09, the user's MT5-tester
        policy): reserve_cores logical cores always stay free for the OS
        and neighbours. A new worker is admitted only while
        our_workers + foreign_cpu_cores + 1 <= cpu_count - reserve_cores,
        where foreign_cpu_cores is the system-wide CPU usage MINUS what
        our own workers consume, measured over the last poll. So when a
        third-party app starts demanding CPU, finished workers are simply
        not replaced (the pool shrinks by exactly the contention amount),
        and when the neighbour goes away the pool grows back toward
        max_workers. max_workers stays the hard ceiling.

        calibration (2026-07-17, docs/RESOURCE_SCHEDULING_PLAN.md): an
        optional CalibrationStore (mem_calibration.py) of real historical
        (symbol, config geometry) -> peak_memory_mb observations. When a
        Job carries `symbol` (and, for a sharper estimate, the 4 geometry
        fields) AND the store has enough same-symbol history,
        estimate_memory_mb() TRUSTS the calibrated figure (its own P75-
        of-nearest-neighbors margin, see CalibrationStore.estimate_mb's
        docstring) over the plain tick-count formula, rather than
        max()-ing the two - validated against 8684 real historical runs
        that the plain formula can be wrong in EITHER direction for a
        real workload (this specific supervisor_worker.py calibration
        set, using the REAL production constants
        SUPERVISOR_WORKER_MEM_BASE_MB=300/PER_MILLION_TICKS_MB=80:
        formula overestimated actual usage by ~1.9x on average), so
        max() would only ever suppress the correction when the formula
        happens to overestimate. Falls back to the plain formula only
        when calibration has too little history to say anything - this
        project has ALREADY been logging exactly the data calibration
        needs via `[mem-calibration]` lines since 2026-07-14 without ever
        reading it back - see mem_calibration.load_from_logs() to
        bootstrap a store from past campaigns. None (the default)
        reproduces the exact pre-2026-07-17 behavior."""
        self.max_memory_fraction = max_memory_fraction
        # AN EXPLICIT ZERO IS ZERO (T-244, 07.09.2026). `max_workers or ...`
        # replaced a deliberate "start no local process" with cpu_count-2
        # workers, so a campaign fed only by the farm could not be expressed:
        # the ticket said 0, the pool started 14. None (not stated) keeps the
        # historical default exactly.
        self.max_workers = (max(1, (os.cpu_count() or 3) - 2)
                            if max_workers is None else max(0, int(max_workers)))
        self.ticks_per_month = ticks_per_month
        self.poll_interval = poll_interval
        self.mem_base_mb = mem_base_mb
        self.mem_per_million_ticks_mb = mem_per_million_ticks_mb
        self.calibration = calibration
        self.reserve_cores = 2
        # T-043: a SOFT per-trial wall-clock ceiling. The remote side has had
        # one since the beginning (batch_runner's --job-timeout); the local
        # pool had none, so one pathological config could run without bound
        # while the campaign's stall watchdog eventually killed EVERYTHING.
        # That asymmetry is the bug: a slow trial must be able to fail
        # ITSELF, never the pool. None keeps the historical behaviour exactly.
        self.job_timeout_sec = job_timeout_sec

    def estimate_memory_mb(self, job: Job) -> float:
        ticks = job.estimate_ticks(self.ticks_per_month)
        formula_estimate = self.mem_base_mb + self.mem_per_million_ticks_mb * (ticks / 1_000_000.0)
        if self.calibration is None or job.symbol is None:
            return formula_estimate
        calibrated = self.calibration.estimate_mb(
            job.symbol, ticks, grid_step_pips=job.grid_step_pips, take_proffit_pips=job.take_proffit_pips,
            mult_stop=job.mult_stop, multi_lots_factor=job.multi_lots_factor,
        )
        # Trust the calibrated figure outright when there's enough real
        # history to produce one - NOT max(formula, calibrated). See this
        # method's own docstring: max() was tried first and validated to
        # be nearly useless whenever the formula overestimates (which it
        # does, substantially, for real supervisor_worker.py jobs) since
        # max() can only ever move an estimate UP from the formula, never
        # correct a formula that's already too conservative on paper but
        # wrong in practice. The live-remeasurement fallback in
        # _committed_memory_mb() remains the real safety net against a
        # SPECIFIC job outgrowing even a good estimate mid-run - that
        # mechanism is untouched by this change.
        return formula_estimate if calibrated is None else calibrated

    @staticmethod
    def _kill_tree(proc: subprocess.Popen, grace: float = 5.0) -> None:
        """Kill a job AND everything it started (T-043).

        The whole tree, not just the process: an orphan that outlives its
        parent keeps a core and its memory while the pool goes on admitting
        new work against a budget it has already spent. That exact shape
        cost this project real farm time - see docs/FINDINGS.md on orphaned
        remote_worker processes and scripts/proc_tree.py.

        Never raises. This runs inside the poll loop, and a failure to kill
        one job must not take the pool down - the job is reported as failed
        either way, which is strictly better than the unbounded run it
        replaces.
        """
        try:
            parent = psutil.Process(proc.pid)
            kin = parent.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            kin = []
            parent = None
        for p in kin + ([parent] if parent is not None else []):
            try:
                p.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        try:
            proc.wait(timeout=grace)
        except Exception:  # noqa: BLE001 - subprocess.TimeoutExpired and friends
            pass
        for p in kin + ([parent] if parent is not None else []):
            try:
                if p.is_running():
                    p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        try:
            proc.poll()
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _live_memory_mb(proc: subprocess.Popen) -> float | None:
        """Actual high-water-mark memory of an already-running job's process
        (Windows' peak_wset, via psutil - available for ANY process you can
        open a handle to, not just self, confirmed 2026-07-07). None if the
        process already exited or can't be queried (permissions, or a race
        between poll() reporting "still running" and the process actually
        exiting) - the caller falls back to the static estimate in that case.

        Why this exists: estimate_memory_mb() is computed ONCE per job and
        then treated as that job's fixed "committed" cost for its entire
        lifetime, but a job's real memory keeps growing as it processes
        more of its tick range (floating_pnl_curve/margin_curve grow via
        .extend() - see tick_core_fast.py) - found 2026-07-07 watching real
        campaign workers grow from ~4.3GB to ~10GB while still "running" at
        their original ~4.7GB estimate. Without re-measuring, the scheduler
        keeps admitting new jobs against a budget that already-running jobs
        have quietly blown past, which is what actually eats into swap -
        not the static estimate being wrong for any ONE job in isolation."""
        try:
            mem = psutil.Process(proc.pid).memory_info()
            peak = getattr(mem, "peak_wset", None) or mem.rss
            return peak / (1024 * 1024)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None

    def _committed_memory_mb(self, job: Job, proc: subprocess.Popen) -> float:
        """max(), not the live figure alone: a job that hasn't allocated its
        eventual peak YET (still fetching ticks, early in its run) could
        under-report via a low current psutil reading just as easily as the
        static estimate can under-report for a heavier-than-calibrated
        workload - always budget for whichever signal currently looks
        worse, not whichever loaded first."""
        live = self._live_memory_mb(proc)
        estimated = self.estimate_memory_mb(job)
        return max(estimated, live) if live is not None else estimated

    def run(self, jobs: list[Job], on_complete=None, job_source=None,
            should_abort=None, source_done=None) -> list[JobResult]:
        """Runs every job in `jobs`, admitting as many as fit the current
        memory/worker budget at each poll tick. on_complete(JobResult), if
        given, is called synchronously as each job finishes (e.g. to write
        straight into the run catalog rather than waiting for the whole
        batch) - a crash partway through a big campaign still leaves every
        already-completed job's result recorded.

        job_source (task #15, continuous dispatch): an optional callable
        returning the NEXT Job, or None when it has nothing to hand out at
        this instant. It is consulted whenever a worker slot frees up and the
        pending list is empty, so the pool stays continuously fed instead
        of draining in waves (the old wave join idled the whole tail of
        every batch). Memory admission applies to sourced jobs exactly as
        to pre-listed ones.

        source_done (2026-08-12, the 25-hour gold fold8): an optional
        callable answering "is the CAMPAIGN over?", polled only when
        job_source() came back empty. Until it exists, None from the source
        meant both "nothing right now" and "nothing ever", and this loop
        latched the second reading - `source_exhausted` was set once and
        never cleared. That is not a corner case: a campaign's remote feeder
        buys a buffer of trials ahead of the farm, so near the end of EVERY
        campaign the budget goes momentarily dry while the farm still holds
        queued work - and the local pool shut down for good at that instant.
        Measured on the gold fold8 campaign: the last trial was handed out at
        07:27, and for the following ELEVEN HOURS a 16-core box ran nothing
        for the campaign while a single farm worker chewed the tail, with
        nine other drivers queued behind it. With source_done supplied, a dry
        source only pauses the pool; the run ends when the campaign says it
        is finished (or should_abort fires). None (the default) keeps the
        exact pre-2026-08-12 contract for every other caller.

        should_abort (2026-08-11, the campaign-wedge fix): an optional
        callable polled once per tick; when it returns True the whole run is
        ABANDONED - every running job is killed, the pending queue is
        dropped, and run() returns the results it has so far. Killed jobs
        get NO JobResult and NO on_complete call (their optuna trials stay
        RUNNING and are simply re-asked on a resume, exactly like a crash).
        Exists because job_source() returning None can only stop NEW work:
        a caller whose campaign has already failed (see
        optimize_supervisor_config_fast.py's circuit breaker) otherwise
        stays hostage to jobs that are still running - and on a sick box
        those are precisely the jobs that never end. None (the default) is
        the exact pre-2026-08-11 behavior: nothing is ever killed.

        stdout/stderr are captured via temp files, NOT subprocess.PIPE.
        Found the hard way (2026-07-06, real SSH-dispatched remote trials):
        this loop only calls proc.communicate() AFTER proc.poll() reports
        the process has exited - with stdout=PIPE, a child that writes more
        than the OS pipe buffer (64KB on Windows) before finishing blocks
        on that write() forever, since nobody drains the pipe while poll()
        keeps saying "still running" - poll() then never sees an exit
        because the process is stuck mid-write, a textbook subprocess
        deadlock. A single JSON result line for a multi-month trial
        (sub_periods + calendar breakdowns) is easily bigger than 64KB.
        Files don't have this problem - a child can write arbitrarily much
        without ever blocking on a reader."""
        # REMOTE-ONLY POOL (T-244): zero local slots means this scheduler
        # starts NO process and returns at once, so a caller that also runs a
        # farm feeder goes straight to waiting on it. Returning instead of
        # looping matters: with max_workers=0 the loop below never consults
        # job_source, so `source_exhausted` could never flip and the campaign
        # would poll forever without ever computing anything. Pre-listed jobs
        # are declined OUT LOUD - silence here reads exactly like "they ran".
        if self.max_workers <= 0:
            if jobs:
                print(f"[scheduler] локальных слотов 0 (max_workers=0): "
                      f"{len(jobs)} заданий локально НЕ запущены - считать их "
                      f"здесь нечем, работа только на ферме",
                      file=sys.stderr, flush=True)
            return []
        pending = list(jobs)
        running: list[tuple[Job, subprocess.Popen, float, object, object]] = []  # (job, proc, start_time, stdout_f, stderr_f)
        results: list[JobResult] = []
        source_exhausted = job_source is None
        psutil.cpu_percent(interval=None)  # prime: first call always returns 0.0

        while pending or running or not source_exhausted:
            if should_abort is not None and should_abort():
                # ABANDON: the caller's whole run is over (circuit breaker,
                # stall watchdog). Kill what is running, drop what is
                # pending, and get out - a caller that cannot exit cleanly
                # must still exit. Temp files are cleaned up here because
                # nobody downstream will ever read them.
                for _job, proc, _start, stdout_f, stderr_f in running:
                    try:
                        if proc.poll() is None:
                            proc.kill()
                    except Exception:  # noqa: BLE001 - best effort, never block the exit
                        pass
                    try:
                        stdout_f.close()
                        stderr_f.close()
                        os.unlink(stdout_f.name)
                        os.unlink(stderr_f.name)
                    except OSError:
                        pass
                return results
            # top up from the source while there is slot room - BEFORE the
            # admission loop below so a freshly freed slot gets refilled on
            # the same poll tick
            while (not source_exhausted
                    and len(pending) + len(running) < self.max_workers):
                nxt = job_source()
                if nxt is None:
                    # DRY is not DONE (see source_done in the docstring).
                    # Without an explicit "the campaign is over" answer we
                    # keep the historical contract and treat the first empty
                    # hand as terminal.
                    if source_done is None or source_done():
                        source_exhausted = True
                    break
                pending.append(nxt)
            still_running = []
            timed_out: set[int] = set()
            for job, proc, start_time, stdout_f, stderr_f in running:
                if proc.poll() is None:
                    # T-043: THIS trial's ceiling, not the pool's. A config
                    # that genuinely needs hours (a deep op_stop ladder) is
                    # legitimate work, so the cap is meant to catch a RUNAWAY,
                    # not to bound slowness - callers size it from the window
                    # and deposit exactly as the farm's --job-timeout does.
                    # Killed here, the job comes back as an ordinary FAILED
                    # result: the campaign tells optuna and keeps going, which
                    # is the whole difference from a stall watchdog that takes
                    # the run down with it.
                    cap = job.timeout_sec if job.timeout_sec is not None \
                        else self.job_timeout_sec
                    if cap is not None and (time.perf_counter() - start_time) > cap:
                        timed_out.add(id(proc))
                        self._kill_tree(proc)
                        # fall through to the result-handling below
                    else:
                        still_running.append((job, proc, start_time, stdout_f, stderr_f))
                        continue

                # A single job's result-handling must never take the whole
                # run() call (and every job still pending behind it) down
                # with it - a real incident (2026-07-06) lost an entire
                # in-progress wave's remaining trials to one uncaught
                # exception reading a single job's output. Whatever goes
                # wrong here, still report SOMETHING for this job (as a
                # failure) and keep going.
                try:
                    stdout_f.seek(0)
                    stderr_f.seek(0)
                    stdout = stdout_f.read()
                    stderr = stderr_f.read()
                    returncode = proc.returncode
                except Exception as e:  # noqa: BLE001 - deliberately broad, see comment above
                    stdout = ""
                    stderr = f"scheduler failed to read this job's output: {e!r}"
                    returncode = proc.returncode if proc.returncode is not None else -1
                else:
                    if id(proc) in timed_out:
                        # NAMED, not just failed. A trial that reads "returncode
                        # -9, empty stderr" is indistinguishable from a crash,
                        # and the campaign's failure-signature ledger would
                        # bucket every timeout under one meaningless key.
                        cap = job.timeout_sec if job.timeout_sec is not None \
                            else self.job_timeout_sec
                        elapsed = time.perf_counter() - start_time
                        stderr = ((stderr or "") +
                                  f"\nscheduler: ПОТОЛОК ИСПЫТАНИЯ - снято после "
                                  f"{elapsed:.0f} с при пределе {cap:.0f} с "
                                  f"(job {job.job_id}); пул продолжает работу")
                        if returncode == 0:
                            returncode = -9   # a killed job never counts as OK
                finally:
                    try:
                        stdout_f.close()
                        stderr_f.close()
                        os.unlink(stdout_f.name)
                        os.unlink(stderr_f.name)
                    except OSError:
                        pass

                result = JobResult(
                    job_id=job.job_id, returncode=returncode, stdout=stdout, stderr=stderr,
                    wall_seconds=round(time.perf_counter() - start_time, 3),
                    estimated_memory_mb=self.estimate_memory_mb(job),
                )
                results.append(result)
                if on_complete is not None:
                    try:
                        on_complete(result)
                    except Exception as e:  # noqa: BLE001 - see the try/except above this one
                        # NOT swallowed silently - a caller relying on
                        # on_complete to advance its own bookkeeping (e.g.
                        # optimize_supervisor_config_fast.py's `told`
                        # counter/study.tell()) needs to know this job's
                        # completion was never actually recorded on their
                        # side, or their own wait loop can hang forever
                        # instead. Printing is the least surprising choice
                        # here since run() has no logger of its own.
                        print(f"on_complete raised for job {job.job_id!r}: {e!r}", file=sys.stderr)
            running = still_running

            available_mb = psutil.virtual_memory().available / (1024 * 1024)
            budget_mb = available_mb * self.max_memory_fraction
            # max(static estimate, live-measured peak_wset) per already-
            # running job, not the static estimate alone - see
            # _committed_memory_mb's docstring for why a job that's grown
            # past its own estimate must count against the budget for what
            # it's ACTUALLY using, not what it was guessed to need before it
            # started.
            committed_mb = sum(self._committed_memory_mb(j, proc) for j, proc, _, _, _ in running)

            # CPU-aware dynamic cap: each of our workers is ~1 core of
            # single-threaded compute; whatever the system is busy with
            # beyond that is a NEIGHBOUR's demand, and we simply don't
            # replace finished workers while it persists (see __init__).
            ncpu = psutil.cpu_count() or 1
            busy_cores = psutil.cpu_percent(interval=None) / 100.0 * ncpu
            foreign_cores = max(0.0, busy_cores - len(running))
            dynamic_cap = min(self.max_workers,
                              max(int(ncpu - self.reserve_cores - foreign_cores), 0))
            if not running and self.max_workers > 0:
                # never fully starve the queue - unless the caller asked for
                # exactly that (T-244): with zero local slots "at least one"
                # would be a way around the request, not a safety net.
                dynamic_cap = max(dynamic_cap, 1)

            admitted_any = True
            while admitted_any and pending and len(running) < dynamic_cap:
                admitted_any = False
                for i, candidate in enumerate(pending):
                    cost = self.estimate_memory_mb(candidate)
                    if committed_mb + cost <= budget_mb or (not running and cost <= available_mb):
                        # the "not running" branch: never permanently starve
                        # a job that's simply bigger than the current
                        # budget when nothing else is even in flight - run
                        # it alone rather than deadlock the whole queue.
                        # NamedTemporaryFile(delete=False), not TemporaryFile -
                        # explicit unlink after reading gives predictable
                        # behavior across platforms (Windows' bare
                        # TemporaryFile auto-deletes on close, which would
                        # make a later os.unlink() raise FileNotFoundError).
                        # errors="replace": the CHILD process writes raw
                        # bytes straight to the file descriptor (this
                        # Python file object's own text-mode encoding never
                        # touches the child's writes at all) - a subprocess
                        # (ssh, or a crashed worker) can emit bytes in
                        # whatever encoding its own environment uses (a
                        # legacy Windows console codepage, not UTF-8, is
                        # common for OS-level error text), and decoding
                        # those as strict UTF-8 on read-back raised an
                        # uncaught UnicodeDecodeError that silently killed
                        # an entire scheduler thread mid-wave (2026-07-06,
                        # real incident - lost an in-progress wave's
                        # remaining results). Replacing undecodable bytes
                        # with U+FFFD keeps the result recorded instead.
                        stdout_f = tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", errors="replace", delete=False)
                        stderr_f = tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", errors="replace", delete=False)
                        # stdin=DEVNULL explicitly: without it, Popen inherits
                        # the PARENT's stdin handle - fine for a normal
                        # foreground shell, but this scheduler itself often
                        # runs as a background-dispatched task whose own
                        # stdin isn't a normal closed/terminated handle.  An
                        # ssh child that inherits that can sit waiting to
                        # read something from stdin (a host-key prompt,
                        # password fallback, etc.) that will never arrive -
                        # observed for real (2026-07-06): remote SSH jobs sat
                        # with an authenticated session open and NO child
                        # process ever spawned remotely, for 15+ minutes,
                        # even with BatchMode=yes set on the ssh command
                        # itself. DEVNULL guarantees no subprocess this
                        # scheduler launches can ever block on stdin.
                        proc = subprocess.Popen(candidate.command, stdout=stdout_f, stderr=stderr_f,
                                                 stdin=subprocess.DEVNULL, text=True)
                        running.append((candidate, proc, time.perf_counter(), stdout_f, stderr_f))
                        committed_mb += cost
                        pending.pop(i)
                        admitted_any = True
                        break
                    if len(running) >= dynamic_cap:
                        break

            if pending or running or not source_exhausted:
                time.sleep(self.poll_interval)

        return results


def job_from_worker_call(
    job_id: str, symbol: str, date_from: datetime, date_to: datetime,
    grid_step_pips: float | None = None, take_proffit_pips: float | None = None,
    mult_stop: float | None = None, multi_lots_factor: float | None = None,
) -> Job:
    """Convenience constructor for the common case - one worker.py subprocess
    invocation per (symbol, date_from, date_to). The 4 geometry kwargs are
    optional (2026-07-17) - pass them (e.g. from the SupervisorConfig being
    dispatched) to let a scheduler with a CalibrationStore attached sharpen
    its memory estimate for this job; omitting them costs nothing, the
    Job just carries `symbol` alone (still enough for a coarse per-symbol
    calibration lookup - see mem_calibration.CalibrationStore.estimate_mb)."""
    return Job(
        job_id=job_id,
        command=[sys.executable, "-m", "python_bridge.loadtest.worker",
                 symbol, date_from.strftime("%Y-%m-%d"), date_to.strftime("%Y-%m-%d")],
        date_from=date_from,
        date_to=date_to,
        symbol=symbol,
        grid_step_pips=grid_step_pips,
        take_proffit_pips=take_proffit_pips,
        mult_stop=mult_stop,
        multi_lots_factor=multi_lots_factor,
    )
