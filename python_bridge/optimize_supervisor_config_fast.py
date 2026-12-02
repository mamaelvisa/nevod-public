"""Fast parallel supervisor-config optimization via the Python engine (not
real MT5) - optuna's ask/tell interface drives AdaptiveScheduler-dispatched
parallel trials in WAVES of scheduler.max_workers at a time: ask N candidates,
run all N through supervisor_worker.py in parallel, tell optuna every result,
THEN ask the next N - so the TPE sampler's next wave is informed by the
previous one's outcomes (the statistically sound way to batch a Bayesian
search), while still getting full hardware parallelism within each wave.

Every trial - pruned (failed config.validate()/margin_check), errored, or
completed - is recorded into the RunCatalog immediately as it resolves, not
buffered until the whole campaign finishes: a crash or an early Ctrl-C still
leaves every already-decided trial fully queryable.

Usage:
    python -m python_bridge.optimize_supervisor_config_fast EURUSD 2025-01-01 2025-06-01 --n-trials 60
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zlib
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta

import optuna

from . import mt5_feed, provenance, symbol_spec
from .catalog import RunCatalog
from .catalog.freshness import find_reusable_result
from .catalog.fingerprint import FP_KEY, config_fingerprint
from .catalog.store import curves_truncated
from .config import LADDER_STATIC_FIELDS, SupervisorConfig, TUNABLE_FIELDS
from .loadtest.mem_calibration import load_from_logs_cached as load_mem_calibration
from .loadtest.scheduler import AdaptiveScheduler, Job
from .margin_check import check_both_sides
from .progress import Progress
from .search_space import DEFAULT_ACTIVE_FIELDS, suggest_config


# --tune-ladder (PLAN_CORE §3, CORE_LOG.md "LADDER GEOMETRY TUNING", commit
# 8c1fbed 2026-07-10): the 6 static ladder fields (grid_add_pips_base,
# grid_level2_start_base, grid_level2_add_pips_base, mult_start_base,
# multi_lots_level2_start_base, multi_lots_level2_corr_base), buy+sell each -
# sampled ONLY when this flag is passed, so a plain --tune campaign's
# geometry (and so its results' comparability) stays unchanged. Originally a
# dedicated flag in both optimizer pipelines; the 2026-07-11 buy/sell
# independence + full-TUNABLE_FIELDS expansion left this fast script's own
# argparse without it (found by ROADMAP.md's 2026-07-12 audit, fixed here
# 2026-07-15) even though manager/task_types.py::_campaign() already emitted
# --tune-ladder for any ticket with tune_ladder=True - a latent argparse
# crash waiting for the first such ticket.
LADDER_TUNE_FIELDS: tuple[str, ...] = tuple(
    f"{base}_{side}" for base in LADDER_STATIC_FIELDS for side in ("buy", "sell")
)


def _is_red_ocean(metrics: dict) -> bool:
    """Same threshold gui/server.py::catalog_stats()'s red_ocean_approx
    tile uses (recovery_factor<=0) - stopped-out/blown-deposit results are
    valuable negative-space data (ROADMAP.md M4), not noise, so a
    --personal trial that lands here is auto-published to the shared
    catalog immediately instead of staying "personal" (see optimize()'s
    personal= handling below). None (metric absent, e.g. a pruned/failed
    trial) is NOT red-ocean - nothing actually ran to judge."""
    rf = metrics.get("equity_recovery_factor", metrics.get("recovery_factor"))
    return rf is not None and rf <= 0

# supervisor_worker.py/remote_worker.py trials are a heavier per-tick
# workload than scheduler.py's own MEM_BASE_MB/MEM_PER_MILLION_TICKS_MB
# defaults (calibrated on loadtest/worker.py's plain two-sided backtest).
# History: pre-2026-07-07 the engines tracked both curves as Python lists
# of one tuple PER TICK (~9.7GB/worker at 18.6M ticks - killed 3 real v4
# workers via pagefile thrashing); after the CurveBuffer rework
# (engine/curves.py) the same reference run measures peak_wset=5444MB at
# 18,622,288 ticks (scripts/verify_engine_determinism.py, 2026-07-07).
# Constants below encode that measurement with ~6% headroom (200 + 300 *
# 18.6 = 5780MB). Deliberately a MEASURED WORKLOAD model, not a hardware
# hardcode - admission stays dynamic: AdaptiveScheduler sizes worker count
# from whatever RAM the machine actually has, and its live-RSS
# re-measurement (scheduler.py's _committed_memory_mb) corrects individual
# over/under-estimates while a job runs; this only seeds the INITIAL
# admission decision for a job with no live reading yet. The remaining
# ~5GB is dominated by full-tick-density pandas stages in the worker
# (combined floating Series, equity merge_asof) plus the tick DataFrame -
# see task #16 for the next reduction layers (mmap tick cache etc.).
# RECALIBRATED 2026-07-09 (task #18): those reduction layers LANDED
# (floating segments + mmap tick sidecars, speed steps 2B/3) - live
# mem-calibration lines from the continuous-dispatch burns show
# peak_wset ~1530MB at 18.6M ticks while the old constants predicted
# 6613MB (4.3x over → admission far too conservative). New constants
# encode the measured 1530MB with ~15% headroom: 300 + 80*18.6 = 1788MB.
# ЕДИНСТВЕННОЕ ОПРЕДЕЛЕНИЕ ЖИВЁТ В ПОЛИТИКЕ (12.08.2026): те же числа
# стояли ещё и в fleet_policy, только другие - 1.0 ГБ + 55 МБ/Мтик против
# здешних 300 МБ + 80. Леджер допуска считал одной моделью, живой пул
# другой, и на окне золота они расходились в полтора раза. Проверка по
# 4093 замерам оставила эту (недооценка 0.7% против 7.9%), а место у неё
# теперь одно - см. комментарий в fleet_policy.
from .fleet_policy import WORKER_BASE_GB as _W_BASE_GB
from .fleet_policy import WORKER_GB_PER_MTICK as _W_GB_PER_MTICK

SUPERVISOR_WORKER_MEM_BASE_MB = _W_BASE_GB * 1024.0
SUPERVISOR_WORKER_MEM_PER_MILLION_TICKS_MB = _W_GB_PER_MTICK * 1024.0


# ---------------------------------------------------------------------------
# ABORT / LIVENESS INFRASTRUCTURE (2026-08-11, the ENOSPC wedge)
#
# The incident: ticket 20260811_100341_dc6236 (T42 gold fold9) tripped the
# mass-fail circuit breaker on a full cache volume and then simply STOPPED -
# process alive, 0% CPU, one child (the ssh --watch session), log frozen for
# 71 minutes, until an operator cancelled it. The manager treats a live
# owner_pid as a running ticket, so four queued tickets (two of them
# re-queued walk-forward folds) waited 3.5h behind a campaign that had
# already decided to do nothing.
#
# The blocking cause: the breaker's ONLY propagation channel was "_ask_next()
# from now on returns None". The remote feeder hears that only when it
# actually CALLS _ask_next() - and it parks in its own backpressure branch
# (len(inflight) >= remote_max_workers + FARM_FEED_AHEAD -> sleep 0.5s) until
# the poller retires in-flight run_ids. The poller's exit condition
# (feeder_done AND inflight empty) needs the remote box to deliver every one
# of those results, and its stall watchdog resets its own timer whenever any
# remote worker is still breathing - so on a full local disk (result fetch/
# catalog write fails, or the poller thread dies outright) inflight never
# drains, the feeder never wakes, and the master sits in the unbounded
# `for t in remote_threads: t.join()` forever. Nothing in that path is
# bounded and nothing in it ever hears the word "abort".
#
# The pieces below are the answer: one signal every loop can see
# (campaign_abort, threaded through the feeder, the poller, _ask_next and
# the local scheduler), a teardown that cannot itself hang
# (_teardown_remote), and a last-resort liveness bound (_StallWatchdog).
# A campaign that cannot exit cleanly must still exit.
# ---------------------------------------------------------------------------

# Watchdog default: how long the campaign may go without a SINGLE trial
# reaching a terminal state (completed/failed/pruned/reused) before the
# process declares itself wedged and leaves. Must sit far above the longest
# LEGITIMATE single-trial wall time this project has ever observed, because
# at campaign start every worker is busy on its first trial and nothing has
# resolved yet: the heaviest real measurements on record are a GBPUSD
# op_stop-ladder trial at 1h48m (2026-07-31, see _remote_poller's
# SLOW-TRIAL vs WEDGE note) and gold fold6 on a 4-year window at $1M with
# successful trials up to 4344s (~72 min, 2026-08-10, see the job-timeout
# formula below). 240 min is >2x that worst observed legitimate trial, so a
# healthy campaign - where several trials run in parallel and at least one
# resolves per wave - cannot reach it, while the failure it exists to catch
# is UNBOUNDED (today's wedge was still going at 3.5h). Deliberately NOT
# tied to the remote --job-timeout (which is a per-job runaway bound with
# 3x headroom and reaches ~12h on a 4-year/$1M window): that bounds ONE
# trial, this bounds the whole campaign's liveness. Operator-tunable via
# --stall-timeout-min; 0 disables the watchdog entirely.
_STALL_TIMEOUT_MIN_DEFAULT = 240.0
_WATCHDOG_POLL_SEC = 30.0
# after the watchdog signals the abort, the cooperative teardown gets this
# long to finish (kill the ssh session, reap the remote scratch, write the
# summary) before the hard exit
_WATCHDOG_GRACE_SEC = 120.0
_WATCHDOG_EXIT_CODE = 3   # hard watchdog exit; a clean campaign failure is 2
# bound on joining the remote feeder/poller threads ON ABORT ONLY - both are
# daemons, so abandoning one cannot keep the interpreter alive
_ABORT_JOIN_TIMEOUT_SEC = 60.0


def trial_timeout_sec(period, deposit: float) -> int:
    """Wall-clock ceiling for ONE trial, from the window and the deposit.

    Per-job timeout scales with the WINDOW (2026-07-27, kopilka campaign):
    batch_runner's 1800s default was calibrated on the standard 6-month lab
    window; on a 4-year window the heavy op_stop tail legitimately needs
    hours, and a fixed 30-min kill silently biases the search away from
    grid-heavy configs (10 'timeout after 1800s' FAILs in one 15-min stretch).

    И с ДЕПОЗИТОМ (10.08.2026). Прежняя формула знала только длину окна:
    548 дней -> 5480 с. На $1M сетки живут глубже и симулируются дольше -
    fold6 золота потерял два конфига ровно на 5480 с при успешных до 4344 с,
    и терял бы СМЕЩЁННО: таймаут убивает самые глубокие сетки, то есть ровно
    тот угол пространства, ради которого прогон на большом депозите и
    затевался (капитальный пол). Работа таймаута - ловить ЗАВИСШИХ, а не
    ограничивать медленных: множитель по порядкам депозита ($10k x1, $100k
    x2, $1M x3) держит запас втрое выше наблюдаемого максимума.

    ONE formula for BOTH sides since T-043 (2026-08-15). It used to live
    inline in the remote branch and bound only the farm; the local pool had
    no ceiling at all, so a runaway trial there ran unbounded until the
    stall watchdog took the WHOLE campaign down. A trial must be able to
    fail itself on either machine, by the same rule.

    Note on T-043's wording. The task asked for a cap "well below 4.2 h".
    That is what this gives for the case it was written about - the standard
    6-month window at $10k is 30 minutes. A flat sub-4.2h number is NOT
    applied to the heavy windows on purpose: it would re-introduce exactly
    the biased truncation the 2026-08-10 note above was written to remove.
    """
    try:
        p0 = datetime.strptime(str(period[0])[:10], "%Y-%m-%d")
        p1 = datetime.strptime(str(period[1])[:10], "%Y-%m-%d")
        win_days = max(1, (p1 - p0).days)
    except Exception:  # noqa: BLE001
        win_days = 180
    import math as _math
    dep_mult = max(1.0, 1.0 + _math.log10(max(deposit, 10000.0) / 10000.0))
    return int(max(1800, 1800 * win_days / 180) * dep_mult)


def stealable_from_farm(queued: list[str], remote_max_workers: int) -> str | None:
    """Which queued trial a free LOCAL slot may take back from the farm.

    `queued` is the send order of trials the farm has been given and has not
    answered for; it can run at most `remote_max_workers` of them at once, so
    everything past that count is provably sitting idle in its watch
    directory. We take the LAST one - what the farm would reach last - and
    leave exactly `remote_max_workers` with it, so the farm never runs dry
    either. None means "nothing here the farm isn't already working on".

    Public and pure so the rule can be tested without a farm: this is the
    piece whose absence cost gold fold8 eleven hours of an idle 16-core box
    (2026-08-12), and a rule that only exists inside a closure is a rule
    nobody can check.
    """
    if remote_max_workers < 0:
        remote_max_workers = 0
    if len(queued) <= remote_max_workers:
        return None
    return queued[-1]


def local_pool_width(max_workers: int | None) -> int:
    """How many LOCAL workers this campaign runs. An explicit 0 is 0 (T-244).

    Public and pure for the same reason stealable_from_farm is: the rule that
    a remote-only campaign occupies no local core has to be checkable without
    a farm, a box and four hours. None (nothing said) reproduces
    AdaptiveScheduler's own default, and the two must not drift - a campaign
    that PRINTS one width and RUNS another is worse than one that prints
    nothing.
    """
    if max_workers is None:
        return max(1, (os.cpu_count() or 3) - 2)
    return max(0, int(max_workers))


def campaign_pool_width(max_workers: int | None, remote_max_workers: int,
                        remote_host: str | None) -> int:
    """Total simultaneous trials: local slots + the farm's, when there is one.

    Used as a DIVISOR in the duration warning, hence the floor of 1 - the old
    `max(1, (max_workers or 1) + ...)` floored the LOCAL half instead, which is
    exactly how "zero local workers" became "one local worker" in the printed
    plan while the pool ran cpu_count-2 of them.
    """
    width = local_pool_width(max_workers)
    if remote_host:
        width += max(0, int(remote_max_workers or 0))
    return max(1, width)


def _log(message: str) -> None:
    """stderr print that can never itself take the campaign down. The wedge
    this file exists to prevent was born on a FULL DISK, where the ticket log
    is exactly the file you cannot write to - a plain print() raising OSError
    inside a teardown/except path would kill the very code meant to get the
    process out of the building."""
    try:
        print(message, file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001 - a lost log line must never block an exit
        pass


def _failure_reason(abort_reason: str | None, n_completed: int, n_trials: int) -> str | None:
    """The single place deciding whether a FINISHED campaign is a failure
    (nonzero exit -> the manager daemon marks the ticket failed -> the
    walk-forward driver retries the fold as campaign_failed). Returns the
    human reason, or None when the campaign is a normal success. Extracted
    from main() 2026-08-11 so the exit-code contract is testable without
    launching a process."""
    if abort_reason:
        return abort_reason
    if n_completed == 0 and n_trials > 0:
        return "0 completed trials (all failed/pruned)"
    return None


def _kill_own_children(log=_log) -> int:
    """Best-effort kill of the worker subprocesses THIS campaign started.
    Used only on the hard-exit path: an os._exit() leaves children running,
    and the wedge the watchdog exists to catch is exactly the one where a
    local worker is still holding cores/RAM. The remote side needs no
    equivalent here - the next launch of the same fold fences dead-generation
    processes by campaign token (see the GENERATION FENCE note below).
    Never raises; returns how many it killed."""
    try:
        import psutil

        kids = psutil.Process().children(recursive=True)
    except Exception:  # noqa: BLE001 - never block an exit on the cleanup
        return 0
    killed = 0
    for child in kids:
        try:
            child.kill()
            killed += 1
        except Exception:  # noqa: BLE001
            pass
    if killed:
        log(f"[watchdog] сняты {killed} дочерних процесса кампании перед выходом")
    return killed


class _StallWatchdog:
    """Hard liveness bound for one campaign process (2026-08-11).

    Belt to the circuit breaker's braces: the breaker only fires on trials
    that actually FAIL, so it is blind to a campaign that stops resolving
    trials at all (wedged worker, dead poller, hung ssh). This watchdog
    watches one number - the wall time since the last trial reached a
    terminal state - and when it exceeds `stall_sec` it (1) logs why,
    (2) calls on_stall() so the campaign can abort cooperatively and still
    write its usual summary, and (3) if the process is STILL here
    grace_sec later, calls hard_exit(_WATCHDOG_EXIT_CODE) - because the
    thing it is guarding against is precisely a main thread that cannot be
    reached by any cooperative signal.

    Every dependency (clock, sleeper, exit) is injected so the tests drive
    it in milliseconds instead of hours.
    """

    def __init__(self, stall_sec: float, *, on_stall, hard_exit,
                 poll_sec: float = _WATCHDOG_POLL_SEC,
                 grace_sec: float = _WATCHDOG_GRACE_SEC,
                 clock=time.monotonic, log=_log, reap_children=_kill_own_children):
        self.stall_sec = stall_sec
        self._reap_children = reap_children
        self.poll_sec = poll_sec
        self.grace_sec = grace_sec
        self._on_stall = on_stall
        self._hard_exit = hard_exit
        self._clock = clock
        self._log = log
        self._stop = threading.Event()
        self._last_progress = clock()
        self._thread: threading.Thread | None = None
        self.fired = False

    def note_progress(self) -> None:
        """Called for every trial that reaches a terminal state - completed,
        failed, pruned or reused-from-catalog. A plain float assignment: no
        lock, because a torn read is impossible for a float rebind in CPython
        and the worst a stale read could ever cost is one extra poll tick."""
        self._last_progress = self._clock()

    def idle_seconds(self) -> float:
        return self._clock() - self._last_progress

    def start(self) -> "_StallWatchdog":
        self.note_progress()  # arm from NOW, not from construction time
        self._thread = threading.Thread(target=self._loop, name="stall-watchdog", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        """Disarm - the campaign finished on its own terms. MUST be called
        before the caller returns, or a legitimately slow post-campaign step
        (the Pareto write, the summary, main()'s alert popup) could be shot
        by a watchdog still counting from the last trial."""
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.poll_sec):
            idle = self.idle_seconds()
            if idle < self.stall_sec:
                continue
            self.fired = True
            # user-facing: RU, ASCII-only math around the numbers
            self._log(f"[watchdog] !! КАМПАНИЯ ЗАВИСЛА: ни один трейл не завершился "
                      f"за {idle / 60.0:.0f} мин (порог {self.stall_sec / 60.0:.0f} мин) - "
                      f"аварийное завершение, тикет будет помечен провалившимся")
            try:
                self._on_stall(f"stall watchdog: no trial resolved for {idle / 60.0:.0f} min "
                               f"(limit {self.stall_sec / 60.0:.0f} min)")
            except Exception as e:  # noqa: BLE001 - the hard exit below is the real guarantee
                self._log(f"[watchdog] cooperative abort raised {e!r} - going straight to the hard exit")
            if self._stop.wait(self.grace_sec):
                return  # the cooperative path won: main() prints the summary and exits 2
            self._log(f"[watchdog] мягкое завершение не сработало за {self.grace_sec:.0f} с - "
                      f"жёсткий выход с кодом {_WATCHDOG_EXIT_CODE}")
            try:
                self._reap_children()
            except Exception as e:  # noqa: BLE001 - the exit itself is the guarantee
                self._log(f"[watchdog] child reap failed ({e!r}) - exiting anyway")
            for stream in (sys.stdout, sys.stderr):
                try:
                    stream.flush()
                except Exception:  # noqa: BLE001
                    pass
            self._hard_exit(_WATCHDOG_EXIT_CODE)
            return


def _teardown_remote(*, ssh_cmd: list[str] | None, campaign_token: str | None,
                     remote_cfg_dir: str | None, remote_out_dir: str | None,
                     watch_proc=None, watch_log=None, force: bool = False,
                     drain_timeout: float = 120.0, reap_timeout: float = 60.0,
                     runner=None, log=_log) -> list[str]:
    """Tear down everything this campaign owns on the remote box, and never
    hang doing it. Returns the list of steps it GAVE UP on (also logged).

    Every step is bounded AND individually guarded: before 2026-08-11 the
    pkill and the rm -rf shared one try block, so an ssh that timed out on
    the pkill silently skipped the workspace wipe. force=True is the abort
    path - the watch session is killed outright instead of being given
    drain_timeout to finish work whose results nobody will record anyway."""
    runner = runner or subprocess.run
    gave_up: list[str] = []

    def _give_up(step: str, exc: BaseException) -> None:
        gave_up.append(step)
        log(f"[continuous] teardown: {step} gave up ({type(exc).__name__}: {exc})")

    if watch_proc is not None:
        try:
            if force:
                watch_proc.kill()
            else:
                watch_proc.wait(timeout=drain_timeout)
        except subprocess.TimeoutExpired:
            try:
                watch_proc.kill()
            except Exception as e:  # noqa: BLE001
                _give_up("watch-session kill", e)
        except Exception as e:  # noqa: BLE001
            _give_up("watch-session shutdown", e)
    if ssh_cmd and campaign_token:
        # ДВЕ ГРАБЛИ САМОСОВПАДЕНИЯ (смоук изоляции 2026-07-09):
        # 1) plain-паттерн матчит cmdline собственного remote-shell'а;
        # 2) скобочный трюк [X] недостаточен, если в ТОЙ ЖЕ команде есть
        #    rm с нескобочными путями - pkill убивает shell через rm-часть
        #    cmdline, и до rm дело не доходит (exit 255). Поэтому pkill и
        #    rm идут ДВУМЯ отдельными ssh-вызовами.
        self_safe = f"campaign_watch_[{campaign_token[0]}]{campaign_token[1:]}"
        try:
            runner([*ssh_cmd, f"pkill -f '{self_safe}' ; true"],
                   capture_output=True, timeout=reap_timeout)
        except Exception as e:  # noqa: BLE001
            _give_up("remote pkill", e)
    if ssh_cmd and remote_cfg_dir and remote_out_dir:
        try:
            runner([*ssh_cmd, f"rm -rf {remote_cfg_dir} {remote_out_dir}"],
                   capture_output=True, timeout=reap_timeout)
        except Exception as e:  # noqa: BLE001
            _give_up("remote workspace wipe", e)
    if watch_log is not None:
        try:
            watch_log.close()
        except Exception as e:  # noqa: BLE001
            _give_up("watch log close", e)
    return gave_up


def _campaign_token(catalog_dir: str) -> str:
    """Уникальный идентификатор кампании = имя её каталога (безопасное для
    имён файлов/путей/pkill-паттернов). Ключ ИЗОЛЯЦИИ параллельных кампаний
    (прожиг 2026-07-09): namespace remote-воркспейса на FARMNODE и имя маркера
    _ACTIVE_CAMPAIGN_<token>.json. Резюм той же кампании даёт тот же токен.

    ОДНОГО БАЗОВОГО ИМЕНИ МАЛО (найдено 09.08.2026, четыре параллельных
    walk-forward). Фолдовые каталоги называются одинаково у всех прогонов:
    run_catalog/T13R_XAUUSD/fold5_IS и run_catalog/T36_CADCHF/fold5_IS оба
    давали токен «fold5_IS». Следствия: (а) чужие конфиги в одном
    watch-каталоге - раннер пятого фолда CADCHF подхватил бы 12 конфигов
    УБИТОЙ золотой кампании; (б) хуже - зачистка кампании бьёт pkill по
    токену, то есть завершение одной кампании снесло бы живой раннер
    ДРУГОЙ пары на том же номере фолда. Это механика инцидента -10004
    (чужой shutdown на общем IPC), только на уровне watch-каталогов.

    Поэтому токен включает и имя РОДИТЕЛЬСКОГО каталога, когда тот несёт
    смысл (пропускаются лишь корневые «run_catalog»/«.»): фолд получает
    токен T36_CADCHF_fold5_IS, а самостоятельные кампании верхнего уровня
    (EURUSD_KOPILKA_V4) сохраняют прежние токены - их резюм не ломается."""
    ap = os.path.abspath(catalog_dir)
    base = os.path.basename(ap)
    parent = os.path.basename(os.path.dirname(ap))
    if parent and parent not in ("run_catalog", ".", ""):
        base = f"{parent}_{base}"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", base)


optuna.logging.set_verbosity(optuna.logging.WARNING)

# Sampler choice (I1 meta-optimization design, ROADMAP.md "## I. Optimizer
# scaling", 2026-07-12) - infrastructure only, NOT a claim that any of these
# beats TPE on this project's own campaigns; see OPTIMIZER_SCALING_DESIGN.md
# for why staged/hierarchical search (python_bridge/staged_search.py) is
# ranked ahead of a sampler swap as the primary answer to the exploded
# 182-field space, and why a real head-to-head comparison campaign was
# deliberately NOT run in that same pass (too expensive for a design-only
# gate). TPE stays the default - unchanged behavior for every existing
# campaign command. NSGA-II/QMC ignore `seed=None` gracefully (optuna's own
# default); CMA-ES needs an explicit x0 in high-dimension/many-categorical
# spaces this project's search_space.py can produce (enum/bool fields) -
# left to fail loudly from optuna itself rather than pre-validated here,
# since the failure mode (a clear optuna exception) is not one this
# wrapper needs to duplicate.
_SAMPLER_FACTORIES = {
    "tpe": lambda seed: optuna.samplers.TPESampler(seed=seed),
    "nsga2": lambda seed: optuna.samplers.NSGAIISampler(seed=seed),
    "cmaes": lambda seed: optuna.samplers.CmaEsSampler(seed=seed),
    "qmc": lambda seed: optuna.samplers.QMCSampler(seed=seed),
}


def make_sampler(name: str, seed: int) -> "optuna.samplers.BaseSampler":
    """Real optuna sampler instance for --sampler {tpe,nsga2,cmaes,qmc} -
    the whole point is that swapping the sampler is now a one-flag change,
    not a code edit, so a future comparison campaign (once I1's staged
    search has actually run and there's real appetite/budget for a
    sampler-choice experiment) doesn't need to touch this file again."""
    try:
        factory = _SAMPLER_FACTORIES[name]
    except KeyError:
        raise ValueError(
            f"unknown sampler {name!r} - choose one of {sorted(_SAMPLER_FACTORIES)}"
        ) from None
    return factory(seed)


def _parse_field_bounds(spec: str | None) -> dict:
    """Parse --field-bounds 'field=lo:hi,field2=lo:hi' into {field: (lo, hi)}
    for suggest_config. Malformed tokens are skipped (never crash a launch on
    a bad picker payload); suggest_config itself falls back to AUTHOR_RANGES on
    an inverted lo>hi, so this only needs to parse, not validate ordering."""
    out: dict[str, tuple[float, float]] = {}
    if not spec:
        return out
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok or "=" not in tok:
            continue
        name, _, rng = tok.partition("=")
        if ":" not in rng:
            continue
        lo_s, _, hi_s = rng.partition(":")
        try:
            out[name.strip()] = (float(lo_s), float(hi_s))
        except ValueError:
            continue
    return out


def _parse_field_overrides(spec: str | None) -> dict:
    """Parse --field-overrides 'field=value,...' into {field: typed_value} for
    suggest_config: 'true'/'false' -> bool, numeric -> int/float, else the raw
    string (enum values like 'op_stop'). Malformed tokens skipped."""
    out: dict = {}
    if not spec:
        return out
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok or "=" not in tok:
            continue
        name, _, val = tok.partition("=")
        name, val = name.strip(), val.strip()
        if not name:
            continue
        if val.lower() in ("true", "false"):
            out[name] = (val.lower() == "true")
            continue
        try:
            out[name] = int(val)
        except ValueError:
            try:
                out[name] = float(val)
            except ValueError:
                out[name] = val
    return out


# campaign-level EXECUTION flags that ride on the sampled config but are not
# tuned - they MUST survive serialization to the worker spec (2026-07-28:
# force_max_spread was set on the cfg object and silently dropped right here,
# so campaign #3's "mode A" never engaged - the same allowlist-drop class as
# the 2026-07-20 guard-drop bug in build_supervisor_config_dict).
_CAMPAIGN_EXEC_FIELDS = ("force_max_spread", "spread_pad_pips", "use_adx_gate", "max_spread")


def _config_dict(cfg: SupervisorConfig) -> dict:
    d = {f: getattr(cfg, f) for f in TUNABLE_FIELDS}
    for f in _CAMPAIGN_EXEC_FIELDS:
        d[f] = getattr(cfg, f)
    return d


def _objective_value(metrics: dict) -> float:
    """equity_recovery_factor (real mark-to-market drawdown, see report.py/
    supervisor_worker.py) is the campaign's objective - NOT the balance-
    based recovery_factor this used to be. trades==0 is a dead config (the
    schedule's own kill-switch, or the window simply never triggered a
    first order) - actively discouraged, not just ignored, so optuna
    doesn't drift toward "never trade" as a false optimum.

    Found 2026-07-07: the previous version used balance-based
    recovery_factor, which is None exactly when balance-drawdown==0 - and
    under tp_level_without_loss (every closed cycle is a win by
    construction) that is the NORMAL case, not a rare "flawless run", so
    the "None -> 100+net_profit" fallback below effectively fired for
    nearly every trial, meaning the whole prior campaign (run_catalog/
    EURUSD_stopout_v2_tpfix) optimized raw profit with NO risk penalty at
    all. Verified against real MT5: its #1 pick (run 9936546e) rode a
    65.6%-of-deposit real equity drawdown that this balance-only view
    reported as exactly 0.0. equity_recovery_factor is None only when
    equity_max_drawdown==0, which is genuinely rare (the price never once
    moved against any open position for the whole window) - the same
    net_profit-scaled fallback below still applies to that real edge case."""
    if metrics.get("trades", 0) == 0:
        return -1000.0
    rf = metrics.get("equity_recovery_factor")
    if rf is not None:
        return rf
    net_profit = metrics.get("net_profit", 0.0)
    return 100.0 + net_profit if net_profit > 0 else -500.0


# T-072 (2026-08-15): величина, которой судит ПРИЁМКА - доход на доллар
# собственного пола конфига. Формула живёт в python_bridge/objective.py и здесь
# НЕ дублируется: копия числа/формулы в этом проекте уже трижды становилась
# будущей ложью (эталон детерминизма в трёх файлах).
#
# ОТКАЗ НЕ МОЛЧАЛИВЫЙ. Пол считается из hourly_curves, а их эмитит
# supervisor_worker всегда, когда движок реально считал (loadtest/
# supervisor_worker.py:841). Значит их отсутствие - это поломка, а не режим:
# испытание получает штраф мёртвого конфига И громкую строку с причиной, а
# счётчик печатается в конце кампании. Тихо вернуть 0.0 значило бы поставить
# неизмеримый конфиг в середину ранжировки - тот самый класс «безобидного
# дефолта», который однажды напечатал «мы ниже порога разорения».
_gate_unavailable = {"n": 0, "reasons": {}}


def _capped_axis(metrics: dict) -> float:
    """T-176 follow-up: деньги окна при потолке пола. Отказ по риску - это
    -1000, как у мёртвого конфига, а не ObjectiveUnavailable: пол посчитан,
    конфиг измерим, он просто не проходит линию."""
    from python_bridge.objective import ObjectiveUnavailable, capped_income
    try:
        return capped_income(metrics)
    except ObjectiveUnavailable as exc:
        reason = str(exc)
        _gate_unavailable["n"] += 1
        _gate_unavailable["reasons"][reason] =             _gate_unavailable["reasons"].get(reason, 0) + 1
        return -1000.0


def _consistent_axis(metrics: dict) -> float:
    """T-176: комплексный критерий (устойчивость ворота, деньги цель, пол
    линия) - см. consistent_income в python_bridge/objective.py."""
    from python_bridge.objective import (ObjectiveUnavailable,
                                         consistent_income)
    try:
        return consistent_income(metrics)
    except ObjectiveUnavailable as exc:
        _gate_unavailable["n"] += 1
        _gate_unavailable["reasons"][str(exc)] =             _gate_unavailable["reasons"].get(str(exc), 0) + 1
        return -1000.0


def _gate_axis(metrics: dict, tail_safe: bool = False) -> float:
    from python_bridge.objective import ObjectiveUnavailable, gate_objective
    try:
        return gate_objective(metrics, tail_safe=tail_safe)
    except ObjectiveUnavailable as exc:
        reason = str(exc)
        _gate_unavailable["n"] += 1
        _gate_unavailable["reasons"][reason] = \
            _gate_unavailable["reasons"].get(reason, 0) + 1
        print(f"[objective] испытание без целевой функции приёмки: {reason} "
              f"- штраф мёртвого конфига (всего таких {_gate_unavailable['n']})",
              file=sys.stderr, flush=True)
        return -1000.0


def _passport_axis(metrics: dict) -> float:
    """T-215 п.3: ПАСПОРТ КАК КРИТЕРИЙ ОТБОРА. Доход на доллар пола у карточки,
    прошедшей жёсткие критерии паспорта чемпиона, и штраф passport_objective.
    REFUSED у не прошедшей. Формула и пороги - python_bridge/
    passport_objective.py + scripts/champion_judge.py, здесь НЕ дублируются.

    Контекст (окно, символ, депозит) ставит optimize() на старте кампании. Если
    его нет - целевую функцию зовут мимо кампании, и это поломка, а не режим:
    отвечаем штрафом и говорим вслух, потому что тихое «доход/пол без ворот»
    неотличимо от income_per_floor и молча вернуло бы кампанию к тому, что
    T-214 уже измерил как непригодное."""
    from python_bridge import passport_objective as po
    if not po.configured():
        print("[passport] контекст кампании не задан - паспорт не судится, "
              "испытание получает штраф отказа", file=sys.stderr, flush=True)
        return po.REFUSED
    return po.passport_objective(metrics)


# Multi-objective (Pareto, #27) registry: metric -> (optuna direction,
# extractor(metrics)->float). Used when --objectives names >=2 of these; the
# study then becomes multi-directional (NSGA-II). equity_recovery_factor reuses
# the single-objective scaling above (trades==0 penalty etc.).
_MO_OBJECTIVES = {
    "equity_recovery_factor": ("maximize", lambda m: _objective_value(m)),
    # T-072: те же две величины и как оси Парето - доход на доллар пола, суммой
    # и квантильным оценивателем (при alpha ~1.35 состоятелен только второй).
    "income_per_floor":       ("maximize", lambda m: _gate_axis(m)),
    "income_per_floor_tail":  ("maximize", lambda m: _gate_axis(m, tail_safe=True)),
    "capped_income":          ("maximize", lambda m: _capped_axis(m)),
    "consistent_income":      ("maximize", lambda m: _consistent_axis(m)),
    # T-215 п.3: паспорт чемпиона В целевой функции, а не пересудом готовых
    # карточек - см. _passport_axis. Как ось Парето годится в паре с любой
    # денежной: фронт тогда строится ТОЛЬКО на паспортных конфигах.
    "passport":               ("maximize", lambda m: _passport_axis(m)),
    "net_profit":             ("maximize", lambda m: float(m.get("net_profit") or 0.0)),
    # net_profit_liquidation ("net_liq", 2026-07-30): the HONEST "close
    # everything now" P/L - maximizing it minimizes hidden hanging-basket
    # tail loss, the risk axis the whole session pointed at (recF-only
    # search escalates this tail; see HYPOTHESES wide-vs-narrow). Paired
    # with recF as a Pareto front = stable-profit-vs-tail-risk trade-off.
    "net_profit_liquidation": ("maximize", lambda m: float(m.get("net_profit_liquidation") or 0.0)),
    "equity_max_drawdown":    ("minimize", lambda m: float(m.get("equity_max_drawdown") or 0.0)),
    "profit_factor":          ("maximize", lambda m: float(m.get("profit_factor") or 0.0)),
    "sharpe_ratio":           ("maximize", lambda m: float(m.get("sharpe_ratio") or 0.0)),
    "seismo_score":           ("maximize", lambda m: float(m.get("seismo_score") or 0.0)),
}
_MO_MAX_OBJECTIVES = 4  # user cap (2026-07-25); more axes just degenerate the front


#: ОДНОцелевой выбор (T-072). Ключ -> извлекатель.
#:
#: УМОЛЧАНИЕ СМЕНЕНО 15.08.2026 РЕШЕНИЕМ ОПЕРАТОРА: кампания максимизирует
#: доход на доллар собственного пола, то есть ровно ту величину, которой судит
#: приёмка. Прежнее умолчание (equity_recovery_factor) осталось выбираемым и
#: обратный ход стоит один флаг.
#:
#: Основание - замер T-072 по 26 каталогам без единого прогона: ранжировка
#: расходится (ро Спирмена 0.721-0.999, медиана 0.859), чемпион меняется в 6
#: каталогах из 17, а расходятся метрики ровно на конфигах с ВИСЯКОМ, потому
#: что recF считает прибыль закрытых корзин и незакрытую не видит вовсе.
#: Разбор и оговорки - docs/FINDINGS.md.
_SINGLE_OBJECTIVES = {
    "equity_recovery_factor": _objective_value,
    "income_per_floor": lambda m: _gate_axis(m),
    "income_per_floor_tail": lambda m: _gate_axis(m, tail_safe=True),
    # T-176 follow-up (30.08): деньги при потолке пола. Не отношение, а
    # ограничение - см. capped_income в python_bridge/objective.py.
    "capped_income": lambda m: _capped_axis(m),
    "consistent_income": lambda m: _consistent_axis(m),
    # T-215 п.3 (05.09): доход на доллар пола ТОЛЬКО у карточки с паспортом.
    "passport": lambda m: _passport_axis(m),
}
DEFAULT_SINGLE_OBJECTIVE = "income_per_floor"

#: целевые функции, которым нужны поля СВЕЖЕГО прогона (почасовые кривые) и
#: которые поэтому нельзя считать по любой сохранённой карточке - см.
#: _reuse_scorable ниже.
_CURVE_HUNGRY_OBJECTIVES = ("income_per_floor", "income_per_floor_tail",
                            "capped_income", "consistent_income")

#: сколько переиспользуемых карточек пришлось отвергнуть, потому что по ним
#: критерий отбора не считается. Печатается в конце кампании: ноль здесь -
#: утверждение, а не отсутствие проверки.
_reuse_rejected = {"n": 0, "reasons": {}}


def _reuse_scorable(metrics: dict, objective_name: str) -> bool:
    """Годится ли СОХРАНЁННАЯ карточка как ответ при текущем критерии отбора.

    Дедупликация (freshness.find_reusable_result) отдаёт метрики карточки прямо
    в study.tell. Карточка, записанная урезанным payload'ом, не несёт
    hourly_curves - а значит и пола, - и наивная подстановка дала бы штраф
    мёртвого конфига ХОРОШЕМУ конфигу за дефект ЗАПИСИ месячной давности
    (T-073: ферма 27-28.07 теряла кривые у 90+ процентов испытаний).
    Переиспользование - оптимизация; оптимизация не имеет права испортить
    критерий, поэтому отказ здесь означает «посчитать честно», а не «наказать».
    """
    if objective_name == "passport":
        # T-215: паспорт судится по СПИСКУ циклов карточки. Карточка без него
        # (урезанный payload, чужой писатель) не «без паспорта», а несудимая -
        # переиспользовать её значило бы выдать отказ за дефект записи.
        from python_bridge import passport_objective as po
        ok, reason = po.can_judge(metrics)
        if not ok:
            _reuse_rejected["n"] += 1
            _reuse_rejected["reasons"][reason] = \
                _reuse_rejected["reasons"].get(reason, 0) + 1
        return ok
    if objective_name not in _CURVE_HUNGRY_OBJECTIVES:
        return True
    from python_bridge.objective import can_score
    ok, reason = can_score(
        metrics, tail_safe=(objective_name == "income_per_floor_tail"))
    if not ok:
        _reuse_rejected["n"] += 1
        _reuse_rejected["reasons"][reason] = \
            _reuse_rejected["reasons"].get(reason, 0) + 1
    return ok


def _reuse_ok(metrics: dict, objective_name: str, objectives: tuple) -> bool:
    """T-504 / rv-bridge-2 H3: the T-072 scorability guard applies to EVERY
    axis the study will be told, not only in single-objective mode. It used
    to run only when `objectives` was empty, so in a Pareto campaign a reused
    card without hourly_curves was told -1000 on income_per_floor and a good
    config fell off the front. Refusal means "compute honestly"."""
    names = tuple(objectives) if objectives else (objective_name,)
    return all(_reuse_scorable(metrics, n) for n in names)


def _parse_objectives(spec: str | None) -> tuple:
    """--objectives 'a,b,c' -> validated, de-duped, order-preserving, capped
    tuple of known objective names. <2 valid names => () = single-objective."""
    if not spec:
        return ()
    seen, out = set(), []
    for tok in spec.split(","):
        n = tok.strip()
        if n in _MO_OBJECTIVES and n not in seen:
            seen.add(n)
            out.append(n)
    return tuple(out[:_MO_MAX_OBJECTIVES]) if len(out) >= 2 else ()


def _objective_tuple(metrics: dict, objectives: tuple) -> tuple:
    """Per-objective values in `objectives` order (matches the study's
    directions). A dead config (trades==0) is pushed to the worst end of every
    axis so the Pareto front never fills with non-trading configs."""
    dead = metrics.get("trades", 0) == 0
    vals = []
    for name in objectives:
        direction, extract = _MO_OBJECTIVES[name]
        vals.append((-1e12 if direction == "maximize" else 1e12) if dead else extract(metrics))
    return tuple(vals)


def _conversion_pair_for(symbol: str) -> str | None:
    """The conversion-feed pair a run on `symbol` also reads (None for
    USD-quoted symbols). Never raises - a spec hiccup just means 'unknown',
    and the primary-symbol checks still apply."""
    try:
        from python_bridge import symbol_spec
        from python_bridge.basket_builder import conversion_rule_for_currency
        rule = conversion_rule_for_currency(symbol_spec.load(symbol).currency_profit)
        return rule[0] if rule else None
    except Exception:  # noqa: BLE001
        return None


#: Насколько конвейер фермы глубже её параллельности. Одно число на два
#: места: кормящий цикл спит по нему, эндшпильное правило по нему же считает
#: свободное место. Разойдутся - правило начнёт врать в ту сторону, которую
#: никто не заметит.
FARM_FEED_AHEAD = 4


def farm_can_absorb_the_rest(remaining_to_ask: int, inflight: int,
                             remote_max_workers: int,
                             feed_ahead: int = FARM_FEED_AHEAD) -> bool:
    """Заберёт ли ферма ВЕСЬ остаток кампании прямо сейчас (T-044)?

    ЗАЧЕМ ЭТО ПРАВИЛО. Местный воркер на тиковом символе в разы медленнее
    фермерского - у этой машины потолок диск. Пока работы много, он полезен:
    считает свою долю параллельно. Но испытание, начатое им ПОЗДНО,
    становится критическим путём всей кампании: ферма доедает остальное за
    минуты и простаивает, а кампания ждёт один местный слот.

    Замер, из-за которого это правится (fold2 золота, 21.08): на 29.8-й
    минуте все 250 карточек написаны, ферма посчитала 224 из 250 и опустела
    до одного воркера, остаток доедали ДВА местных. Втрое больше слотов дали
    не втрое, а 1.76x.

    Правило срабатывает ТОЛЬКО в эндшпиле - когда свободного места в
    конвейере фермы хватает на весь неспрошенный остаток. Тогда новое
    местное испытание не ускоряет ничего и может только удлинить хвост.
    Раньше этого момента местные слоты работают как работали: отдать им всю
    кампанию нельзя, но и запрещать помогать - значит потерять параллельность
    там, где она реальна.

    Возвращает False, если у фермы нет свободного места, если остаток больше
    этого места, и если фермы нет вовсе (remote_max_workers <= 0) - в
    последнем случае уступать некому, и местный слот обязан брать сам.
    """
    if remote_max_workers <= 0:
        return False
    free = remote_max_workers + feed_ahead - max(0, inflight)
    return free > 0 and max(0, remaining_to_ask) <= free


def _mangled_remote_path_reason(path: str | None) -> str | None:
    """T-144: why remote_repo_path looks MSYS-mangled, or None if it is sane.

    Git Bash (MSYS) rewrites POSIX-looking argv values BEFORE python sees
    them: /home/worker/setka becomes C:/Program Files/Git/home/worker/setka, tar
    resync then fails and the campaign SILENTLY degrades to local-only (one
    FAILSAFE line, half the machine lost for hours - 24.08, v6 EURUSD).
    The legit value is an absolute POSIX path on the LINUX farm, so anything
    with a drive letter, a backslash, or no leading slash is refused LOUDLY
    at launch instead of becoming a quiet fallback three minutes later."""
    if path is None:
        return None
    if re.match(r"^[A-Za-z]:[/\\]", path):
        return ("буква диска в начале - почерк MSYS-конвертации "
                "(/home/... -> C:/Program Files/Git/home/...)")
    if "\\" in path:
        return "обратный слэш - это не POSIX-путь фермы"
    if not path.startswith("/"):
        return "путь не абсолютный POSIX (должен начинаться с /)"
    return None


def _tiny_take_cost_lines(symbol: str, params: dict, thr_fn=None) -> list[str]:
    """T-139: the cost-share note beside any champion take BELOW 5 pips.

    tp02-class champions are an UPPER estimate by construction (T-120: costs
    are 27-57% of gross at take 2, slippage unmodeled) - a final report that
    prints such a take without its cost share invites reading it as money.
    thr_fn injects the threshold source for tests; the default asks
    scripts/t120_tiny_tp.spread_and_commission (the measured, not quoted,
    per-symbol spread plus round-turn commission)."""
    tiny = {}
    for side in ("buy", "sell"):
        t = params.get(f"take_proffit_base_pips_{side}")
        if isinstance(t, (int, float)) and 0 < t < 5:
            tiny[side] = float(t)
    if not tiny:
        return []
    if thr_fn is None:
        def thr_fn(sym):
            import importlib.util
            p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "scripts", "t120_tiny_tp.py")
            spec = importlib.util.spec_from_file_location("t120_tiny_tp", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sp, cm, _price, _pip = mod.spread_and_commission(sym)
            return None if sp is None else sp + cm
    try:
        thr = thr_fn(symbol)
    except Exception as exc:                                # noqa: BLE001
        return [f"[costs] порог издержек {symbol} не посчитан "
                f"({exc.__class__.__name__}) - тейк < 5 читать как верхнюю "
                f"оценку (T-120)"]
    if thr is None:
        return [f"[costs] порог издержек {symbol} не посчитан (нет тиковых "
                f"сайдкаров) - тейк < 5 читать как верхнюю оценку (T-120)"]
    out = []
    for side, take in sorted(tiny.items()):
        out.append(f"[costs] тейк {side} = {take:g} ниже 5: порог издержек "
                   f"{symbol} {thr:.3f} пипса за круг = {100.0 * thr / take:.0f}% "
                   f"валовой - ВЕРХНЯЯ оценка, проскальзывание не моделируется "
                   f"(T-120/T-139)")
    return out


def _voice_alert(text: str, severity: str = "warn") -> None:
    """Best-effort Russian alert. Since 28.09 (T-483) it goes as TEXT to the
    operator's assistant assistant through scripts/stan_alert.py, which itself falls
    back to the old voice (scripts/alert_user.ps1, the T-141 channel) when the
    text path fails. Called through the CLI, not imported: python_bridge does
    not import scripts/. Never raises - losing the alert must not hurt the
    campaign."""
    if os.name != "nt":
        return
    try:
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "scripts", "stan_alert.py")
        subprocess.run([sys.executable, "-X", "utf8", cli, "--origin",
                        "optimize_supervisor_config_fast.py", "--severity", severity,
                        "--text", text], capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001 - alert is best-effort
        pass


#: T-179: сколько ждать ферму, прежде чем увести кампанию в local, и с каким
#: шагом. Числа не с потолка: 30.08 сеть до FARMNODE легла в момент старта и
#: вернулась ЧЕРЕЗ НЕСКОЛЬКО МИНУТ, но проверка делалась ОДИН РАЗ - кампания
#: считала одна около трёх часов (0 строк where=remote при 383 карточках,
#: нагрузка фермы 0.77 при 120 ядрах). Цена сетевой паузы в минуту - вся
#: длительность кампании. Шесть попыток по 30 секунд закрывают именно этот
#: случай и стоят максимум три минуты на старте, когда ферма мертва по-настоящему.
REMOTE_PREFLIGHT_RETRIES = 6
REMOTE_PREFLIGHT_SLEEP_SEC = 30.0


def _remote_preflight_with_retry(remote_host: str, remote_repo_path: str,
                                 symbol: str, date_from=None, date_to=None,
                                 retries: int = REMOTE_PREFLIGHT_RETRIES,
                                 sleep_sec: float = REMOTE_PREFLIGHT_SLEEP_SEC,
                                 probe=None, sleep=None) -> bool:
    """Тот же предохранитель, но не с одной попытки (T-179, часть 1).

    ЧТО ЭТО НЕ ЛЕЧИТ, и это надо знать: ферму, УПАВШУЮ ПОСРЕДИ кампании, и
    ферму, вернувшуюся ПОЗЖЕ окна ретраев, кампания по-прежнему не подхватит -
    для этого нужен отложенный старт удалённого пула, а он живёт внутри
    трёхсотстрочного блока с потоками и watch-сессией. Здесь закрыт РОВНО тот
    случай, который стоил трёх часов: короткая сетевая пауза на старте.

    `probe` и `sleep` подменяются в тесте - иначе проверить "сперва отказ,
    потом согласие" можно было бы только настоящим падением сети."""
    probe = probe or _remote_preflight
    sleep = sleep or time.sleep
    for attempt in range(1, max(1, retries) + 1):
        if probe(remote_host, remote_repo_path, symbol,
                 date_from=date_from, date_to=date_to):
            if attempt > 1:
                # ВОЗВРАТ ПЕЧАТАЕТСЯ ТАК ЖЕ ГРОМКО, КАК УХОД (приёмка п.2):
                # до сих пор уход был виден, а возврат - никогда, потому что
                # его не было.
                print(f"[continuous] ФЕРМА ВЕРНУЛАСЬ с попытки {attempt} из "
                      f"{retries} ({(attempt - 1) * sleep_sec:.0f} с ожидания) - "
                      f"кампания идёт С ФЕРМОЙ, локальный режим не нужен",
                      file=sys.stderr, flush=True)
            return True
        if attempt < retries:
            print(f"[continuous] ферма не готова (попытка {attempt} из "
                  f"{retries}) - жду {sleep_sec:.0f} с и пробую снова",
                  file=sys.stderr, flush=True)
            sleep(sleep_sec)
    return False


# ---------------------------------------------------------------------------
# T-219 (05.09.2026): SIDECARS ARE REBUILT ON THE FARM, THE SLICE IS NOT RESENT
#
# The farm's disk janitor (scripts/cache_gc.py, fired by fleet_heal.py on the
# DISK_LOW trigger) evicts .npy mmap sidecars older than 7 days while leaving
# the parquet in place - 21 + 27 files, 15.8 GiB, in two sweeps on 05.09 alone,
# 39 and 24 of them open at the time. The preflight's sidecar-integrity check
# then read "sidecars missing" as "window missing" and re-shipped the whole
# ~1 GB slice over the LAN, once per symbol, every morning after a sweep.
#
# The parquet is the expensive thing; the sidecars are derived from it and cost
# ~1-2 min of farm CPU (a first worker has always built them itself, see
# tick_cache.load_or_fetch_mmap's stampede guard). So when the remote parquet
# is present AND the same size as ours, the repair is a remote build, not a
# transfer. A re-ship stays the answer for an ABSENT or DIFFERENTLY SIZED
# parquet - the two cases where the farm's bytes are not ours.
REMOTE_SIDECAR_BUILD_TIMEOUT_SEC = 1800
# A `.part.*` younger than this belongs to a shipper that is still alive; older
# than this it is debris from a dispatcher that died mid-scp, and waiting on it
# would be waiting on nobody.
REMOTE_PART_FRESH_SEC = 600
REMOTE_PART_WAIT_SEC = 900
REMOTE_PART_POLL_SEC = 15


def _remote_window_state(ssh: list[str], cache_dir: str, base: str
                         ) -> tuple[int | None, int | None]:
    """(size of the final parquet, age in seconds of the youngest `.part.*`).

    One ssh round trip. The age is computed with the FARM's own clock
    (`date +%s`), not ours: the operator's Windows box and the FARMNODE do not
    share one, and a skew read as "this .part is ancient" would restart
    exactly the duplicate ship this check exists to prevent.
    """
    cmd = (f"cd '{cache_dir}' 2>/dev/null || exit 0; "
           f"echo NOW $(date +%s); "
           f"[ -f '{base}' ] && echo FINAL $(stat -c%s '{base}'); "
           f"for f in '{base}'.part.*; do [ -f \"$f\" ] && echo PART $(stat -c%Y \"$f\"); done; "
           f"echo END")
    try:
        out = subprocess.run([*ssh, cmd], capture_output=True, text=True, timeout=90).stdout
    except Exception:  # noqa: BLE001 - an unanswered probe is not evidence of anything
        return None, None
    now = final = None
    parts: list[int] = []
    for line in (out or "").splitlines():
        f = line.split()
        if len(f) == 2 and f[0] == "NOW":
            now = int(f[1]) if f[1].isdigit() else None
        elif len(f) == 2 and f[0] == "FINAL" and f[1].isdigit():
            final = int(f[1])
        elif len(f) == 2 and f[0] == "PART" and f[1].isdigit():
            parts.append(int(f[1]))
    age = (now - max(parts)) if (parts and now is not None) else None
    return final, (max(0, age) if age is not None else None)


def _repair_remote_sidecars(ssh: list[str], remote_repo_path: str, cache_dir: str,
                            name: str, need_sfx: list[str], local_parquet: str) -> bool:
    """Only the mmap sidecars are gone? Rebuild them ON THE FARM.

    Returns True when the remote window is whole again (parquet verified +
    every sidecar rebuilt non-empty), so the caller can count the symbol as
    covered. False means "re-ship", and the reason is always printed - this
    decision used to be one silent `continue` that cost a gigabyte.
    """
    try:
        _sz = subprocess.run(
            [*ssh, f"stat -c%s '{cache_dir}/{name}' 2>/dev/null || echo 0"],
            capture_output=True, text=True, timeout=90)
        if _sz.returncode == 255:
            # ОБРЫВ ssh - НЕ "parquet отсутствует" (13.09 вечер): пустой ответ читался как
            # нулевой размер, и полная лента 1207 МБ ехала по сети заново
            raise FarmUnreachable(f"{name}: ssh до фермы оборвался при stat (rc=255)")
        remote_size = _sz.stdout.strip().split()
        remote_size = int(remote_size[-1]) if remote_size and remote_size[-1].isdigit() else 0
    except FarmUnreachable:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"[preflight] {name}: не смог узнать размер parquet на ферме "
              f"({type(e).__name__}) - пересылаю срез заново", file=sys.stderr, flush=True)
        return False
    if remote_size <= 0:
        print(f"[preflight] {name}: на ферме нет самого parquet - пересылаю срез",
              file=sys.stderr, flush=True)
        return False
    if not os.path.exists(local_parquet):
        print(f"[preflight] {name}: локальной копии нет, сверить размер не с чем "
              f"- пересылаю срез заново", file=sys.stderr, flush=True)
        return False
    local_size = os.path.getsize(local_parquet)
    if remote_size != local_size:
        print(f"[preflight] {name}: размер parquet на ферме {remote_size/1e6:.0f} МБ "
              f"против {local_size/1e6:.0f} МБ локально - это ДРУГОЙ файл, "
              f"пересылаю срез заново", file=sys.stderr, flush=True)
        return False

    print(f"[preflight] {name}: parquet на ферме целый ({remote_size/1e6:.0f} МБ), "
          f"нет только mmap-сайдкаров ({len(need_sfx)} шт) - строю их НА МЕСТЕ, "
          f"срез по сети не пойдёт", file=sys.stderr, flush=True)
    # venv python if there is one, else the system python3 - the same
    # fallback the core-hash probe above uses. Chosen ONCE in the shell so a
    # genuine build failure is not silently paid for twice.
    build = (f"cd '{remote_repo_path}' && "
             f"PY=venv/bin/python; [ -x \"$PY\" ] || PY=python3; "
             f"\"$PY\" -m python_bridge.tick_cache --build-sidecars '{cache_dir}/{name}'")
    t0 = time.time()
    try:
        r = subprocess.run([*ssh, build], capture_output=True, text=True,
                           timeout=REMOTE_SIDECAR_BUILD_TIMEOUT_SEC)
    except Exception as e:  # noqa: BLE001
        print(f"[preflight] {name}: сборка сайдкаров на ферме сорвалась "
              f"({type(e).__name__}) - пересылаю срез заново", file=sys.stderr, flush=True)
        return False
    elapsed = time.time() - t0
    if r.returncode == 255:
        # обрыв транспорта, а не отказ сборки: 13.09 запись "вернула код 255
        # (kex_exchange_identification ...) - пересылаю срез заново" стоила 1207 МБ сети
        raise FarmUnreachable(f"{name}: ssh оборвался на сборке сайдкаров (rc=255)")
    if r.returncode != 0:
        _err = ((r.stderr or "") + (r.stdout or "")).strip().replace("\n", " ")
        print(f"[preflight] {name}: сборка сайдкаров на ферме вернула код "
              f"{r.returncode} ({_err[-200:] or 'без вывода'}) - пересылаю срез заново",
              file=sys.stderr, flush=True)
        return False
    # VERIFY, don't trust: the builder can exit 0 having written a 0-byte file
    # on a full disk, and a 0-byte sidecar is the exact defect this whole
    # branch exists to repair (it also defeats the worker-side self-heal,
    # which only fires on ABSENT).
    try:
        paths = " ".join(f"'{cache_dir}/{name}{s}'" for s in need_sfx)
        out = subprocess.run([*ssh, f"for f in {paths}; do stat -c%s $f 2>/dev/null || echo 0; done"],
                             capture_output=True, text=True, timeout=90).stdout.split()
        ok = len(out) >= len(need_sfx) and all(int(x or 0) > 0 for x in out)
    except Exception:  # noqa: BLE001
        ok = False
    if not ok:
        print(f"[preflight] {name}: после сборки сайдкары на ферме всё ещё "
              f"пустые/отсутствуют - пересылаю срез заново", file=sys.stderr, flush=True)
        return False
    print(f"[preflight] {name}: сайдкары построены на ферме за {elapsed:.0f} с "
          f"- пересылка {local_size/1e6:.0f} МБ по сети НЕ понадобилась",
          file=sys.stderr, flush=True)
    return True


def _ship_window_atomic(ssh: list[str], scp_base: list[str], remote_host: str,
                        cache_dir: str, files: list[str], timeout: int = 1800,
                        sleep=None) -> bool:
    """Ship a window to the farm without two dispatchers writing one file.

    MECHANISM: temporary name + atomic rename, and NOT a lock file. Chosen
    because the `.part.<pid>-<uuid>` name IS the lock and carries the payload,
    so there is no second object that can outlive the work: `mv -f` inside one
    filesystem is atomic in the kernel, a reader never sees a partial file
    under the final name, and a shipper that dies leaves debris that ages out
    by its own mtime. A lock file needs a liveness story instead - whose pid,
    on which host, still alive? - and this project has already paid for that
    twice (the optuna journal lock of T-185 hung a campaign for 12 minutes;
    tick_cache's fetch lock needed a staleness reclaim for the same reason).
    A second dispatcher that finds a FRESH `.part` waits for the final file
    rather than shipping; if the wait expires or the `.part` goes stale it
    ships under its OWN unique temp name, so even a wrong guess about the
    neighbour cannot corrupt anything.

    T-214/T-213 collided exactly here on 05.09: both preflighted the same
    symbol and scp'd into the same path at the same time.
    """
    sleep = sleep or time.sleep
    parquet = files[0]
    base = os.path.basename(parquet)
    expect = os.path.getsize(parquet)

    final, age = _remote_window_state(ssh, cache_dir, base)
    if final == expect:
        print(f"[preflight] {base}: срез уже лежит на ферме целиком "
              f"({expect/1e6:.0f} МБ) - не пересылаю", file=sys.stderr, flush=True)
        return True
    waited = False
    deadline = time.monotonic() + REMOTE_PART_WAIT_SEC
    while age is not None and age <= REMOTE_PART_FRESH_SEC and time.monotonic() < deadline:
        if not waited:
            print(f"[preflight] {base}: этот же срез сейчас везёт другой диспетчер "
                  f"(.part моложе {age} с) - жду его вместо второй отгрузки",
                  file=sys.stderr, flush=True)
            waited = True
        sleep(REMOTE_PART_POLL_SEC)
        final, age = _remote_window_state(ssh, cache_dir, base)
        if final == expect:
            print(f"[preflight] {base}: сосед довёз срез целиком - беру готовый, "
                  f"свою отгрузку отменяю", file=sys.stderr, flush=True)
            return True
    if waited:
        print(f"[preflight] {base}: сосед не довёз (его .part замер или ожидание "
              f"вышло) - везу сам", file=sys.stderr, flush=True)

    # stale sidecars under a fresh parquet silently serve old data - purge
    # them BEFORE the new bytes land, and only once we own the ship
    subprocess.run([*ssh, f"rm -f '{cache_dir}/{base}.times.npy' '{cache_dir}/{base}.bid.npy' "
                          f"'{cache_dir}/{base}.ask.npy' '{cache_dir}/{base}.sha256'"],
                   capture_output=True, timeout=90)

    tag = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
    moves: list[tuple[str, str, int]] = []
    for f in files:
        b = os.path.basename(f)
        tmp = f"{cache_dir}/{b}.part.{tag}"
        if subprocess.run([*scp_base, f, f"{remote_host}:{tmp}"],
                          capture_output=True, timeout=timeout).returncode != 0:
            subprocess.run([*ssh, f"rm -f '{cache_dir}'/*.part.{tag}"],
                           capture_output=True, timeout=90)
            print(f"[preflight] {b}: отгрузка во временное имя не удалась "
                  f"- временные файлы убраны", file=sys.stderr, flush=True)
            return False
        moves.append((tmp, f"{cache_dir}/{b}", os.path.getsize(f)))
    # verify every temp first, publish second, parquet LAST: the coverage
    # check keys on the parquet, so it must only appear once its sidecars do
    moves.sort(key=lambda m: m[1].endswith(".parquet"))
    checks = "; ".join(f"[ \"$(stat -c%s '{t}' 2>/dev/null)\" = \"{sz}\" ] || ok=0"
                       for t, _, sz in moves)
    renames = "; ".join(f"mv -f '{t}' '{d}'" for t, d, _ in moves)
    publish = (f"ok=1; {checks}; "
               f"if [ \"$ok\" = \"1\" ]; then {renames}; else "
               f"rm -f '{cache_dir}'/*.part.{tag}; echo TORN; exit 3; fi")
    r = subprocess.run([*ssh, publish], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(f"[preflight] {base}: временная копия на ферме не совпала по размеру "
              f"(код {r.returncode}) - отгрузка отменена, файлы убраны",
              file=sys.stderr, flush=True)
        return False
    print(f"[preflight] {base}: срез отгружен через временное имя .part.{tag} и "
          f"переименован на месте ({expect/1e6:.0f} МБ, {len(files)} файл(ов))",
          file=sys.stderr, flush=True)
    return True


# ---------------------------------------------------------------------------
# T-225 (05.09.2026): THE CODE RESYNC MUST NOT REWRITE FILES A WORKER IS READING
#
# The resync used to extract the tar IN PLACE (`cd <repo> && tar xzf -`), over
# a live tree. At 16:50 today two running farm workers imported tick_core.py
# exactly while tar was rewriting it and died with
#   ImportError: cannot import name '_PRELUDE_SKIP'
# - the name is defined at the END of a 213 KB file, so a reader that arrives
# mid-write sees a syntactically complete but truncated module. The ctime of
# 134 .py files on the farm shows the rewrite. And the code was IDENTICAL: the
# resync was a no-op that still killed two legs.
#
# Two independent fixes, in this order of value:
#   1. DO NOT REWRITE WHAT DID NOT CHANGE. A content digest of the package is
#      kept on the farm in `<repo>/.python_bridge.sha256`; equal digest means
#      no tar is sent at all, which removes today's incident entirely.
#   2. When it DID change, unpack beside the tree and swap whole DIRECTORIES,
#      so an importer sees either the complete old tree or the complete new
#      one - never a half-written file.
#
# HONEST LIMIT of (2): rename(2) is atomic per call, but a swap is two calls,
# so there is a sub-millisecond instant with no `python_bridge` directory at
# all. An import landing exactly there gets ModuleNotFoundError - loud, and
# retried by the dispatcher - instead of a truncated module, which is silent
# corruption. Against a multi-second rewrite of 134 files that window is not
# the same order of magnitude. A truly atomic swap needs
# renameat2(RENAME_EXCHANGE) or a symlinked release dir; neither is worth the
# deploy-layout change while (1) makes the common case zero-touch.
REMOTE_CODE_MARKER = ".python_bridge.sha256"


def _python_bridge_payload_sha256(pkg_dir: str) -> str:
    """CONTENT-only digest of the python_bridge tree (T-225).

    Deliberately NOT a hash of the tar bytes: `tarfile` in "w:gz" mode stamps
    the current time into the gzip header, so the same unchanged package
    digests differently on every call - a marker built that way would never
    match and the skip would never fire. Deliberately not mtime-based either:
    a `git checkout` touches mtimes without touching content, and that would
    re-trigger the very rewrite this exists to avoid.

    Same membership filter as the tar itself (no __pycache__, no .pyc), same
    sorted order on every box, so the digest is comparable across machines.
    """
    h = hashlib.sha256()
    for root, dirs, files in os.walk(pkg_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name.endswith(".pyc"):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, pkg_dir).replace(os.sep, "/")
            h.update(rel.encode("utf-8") + b"\0")
            with open(path, "rb") as fh:
                while True:
                    chunk = fh.read(1 << 20)
                    if not chunk:
                        break
                    h.update(chunk)
            h.update(b"\0")
    return h.hexdigest()


def _resync_python_bridge(ssh: list[str], remote_repo_path: str, repo: str,
                          force: bool = False) -> tuple[bool, bool]:
    """Deploy python_bridge to the farm. Returns (ok, actually_synced).

    ok=False means the caller must fall back to local - the reason is always
    printed. actually_synced=False means the farm already had this exact code
    and NOTHING on its disk was touched, which is the whole point (see T-225
    above).
    """
    import io
    import tarfile
    pkg = os.path.join(repo, "python_bridge")
    want = _python_bridge_payload_sha256(pkg)
    have = ""
    if not force:
        try:
            out = subprocess.run(
                [*ssh, f"cat '{remote_repo_path}/{REMOTE_CODE_MARKER}' 2>/dev/null || true"],
                capture_output=True, text=True, timeout=90).stdout.split()
            have = out[-1] if out else ""
        except Exception:  # noqa: BLE001 - an unanswered probe is not "unchanged"
            have = ""
    if have == want and not force:
        print(f"[preflight] код совпал ({want[:8]}), пересинк пропущен - tar не "
              f"пойдёт, ни один файл python_bridge на ферме не будет переписан",
              file=sys.stderr, flush=True)
        return True, False

    _why = "принудительно" if force else f"{have[:8] or '(нет метки)'} -> {want[:8]}"
    print(f"[preflight] код сменился {_why} - разворачиваю в python_bridge.new "
          f"и подменяю каталог целиком, а не поверх живого дерева",
          file=sys.stderr, flush=True)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(pkg, arcname="python_bridge",
               filter=lambda ti: None if ("__pycache__" in ti.name or ti.name.endswith(".pyc")) else ti)
    # ЗАМОК ПЕРЕСИНКА (13.09.2026, T-287). Все клиенты распаковывались в ОДИН И ТОТ ЖЕ
    # .python_bridge.stage: сорок заданий, поданных разом, затаптывали друг друга, и
    # дерево на ферме исчезало целиком - воркеры падали с "No module named
    # python_bridge". За сутки это случилось ТРИЖДЫ, и каждый раз чинилось руками, хотя
    # приём известен и стоит рядом (сборка сайдкаров, python_bridge/engine/lockpulse.py):
    # один платит, остальные ждут готового. mkdir атомарен на любой файловой системе,
    # поэтому замок - каталог, а не файл.
    lock = f"{remote_repo_path}/.python_bridge.resync.lock"
    got = subprocess.run([*ssh, f"mkdir '{lock}' 2>/dev/null && echo GOT || "
                                f"(find '{lock}' -maxdepth 0 -mmin +10 >/dev/null 2>&1 "
                                f"&& echo STALE || echo WAIT)"],
                         capture_output=True, text=True, timeout=90).stdout.strip()
    if got == "WAIT":
        # НЕ ПЕРЕСИНКАЕМ ПОВЕРХ ЧУЖОГО: ждём метку, а не лезем в stage.
        for _ in range(60):
            time.sleep(5)
            cur = subprocess.run(
                [*ssh, f"cat '{remote_repo_path}/{REMOTE_CODE_MARKER}' 2>/dev/null || true"],
                capture_output=True, text=True, timeout=60).stdout.split()
            if cur and cur[-1] == want:
                print("[preflight] пересинк делает другой клиент - дождался метки %s"
                      % want[:8], file=sys.stderr, flush=True)
                return True, False
        print("[preflight] ждал чужого пересинка 5 минут и не дождался - иду локально",
              file=sys.stderr, flush=True)
        return False, False
    if got == "STALE":
        print("[preflight] замок пересинка протух (>10 мин) - забираю его себе",
              file=sys.stderr, flush=True)
    stage = f"{remote_repo_path}/.python_bridge.stage"
    unpack = (f"rm -rf '{stage}' '{remote_repo_path}/python_bridge.new' && "
              f"mkdir -p '{stage}' && cd '{stage}' && tar xzf - && "
              f"mv '{stage}/python_bridge' '{remote_repo_path}/python_bridge.new' && "
              f"rmdir '{stage}'")
    _tar = subprocess.run([*ssh, unpack], input=buf.getvalue(),
                          capture_output=True, timeout=300)
    if _tar.returncode != 0:
        # ПРИЧИНА ОТКАЗА ПЕЧАТАЕТСЯ (T-044, 21.08.2026). Здесь стояло голое
        # "tar resync FAILED", и этого хватало, чтобы кампания молча уехала в
        # локальный режим, а человек три раза подряд не мог понять, почему:
        # ровно те же команды, запущенные руками с теми же ssh-ключами,
        # проходили с кодом 0. Отказ, не называющий причины, стоит дороже
        # самого отказа.
        _err = (_tar.stderr or b"").decode("utf-8", "replace").strip()
        print(f"[preflight] tar resync FAILED (код {_tar.returncode}): "
              f"{_err[-400:] or 'без вывода'} | путь репозитория на ферме "
              f"= {remote_repo_path!r} - falling back to local",
              file=sys.stderr, flush=True)
        subprocess.run([*ssh, f"rmdir '{lock}' 2>/dev/null || true"],
                       capture_output=True, timeout=60)
        return False, False
    # `if`, not `[ -d x ] && mv`: under `set -e` a failing test is a failing
    # command and would abort the swap on a box that has no tree yet.
    # The marker is written LAST, so a swap that dies halfway leaves a marker
    # that does not match and the next preflight re-deploys instead of
    # trusting a tree it never finished installing.
    # СНАЧАЛА УБЕДИТЬСЯ, ЧТО НОВОЕ ЕСТЬ, И ТОЛЬКО ПОТОМ УБИРАТЬ ЖИВОЕ (13.09, T-287).
    # Здесь стояло: убрать python_bridge в .old, затем переставить .new на его место.
    # Если .new не появился - распаковка не дошла, диск кончился, чужой клиент затоптал
    # stage, - ферма оставалась БЕЗ КОДА ВООБЩЕ, и каждый воркер падал с "No module
    # named python_bridge". За 13.09 это случилось ТРИЖДЫ, и один раз положило все 40
    # заданий разом. Проверка наличия .new перед сносом живого стоит одну строку и
    # делает отказ безвредным: дерево прежнее, метка не обновлена, следующий заход
    # повторит. Плюс возврат: если перестановка не удалась, .old встаёт обратно.
    swap = (f"set -e; cd '{remote_repo_path}'; "
            f"test -d python_bridge.new; "
            f"rm -rf python_bridge.old; "
            f"if [ -d python_bridge ]; then mv python_bridge python_bridge.old; fi; "
            f"if ! mv python_bridge.new python_bridge; then "
            f"if [ -d python_bridge.old ]; then mv python_bridge.old python_bridge; fi; "
            f"exit 3; fi; "
            f"printf '%s\n' '{want}' > '{REMOTE_CODE_MARKER}'")
    _sw = subprocess.run([*ssh, swap], capture_output=True, text=True, timeout=120)
    if _sw.returncode != 0:
        _err = ((_sw.stderr or "") + (_sw.stdout or "")).strip().replace("\n", " ")
        print(f"[preflight] подмена каталога python_bridge на ферме не удалась "
              f"(код {_sw.returncode}): {_err[-300:] or 'без вывода'} "
              f"- falling back to local", file=sys.stderr, flush=True)
        subprocess.run([*ssh, f"rmdir '{lock}' 2>/dev/null || true"],
                       capture_output=True, timeout=60)
        return False, False
    subprocess.run([*ssh, f"rmdir '{lock}' 2>/dev/null || true"],
                   capture_output=True, timeout=60)
    print(f"[preflight] python_bridge подменён целиком, метка {want[:8]} записана "
          f"(старое дерево оставлено как python_bridge.old до следующего пересинка)",
          file=sys.stderr, flush=True)
    return True, True


#: УСПЕШНО ПРОВЕРЕННЫЕ МАШИНЫ (T-287): (хост, путь) -> True. Общая часть
#: preflight - доступность, пересинк кода, сверка ядра - не зависит ни от
#: символа, ни от окна, поэтому платится один раз. Отказ НЕ запоминается:
#: сетевая заминка не должна выключать ферму на весь прогон.
_CODE_READY: dict = {}
#: ОТМЕТКА ЖИВЁТ ФАЙЛОМ, А НЕ ПАМЯТЬЮ (13.09.2026, вторая попытка T-287). Первый
#: заход держал её в словаре модуля - и не помог совсем: драйвер считает задания в
#: ОТДЕЛЬНЫХ ПРОЦЕССАХ, каждый импортирует модуль заново и начинает с пустого
#: словаря. В журнале это выглядело как 45 отказов preflight и ноль карточек.
#: Имя отметки несёт дайджест локального кода, поэтому она сама протухает, как
#: только код меняется - забыть её невозможно.
_PREFLIGHT_TTL_SEC = 900.0


def _preflight_stamp(host: str, repo_path: str, digest: str) -> str:
    import hashlib as _h
    key = _h.sha256(("%s|%s|%s" % (host, repo_path, digest)).encode("utf-8")).hexdigest()[:16]
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "scratch", "preflight")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return os.path.join(d, "ok_%s" % key)


def shared_preflight_needed(host: str, repo_path: str, digest: str,
                            memo: dict | None = None) -> bool:
    """Нужна ли ОБЩАЯ часть preflight для этой машины и этого кода.

    Вынесено отдельной чистой функцией сознательно: проверять решение через настоящий
    _remote_preflight нельзя - подмена subprocess в одном модуле не мешает соседним лезть
    по сети на выдуманный хост с девяностосекундными таймаутами, и тест виснет вместо
    того чтобы проверять. Здесь решение и проверяется."""
    memo = _CODE_READY if memo is None else memo
    if memo.get((host, repo_path)):
        return False
    return not _preflight_fresh(_preflight_stamp(host, repo_path, digest))


_PAYLOAD_DIGEST: dict = {}
_PAYLOAD_LOCK = __import__("threading").Lock()
_SHARED_PREFLIGHT_LOCK = __import__("threading").Lock()

# ОКОННАЯ ЧАСТЬ PREFLIGHT ПОД СЕМАФОРОМ, СРЕЗ ПОД ЗАМКОМ (13.09.2026 вечер, T-287).
# Драйвер с parallel 60 положил ЛОКАЛЬНУЮ машину, а не ферму: шестьдесят потоков одного
# процесса разом вошли в оконную часть preflight (по 8-10 ssh/scp на окно), sshd фермы
# отбивал соединения за MaxStartups ("drop connection #13 past MaxStartups", 279 записей
# за день), оборванный `ls` читался как "на ферме нет ни одного окна", и каждый поток
# резал СВОЙ срез из локальной ленты (materialize_window, около 1 ГБ RAM на срез) и гнал
# его по сети. Один процесс python занял всю память, scp и ssh перестали запускаться
# (0xC0000142 - системе не из чего создать процесс), оператор убил драйвер руками; из 54
# окон AUDCAD посчитано 11, на /data легло 9.2 ГБ срезов, которые полная лента и так
# покрывает. Три закреплённых следствия:
#  * оконная часть идёт не больше чем в _PREFLIGHT_DATA_PARALLEL потоков разом;
#  * ОТКАЗ ssh - это "не знаю", а не "нет": на нём preflight поднимает FarmUnreachable,
#    возвращает False и повторяется, а не отгружает срез. Это форма из CLAUDE.md -
#    ОТСУТСТВИЕ, прочитанное как доказательство;
#  * срез режется по одному на процесс и только при свободной локальной памяти выше
#    LOCAL_RAM_FLOOR_MB - эта машина держит сессии оператора, её не кладут;
#  * реестр плотности, quality-сайдкары и проверка покрывающего файла запоминаются на
#    процесс и срок _PREFLIGHT_TTL_SEC: они не зависят от окна, а платились на каждое.
_PREFLIGHT_DATA_PARALLEL = 3
_PREFLIGHT_DATA_SEM = __import__("threading").BoundedSemaphore(_PREFLIGHT_DATA_PARALLEL)
_MATERIALIZE_LOCK = __import__("threading").Lock()
LOCAL_RAM_FLOOR_MB = 12000
#: (host, имя покрывающего файла) -> когда его sha и сайдкары проверены этим процессом
_COVER_MEMO: dict = {}
#: ("что", host, ...) -> когда отгружено (реестр плотности, quality-сайдкары)
_SHIP_MEMO: dict = {}
_MEMO_LOCK = __import__("threading").Lock()


class FarmUnreachable(RuntimeError):
    """ssh/scp до фермы оборвался: ответа НЕТ, и это не то же самое, что 'файла нет'."""


def listing_or_none(rc: int, stdout: str):
    """Список файлов кэша фермы по коду возврата `ls`; при обрыве None, а не пустой список."""
    if rc != 0:
        return None
    return (stdout or "").split()


def memo_fresh(key, memo: dict, now: float, ttl: float = None) -> bool:
    """Есть ли отметка по ключу моложе ttl (по умолчанию - срок общей части preflight)."""
    ttl = _PREFLIGHT_TTL_SEC if ttl is None else ttl
    with _MEMO_LOCK:
        ts = memo.get(key)
    return ts is not None and (now - ts) < ttl


def memo_mark(key, memo: dict, now: float) -> None:
    with _MEMO_LOCK:
        memo[key] = now


def local_ram_allows_cut(avail_mb: float, floor_mb: float = LOCAL_RAM_FLOOR_MB) -> bool:
    """Резать срез локально можно только при запасе памяти: драйвер живёт у оператора."""
    return float(avail_mb) >= float(floor_mb)


def _local_avail_mb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / (1024.0 * 1024.0)
    except Exception:                                    # noqa: BLE001 - нет замера - нет запрета
        return float("inf")


def _payload_digest_cached(pkg_dir: str) -> str:
    """Дайджест дерева кода, посчитанный один раз на процесс: код во время прогона не
    меняется, а считать его на каждое окно значит платить обход дерева сорок раз.
    Под замком: драйвер зовёт это из 60 потоков разом, и без замка все 60 считали бы
    дайджест одновременно, пока кеш пуст."""
    with _PAYLOAD_LOCK:
        d = _PAYLOAD_DIGEST.get(pkg_dir)
        if d is None:
            d = _python_bridge_payload_sha256(pkg_dir)
            _PAYLOAD_DIGEST[pkg_dir] = d
        return d


def _preflight_fresh(path: str) -> bool:
    try:
        return (time.time() - os.path.getmtime(path)) < _PREFLIGHT_TTL_SEC
    except OSError:
        return False


def _remote_preflight(remote_host: str, remote_repo_path: str, symbol: str,
                      date_from: datetime | None = None,
                      date_to: datetime | None = None) -> bool:
    """FAILSAFE gate before any remote (FARMNODE) dispatch (#31, 2026-07-25).
    Returns True only if the second machine is safe to use, else False so the
    caller runs LOCAL-ONLY (with a loud warning). Never raises. Checks:
      1. reachable (ssh echo);
      2. engine code is CURRENT - re-syncs python_bridge as an in-memory tar
         over ssh stdin (scp/rsync-without-git means FARMNODE silently lingers on
         an old core otherwise - remote_worker.py:481; this is what made it
         stale before). Since T-225 the tar is only SENT when a content
         digest differs from the farm's marker file, and it is unpacked
         beside the live tree and swapped in as a whole directory - an
         in-place rewrite killed two running workers mid-import on 05.09;
      3. tick data present on FARMNODE for the symbol AND its conversion pair -
         and since 2026-07-26 ("максимально уходить от ручного пропихивания"),
         a missing window is AUTO-SHIPPED: the exact [date_from, date_to)
         slice is materialized locally (never a broker fetch, never the
         multi-GB covering file) and scp'd, with the remote's stale mmap
         sidecars purged first (a stale .times.npy under a fresh parquet
         silently serves old data). Without dates the old bare presence
         check applies (no window to slice)."""
    _sem_held = False
    try:
        from .remote.ssh_jobs import _DEFAULT_IDENTITY_FILE, _ssh_base_args
        ssh = ["ssh", *_ssh_base_args(_DEFAULT_IDENTITY_FILE), remote_host]
        # 90s, not 20 (2026-07-27): a busy FARMNODE serves the ssh banner in
        # PREFLIGHT ОБЩЕЙ ЧАСТИ - ОДИН РАЗ НА ПРОЦЕСС (13.09.2026, T-287, требование
        # оператора "делай preflight один раз на драйвер"). Доступность, чистка .git,
        # пересинк кода и сверка ядра НЕ ЗАВИСЯТ от символа и окна, а вызывался
        # preflight на КАЖДОЕ задание: при parallel 40 это сорок ssh-сессий и сорок
        # попыток пересинка. Ферма отвечала обрывами (kex_exchange_identification:
        # connection abort, 6 раз за прогон), клиенты дрались за общий stage, и из сорока
        # заданий считалось пять. Теперь общая часть делается один раз и её успех
        # запоминается на процесс; символьная проверка данных ниже остаётся на каждое
        # задание, потому что она про ОКНО, а не про машину.
        # Запоминается только УСПЕХ: отказ должен пробоваться заново, иначе одна
        # сетевая заминка выключила бы ферму на весь прогон.
        # repo НУЖЕН И НА КЕШИРОВАННОМ ПУТИ (он же путь к локальному дереву),
        # поэтому считается ДО развилки: внутри блока он остался бы неопределённым
        # при втором вызове, и это был бы NameError на живой ферме.
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        _code_key = (remote_host, remote_repo_path)
        # ДАЙДЖЕСТ - ОТ python_bridge, А НЕ ОТ КОРНЯ РЕПОЗИТОРИЯ, И ОДИН РАЗ НА ПРОЦЕСС
        # (13.09, второй промах в T-287). Здесь стояло payload_sha256(repo): repo это
        # корень Nevod, и функция честно хэшировала всё дерево вместе с tick_cache и
        # run_catalog - сотни гигабайт на КАЖДОЕ окно. Стек драйвера сидел в этой строке,
        # чтений 33.7 ГБ за девять минут, ферма при этом пустая. Сам python_bridge - 5.8 МБ.
        _stamp = _preflight_stamp(remote_host, remote_repo_path,
                                  _payload_digest_cached(os.path.join(repo, "python_bridge")))
        # ОДИН ПОТОК ДЕЛАЕТ ОБЩУЮ ЧАСТЬ, ОСТАЛЬНЫЕ ЖДУТ ЕГО (13.09, T-287 п.3). Файловая
        # отметка бережёт СОСЕДНИЕ процессы, но внутри одного драйвера 60 потоков входили
        # в блок разом, пока отметки ещё нет: 21 отказ preflight на старте и обрывы ssh
        # (kex_exchange_identification). Замок процесса плюс повторная проверка под ним.
        with _SHARED_PREFLIGHT_LOCK:
            if shared_preflight_needed(remote_host, remote_repo_path,
                                       _payload_digest_cached(os.path.join(repo, "python_bridge"))):
                # 20-40s - see _SSH_OPTS' ConnectTimeout note. A slow box is a
                # usable box; only a genuinely dead one should trip the failsafe.
                # ЭТО БЫЛ САМЫЙ ДОРОГОЙ МОЛЧАЩИЙ ОТКАЗ В ПРОЕКТЕ (13.09.2026, ночь).
                # Строка `if ...stdout.strip() != "ok": return False` не печатала НИЧЕГО.
                # В прогоне 19:43-23:05 ферма перестала отвечать этой машине в 19:55, и
                # 616 заданий по очереди (под общим замком) получили False без единого
                # слова: в журнале 11 ног по "0 из 56 посчитано", ноль строк [preflight],
                # ноль причин. Три часа машинного времени и ни одной улики - ровно тот
                # класс, про который в CLAUDE.md сказано "спроси источник, который ОБЯЗАН
                # ответить": источник (stderr ssh) существовал и выбрасывался.
                _p = subprocess.run([*ssh, "echo ok"], capture_output=True, text=True,
                                    timeout=90)
                if (_p.stdout or "").strip() != "ok":
                    print(f"[preflight] ФЕРМА НЕ ОТВЕТИЛА на echo ok: rc={_p.returncode} "
                          f"stdout={(_p.stdout or '')[:120]!r} "
                          f"stderr={(_p.stderr or '').strip()[:300]!r} - локальный режим",
                          file=sys.stderr, flush=True)
                    return False
                # a leftover .git on the tar-deployed box is pure noise (2026-07-26:
                # 68 dirty entries vs a months-old HEAD made every worker print a
                # DIRTY provenance banner, which then masked the REAL failure for
                # hours) - the deploy is tar-based, git has no business there and
                # core_sha256 remains the code identifier
                subprocess.run([*ssh, f"rm -rf {remote_repo_path}/.git"],
                               capture_output=True, timeout=90)
                # T-225: skip-if-identical + unpack-beside-and-swap. See the block
                # above _python_bridge_payload_sha256 for the two workers this killed.
                ok, synced = _resync_python_bridge(ssh, remote_repo_path, repo)
                if not ok:
                    return False
                # VERIFY the sync instead of trusting it (2026-07-26): the remote's
                # own engine-core hash must equal ours - this is the same hash the
                # dispatcher pins as NEVOD_EXPECT_CORE, so passing here guarantees
                # remote workers won't strict-refuse later
                from python_bridge import provenance
                local_core = provenance.core_sha256()
                _core_cmd = "-c 'from python_bridge import provenance; print(provenance.core_sha256())'"

                def _remote_core() -> str:
                    r = subprocess.run([*ssh, f"cd {remote_repo_path} && "
                                              f"(venv/bin/python {_core_cmd} 2>/dev/null || python3 {_core_cmd})"],
                                       capture_output=True, text=True, timeout=240)
                    return (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""

                remote_core = _remote_core()
                if remote_core != local_core and not synced:
                    # THE MARKER IS A FAST PATH, NOT THE AUTHORITY (T-225). It can only
                    # lie one way - somebody edited the farm's tree by hand under a
                    # marker that still says "in sync" - and the core hash is what
                    # catches that. Catching it must mean "deploy properly", not
                    # "abandon the farm", so the skip is retried ONCE as a forced sync.
                    print(f"[preflight] метка кода совпала, а ядро на ферме - нет "
                          f"({remote_core[:12] or '(none)'} против {local_core[:12]}): "
                          f"метка врёт, повторяю пересинк принудительно",
                          file=sys.stderr, flush=True)
                    ok, synced = _resync_python_bridge(ssh, remote_repo_path, repo, force=True)
                    if not ok:
                        return False
                    remote_core = _remote_core()
                if remote_core != local_core:
                    print(f"[preflight] CORE VERIFY FAILED after tar resync: local {local_core[:12]} "
                          f"vs remote {remote_core[:12] or '(none)'} - falling back to local",
                          file=sys.stderr, flush=True)
                    return False
                _CODE_READY[_code_key] = True
                try:                       # отметка для СОСЕДНИХ процессов того же прогона
                    with open(_stamp, "w", encoding="utf-8") as _fh:
                        _fh.write(str(time.time()))
                except OSError:
                    pass
        # ОКОННАЯ ЧАСТЬ - НЕ БОЛЬШЕ ТРЁХ ПОТОКОВ РАЗОМ (13.09 вечер, см. _PREFLIGHT_DATA_SEM)
        _PREFLIGHT_DATA_SEM.acquire()
        _sem_held = True
        cache_dir = f"{remote_repo_path}/tick_cache"
        # ship the density registry alongside the code (2026-07-26): the remote
        # worker's assert_data_verified enforces the same thin-data gate as the
        # local one, and without the registry its verdict degrades to 'unknown'
        # (= gate silently off on FARMNODE, the machine most likely to hold a
        # stale slice). Tiny JSON - ship every preflight, never stale.
        reg = os.path.join(repo, "tick_cache", "density_registry.json")
        # раз на процесс и срок (13.09 вечер): реестр не зависит от окна, а грузился на каждое
        if os.path.exists(reg) and not memo_fresh(("density", remote_host), _SHIP_MEMO, time.time()):
            _rr = subprocess.run([*ssh, f"cat > {cache_dir}/density_registry.json"],
                                 input=open(reg, "rb").read(), capture_output=True, timeout=90)
            if _rr.returncode == 0:
                memo_mark(("density", remote_host), _SHIP_MEMO, time.time())

        needed = [symbol]
        conv = _conversion_pair_for(symbol)
        if conv and conv != symbol:
            needed.append(conv)

        if date_from is None or date_to is None:
            # no window known - the historical bare presence check
            for sym in needed:
                r = subprocess.run([*ssh, f"ls {cache_dir}/{sym}_*.parquet >/dev/null 2>&1 "
                                          f"&& echo yes || echo no"],
                                   capture_output=True, text=True, timeout=20)
                if "yes" not in r.stdout:
                    return False
            return True

        from python_bridge import tick_cache
        # GRACE-EXTENDED effective window (2026-07-28, WORKER_AUTONOMY §5):
        # workers fetch date_to + grace, capped at the LOCAL cache edge (the
        # same rule supervisor_worker/remote_worker apply) - preflight used
        # to check/ship the NOMINAL window, so remote coverage looked fine
        # while every trial asked for more and CacheMissed past midnight.
        # Per-symbol effective end = min(clamped grace end, local cache edge).
        _grace_end = tick_cache._clamp_future(date_to + timedelta(days=21))
        eff_to = {}
        for sym in needed:
            _edge = tick_cache.cache_edge(sym, date_from)
            eff_to[sym] = min(_grace_end, _edge) if (_edge is not None and _edge >= date_to) else date_to
        # LOCAL DATA GATE FIRST (2026-07-28, the fold0 burn): run the exact
        # same assert_data_verified every worker will run, HERE, before a
        # single trial is dispatched anywhere. An unreviewed hole used to be
        # discovered 240 dead trials later on the remote box with the error
        # buried in consumed result files. The auto-review inside the gate
        # (holiday gaps / inherited stamps) also runs now, so the stamp is
        # written up front and ships below with the quality sidecars.
        for sym in needed:
            try:
                tick_cache.assert_data_verified(sym, date_from, eff_to[sym])
            except Exception as e:  # noqa: BLE001
                print(f"[preflight] LOCAL data gate refuses {sym} "
                      f"{date_from:%Y-%m-%d}..{eff_to[sym]:%Y-%m-%d}: {e}\n"
                      f"[preflight] every trial (local AND remote) would fail this same "
                      f"gate - review/patch the window first. Falling back to local, where "
                      f"the circuit breaker will stop the campaign loudly.",
                      file=sys.stderr, flush=True)
                return False
        win_re = re.compile(r"^([A-Z0-9]+)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_[0-9a-f]+\.parquet$")
        _lsr = subprocess.run([*ssh, f"ls {cache_dir}/ 2>/dev/null"],
                              capture_output=True, text=True, timeout=90)
        names = listing_or_none(_lsr.returncode, _lsr.stdout)
        if names is None:
            # ОБРЫВ - НЕ ПУСТОТА (13.09 вечер): пустой список здесь читался как "на ферме нет
            # ни одного окна", и шестьдесят потоков резали и слали срезы по сети
            raise FarmUnreachable(f"ls {cache_dir} на ферме оборвался (rc={_lsr.returncode}: "
                                  f"{(_lsr.stderr or '').strip()[:120]}) - срез НЕ отгружаю, "
                                  f"preflight повторится")
        # ALWAYS re-ship the tick quality sidecars for the needed symbols
        # (2026-07-28): a verified stamp added locally (mark_verified /
        # auto-review) never reached a remote box that already had the
        # window - its gate kept refusing on stale metadata until someone
        # scp'd the json by hand. Tiny files; also the inheritance material
        # the remote auto-review needs for windows it materializes itself.
        try:
            lcache = os.path.join(repo, "tick_cache")
            q_re = re.compile(r"^([A-Z0-9]+)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_[0-9a-f]+\.parquet\.quality\.json$")
            q_ship = []
            for n in os.listdir(lcache):
                m = q_re.match(n)
                # 2026-08-04: the end-date filter used to demand
                # `end >= date_to`, so a window CLAMPED to the cache edge
                # (the very one the run then uses) never had its healed
                # quality.json shipped - the JPY block stayed blocked on
                # the remote's stale sidecars for hours. Ship any window
                # of a needed symbol that starts early enough.
                if (m and m.group(1) in needed
                        and datetime.fromisoformat(m.group(2)) <= date_from):
                    q_ship.append(os.path.join(lcache, n))
            # те же файлы из этого процесса уже уезжали - второй раз не везём (13.09 вечер)
            _qkey = ("quality", remote_host, tuple(sorted(needed)), str(date_from))
            if q_ship and memo_fresh(_qkey, _SHIP_MEMO, time.time()):
                q_ship = []
            if q_ship:
                r = subprocess.run(["scp", *_ssh_base_args(_DEFAULT_IDENTITY_FILE),
                                    "-q", *q_ship, f"{remote_host}:{cache_dir}/"],
                                   capture_output=True, timeout=120)
                # was fire-and-forget: a failed scp left the remote on stale
                # metadata and printed nothing at all
                if r.returncode != 0:
                    print(f"[preflight] quality-sidecar ship FAILED rc="
                          f"{r.returncode}: {r.stderr.decode(errors='replace')[:200]}",
                          file=sys.stderr, flush=True)
                else:
                    memo_mark(_qkey, _SHIP_MEMO, time.time())
        except Exception as e:  # noqa: BLE001 - metadata ship is best-effort
            print(f"[preflight] quality-sidecar ship skipped ({e!r})", file=sys.stderr, flush=True)
        # CONTENT-PARITY check on covering candidates (2026-07-28 audit): the
        # cache's deterministic names mean an in-place local redownload (the
        # ms migration, refetch_thin_months) REGENERATES the same filename
        # with different content - a remote copy shipped before that keeps
        # the OLD bytes under the NEW-looking name, and the remote covering
        # lookup then slices thin/s-era data from it forever (live today:
        # remote EURUSD_2023-01-01_2025-06-22 was a thin vintage of a file
        # that is dense locally). Where both sides carry a .sha256 sidecar,
        # a mismatch disqualifies the candidate AND deletes it remotely so
        # the worker-side covering lookup can't get poisoned either.
        lcache = os.path.join(repo, "tick_cache")
        name_set = set(names)
        covered = set()
        for n in names:
            m = win_re.match(n)
            if not (m and datetime.fromisoformat(m.group(2)) <= date_from
                    and m.group(1) in eff_to
                    and datetime.fromisoformat(m.group(3)) >= eff_to[m.group(1)]):
                continue
            if memo_fresh((remote_host, n), _COVER_MEMO, time.time()):
                covered.add(m.group(1))       # этот процесс проверял файл недавно (13.09 вечер)
                continue
            l_sha_path = os.path.join(lcache, n + ".sha256")
            if os.path.exists(l_sha_path) and (n + ".sha256") in name_set:
                try:
                    # the sidecar is "size:mtime_ns\n<sha256hex>" - the first
                    # line is a LOCAL freshness cache key (mtime differs
                    # across copies by construction); only the digest line
                    # is content identity. Comparing the whole text would
                    # false-positive on every legitimately identical copy.
                    def _digest(text: str) -> str:
                        lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
                        return lines[-1] if lines else ""
                    l_sha = _digest(open(l_sha_path, encoding="ascii").read())
                    r_sha = _digest(subprocess.run([*ssh, f"cat {cache_dir}/{n}.sha256"],
                                                   capture_output=True, text=True,
                                                   timeout=90).stdout)
                    if l_sha and r_sha and l_sha != r_sha:
                        print(f"[preflight] {n}: remote content differs from local "
                              f"(sha256 mismatch - stale vintage under a same name); "
                              f"deleting the remote copy", file=sys.stderr, flush=True)
                        subprocess.run([*ssh, f"rm -f {cache_dir}/{n} {cache_dir}/{n}.*"],
                                       capture_output=True, timeout=60)
                        continue
                except Exception:  # noqa: BLE001 - parity check is best-effort
                    pass
            # SIDECAR INTEGRITY (2026-07-31, GBPUSD circuit-breaker burn): a
            # matching-sha256 parquet still CacheMisses on every worker if its
            # mmap sidecars are torn - a 0-byte .times.npy / missing .ask+.bid
            # from an interrupted earlier ship. The parquet-only parity check
            # above would otherwise mark the symbol "covered" forever and never
            # repair it (a 0-byte sidecar also defeats _build_missing_sidecars,
            # which only fires on ABSENT, not empty). Require every sidecar that
            # exists LOCALLY to be present AND non-empty remotely; else REPAIR
            # (T-219, below) and only then fall through to a full re-ship.
            # DOWNGRADE-ONLY: an ambiguous or failed check forces a re-ship,
            # never skips one (same "whichever signal looks worse" safety rule
            # as the sha256 parity above).
            need_sfx = [s for s in (".times.npy", ".ask.npy", ".bid.npy")
                        if os.path.exists(os.path.join(lcache, n + s))]
            if need_sfx:
                try:
                    paths = " ".join(f"{cache_dir}/{n}{s}" for s in need_sfx)
                    _st = subprocess.run(
                        [*ssh, f"for f in {paths}; do stat -c%s $f 2>/dev/null || echo 0; done"],
                        capture_output=True, text=True, timeout=90)
                    if _st.returncode != 0:
                        raise FarmUnreachable(f"stat сайдкаров {n} оборвался (rc={_st.returncode})"
                                              f" - срез НЕ отгружаю, preflight повторится")
                    out = _st.stdout.split()
                    if len(out) < len(need_sfx) or any(int(x or 0) <= 0 for x in out):
                        # T-219: THE SIDECARS ARE DERIVED DATA - the parquet is
                        # not. Missing sidecars over an intact parquet used to
                        # mean a gigabyte back over the LAN every morning after
                        # the farm's disk janitor swept them; now they are
                        # rebuilt where they are needed. A re-ship still happens
                        # for an absent or differently sized parquet, and the
                        # reason is printed either way.
                        if not _repair_remote_sidecars(ssh, remote_repo_path, cache_dir,
                                                       n, need_sfx,
                                                       os.path.join(lcache, n)):
                            continue
                except FarmUnreachable:
                    raise
                except Exception:  # noqa: BLE001 - can't verify -> don't trust coverage
                    continue
            memo_mark((remote_host, n), _COVER_MEMO, time.time())
            covered.add(m.group(1))
        for sym in needed:
            if sym in covered:
                continue
            # AUTO-SHIP the exact slice (bounded MBs). materialize_window never
            # broker-fetches; if even the LOCAL cache can't cover this window
            # the campaign can't run remotely on it either -> local fallback.
            # СРЕЗ - ПО ОДНОМУ НА ПРОЦЕСС И ТОЛЬКО ПРИ ЗАПАСЕ ЛОКАЛЬНОЙ ПАМЯТИ (13.09 вечер):
            # шестьдесят потоков резали по срезу разом и положили машину оператора.
            with _MATERIALIZE_LOCK:
                _avail = _local_avail_mb()
                if not local_ram_allows_cut(_avail):
                    print(f"[preflight] {sym}: local RAM {_avail:.0f} MB is below the "
                          f"{LOCAL_RAM_FLOOR_MB} MB floor - NOT cutting a slice on the "
                          f"operator's machine; preflight will retry", file=sys.stderr, flush=True)
                    return False
                try:
                    local = tick_cache.materialize_window(sym, date_from, eff_to[sym])
                except Exception as e:  # noqa: BLE001
                    print(f"[preflight] {sym}: no local covering window to ship ({e}) "
                          f"- falling back to local", file=sys.stderr)
                    return False
                # NEVER ship an invalid parquet (2026-07-27: a torn slice - the
                # pre-atomic materialize race - went to FARMNODE as 10MB and burned
                # 177 trials on CacheMiss; exists() alone is not "complete").
                if not tick_cache._parquet_ok(local):
                    print(f"[preflight] {sym}: local slice {os.path.basename(local)} is "
                          f"INVALID (torn/corrupt) - not shipping, falling back to local",
                          file=sys.stderr, flush=True)
                    return False
                files = [local] + [local + ".quality.json"] * os.path.exists(local + ".quality.json")
                # ship the mmap sidecars too (WORKER_AUTONOMY quick-win #3,
                # 2026-07-28): a parquet without sidecars costs either a
                # first-touch stampede (the 46GB swap storm that killed sshd) or
                # fat full-frame workers that choke the memory admission - both
                # needed hand-built sidecars twice in one night. ~2.5GB extra
                # over the gigabit link is ~30-45s, paid once per window.
                files += [local + sfx for sfx in (".times.npy", ".bid.npy", ".ask.npy")
                          if os.path.exists(local + sfx)]
                # T-219: through a temporary name and an atomic rename, and only
                # after checking that a neighbour dispatcher is not already
                # carrying the same window (T-214 and T-213 scp'd into one path on
                # 05.09 - the stale-sidecar purge moved inside for the same
                # reason: it must not fire while someone else's bytes are landing).
                if not _ship_window_atomic(ssh, ["scp", *_ssh_base_args(_DEFAULT_IDENTITY_FILE), "-q"],
                                           remote_host, cache_dir, files):
                    return False
                print(f"[preflight] {sym}: slice auto-shipped to FARMNODE "
                      f"({os.path.getsize(local)/1e6:.0f}MB)", file=sys.stderr, flush=True)
        # RATES cache too (2026-07-27, layer 5 of the kopilka campaign burn):
        # ticks alone are not enough - the schedule/regime builder needs H1
        # bars (and the candle filter M1 when enabled), remote workers run
        # require_cache=True and died on "no cached H1 bars" for every trial
        # while the tick slice sat there perfectly healthy. Ship every LOCAL
        # rates file (tiny, <1MB each) whose date range covers the campaign
        # window and whose symbol is needed; the remote covering-window
        # lookup matches them by date. Idempotent: skip names already there.
        try:
            local_cache = os.path.join(repo, "tick_cache")
            have = set(names)
            rate_re = re.compile(r"^([A-Z0-9]+)_(M1|M5|M15|M30|H1|H4|D1)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_[0-9a-f]+_rates\.parquet$")
            # MATERIALIZE the H1 rates when NO local file covers the window
            # (2026-07-28, gold-trio burn: the local box fetches bars live
            # from the terminal per trial, so it never NEEDS a covering
            # rates file on disk - and then this ship step found nothing to
            # ship, and every remote trial died on "no cached H1 bars"
            # until the circuit breaker stopped the campaign). The schedule
            # builder's real request is [date_from - 400*TF, grace end] -
            # fetch it once here (this box HAS the terminal), cache, ship.
            try:
                _rates_from = date_from - timedelta(minutes=60 * 400)
                for sym in needed:
                    tick_cache.load_or_fetch_rates(sym, "H1", _rates_from, eff_to[sym])
            except Exception as e:  # noqa: BLE001 - best effort; worker gate still catches
                print(f"[preflight] H1 rates materialize skipped ({e!r})",
                      file=sys.stderr, flush=True)
            to_ship = []
            for n in os.listdir(local_cache):
                m = rate_re.match(n)
                if (m and m.group(1) in needed and n not in have
                        and datetime.fromisoformat(m.group(3)) <= date_from
                        and datetime.fromisoformat(m.group(4)) >= eff_to.get(m.group(1), date_to)):
                    to_ship.append(os.path.join(local_cache, n))
            if to_ship:
                if subprocess.run(["scp", *_ssh_base_args(_DEFAULT_IDENTITY_FILE), "-q", *to_ship,
                                   f"{remote_host}:{cache_dir}/"],
                                  capture_output=True, timeout=300).returncode == 0:
                    print(f"[preflight] rates cache shipped to FARMNODE: "
                          f"{', '.join(os.path.basename(p) for p in to_ship)}",
                          file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001 - rates shipping is best-effort
            print(f"[preflight] rates-cache ship skipped ({e!r})", file=sys.stderr, flush=True)
        return True
    except Exception as e:  # noqa: BLE001 - any failure => fall back to local
        # NEVER silent (2026-07-27): a bare False here left the operator
        # guessing which of six ssh/scp steps died - print the culprit.
        print(f"[preflight] failed with {type(e).__name__}: {e} - falling back to local",
              file=sys.stderr, flush=True)
        return False
    finally:
        if _sem_held:
            _PREFLIGHT_DATA_SEM.release()


def _clear_orphan_journal_lock(catalog_dir: str) -> None:
    """T-185 (01.09): a cancelled campaign leaves optuna_journal.log.lock
    behind, and the next campaign of the SAME catalog hangs FOREVER on
    optuna's 10 s acquire retry - 12 minutes were lost live before anyone
    looked. The holder check is the file class itself: optuna's
    JournalFileOpenLock keeps the lock file OPEN, so removing one that a
    LIVE process holds is refused by the OS file lock (Windows) - a dead
    holder's lock removes fine. A live holder means a SECOND campaign is
    writing this catalog, which is always a collision - refuse loudly
    instead of inheriting optuna's eternal retry."""
    lock_path = os.path.join(catalog_dir, "optuna_journal.log.lock")
    if not os.path.lexists(lock_path):
        return
    try:
        os.remove(lock_path)
        print("[storage] снят осиротевший лок журнала: " + lock_path,
              flush=True)
    except OSError as e:
        raise SystemExit(
            "[storage] лок журнала ДЕРЖИТ ЖИВОЙ процесс: %s (%r). Две "
            "кампании на одном каталоге - всегда коллизия; вечный ретрай "
            "optuna заменён отказом (T-185). Если держатель точно мёртв, "
            "снимите файл руками." % (lock_path, e))


def optimize(
    symbol: str,
    date_from: datetime,
    date_to: datetime,
    n_trials: int,
    catalog_dir: str,
    timeframe: str = "H1",
    use_probe: bool = False,
    deposit: float = 10000.0,
    leverage: int = 500,
    margin_safety_fraction: float = 0.5,
    grace_period_days: int = 21,
    scratch_dir: str | None = None,
    max_workers: int | None = None,
    seed: int = 42,
    direction: str = "both",
    remote_host: str | None = None,
    remote_repo_path: str | None = None,
    remote_python: str = "python3",
    remote_cache_dir: str | None = None,
    remote_max_workers: int = 0,
    remote_mem_per_worker_mb: float | None = None,
    check_stop_out: bool = False,
    account_leverage: int = 500,
    stop_out_level_percent: float = 50.0,
    enable_costs: bool = False,
    truncate_at_stop_out: bool = False,
    use_ledger_sweep: bool = False,
    enable_swap: bool = False,
    enable_commission: bool = False,
    delay_min_ms: int = 50,
    delay_max_ms: int = 200,
    active_fields: tuple[str, ...] = DEFAULT_ACTIVE_FIELDS,
    baseline: SupervisorConfig | None = None,
    field_bounds: dict | None = None,
    field_overrides: dict | None = None,
    skip_margin_check: bool = False,
    skip_validate: bool = False,
    use_adx_gate: bool = True,
    force_max_spread: bool = False,
    spread_pad_pips: float = 0.0,
    max_spread_pips: float | None = None,
    skip_dedup: bool = False,
    sampler_name: str = "tpe",
    personal: bool = False,
    objectives: tuple = (),
    objective_name: str = DEFAULT_SINGLE_OBJECTIVE,
    passport_profile: str = "lab-4y",
    auto_slow_verify: int = 0,
    stall_timeout_min: float = _STALL_TIMEOUT_MIN_DEFAULT,
) -> tuple[optuna.Study, RunCatalog]:
    """direction: "both" (default), "buy", or "sell" - task #36's single-
    direction-vs-bidirectional comparison. Recorded in the catalog's own
    direction column as "BS"/"B"/"S" so all three studies can share one
    catalog directory and still be filtered/compared via catalog.query().

    remote_host (e.g. "worker@192.0.2.40"), if given, splits each wave between
    the LOCAL AdaptiveScheduler and a second one dispatching over SSH to a
    compute-only Linux worker (see python_bridge/remote/) - both run in
    parallel background threads so neither waits idle for the other. The
    remote box must already have python_bridge/ deployed and its tick_cache/
    synced (sync_cache.py) - a remote trial only ever reads local cache
    files there, never MT5, so its window must already be cached.

    check_stop_out/account_leverage/stop_out_level_percent/enable_costs/
    truncate_at_stop_out/use_ledger_sweep: forwarded to every trial (local
    via supervisor_worker.py, remote via remote_worker.py) - see those
    modules' docstrings. Added 2026-07-06 after finding the prior top-5
    configs from this campaign were invalid: they profited nicely in the
    Python engine's own UNCONSTRAINED metrics while a real MT5 Tester pass
    on the same config catastrophically lost money to a real broker
    stop-out the Python side never modeled. check_stop_out=True alone only
    detects a breach for reporting; truncate_at_stop_out=True is what
    actually makes the objective/recovery_factor optuna optimizes against
    reflect the post-stop-out reality instead of an alternate universe
    where the account was never destroyed.

    skip_margin_check (ROADMAP.md V4, 2026-07-11): before this flag, the
    margin/balance-sufficiency pre-flight (margin_check.check_both_sides)
    had NO on/off switch in this campaign path at all - confirmed gap,
    matches supervisor.py's own skip_margin_check on the live-trading
    side. True bypasses the prune entirely (every trial proceeds
    regardless of worst-case margin/floating-loss) - a power-user escape
    hatch, not a default; a loud warning is printed once when set.

    use_adx_gate (ROADMAP.md V5, 2026-07-11): a REAL campaign-wide on/off
    switch for the ADX trend kill-switch (config.SupervisorConfig.
    use_adx_gate) - before this, "off" could only mean tuning
    adx_trend_threshold somewhere the gate never actually fires, not a
    genuine toggle. False is force-applied to every sampled trial's
    config regardless of active_fields/baseline (not something a single
    trial samples per-config - a campaign-level choice, like V2's piggy
    toggle).

    skip_dedup (ROADMAP.md M4, 2026-07-12): before dispatching a real
    trial, checks catalog/freshness.find_reusable_result() for an
    existing, FRESH (not stale - catalog/freshness.DEFAULT_STALE_AFTER_DAYS)
    python result at the SAME param_hash and the SAME period - if found,
    tells optuna that objective immediately and records a
    "reused_from_run_id"-tagged test_run instead of spending a real
    trial's compute. Stopped-out/net-negative matches are reused exactly
    like winners - they're valuable negative-space data, not noise to
    discard. True disables this (every trial always actually runs) - a
    power-user escape hatch for when a fresh recompute is wanted on
    purpose (e.g. after a code change that SHOULD change the numbers but
    doesn't bump param_hash - see catalog/hashing.py's own caveats).

    sampler_name (I1 meta-optimization design, 2026-07-12): one of
    make_sampler()'s _SAMPLER_FACTORIES keys ("tpe" default, "nsga2",
    "cmaes", "qmc") - infrastructure for a future sampler-choice comparison,
    NOT itself evidence any of these beats TPE here (see
    OPTIMIZER_SCALING_DESIGN.md). On a RESUMED campaign (journal already
    has trials), pass the SAME sampler_name every relaunch - optuna does
    not persist the sampler object itself in the journal, only the trial
    history, so a changed sampler_name mid-campaign silently switches
    strategy on resume rather than erroring.

    personal (2026-07-12, "личный прогон/оптимизация" - GUI ad-hoc
    testing, confirmed with the user this covers both a single manual
    trial AND a multi-trial personal search, not just n_trials=1): every
    trial is still fully recorded (create_run/add_test_result unchanged),
    just created with visibility="personal" instead of "catalog" - held
    out of the default катротека listing. A trial whose result turns out
    red-ocean (_is_red_ocean, same threshold as catalog_stats()'s
    red_ocean_approx) is immediately promoted back to "catalog" - blown-
    deposit results are valuable negative-space data (ROADMAP.md M4), not
    something to hide. Non-red-ocean personal results stay "personal"
    until the user completes+sends them (scripts/complete_card.py, the
    Информер "сделать проходы завершенными" button). False (default):
    zero behavior change, every trial is "catalog" immediately, exactly
    as before this flag existed."""
    # AccountGuards fields are validated and (in the SLOW real-MT5 optimizer)
    # actually enforced, but THIS fast worker's engine construction
    # (supervisor_worker.py/remote_worker.py) never calls run_interleaved -
    # the only path that computes the COMBINED cross-side floating P&L
    # AccountGuards needs - so a guard trip in real MT5 would never be
    # reproduced here. Sampling a guard_* field today would silently
    # optimize against a python objective that can never disagree with a
    # guard (it doesn't see one), while the real MT5 pass a config later
    # gets verified against DOES enforce it - a divergence that would look
    # like a core-fidelity bug, not this documented, structural gap. Raise
    # loudly rather than silently accept until the fast worker's own
    # enforcement lands (STATE.md, 2026-07-11 identity audit follow-up).
    guard_fields_requested = sorted(f for f in active_fields if f.startswith("guard_"))
    if guard_fields_requested:
        raise ValueError(
            f"active_fields includes AccountGuards field(s) {guard_fields_requested} - "
            f"the fast Python engine cannot enforce guards (needs run_interleaved, not "
            f"wired into supervisor_worker.py/remote_worker.py - see their own "
            f"docstrings). A trial here would silently diverge from a real MT5 "
            f"verification pass on the same config. Use optimize_supervisor_config.py "
            f"(real MT5) to search over guard fields instead."
        )

    # НЕКУДА СЧИТАТЬ - ЭТО ОШИБКА ЗАПУСКА, А НЕ ПОВОД ЖДАТЬ (T-244).
    # max_workers=0 значит «локально не считать»; без фермы такой прогон не
    # медленный, а невозможный, и молчаливое ожидание выглядело бы как живая
    # кампания. Отказ громкий и до единой строки журнала optuna.
    if max_workers is not None and int(max_workers) == 0 \
            and not (remote_host and int(remote_max_workers or 0) > 0):
        raise SystemExit(
            "[continuous] ОТКАЗ: --max-workers 0 означает «локально не "
            "считать», а фермы у этой кампании нет (--remote-host не задан "
            "или --remote-max-workers <= 0). Считать испытания негде: это "
            "ошибка запуска, а не ожидание. Либо задайте ферму, либо уберите "
            "--max-workers 0 (T-244).")

    catalog_direction = {"both": "BS", "buy": "B", "sell": "S"}[direction]
    scratch_dir = scratch_dir or tempfile.mkdtemp(prefix="setka_optuna_")
    os.makedirs(scratch_dir, exist_ok=True)

    if skip_margin_check:
        print("[continuous] WARNING: margin pre-flight SKIPPED by --skip-margin-check - "
              "no trial in this campaign is sized against the deposit/leverage", file=sys.stderr)

    # instrument identity: broker label for the catalog docs + the real
    # contract/pip for the pre-flight margin prune (with the 100k/0.0001
    # EURUSD defaults, XAUUSD margins came out 1000x too big and every
    # trial got pruned - burn-in blocker found 2026-07-09)
    spec = symbol_spec.load(symbol)
    broker = spec.broker_label()

    mt5_feed.connect()
    try:
        representative_price = mt5_feed.representative_price(symbol, date_from, date_to)
    finally:
        mt5_feed.shutdown()

    # Crash/power-loss resume (task #25): the study lives in an append-only
    # journal file inside the catalog. Relaunching the SAME command continues
    # where the campaign died - finished trials count against the budget,
    # trials that were in flight at the crash stay RUNNING forever (zombies)
    # and are simply re-asked.
    os.makedirs(catalog_dir, exist_ok=True)
    from optuna.storages.journal import JournalFileBackend
    # T-184 (01.09): БУФЕРНЫЙ бэкенд вместо голого. Прямой писал каждый
    # из ~28 параметров испытания отдельной записью с блокировкой файла на
    # Windows - 0.9-1.5 с на suggest_config против 0.02 с в памяти, и
    # контроллер выдавал ~29 испытаний в минуту на обе стороны. Флот фермы
    # равен темпу x время задания, поэтому 120-ядерная машина месяц несла
    # 3-6 воркеров при разрешённых 48. Измерено на копии живого журнала:
    # 0.60 с/испытание против 1.68 (2.8x). Resume цел: завершение испытания
    # сбрасывает его записи одной пачкой в исходном порядке, а падение
    # контроллера теряет только параметры НЕзавершённого испытания - ровно
    # то, что resume отбрасывает и так. См. python_bridge/journal_batch.py.
    from python_bridge.journal_batch import BatchedJournalBackend
    _clear_orphan_journal_lock(catalog_dir)
    storage = optuna.storages.JournalStorage(
        BatchedJournalBackend(
            JournalFileBackend(os.path.join(catalog_dir, "optuna_journal.log"))))
    # PER-SYMBOL SEED DECORRELATION (2026-07-31): a FIXED seed across campaigns
    # makes every study's DETERMINISTIC startup trials identical whenever the
    # search space matches - TPE's n_startup_trials random draws and NSGA-II's
    # initial population are seed-only before any observation exists. Result:
    # one strong startup config was evaluated in EVERY pair's campaign and, on
    # the pairs where later trials didn't beat it, became that pair's champion -
    # the SAME config (param_hash 36bd992e) topped net_liq on USDCAD, EURCAD
    # AND AUDUSD, faking basket diversity (a basket of "different pairs" was
    # secretly the same strategy thrice). Fold the symbol into the seed so each
    # pair explores an INDEPENDENT startup path, still fully reproducible (same
    # symbol+seed -> same run). crc32 is a stable, process-independent hash
    # (Python's built-in hash() is salted per-process and would break resume).
    effective_seed = seed ^ (zlib.crc32(symbol.encode("utf-8")) & 0x7FFFFFFF)
    # T-072: ЧЕМ ИМЕННО судят это испытание - выбирается здесь и печатается.
    # Кампания, не сказавшая, что она оптимизировала, через месяц неотличима от
    # любой другой: каталог хранит метрики, а не критерий отбора.
    if objective_name not in _SINGLE_OBJECTIVES:
        raise ValueError(
            f"неизвестная целевая функция {objective_name!r}; известны: "
            + ", ".join(sorted(_SINGLE_OBJECTIVES)))
    single_objective = _SINGLE_OBJECTIVES[objective_name]
    if objectives:
        # multi-objective (Pareto, #27): one direction per selected objective +
        # NSGA-II. study.best_value does NOT exist here - the result is a Pareto
        # FRONT (study.best_trials). Parameter search is unchanged (same
        # suggest_config over the same active_fields/bounds).
        study = optuna.create_study(
            study_name="campaign", storage=storage, load_if_exists=True,
            directions=[_MO_OBJECTIVES[o][0] for o in objectives],
            sampler=optuna.samplers.NSGAIISampler(seed=effective_seed))
    else:
        study = optuna.create_study(
            study_name="campaign", storage=storage, load_if_exists=True,
            direction="maximize", sampler=make_sampler(sampler_name, effective_seed))
    # ПРОВЕНАНС КРИТЕРИЯ ОТБОРА. Пишется в журнал optuna и печатается: иначе
    # через месяц по каталогу не отличить кампанию, максимизировавшую recF, от
    # кампании, максимизировавшей доход на доллар пола, - метрики в карточках
    # одни и те же, разный только критерий, по которому выбирали.
    study.set_user_attr("objective",
                        list(objectives) if objectives else objective_name)
    print(f"[objective] кампания судит по: "
          + (", ".join(objectives) + " (фронт Парето)" if objectives
             else objective_name), file=sys.stderr, flush=True)
    # T-215 п.3: паспорту нужно то, чего в метриках испытания нет - окно,
    # символ и депозит кампании. Ставим их ОДИН раз и тут же печатаем, какие
    # ворота реально стоят, а какие отложены судье четырёх лет: кампания,
    # назвавшаяся паспортной и не сказавшая, что окно короче 1000 дней, - это
    # ровно тот номинальный чемпион, ради которого задача и заведена.
    if objective_name == "passport" or "passport" in (objectives or ()):
        from python_bridge import passport_objective as _po
        # T-233 п.2: ПРОФИЛЬ судьи. Умолчание lab-4y - паспорт четырёх лет, тот
        # же, что был; профиль fold судит IS-окно фолда (окно по его длине при
        # поле 360 дн, монстр ВНУТРИ окна). Под lab-4y кампания фолда в 548 дней
        # печатала бы «ОТЛОЖЕНО СУДЬЕ 4 ЛЕТ: window_days, has_monster» - то есть
        # паспортной называлась бы, а паспорта не судила.
        _po.configure(symbol, date_from, date_to, deposit=deposit,
                      check_stop_out=check_stop_out, skip_validate=skip_validate,
                      enable_swap=enable_swap or enable_costs,
                      enable_commission=enable_commission or enable_costs,
                      profile=passport_profile)
        print(_po.gates_line(), file=sys.stderr, flush=True)
    # T-148: name the band epoch in the header - catalogs from different
    # epochs are NOT comparable, and the log is where that must be visible.
    try:
        from .config import current_band_epoch
        _ep = current_band_epoch()
        print(f"[bands] эпоха полос: {_ep['epoch']} ({_ep['date']}, "
              f"{_ep['task']})", file=sys.stderr, flush=True)
    except Exception as _exc:                               # noqa: BLE001
        print(f"[bands] эпоха полос не прочиталась ({_exc!r})",
              file=sys.stderr, flush=True)
    n_resumed = len([t for t in study.trials if t.state.is_finished()])
    # FAILED trials do not spend the budget (2026-07-28, the fold0 burn):
    # 240 infrastructure FAILs ate the whole 250-trial budget, so the
    # resumed campaign "finished" in seconds with zero completed trials
    # and the ticket went green. A FAIL is an error, not a search result.
    n_failed_prior = len([t for t in study.trials
                          if t.state == optuna.trial.TrialState.FAIL])
    if n_resumed:
        print(f"[resume] {n_resumed} finished trials found in the journal "
              f"({n_failed_prior} FAILED - not counted against the budget) - "
              f"continuing the campaign from there", file=sys.stderr)
    n_resumed -= n_failed_prior
    catalog = RunCatalog(catalog_dir)
    # отпечаток кода/окружения кампании - в каждый run-документ (разбор
    # полётов: какой код дал эту цифру); remote-воркеры получают тот же
    # код rsync'ом на старте кампании, так что отпечаток драйвера
    # идентифицирует и их
    fingerprint = provenance.engine_fingerprint(engine="supervisor-campaign-fast")
    # Config-geometry-aware memory calibration (2026-07-17,
    # docs/RESOURCE_SCHEDULING_PLAN.md): bootstraps from this project's
    # OWN accumulated `[mem-calibration]` log history (this campaign's
    # own past runs, and every other symbol's - see mem_calibration.py's
    # module docstring, validated to cut over-reservation from ~1.9x to
    # ~1.28x of real usage on 8684 historical runs). One-time cost at
    # campaign start (a few seconds to ~2min depending on how much
    # history exists); never fatal - an empty/failed load just means
    # every job falls back to the plain formula exactly as before
    # 2026-07-17, so this can never make a campaign LESS able to start
    # than it already was.
    try:
        calibration = load_mem_calibration("**/*.log", "run_catalog/*/*.json")
        print(f"[mem-calibration] bootstrapped {len(calibration.records)} historical records", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - calibration is a pure optimization, never block a campaign on it
        print(f"[mem-calibration] bootstrap failed, falling back to the plain formula: {e!r}", file=sys.stderr)
        calibration = None
    period = (date_from.strftime("%Y-%m-%d"), date_to.strftime("%Y-%m-%d"))
    # T-043: the local pool gets the SAME per-trial ceiling the farm has had
    # all along. Without it one pathological config ran unbounded here while
    # the stall watchdog eventually killed the whole campaign - a slow trial
    # could take the pool down with it, which is the defect. Now it fails
    # itself: optuna is told, and the other 15 workers never notice.
    _trial_cap = trial_timeout_sec(period, deposit)
    print(f"[continuous] потолок одного испытания: {_trial_cap} с "
          f"({_trial_cap / 3600:.1f} ч; окно {period[0]}..{period[1]}, "
          f"депозит ${deposit:,.0f})", file=sys.stderr)
    # ПРЕДУПРЕЖДЕНИЕ О ДЛИТЕЛЬНОСТИ (решение оператора 15.08.2026, при
    # утверждении потолка T-043: «12.5 ч приемлемо, но желательно выводить
    # предупреждение, что прогоны займут столько-то времени»).
    #
    # Печатается ВЕРХНЯЯ ГРАНИЦА и названа верхней границей. Выдавать её за
    # прогноз нельзя: реальный темп на порядки быстрее потолка (лабораторное
    # окно идёт ~1130 испытаний в час), потолок ловит ЗАВИСШИХ, а не описывает
    # обычное испытание. Честный прогноз печатается ниже по ходу прогона, из
    # НАБЛЮДАЕМОГО темпа, а не отсюда.
    if _trial_cap > 3600:
        _width = campaign_pool_width(max_workers, remote_max_workers, remote_host)
        print(f"[continuous] ВНИМАНИЕ: одно испытание вправе законно идти до "
              f"{_trial_cap / 3600:.1f} ч на этом окне и депозите. Это ПОТОЛОК, "
              f"а не ожидание: он ловит зависших, обычное испытание много "
              f"быстрее. Верхняя граница всей кампании при ширине {_width}: "
              f"{n_trials * _trial_cap / 3600 / _width:.0f} ч. Настоящую оценку "
              f"по наблюдаемому темпу прогон печатает сам, начиная с 25-го "
              f"испытания.", file=sys.stderr, flush=True)
    # ШИРИНА ПУЛА - ВСЛУХ (T-244). Мини-прогон судят по числу, которого не
    # может быть при старом коде: «локальных воркеров 0» печатается ровно
    # тогда, когда тикет попросил считать только на ферме, и рядом с ним
    # локальных supervisor_worker в списке процессов быть не должно.
    _local_w = local_pool_width(max_workers)
    print(f"[continuous] ширина пула: локальных воркеров {_local_w}, "
          f"фермских {remote_max_workers if remote_host else 0}"
          + (" - ТОЛЬКО ФЕРМА (T-244)" if _local_w == 0 else ""),
          file=sys.stderr, flush=True)
    scheduler = AdaptiveScheduler(
        max_workers=max_workers,
        mem_base_mb=SUPERVISOR_WORKER_MEM_BASE_MB,
        mem_per_million_ticks_mb=SUPERVISOR_WORKER_MEM_PER_MILLION_TICKS_MB,
        calibration=calibration,
        job_timeout_sec=_trial_cap,
    )

    # ------------------------------------------------------------------
    # CONTINUOUS dispatch (task #15, 2026-07-09) - replaces the wave loop.
    # One shared trial budget: whoever has a free slot (a local worker via
    # AdaptiveScheduler's job_source, or the remote feeder keeping the
    # FARMNODE's own 28-slot pool topped up) asks the sampler for the next
    # trial the moment it can take one. No wave joins - the old dispatcher
    # idled the whole tail of every batch behind its slowest member, and
    # the local/remote split was static instead of self-balancing.
    # The remote side runs через ONE persistent ssh session
    # (batch_runner --watch): per-slot ssh logins are forbidden - 28
    # simultaneous logins wedged sshd/PAM on 2026-07-09 (authenticated
    # sessions sat 11+ min without ever exec'ing).
    # ------------------------------------------------------------------
    told = n_resumed
    asked = n_resumed
    campaign_started = time.time()   # опора для оценки остатка по темпу
    # MASS-FAIL CIRCUIT BREAKER (2026-07-28, the fold0 burn): when trials
    # die back-to-back (a data-gate refusal, a stale remote core, a broken
    # flag) the campaign used to grind the whole budget into FAIL cards in
    # minutes and exit 0. Now: track failures by signature; a long enough
    # unbroken streak aborts the campaign (=_ask_next stops issuing trials),
    # main() exits nonzero, and the top signatures are printed either way.
    _FAIL_STREAK_ABORT = 30
    fail_stats = {"streak": 0, "total": 0, "abort_reason": None}
    fail_signatures: dict[str, int] = {}
    # ONE abort signal every dispatch loop can see (2026-08-11, the ENOSPC
    # wedge - see the ABORT / LIVENESS INFRASTRUCTURE block at the top of this
    # file). Set by the circuit breaker and by the stall watchdog; read by
    # _ask_next(), the remote feeder, the remote poller and the local
    # scheduler. Never set on a healthy campaign, so every loop below behaves
    # bit-for-bit as before unless something has already gone wrong.
    campaign_abort = threading.Event()
    watchdog = _StallWatchdog(
        stall_sec=max(0.0, float(stall_timeout_min)) * 60.0,
        on_stall=lambda reason: _abort_campaign(reason),
        hard_exit=os._exit,
    )

    def _abort_campaign(reason: str) -> None:
        """Stop issuing trials, release every dispatch loop, and make sure
        main() exits nonzero. Idempotent: the first reason wins, so a
        watchdog that fires while the breaker is already tearing down does
        not overwrite the breaker's much more informative message."""
        if not fail_stats["abort_reason"]:
            fail_stats["abort_reason"] = reason
        campaign_abort.set()
    reused_count = 0  # user request 2026-07-15: report how many trials this
                       # campaign skipped recomputing because find_reusable_
                       # result() already had a fresh, period-matching catalog
                       # hit - see the summary print at the end of this function
    state_lock = threading.Lock()  # guards ask/tell, catalog writes, counters
    trial_by_run_id: dict[str, optuna.Trial] = {}
    cfg_path_by_run_id: dict[str, str] = {}
    input_fp_by_run_id: dict[str, str] = {}   # T-504: recorded on the card, the reuse key
    # geometry side-table for AdaptiveScheduler's calibration lookup
    # (2026-07-17, mem_calibration.py) - _ask_next()'s own return type
    # stays the plain (run_id, cfg_path) 2-tuple the remote feeder already
    # unpacks (it dispatches via ssh, never touches Job/AdaptiveScheduler
    # at all), so geometry rides along in this side-table instead, same
    # idiom as trial_by_run_id/cfg_path_by_run_id above. Only the LOCAL
    # pool (_local_source(), below) ever reads this.
    cfg_geometry_by_run_id: dict[str, dict] = {}
    recorded: set[str] = set()  # dedupe: a taken-over trial's LATE remote result must not double-tell

    common_flags = [
        "--reference-deposit", str(deposit),
        "--grace-period-days", str(grace_period_days),
        "--direction", direction,
    ]
    if check_stop_out:
        common_flags += ["--check-stop-out", "--account-leverage", str(account_leverage),
                         "--stop-out-level-percent", str(stop_out_level_percent)]
        if truncate_at_stop_out:
            common_flags.append("--truncate-at-stop-out")
        if use_ledger_sweep:
            common_flags.append("--use-ledger-sweep")
    if enable_costs:
        common_flags.append("--enable-costs")
    if enable_swap:
        common_flags.append("--enable-swap")
    if enable_commission:
        common_flags.append("--enable-commission")
    common_flags += ["--delay-min-ms", str(delay_min_ms), "--delay-max-ms", str(delay_max_ms)]

    def _ask_next() -> tuple[str, str] | None:
        """study.ask -> validate/margin-prune (pruned trials are told and
        counted inline) -> (run_id, cfg_path), or None when the budget is
        spent. Serialized under state_lock - the TPE sampler and the
        catalog are not thread-safe."""
        nonlocal asked, told, reused_count
        with state_lock:
            while asked < n_trials and not fail_stats["abort_reason"]:
                trial = study.ask()
                asked += 1
                cfg = suggest_config(trial, symbol, timeframe, use_probe,
                                     active_fields=active_fields, baseline=baseline,
                                     field_bounds=field_bounds, field_overrides=field_overrides)
                cfg.use_adx_gate = use_adx_gate  # campaign-wide choice (ROADMAP.md V5), not per-trial sampled
                cfg.force_max_spread = force_max_spread  # campaign-wide "всегда max spread" stress, not per-trial sampled
                cfg.spread_pad_pips = spread_pad_pips  # campaign-wide synthetic +N pips spread pad
                if max_spread_pips is not None:
                    # mode-A ceiling (2026-07-28): the default max_spread=50
                    # pips means "gate off"; a meaningful force_max_spread
                    # needs the SET-level ceiling (EURUSD real spread: median
                    # 1 pt, p90 4 pt - the set convention "MaxSpread 4" is
                    # 4 POINTS = 0.4 pips)
                    cfg.max_spread = max_spread_pips
                cfg_dict = _config_dict(cfg)
                # T-504: the reuse key is the WHOLE input, not param_hash -
                # symbol, direction, exec fields (in cfg_dict), window, the
                # worker argv (deposit, costs, stop-out, leverage, delay,
                # ledger_sweep), probe, broker and core.
                input_fp = config_fingerprint(
                    {**cfg_dict, "symbol": symbol, "direction": catalog_direction},
                    period, worker_flags=common_flags, deposit=deposit,
                    ledger_sweep=use_ledger_sweep,
                    recipe={"use_probe": use_probe, "broker": broker},
                    engine_fp=(fingerprint or {}).get("core_sha256"))
                run_id = catalog.create_run(symbol, catalog_direction, cfg_dict, use_probe,
                                            broker=broker, provenance=fingerprint,
                                            visibility="personal" if personal else "catalog")
                trial.set_user_attr("run_id", run_id)  # link optuna trial -> card (Pareto marking + monitor)

                problems = [] if skip_validate else cfg.validate()
                if not problems and not skip_margin_check:
                    # 2026-07-11: buy and sell can now have independently
                    # tuned geometry - a config is only safe to trial if
                    # BOTH sides pass (pre-expansion, one shared geometry
                    # covered both by construction).
                    margin_results = check_both_sides(
                        cfg, deposit=deposit, leverage=leverage, price=representative_price,
                        pip_size=spec.pip_size, contract_size=spec.usd_per_unit_per_lot,
                        safety_fraction=margin_safety_fraction,
                    )
                    for side, margin_result in margin_results.items():
                        if not margin_result.safe:
                            problems.append(
                                f"{side}: worst-case margin ${margin_result.worst_case_margin_usd:.2f} "
                                f"({margin_result.margin_fraction_of_deposit:.1%}) or floating loss "
                                f"${margin_result.worst_case_floating_loss_usd:.2f} "
                                f"({margin_result.floating_loss_fraction_of_deposit:.1%}) exceeds "
                                f"{margin_safety_fraction:.0%} safety fraction"
                            )

                if problems:
                    study.tell(trial, state=optuna.trial.TrialState.PRUNED)
                    catalog.add_test_result(run_id, engine="python", period=period,
                                             metrics={"pruned_reason": "; ".join(problems)},
                                             deposit=deposit, ledger_sweep=use_ledger_sweep)
                    told += 1
                    watchdog.note_progress()
                    continue

                if not skip_dedup:
                    # ROADMAP.md M4 - a fresh, period-matching result for this
                    # EXACT config already exists somewhere in the catalog;
                    # tell optuna its objective and skip the real compute.
                    reused = find_reusable_result(catalog, cfg_dict, period,
                                                  fingerprint=input_fp)
                    # T-072: карточка, по которой ТЕКУЩИЙ критерий не
                    # считается, переиспользуемой не является - идём считать.
                    # T-504: по КАЖДОЙ оси, и в многоцелевом режиме тоже.
                    if reused is not None and \
                            not _reuse_ok(reused, objective_name, objectives):
                        reused = None
                    if reused is not None:
                        reused_count += 1
                        study.tell(trial, _objective_tuple(reused, objectives)
                                   if objectives else single_objective(reused))
                        # strip the source entry's own tested_at/engine/period/
                        # source_run_id before re-spreading as THIS entry's
                        # metrics - add_test_result() already sets tested_at/
                        # engine/period fresh (this write happens NOW, even
                        # though the underlying numbers are reused), and
                        # source_run_id becomes its own explicit tag instead
                        # of an accidental passthrough key.
                        reused_metrics = {k: v for k, v in reused.items()
                                          if k not in ("tested_at", "engine", "period", "source_run_id")}
                        catalog.add_test_result(
                            run_id, engine="python", period=period,
                            metrics={**reused_metrics, "reused_from_run_id": reused["source_run_id"]},
                            deposit=deposit, ledger_sweep=use_ledger_sweep,
                        )
                        told += 1
                        watchdog.note_progress()
                        continue

                cfg_path = os.path.join(scratch_dir, f"{run_id}.json")
                with open(cfg_path, "w") as f:
                    json.dump({**cfg_dict, "use_probe": use_probe}, f)
                trial_by_run_id[run_id] = trial
                cfg_path_by_run_id[run_id] = cfg_path
                input_fp_by_run_id[run_id] = input_fp
                cfg_geometry_by_run_id[run_id] = {
                    "grid_step_pips": (cfg.grid_step_base_pips_buy + cfg.grid_step_base_pips_sell) / 2,
                    "take_proffit_pips": (cfg.take_proffit_base_pips_buy + cfg.take_proffit_base_pips_sell) / 2,
                    "mult_stop": (cfg.mult_stop_base_buy + cfg.mult_stop_base_sell) / 2,
                    "multi_lots_factor": (cfg.multi_lots_factor_base_buy + cfg.multi_lots_factor_base_sell) / 2,
                }
                return run_id, cfg_path
            return None

    def _record_result(run_id: str, returncode: int, stdout_text: str, stderr_text: str,
                       where: str, estimated_memory_mb: float | None = None) -> None:
        nonlocal told
        trial = trial_by_run_id.get(run_id)
        if trial is None:
            # чужой/неизвестный run_id: до изоляции namespace'ов поллер
            # хватал результаты ПАРАЛЛЕЛЬНОЙ кампании из общего воркспейса
            # FARMNODE и умирал на KeyError, молча оставляя кампанию без фермы
            # (прожиг 2026-07-09, KeyError '1bea0c0a'/'1c6d49ae'). Никогда
            # не роняем поток результата - предупреждаем и пропускаем.
            print(f"[continuous] WARNING: {where} result for unknown run_id "
                  f"{run_id} - ignored", file=sys.stderr)
            return
        with state_lock:
            if run_id in recorded:
                # late duplicate (e.g. the remote pool delivered a result
                # for a trial the master already took over and re-ran)
                return
            recorded.add(run_id)

            def _fail_trial(err_text: str) -> None:
                """Единственный путь отказа испытания - и воркерского, и
                T-073'шного. Вынесен в замыкатель, потому что автомат обрыва
                живёт здесь: отказ, обошедший его, кампанию не остановит, а
                дублировать счётчик значило бы завести второй, который разъедется
                с первым."""
                nonlocal told
                study.tell(trial, state=optuna.trial.TrialState.FAIL)
                catalog.add_test_result(run_id, engine="python", period=period,
                                         metrics={"error": (err_text or "")[-2000:]},
                                         deposit=deposit, ledger_sweep=use_ledger_sweep)
                told += 1
                watchdog.note_progress()  # a FAILED trial is still liveness
                # circuit breaker + signature ledger (2026-07-28)
                sig_lines = [ln.strip() for ln in (err_text or "").strip().splitlines() if ln.strip()]
                sig = (sig_lines[-1] if sig_lines else "(empty stderr)")[:160]
                fail_signatures[sig] = fail_signatures.get(sig, 0) + 1
                fail_stats["total"] += 1
                fail_stats["streak"] += 1
                if fail_stats["streak"] == 5:
                    print(f"[continuous] WARNING: 5 trials failed in a row ({where}); "
                          f"latest error: {sig}", file=sys.stderr, flush=True)
                if (fail_stats["streak"] >= _FAIL_STREAK_ABORT
                        and not fail_stats["abort_reason"]):
                    _abort_campaign(
                        f"{fail_stats['streak']} consecutive trial failures; "
                        f"dominant error: {max(fail_signatures, key=fail_signatures.get)}")
                    # ...AND every dispatch loop is released (2026-08-11): until
                    # this call the breaker only stopped _ask_next(), which the
                    # parked remote feeder never reaches - the campaign then
                    # hung in t.join() forever instead of failing.
                    print(f"[continuous] !! CIRCUIT BREAKER: {fail_stats['abort_reason']} - "
                          f"no further trials will be issued, campaign is shutting down",
                          file=sys.stderr, flush=True)

            if returncode != 0:
                _fail_trial(stderr_text)
                return
            fail_stats["streak"] = 0

            payload = json.loads(stdout_text.strip().splitlines()[-1])
            metrics = payload["metrics"]
            # T-215 (05.09): the judge reads the deposit and the cost flags from
            # the card; a campaign card without them is refused "депозит НЕ ЗАДАН".
            metrics["worker_flags"] = list(common_flags)
            if input_fp_by_run_id.get(run_id):
                metrics[FP_KEY] = input_fp_by_run_id[run_id]
            if payload.get("stop_out") is not None:
                metrics["stop_out"] = payload["stop_out"]
            if payload.get("cycles") is not None:
                metrics["cycles"] = payload["cycles"]
            if payload.get("hourly_curves"):
                metrics["hourly_curves"] = payload["hourly_curves"]
            # T-073: урезанный payload - ОТКАЗ ИСПЫТАНИЯ, а не отказ записи.
            # Спрашиваем ДО study.tell, потому что после него поздно: испытание
            # уже засчитано с оценкой, а исключение из add_test_result полетело
            # бы мимо автомата обрыва - тот считает только returncode != 0 и о
            # неудачной ЗАПИСИ не знает вовсе. Уводим в ту же ветку отказа,
            # которую автомат видит, чтобы регрессия фермы посреди двадцати-
            # часовой кампании остановила её в первые минуты, а не записала
            # тысячу карточек, по которым не считается критерий приёмки.
            if curves_truncated("python", metrics):
                _fail_trial(f"T-073: карточка урезана - seismo есть, "
                            f"hourly_curves нет при {metrics.get('trades')} "
                            f"сделках. Код воркера устарел?")
                return
            vals = (_objective_tuple(metrics, objectives)
                    if objectives else single_objective(metrics))
            study.tell(trial, vals)
            # T-678: the per-trial objective ledger - ONE place for the local and the
            # remote trials (this is the single chokepoint both paths pass), so the null
            # plank reads the SAME metric the lever verdicts use (income / so50 floor).
            try:
                from python_bridge.objective import floor_of
                _floor_so50 = float(floor_of(metrics)[0].floor)
            except Exception:               # noqa: BLE001 - the ledger is best-effort
                _floor_so50 = None
            _ipf = float(vals) if not isinstance(vals, (tuple, list)) else None
            _row = {"run_id": run_id, "where": where,
                    "objectives": list(objectives) or [objective_name],
                    "values": (list(vals) if isinstance(vals, (tuple, list))
                               else [float(vals)]),
                    "income_per_floor": _ipf, "floor_so50": _floor_so50,
                    "income": float(metrics.get("net_profit_liquidation") or 0.0),
                    "trades": int(metrics.get("trades") or 0)}
            try:
                with open(os.path.join(catalog_dir, "_trial_objectives.jsonl"),
                          "a", encoding="utf-8") as _f:
                    _f.write(json.dumps(_row, ensure_ascii=False) + "\n")
            except OSError as e:
                _log(f"[continuous] T-678 ledger write failed: {e!r}")
            print("[trial] income_per_floor="
                  + (f"{_ipf:.6f}" if _ipf is not None else "n/a")
                  + (f" floor_so50={_floor_so50:.2f}"
                     if _floor_so50 is not None else "")
                  + f" income={_row['income']} trades={_row['trades']} "
                  + f"run_id={run_id} where={where}", flush=True)
            catalog.add_test_result(run_id, engine="python", period=period, metrics=metrics,
                                     warnings=payload.get("warnings"),
                                     deposit=deposit, ledger_sweep=use_ledger_sweep)
            if personal and _is_red_ocean(metrics):
                # "по умолчанию только red ocean карточки" (2026-07-12):
                # a blown-deposit personal result is valuable negative-space
                # data (ROADMAP.md M4) - publish it immediately, same full
                # document (config/provenance/test_runs) as any other card,
                # not a stripped-down record.
                catalog.set_visibility(run_id, "catalog")
            told += 1
            watchdog.note_progress()
            done_now = told
        if done_now % 25 == 0 or done_now == n_trials:
            # ОЦЕНКА ОСТАТКА ПО НАБЛЮДАЕМОМУ ТЕМПУ (15.08.2026, по решению
            # оператора вместе с потолком T-043). Считается от ЭТОГО прогона, а
            # не от потолка и не от паспортных «1130 испытаний в час»: темп
            # зависит от символа, окна, депозита и от того, сколько сейчас
            # реально держит ферма. Резюмированный прогон учтён - n_resumed
            # испытаний были посчитаны РАНЬШЕ, и включать их в темп значило бы
            # завысить скорость тем сильнее, чем больше уже сделано.
            _done_here = max(0, done_now - n_resumed)
            _el = time.time() - campaign_started
            _eta = f", прошло {_el / 3600:.2f} ч"
            if _done_here > 0 and done_now < n_trials:
                _rate = _el / _done_here
                _eta += (f", осталось ~{_rate * (n_trials - done_now) / 3600:.1f} ч")
            print(f"[continuous] {done_now}/{n_trials} told "
                  f"({where} finished {run_id}){_eta}", file=sys.stderr)
        if returncode == 0 and "peak_memory_mb" in payload and "tick_count" in payload:
            # `where=` since T-050 (2026-08-15). Without it a fixed remote
            # path is unfalsifiable: the whole point of the fix is that
            # local and remote prediction error MAY diverge (different
            # machine, different libc/allocator, different worker count),
            # and a line that does not say which side it came from cannot
            # show that. Appended at the END on purpose - mem_calibration's
            # _LOG_LINE_RE stops at peak_memory_mb and finditer()s, so every
            # historical parser keeps working unchanged.
            # Reader: scripts/mem_calibration_error.py
            print(
                f"[mem-calibration] run={run_id} tick_count={payload['tick_count']} "
                f"peak_memory_mb={payload['peak_memory_mb']} "
                f"estimated_memory_mb={estimated_memory_mb if estimated_memory_mb is not None else float('nan'):.1f} "
                f"where={where}",
                file=sys.stderr,
            )

    # ---- remote bookkeeping, declared here because the LOCAL source reads
    # it too (see _steal_remote_tail): the feeder fills it, the local pool
    # mines it when the trial budget runs dry.
    inflight: set[str] = set()
    inflight_lock = threading.Lock()
    # T-184: пул отправок и семафор задела (4 в полёте + 4 в очереди пула).
    from concurrent.futures import ThreadPoolExecutor as _TPE
    PUBLISH_POOL_WORKERS = 4
    _publish_pool = _TPE(max_workers=PUBLISH_POOL_WORKERS,
                         thread_name_prefix="publish")
    _publish_sema = threading.Semaphore(PUBLISH_POOL_WORKERS * 2)
    sent_order: list[str] = []         # order the farm received them in
    taken_over_local: set[str] = set()  # re-run here, farm result now moot

    def _job_for(run_id: str, cfg_path: str) -> Job:
        command = [
            sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
            cfg_path, symbol, period[0], period[1], *common_flags,
        ]
        geometry = cfg_geometry_by_run_id.get(run_id, {})
        return Job(job_id=run_id, command=command,
                   date_from=date_from, date_to=date_to + timedelta(days=grace_period_days),
                   symbol=symbol, **geometry)

    # T-050 (2026-08-15): until this side-table existed the REMOTE path
    # recorded no memory estimate at all - _record_result's last argument
    # defaulted to None and every remote trial's [mem-calibration] line
    # printed estimated_memory_mb=nan. Counted on disk before the fix:
    # 19 968 of 27 418 lines under run_catalog/_queue (72.8%) were blind,
    # and they were blind on exactly the trials the farm's width is sized
    # for - the calibration could not measure its own error where it
    # matters most (that is why T-003's under-estimate looked erratic).
    # The estimate is a pure function of the JOB (symbol, tick range,
    # geometry), never of the machine that runs it, so the local
    # scheduler's estimator applies verbatim to a farm trial.
    # Computed at DISPATCH, not at result time, to mirror the local path
    # exactly: there the number is the admission decision the scheduler
    # actually made. (Today the calibration store is frozen for the whole
    # campaign, so both moments give the same number - but that is an
    # implementation detail of scheduler.py, not something to depend on.)
    remote_estimate_mb: dict[str, float] = {}

    #: T-044: сколько раз эндшпильное правило удержало местный слот от нового
    #: испытания. Печатается в конце кампании ВСЕГДА, включая ноль: "правило
    #: не сработало ни разу" - тоже результат, и мини-прогон судят по нему.
    endgame_yields = [0]

    def _estimate_memory_mb(run_id: str, cfg_path: str) -> float | None:
        """None means "the estimator could not answer", which _record_result
        prints as nan - distinguishable from a number, per T-050's accept."""
        try:
            return scheduler.estimate_memory_mb(_job_for(run_id, cfg_path))
        except Exception as e:  # noqa: BLE001 - an estimate is bookkeeping, never a campaign blocker
            print(f"[mem-calibration] estimate failed for {run_id}: {e!r}", file=sys.stderr)
            return None

    def _steal_remote_tail() -> Job | None:
        """A free local slot takes back work the farm CANNOT be running.

        The farm holds at most `remote_max_workers` trials at once; anything
        the feeder queued beyond that is provably sitting idle in its watch
        directory. Until 2026-08-12 nobody ever took those back, so once the
        sampler's budget was fully asked the local machine had nothing left
        to do - and the campaign finished at the speed of one farm worker.
        That is what turned gold fold8 into a 25-hour ticket that nine other
        drivers waited behind: 1 remote worker, ~2 h per trial, 16 local
        cores idle.

        Duplicate work is bounded and already handled: at most one trial can
        race (the farm may start it the instant we take it), and
        _record_result's `recorded` set drops whichever answer arrives
        second. Taking from the END of the send order picks what the farm
        would reach last.

        НА ОБЩЕМ СЕРВЕРЕ ЗАДАНИЙ ПРАВИЛО ТО ЖЕ, И ОНО СТАНОВИТСЯ ЛИШЬ
        ОСТОРОЖНЕЕ (T-229 п.6): `inflight` - это ровно то, что подано в наше
        пространство имён пула и ещё не отчиталось, а сервер держит нашей
        кампании НЕ БОЛЬШЕ remote_max_workers за раз (обычно меньше - бюджет
        памяти общий на всю ферму). Значит "всё сверх remote_max_workers
        заведомо стоит в очереди" остаётся верным, и стягивать безопасно.
        Ровно так же ведёт себя адаптивный допуск частного batch_runner.
        """
        if not remote_host:
            return None
        with inflight_lock:
            spare = [r for r in sent_order if r not in taken_over_local]
            run_id = stealable_from_farm(spare, remote_max_workers)
            if run_id is None:
                return None
            cfg_path = cfg_path_by_run_id.get(run_id)
            if cfg_path is None:
                return None
            taken_over_local.add(run_id)
            inflight.discard(run_id)
            try:
                sent_order.remove(run_id)
            except ValueError:
                pass
        print(f"[continuous] локальный слот забирает у фермы {run_id} "
              f"(ферма держит {remote_max_workers} за раз, в очереди было "
              f"{len(spare)})", file=sys.stderr, flush=True)
        return _job_for(run_id, cfg_path)

    # ---- local pool: AdaptiveScheduler with a continuous job source ------
    def _local_source() -> Job | None:
        # T-044 (21.08): В ЭНДШПИЛЕ МЕСТНЫЙ СЛОТ НЕ БЕРЁТ НОВОЕ ИСПЫТАНИЕ,
        # если ферма способна забрать весь остаток сама. Позднее местное
        # испытание не ускоряет ничего: ферма доест остальное за минуты и
        # будет простаивать, ожидая один медленный слот. Кража хвоста при
        # этом ОСТАЁТСЯ - это ровно то, что ферма заведомо не считает.
        if remote_host:
            with inflight_lock:
                n_inflight = len(inflight)
            with state_lock:
                remaining = n_trials - asked
            if farm_can_absorb_the_rest(remaining, n_inflight, remote_max_workers):
                endgame_yields[0] += 1
                return _steal_remote_tail()
        nxt = _ask_next()
        if nxt is None:
            # Budget dry - but the farm may be sitting on a queue it cannot
            # work through in parallel. Idle is never the right answer while
            # unstarted work exists somewhere.
            return _steal_remote_tail()
        run_id, cfg_path = nxt
        return _job_for(run_id, cfg_path)

    def _local_work_exhausted() -> bool:
        """Is there anything left this pool could POSSIBLY do? (source_done)

        Deliberately NOT "is the campaign finished". The first version of
        this asked exactly that - `told < n_trials` - and an existing
        regression test (test_a_dead_poller_degrades_the_campaign_instead_of
        _wedging_it) immediately caught what it means: when the remote poller
        dies, its trials are never told, `told` never reaches the budget, and
        the local pool spins forever waiting for an answer nobody will give.
        A wedge is a worse failure than the idling this was meant to fix.

        The honest question is local and answerable: the sampler has nothing
        left to hand out (the caller only asks after a dry _local_source),
        so the only work that could still arrive is what the farm is holding
        beyond its own concurrency. Once the budget is dry the feeder has
        stopped asking too, so that queue can only SHRINK - nothing
        stealable now means nothing stealable ever, and exiting is right.
        """
        if campaign_abort.is_set() or not remote_host:
            return True
        with inflight_lock:
            spare = [r for r in sent_order if r not in taken_over_local]
        return stealable_from_farm(spare, remote_max_workers) is None

    def _on_local_complete(result):
        _record_result(result.job_id, result.returncode, result.stdout, result.stderr,
                       "local", result.estimated_memory_mb)

    # ---- remote pool: one persistent watch session + feeder + poller -----
    remote_threads: list[threading.Thread] = []
    watch_proc = None
    watch_log = None
    #: T-229 п.6: WHERE this campaign's trials go on the farm - the shared job
    #: server when its pulse is fresh, today's private watch session otherwise.
    #: Read `channel.cfg_dir`/`channel.out_dir` at use, never copy them into a
    #: local: a demotion MOVES the workspace mid-campaign.
    channel = None
    lease_stop = threading.Event()   # T-046: set on ANY exit path (finally)
    if remote_host and not _remote_preflight_with_retry(
            remote_host, remote_repo_path, symbol,
            date_from=date_from, date_to=date_to):
        # FAILSAFE (#31): FARMNODE unreachable / code not syncable / tick slice
        # neither present NOR auto-shippable -> run LOCAL-ONLY rather than
        # silently on a stale core or tick-rebuilt bars. Loud, never silent.
        # (Since 2026-07-26 a missing remote window is AUTO-SHIPPED as an
        # exact slice first - this fallback fires only when even that failed.)
        print(f"[continuous] ⚠ FAILSAFE: FARMNODE (2-я машина) недоступна или не готова "
              f"(код/тик-кэш {symbol}, авто-доставка не удалась) - кампания идёт ТОЛЬКО ЛОКАЛЬНО",
              file=sys.stderr)
        # T-144: losing half the machine for hours is an ALARM, not a log
        # line - the 24.08 v6 campaign ran local-only for three hours before
        # an operator noticed the farm idling by eye.
        _voice_alert(f"Кампания {symbol}: ферма потеряна, считаю только "
                     f"локально. Проверьте FAILSAFE в логе.")
        remote_host = None
    if remote_host:
        import io
        import tarfile

        from .remote.pool_feed import CampaignChannel
        from .remote.ssh_jobs import _DEFAULT_IDENTITY_FILE, _ssh_base_args

        ssh_cmd = ["ssh", *_ssh_base_args(_DEFAULT_IDENTITY_FILE), remote_host]
        cache_dir = remote_cache_dir or f"{remote_repo_path}/tick_cache"
        # ПЕР-КАМПАНИЙНЫЙ namespace (изоляция, прожиг 2026-07-09): раньше
        # путь был общий - вторая кампания стирала очередь первой своим
        # rm -rf, а поллеры хватали чужие результаты. Токен = имя каталога
        # кампании: резюм после сбоя работает с тем же воркспейсом.
        campaign_token = _campaign_token(catalog_dir)
        _job_to = trial_timeout_sec(period, deposit)
        # ПРИОР ПАМЯТИ ФЕРМЫ - ЧАСТНАЯ ЦЕНА СЛОТА, А НЕ СЛЕД ВОРКЕРА ПО ОКНУ
        # (T-124, 21.08.2026). Флаг батч-раннера с самого начала требовал
        # ЧАСТНУЮ величину ("per_worker_mb here must then be the PRIVATE
        # estimate" - memory_worker_cap), а кампанийный путь слал сюда
        # оценку по окну, то есть полный след воркера вместе с блоком тиков.
        # Блок в памяти ОДИН на всех, и оплачивался он каждым слотом заново:
        # тикет NZDCAD нёс 10125 МБ при замеренном пике 2334 МБ.
        # Число, пришедшее от вызывающего, НЕ выбрасывается молча - оно
        # печатается рядом, чтобы разница была видна человеку.
        from python_bridge.fleet_policy import farm_slot_gb as _farm_slot_gb
        _farm_mb = _farm_slot_gb() * 1024.0
        if remote_mem_per_worker_mb and remote_mem_per_worker_mb > _farm_mb:
            print(f"[ферма] приор памяти: беру частную цену слота "
                  f"{_farm_mb:.0f} МБ вместо оценки по окну "
                  f"{remote_mem_per_worker_mb:.0f} МБ (у флага контракт "
                  f"'частная'; блок тиков общий и считается один раз). "
                  f"Живой контур batch_runner поднимет оценку, если факт "
                  f"окажется выше.", flush=True)
        # ЦЕНА СЛОТА ДЛЯ ОБЩЕГО СЕРВЕРА - ПО ОКНУ, А НЕ ПЛОСКАЯ (T-229 п.6).
        # У ЧАСТНОЙ сессии плоская частная цена честна: батч-раннер этой
        # кампании считает только её воркеров, а блок тиков у них один.
        # У ОБЩЕГО сервера бюджет ГЛОБАЛЬНЫЙ и в очереди чужие окна: объявить
        # четырёхлетнюю ногу FX (8600-9100 МБ по картам 05.09) ценой золотого
        # слота (2714 МБ) значит пустить втрое больше, чем влезает - и своп
        # получит вся ферма, а не одна кампания. Явный --remote-mem-per-worker-mb
        # уважается как есть: это осознанное слово вызывающего.
        from python_bridge.fleet_policy import mem_per_worker_for as _mem_for
        if remote_mem_per_worker_mb:
            _pool_mb = float(remote_mem_per_worker_mb)
        else:
            try:
                _pool_mb = float(_mem_for(symbol, period[0], period[1]))
            except Exception as e:  # noqa: BLE001 - цена не повод ронять кампанию
                print(f"[ферма] цена слота по окну не посчиталась ({e!r}) - "
                      f"объявляю частную цену {_farm_mb:.0f} МБ",
                      file=sys.stderr, flush=True)
                _pool_mb = _farm_mb
        # ДИСКОВАЯ ЦЕНА ОКНА ДЛЯ ОБЩЕГО СЕРВЕРА (T-238, 06.09.2026 21:53).
        # Тот же довод, что абзацем выше про память, только ресурс другой и
        # он НЕ возвращается: 13 четырёхлетних окон профиля robo пришпилили по
        # 3.6 ГБ сайдкаров, /data (158 ГБ, лента 118) встал в 100 процентов, и
        # четыре руки провалились. Кампания - как раз тот клиент, который
        # гонит сотни испытаний по ОДНОМУ окну: объявить его байты нужно один
        # раз, и сервер посчитает их один раз.
        try:
            from python_bridge.fleet_policy import disk_mb_for as _disk_for
            _pool_disk_mb = float(_disk_for(symbol, period[0], period[1]))
        except Exception as e:  # noqa: BLE001 - цена не повод ронять кампанию
            print(f"[ферма] дисковая цена окна не посчиталась ({e!r}) - "
                  f"объявляю 0, сервер переспросит свой кэш",
                  file=sys.stderr, flush=True)
            _pool_disk_mb = 0.0
        # T-046 stage 1 (ORPHAN_OWNERSHIP_DESIGN §5.1): the campaign path now
        # carries the SAME lease dispatch.run_jobs has carried since 07-26 -
        # a LEASE file in the runner's watch dir, refreshed every 30 s from
        # its own daemon thread, and --lease-timeout-sec on the runner. A
        # hard-killed campaign master used to leave the runner and its
        # workers on the farm FOREVER (the "immortal orphan" class, item 0a);
        # now the runner self-exits within 300 s of the controller's death.
        # The refresh thread dying with the controller PROCESS is the actual
        # liveness signal - same reasoning as dispatch.py's lease loop.
        _lease_timeout = 300.0
        # ПРИКОЛОТОЕ ЯДРО ДЛЯ ОБЩЕГО СЕРВЕРА (T-229 п.6). Частная сессия
        # запускается ЭТОЙ кампанией, и её предполётная проверка уже сверила
        # ядро фермы с нашим; сервер заданий поднят кем-то другим и с чужим
        # окружением, а сосед вправе пересинкать код посреди нашей кампании -
        # хеш едет в карточке сессии, и воркеры отказываются громко вместо
        # тихого счёта на чужом ядре.
        try:
            _expect_core = provenance.core_sha256()
        except Exception as e:  # noqa: BLE001 - пиннинг не повод ронять кампанию
            print(f"[ферма] хеш ядра не посчитался ({e!r}) - карточка сессии "
                  f"пойдёт без пиннинга", file=sys.stderr, flush=True)
            _expect_core = None
        # T-229 п.6: ОДИН вопрос ферме - "есть ли общий сервер заданий" - и
        # ответ решает, куда пойдёт подача. Тот же выключатель (NEVOD_FARM_POOL),
        # тот же порог протухшего пульса и та же честная строка в журнале, что
        # у dispatch.run_jobs: решение живёт в ОДНОМ месте (farm_pool_target),
        # здесь только транспорт - ssh этой кампании и её фейки в тестах.
        # Пульса нет - весь код ниже идёт сегодняшним путём байт в байт.
        channel = CampaignChannel(
            ssh_cmd=ssh_cmd, host=remote_host, repo_path=remote_repo_path,
            python=remote_python, campaign_token=campaign_token,
            symbol=symbol, date_from=period[0], date_to=period[1],
            worker_flags=common_flags, cache_dir=cache_dir,
            max_workers=remote_max_workers, mem_per_worker_mb=_farm_mb,
            pool_mem_per_worker_mb=_pool_mb, job_timeout=_job_to,
            lease_timeout=_lease_timeout, expect_core=_expect_core,
            disk_mb=_pool_disk_mb, sp=subprocess, log=_log)
        channel.open()
        _lease_local = os.path.join(scratch_dir, "LEASE")
        with open(_lease_local, "w") as _lf:
            _lf.write("1")
        _scp_base = ["scp", *_ssh_base_args(_DEFAULT_IDENTITY_FILE), "-q"]

        def _refresh_lease_once() -> bool:
            try:
                os.utime(_lease_local, None)
                subprocess.run(
                    [*_scp_base, _lease_local,
                     f"{remote_host}:{channel.cfg_dir}/LEASE"],
                    check=True, capture_output=True, timeout=60)
                return True
            except Exception:  # noqa: BLE001 - one miss is inside the margin
                return False

        def _lease_loop() -> None:
            misses = 0
            while not lease_stop.wait(30.0):
                misses = 0 if _refresh_lease_once() else misses + 1
                if misses in (3, 10):
                    print(f"[continuous] WARNING: аренда фермы не обновляется "
                          f"x{misses} (сеть до {remote_host}?) - раннер может "
                          f"самовыключиться", flush=True)

        # ПЕРЕЕЗД ВОРКСПЕЙСА ЗАБИРАЕТ АРЕНДУ С СОБОЙ: при отказе пула посреди
        # кампании канал открывает частный каталог, и LEASE обязан лечь туда
        # ДО первого опроса раннера, а не через 30 секунд (иначе раннер видит
        # аренду только после первого промаха своего цикла).
        channel.on_reopen = _refresh_lease_once
        _refresh_lease_once()   # plant it before the runner's first poll
        threading.Thread(target=_lease_loop, daemon=True,
                         name="campaign-lease").start()
        watch_log = open(os.path.join(scratch_dir, "remote_watch.log"), "a", encoding="utf-8", errors="replace")

        def _start_watch():
            return channel.start(watch_log)

        watch_proc = _start_watch()

        # inflight / inflight_lock / sent_order / taken_over_local now live
        # above _local_source: the LOCAL pool reads them to take back work
        # the farm cannot be running (see _steal_remote_tail).
        feeder_done = threading.Event()
        remote_abort = threading.Event()   # watchdog verdict: remote pool is dead
        # THE FARM MUST NEVER BE LEFT WAITING FOR A MARKER NOBODY WILL WRITE.
        # This used to be a plain local of _remote_poller_loop, and the STOP
        # touch sat in the middle of that loop under a check that reads
        # feeder_done EARLIER than the drain check which breaks out of it: when
        # the feeder finished between the two, the loop left and the remote
        # watcher waited forever. The dead-pool break skipped it too. As an
        # Event it is visible to the poller's teardown, so EVERY exit path -
        # clean drain, dead pool, raised exception - can close the loop.
        stop_marker_written = threading.Event()
        takeover: list[str] = []           # run_ids the master re-runs locally

        def _remote_feeder_loop() -> None:
            # keep the remote pool topped up with a small buffer so a slot
            # never waits on the next scp; ONE ssh connection per config
            # (cat-over-stdin + atomic mv - the watcher must never read a
            # half-copied json)
            #
            # THE WEDGE (2026-08-11): campaign_abort must be in this loop's
            # condition, not only inside _ask_next(). The backpressure branch
            # below (inflight full -> sleep -> continue) does NOT call
            # _ask_next(), so a feeder parked there could not hear the circuit
            # breaker at all, and t.join() below waited on it forever.
            while not remote_abort.is_set() and not campaign_abort.is_set():
                with inflight_lock:
                    n_inflight = len(inflight)
                if n_inflight >= remote_max_workers + FARM_FEED_AHEAD:
                    campaign_abort.wait(0.5)  # == time.sleep(0.5), but abortable
                    continue
                # transient-error armor (2026-07-28 03:40, live kill): one
                # PermissionError from optuna's journal append (Windows
                # write/read collision with the gui-server's 5s monitor poll
                # of the SAME optuna_journal.log) killed this thread and the
                # whole remote pool went silently local-only. A transient
                # storage hiccup costs one retry, never the pool.
                try:
                    nxt = _ask_next()
                except (PermissionError, OSError) as e:
                    print(f"[continuous] remote feeder: transient storage error "
                          f"({type(e).__name__}: {e}) - retrying in 3s", file=sys.stderr, flush=True)
                    time.sleep(3.0)
                    continue
                if nxt is None:
                    break
                run_id, cfg_path = nxt
                # T-050: same estimator, same moment in the job's life as
                # the local pool's (AdaptiveScheduler computes it when it
                # admits a job). Recorded before the send so a publish that
                # fails still carries its estimate into _record_result.
                est = _estimate_memory_mb(run_id, cfg_path)
                if est is not None:
                    remote_estimate_mb[run_id] = est
                # channel.cfg_dir читается ЗДЕСЬ, на каждой отправке: при
                # отказе пула воркспейс переезжает, и конфиг обязан лететь в
                # новый каталог, а не в тот, что был на старте кампании.
                _cfg_dir = channel.cfg_dir
                publish = (f"cat > {_cfg_dir}/{run_id}.json.tmp && "
                           f"mv {_cfg_dir}/{run_id}.json.tmp {_cfg_dir}/{run_id}.json")
                # T-184 остаток (01.09): отправка ВЫНЕСЕНА из цикла суда в
                # пул. Раньше suggest (~0.6 c) и ssh (~0.5 c) шли
                # ПОСЛЕДОВАТЕЛЬНО в одном потоке, и период подачи ~1.15 с
                # держал флот на 15-17 при заданиях 16-20 с (флот = время
                # задания / период подачи; замер и арифметика в FINDINGS
                # 01.09). Пул из PUBLISH_POOL_WORKERS отправок возвращает
                # период к цене одного суда. Семафор ограничивает задел:
                # без него ask() убежал бы вперёд на сотни конфигов, и
                # оборванная кампания теряла бы их все.
                _publish_sema.acquire()
                _publish_pool.submit(_publish_one, run_id, cfg_path, publish)

        def _publish_one(run_id: str, cfg_path: str, publish: str) -> None:
            try:
                sent = False
                for _ in range(3):
                    try:
                        with open(cfg_path, "rb") as f:
                            subprocess.run([*ssh_cmd, publish], stdin=f, check=True,
                                           capture_output=True, timeout=60)
                        sent = True
                        break
                    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                        time.sleep(2)
                if sent:
                    with inflight_lock:
                        inflight.add(run_id)
                        sent_order.append(run_id)
                else:
                    _record_result(run_id, -1, "", "remote feeder: scp/publish failed 3x", "remote",
                                   remote_estimate_mb.get(run_id))
            finally:
                _publish_sema.release()

        def _remote_feeder() -> None:
            """feeder_done is set NO MATTER HOW the loop ends (2026-08-11).
            It used to be a plain statement after the loop, so a feeder that
            died on an unhandled exception left the poller waiting for a
            drain signal that could never arrive."""
            try:
                _remote_feeder_loop()
            except BaseException as e:  # noqa: BLE001 - a dead feeder must not wedge the campaign
                # the traceback is what threading's own excepthook used to
                # print; keep it, just make sure printing it cannot fail
                _log(f"[continuous] remote feeder died ({type(e).__name__}: {e}) - "
                     f"remote dispatch stops, the local pool keeps the budget moving\n"
                     f"{traceback.format_exc()}")
            finally:
                # T-184: сперва дождаться хвоста отправок - иначе конфиг,
                # ушедший в пул, но ещё не добавленный в inflight, потерялся
                # бы между "фидер умер" и "поллер решил, что всё пришло".
                try:
                    _publish_pool.shutdown(wait=True)
                except Exception:  # noqa: BLE001
                    pass
                feeder_done.set()

        def _remote_poller_loop() -> None:
            nonlocal watch_proc
            fetched: set[str] = set()
            local_out = os.path.join(scratch_dir, "remote_results")
            os.makedirs(local_out, exist_ok=True)
            last_progress = time.time()
            last_liveness_probe = time.time()
            restarted_once = False
            STALL_SEC = 900.0  # a full-window trial finishes in ~20-60s remotely
            PROBE_SEC = 60.0
            while True:
                # ---- campaign-level abort (2026-08-11): the breaker (or the
                # stall watchdog) has ended the campaign. Whatever is still in
                # flight remotely is ABANDONED on purpose - its results would
                # be told to a study nobody is going to read, and waiting for
                # them is exactly what wedged the shared queue for 3.5h. The
                # remote workspace and the watch session are reaped by
                # _teardown_remote() right after the join below.
                if campaign_abort.is_set():
                    with inflight_lock:
                        n_abandoned = len(inflight)
                    _log(f"[continuous] abort signalled - remote poller stops, "
                         f"{n_abandoned} in-flight remote trials abandoned")
                    break
                # ---- watchdog (task #18): the remote pool must either make
                # progress or be declared dead - never hang the campaign.
                with inflight_lock:
                    n_inflight = len(inflight)
                # after STOP is written the watcher exiting is NORMAL (it
                # drains and quits) - only a death BEFORE that is a failure
                session_dead = (watch_proc.poll() is not None
                                and not stop_marker_written.is_set())
                # ACTIVE liveness probe: a killed watcher can leave orphan
                # workers holding the ssh channel's fds, so the local ssh
                # process does NOT exit for minutes - poll() alone is blind
                # to that (seen live on the 2026-07-09 kill test). Ask the
                # box directly whether a batch_runner is still breathing.
                # T-229 п.6: НА ПУЛЕ ВОПРОС ДРУГОЙ, и канал знает какой -
                # "жив ли сервер заданий" (пульс), а не "есть ли батч-раннер":
                # на общем сервере чужой batch_runner соседа отвечал бы "жив"
                # за наш мёртвый пул. session_alive() возвращает None, когда
                # проба сама не смогла ответить - тогда решает таймер.
                if (not session_dead and not stop_marker_written.is_set() and n_inflight > 0
                        and time.time() - last_liveness_probe > PROBE_SEC):
                    last_liveness_probe = time.time()
                    if channel.session_alive() is False:
                        session_dead = True
                stalled = n_inflight > 0 and (time.time() - last_progress) > STALL_SEC
                # SLOW-TRIAL vs WEDGE (2026-07-31): STALL_SEC assumes a trial
                # finishes in ~20-60s, but a heavy op_stop-ladder config genuinely
                # runs 15min-2h+ on the farm (seen live: a GBPUSD trial computed
                # 1h48m in state Rl). A pool that is slow-but-ALIVE was being
                # declared DEAD, and the local takeover of those same heavy trials
                # then wedged the whole campaign. The remote batch_runner's own
                # --job-timeout already bounds a true runaway remotely (failing
                # just that ONE trial, not the pool), so a stall with workers
                # still breathing is NOT a dead pool - only a stall with NO live
                # workers is. Probe the workers before believing the timer.
                if stalled and not session_dead:
                    try:
                        nw = subprocess.run(
                            [*ssh_cmd, "pgrep -fc 'remote[.]remote_worker' || echo 0"],
                            capture_output=True, text=True, timeout=30)
                        if int(nw.stdout.strip().splitlines()[-1].strip()) > 0:
                            # workers are up and busy on a long trial - that IS
                            # progress; reset the timer and let them finish (or
                            # let the remote job-timeout fail the one runaway).
                            stalled = False
                            last_progress = time.time()
                    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                            IndexError, ValueError):
                        pass  # can't tell -> fall through to the timer (safe)
                if session_dead or stalled:
                    if not restarted_once:
                        restarted_once = True
                        print(f"[continuous] remote pool {'session died' if session_dead else 'stalled'} - "
                              f"restarting the watch session once", file=sys.stderr)
                        try:
                            # T-229 п.6: канал сам решает, чем это лечится.
                            # ЧАСТНЫЙ путь - ровно как раньше (kill + pkill -f
                            # batch_runner + новая сессия). ПУЛ - сначала
                            # вопрос "жив ли сервер": жив - поднять follow
                            # заново; мёртв - ПЕРЕЕЗД на свою watch-сессию с
                            # переносом уже поданных заданий и готовых
                            # результатов (нижняя граница T-179 п.2). Слепой
                            # pkill -f batch_runner на пуле снёс бы частные
                            # сессии соседей - на общей ферме это чужая кампания.
                            watch_proc = channel.restart(watch_proc, watch_log)
                            # a fresh watcher rescans the configs dir and re-runs
                            # everything still there (results re-publish
                            # atomically; duplicates are deduped master-side)
                            last_progress = time.time()
                            continue
                        except Exception as e:  # noqa: BLE001
                            print(f"[continuous] watch restart failed: {e!r}", file=sys.stderr)
                    # second strike (or restart failed): MASTER TAKES OVER -
                    # every in-flight trial is re-queued to the local pool
                    with inflight_lock:
                        lost = sorted(inflight)
                        inflight.clear()
                        sent_order.clear()
                    takeover.extend(lost)
                    remote_abort.set()
                    print(f"[continuous] remote pool declared DEAD - master takes over "
                          f"{len(lost)} in-flight trials", file=sys.stderr)
                    break

                if feeder_done.is_set() and not stop_marker_written.is_set():
                    # tell the watcher no more work is coming; it exits
                    # once its own queue drains
                    subprocess.run([*ssh_cmd, f"touch {channel.cfg_dir}/STOP"],
                                   capture_output=True, timeout=60)
                    stop_marker_written.set()
                try:
                    ls = subprocess.run([*ssh_cmd, f"ls {channel.out_dir} 2>/dev/null"],
                                        capture_output=True, text=True, timeout=60)
                    names = [n for n in ls.stdout.split()
                             if n.endswith(".result.json") and n not in fetched]
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    names = []
                if names:
                    try:
                        os.makedirs(local_out, exist_ok=True)
                        tar = subprocess.run(
                            [*ssh_cmd, f"cd {channel.out_dir} && tar cf - " + " ".join(names)],
                            capture_output=True, timeout=300)
                        if tar.returncode != 0 or not tar.stdout:
                            raise RuntimeError(f"remote tar rc={tar.returncode}, {len(tar.stdout)}b")
                        with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as tf:
                            tf.extractall(local_out)
                    except Exception as e:  # noqa: BLE001 - keep polling; retry next tick
                        print(f"[continuous] remote fetch failed, will retry: {e!r}", file=sys.stderr)
                        names = []
                    if names:
                        last_progress = time.time()
                    for name in names:
                        fetched.add(name)
                        run_id = name[: -len(".result.json")]
                        # the per-file read must NEVER kill the poller thread
                        # (2026-07-28 live kill: a result vanished on the remote
                        # between ls and tar - partial extract, FileNotFoundError
                        # OUTSIDE any try, dead poller, zombie remote pool):
                        # un-fetch and pick it up on the next poll.
                        try:
                            raw = open(os.path.join(local_out, name), encoding="utf-8", errors="replace").read()
                        except OSError as e:
                            fetched.discard(name)
                            print(f"[continuous] result {name} not extracted ({e}) - "
                                  f"retrying next poll", file=sys.stderr, flush=True)
                            continue
                        try:
                            obj = json.loads(raw)
                        except json.JSONDecodeError:
                            obj = {"error": f"undecodable result payload: {raw[:500]}"}
                        est = remote_estimate_mb.get(run_id)
                        if isinstance(obj, dict) and "metrics" in obj:
                            _record_result(run_id, 0, raw, "", "remote", est)
                        else:
                            _record_result(run_id, -1, "", str(obj.get("error", obj))[:2000],
                                           "remote", est)
                        with inflight_lock:
                            inflight.discard(run_id)
                            try:
                                sent_order.remove(run_id)
                            except ValueError:
                                pass
                with inflight_lock:
                    drained = feeder_done.is_set() and not inflight
                if drained:
                    break
                campaign_abort.wait(4.0)  # == time.sleep(4.0), but abortable

        def _remote_poller() -> None:
            """A dead poller used to be a WEDGE, not a degradation: nothing
            else ever discards a run_id from `inflight`, so the feeder stayed
            parked on backpressure forever and the master's join() never
            returned (2026-08-11). Whatever kills this thread - a full disk
            under _record_result, an ssh that raised past its own handler -
            release the feeder and let the campaign finish on the local pool."""
            try:
                _remote_poller_loop()
            except BaseException as e:  # noqa: BLE001
                _log(f"[continuous] remote poller died ({type(e).__name__}: {e}) - "
                     f"remote pool abandoned, in-flight remote trials are lost\n"
                     f"{traceback.format_exc()}")
            finally:
                # CLOSE THE LOOP ON THE FARM, WHATEVER HAPPENED. Until 03.09
                # STOP was written only from inside the poller loop, so a
                # campaign that drained cleanly could still leave without it
                # (T-203): the remote watcher then sat waiting for a marker
                # nobody would ever write, holding its slot. Здесь - последний
                # выход, общий для чистого осушения, мёртвого пула и падения.
                if not stop_marker_written.is_set():
                    try:
                        subprocess.run([*ssh_cmd, f"touch {channel.cfg_dir}/STOP"],
                                       capture_output=True, timeout=60)
                        stop_marker_written.set()
                    except Exception as e:  # noqa: BLE001 - teardown never raises
                        _log(f"[continuous] STOP marker not delivered: {e!r}")
                remote_abort.set()
                feeder_done.set()

        remote_threads = [threading.Thread(target=_remote_feeder, daemon=True),
                          threading.Thread(target=_remote_poller, daemon=True)]
        for t in remote_threads:
            t.start()

    # The liveness belt is armed for the DISPATCH phase and disarmed only
    # after teardown (2026-08-11): a hung ssh in the reap is just as capable
    # of holding the manager's queue slot as a hung trial.
    if watchdog.stall_sec > 0:
        watchdog.start()
    try:
        # should_abort (2026-08-11): the ONLY way the local pool learns the
        # campaign is over while a worker is still running. Without it the
        # breaker's shutdown was hostage to whatever the current local jobs
        # decided to do next - and _ask_next() alone cannot reach a job that
        # has already started.
        # source_done (2026-08-12): a dry _local_source is NOT the end of the
        # campaign while the farm still holds queued trials - see
        # AdaptiveScheduler.run and _steal_remote_tail. Without it the local
        # pool latched "exhausted" the first time the sampler's budget was
        # momentarily fully asked and never took another job.
        scheduler.run([], on_complete=_on_local_complete, job_source=_local_source,
                      should_abort=campaign_abort.is_set,
                      source_done=_local_work_exhausted)
        if campaign_abort.is_set():
            # BOUNDED join on the abort path only (the healthy path below is
            # byte-for-byte the pre-2026-08-11 unbounded join). Both threads
            # are daemons: one that refuses to notice the abort cannot keep
            # the interpreter alive, and a campaign that cannot exit cleanly
            # must still exit.
            for t in remote_threads:
                t.join(timeout=_ABORT_JOIN_TIMEOUT_SEC)
                if t.is_alive():
                    _log(f"[continuous] abort: поток {t.name} не завершился за "
                         f"{_ABORT_JOIN_TIMEOUT_SEC:.0f} с - брошен (daemon), выходим")
        else:
            for t in remote_threads:
                t.join()

        # T-044: печатается ВСЕГДА, включая ноль. "Кампания прошла" одинаково
        # выглядит и со сработавшим правилом, и без него - мини-прогон судить
        # нечем, если этой строки нет.
        print(f"[continuous] эндшпиль: местный слот уступил ферме "
              f"{endgame_yields[0]} раз", file=sys.stderr, flush=True)

        if remote_host and takeover and not campaign_abort.is_set():
            # master takeover (task #18): re-run every trial the dead remote
            # pool swallowed, on the LOCAL scheduler; late duplicate results
            # are deduped inside _record_result. Skipped entirely when the
            # campaign is aborting - re-running work whose results nobody
            # will use is the opposite of shutting down.
            # T-043 (c): the takeover path is BOUNDED and OBSERVABLE now.
            # Built through _job_for, so these jobs carry the symbol and the
            # geometry (the hand-rolled Job here carried neither, so the
            # memory calibration could not fire on exactly the heaviest
            # trials in the campaign) and inherit the per-trial ceiling.
            # Unbounded, this is where the supervisor sat at 1% CPU with a
            # frozen log for an hour and a half: it re-ran the very trials
            # that were slow enough to be mistaken for a dead pool.
            takeover_jobs = [_job_for(rid, cfg_path_by_run_id[rid])
                             for rid in takeover if rid in cfg_path_by_run_id]
            print(f"[continuous] master re-running {len(takeover_jobs)} taken-over "
                  f"trials locally, потолок {_trial_cap} с на испытание",
                  file=sys.stderr, flush=True)
            _tp = Progress(len(takeover_jobs), label="подхват", every_sec=600)
            _tp.start()

            def _on_takeover(result):
                _tp.step(note=f"{result.job_id} rc={result.returncode}")
                _on_local_complete(result)

            scheduler.run(takeover_jobs, on_complete=_on_takeover,
                          should_abort=campaign_abort.is_set)
            _tp.finish()
    finally:
        # РИП своего namespace (прожиг 2026-07-09: после «N/N told» ферма
        # ещё минуты жевала осиротевшие джобы - результаты уже никому не
        # нужны). pkill по токену бьёт ТОЛЬКО процессы этой кампании
        # (batch_runner и его воркеры несут пути namespace в argv). Since
        # 2026-08-11 this lives in _teardown_remote(): every step bounded and
        # separately guarded, and it runs on EVERY exit path - normal end,
        # circuit breaker, watchdog, or an exception out of the dispatch loop.
        _aborting = campaign_abort.is_set()
        lease_stop.set()   # T-046: stop refreshing before the workspace dies
        gave_up = _teardown_remote(
            ssh_cmd=ssh_cmd if remote_host else None,
            campaign_token=campaign_token if remote_host else None,
            remote_cfg_dir=channel.cfg_dir if channel is not None else None,
            remote_out_dir=channel.out_dir if channel is not None else None,
            watch_proc=watch_proc, watch_log=watch_log,
            force=_aborting, reap_timeout=30.0 if _aborting else 60.0)
        if gave_up:
            _log(f"[continuous] teardown finished with {len(gave_up)} step(s) given up on: "
                 f"{', '.join(gave_up)}")
        watchdog.stop()

    if fail_stats["total"]:
        # error-signature summary (2026-07-28): the fold0 burn produced 240
        # one-second FAILs whose shared root cause (a data-gate refusal) was
        # only visible by manually reproducing a job on the FARMNODE hours
        # later. Name the dominant errors at campaign end, always.
        top = sorted(fail_signatures.items(), key=lambda kv: -kv[1])[:3]
        print(f"[continuous] {fail_stats['total']} trials FAILED; top error signatures:",
              file=sys.stderr)
        for sig, cnt in top:
            print(f"[continuous]   {cnt}x {sig}", file=sys.stderr)
    if fail_stats["abort_reason"]:
        # let main() turn this into a nonzero exit (ticket -> failed, loud)
        try:
            study.set_user_attr("abort_reason", fail_stats["abort_reason"])
        except Exception as e:  # noqa: BLE001
            # the journal lives on the same disk that just filled up in the
            # incident this guard came from - losing the attribute must not
            # cost the exit. main()'s "0 completed trials" arm still fires,
            # and the reason is already in the log above.
            _log(f"[continuous] abort_reason not persisted to the study ({e!r}) - "
                 f"the nonzero exit does not depend on it")

    if reused_count:
        # user request 2026-07-15: make M4's dedup reuse (find_reusable_
        # result, above) visible, not just a silent compute-cost saving -
        # every reused hit already landed as a real "reused_from_run_id"-
        # tagged test_run on its own card (add_test_result above), so it's
        # already IN the results table (картотека) - this just tells the
        # operator that happened and how often.
        print(f"[continuous] в базе найдено {reused_count} совпадающих прогонов "
              f"с уже посчитанными параметрами - добавлены в таблицу результатов "
              f"без повторного счёта", file=sys.stderr)

    if objectives:
        # Pareto marking (#27, user "конечно помечаем"): persist the front's
        # run_ids so the картотека + monitor can badge the non-dominated
        # configs. study.best_trials exists only for a multi-objective study;
        # each trial carries its card's run_id via the user_attr set at ask time.
        try:
            front = [t.user_attrs.get("run_id") for t in study.best_trials]
            front = [r for r in front if r]
            with open(os.path.join(catalog_dir, "_pareto_front.json"), "w", encoding="utf-8") as f:
                json.dump({"objectives": list(objectives), "run_ids": front}, f)
            print(f"[continuous] Парето-фронт: {len(front)} недоминируемых конфигов "
                  f"по целям {', '.join(objectives)}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"[continuous] не смог записать Парето-фронт: {e!r}", file=sys.stderr)

    if auto_slow_verify and not fail_stats["abort_reason"]:
        # auto fast->slow (#28): at campaign end queue a slow_verify for the
        # winners - the Pareto front for a multi-objective run, else top-N by
        # equity RF. The daemon then runs it (pooled) on the SLOW reference
        # engine -> python_slow cards with chart+trades.
        # NOT queued for an ABORTED campaign (2026-08-11): a campaign that
        # tripped the breaker or the watchdog has no trustworthy winners to
        # verify, and pushing a follow-up ticket into the shared queue is the
        # last thing a failing campaign should do to it. (Before this file's
        # abort fix an aborted campaign never reached this line at all - it
        # hung - so no existing behavior changes here.)
        try:
            from .manager.queue_store import DEFAULT_QUEUE_DIR, QueueStore
            sv_args = {"catalog_dir": catalog_dir,
                       "date_from": date_from.strftime("%Y-%m-%d"),
                       "date_to": date_to.strftime("%Y-%m-%d")}
            if objectives:
                sv_args["pareto"] = True
            else:
                sv_args["top"] = int(auto_slow_verify)
            QueueStore(DEFAULT_QUEUE_DIR).add(type="slow_verify", args=sv_args,
                                              priority=5, note="auto-fast-to-slow")
            print(f"[continuous] авто fast->slow: slow_verify поставлен "
                  f"({'фронт Парето' if objectives else 'топ-' + str(auto_slow_verify)})", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"[continuous] авто fast->slow не поставлен: {e!r}", file=sys.stderr)

    return study, catalog


def _resolve_active_fields(tune_arg: str, tune_ladder: bool) -> tuple[str, ...]:
    """--tune (comma-separated) unioned with LADDER_TUNE_FIELDS when
    --tune-ladder is set, order-preserving and de-duplicated (dict.fromkeys
    keeps first occurrence - a field named in BOTH --tune and the ladder set
    is only sampled once, exactly as if it had only been listed once)."""
    fields = tuple(f.strip() for f in tune_arg.split(",") if f.strip())
    if tune_ladder:
        fields = tuple(dict.fromkeys(fields + LADDER_TUNE_FIELDS))
    return fields


def _build_parser() -> argparse.ArgumentParser:
    """Factored out of main() (2026-07-15) so tests can parse_args() against
    the REAL CLI surface without a subprocess - e.g. verifying a
    manager/task_types.py-built argv is actually accepted (see
    tests/test_manager_task_types.py::test_campaign_ladder_argv_parses)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol")
    parser.add_argument("date_from", help="YYYY-MM-DD")
    parser.add_argument("date_to", help="YYYY-MM-DD")
    parser.add_argument("--n-trials", type=int, default=60)
    parser.add_argument("--timeframe", default="H1")
    parser.add_argument("--use-probe", action="store_true")
    parser.add_argument("--tune", default=",".join(DEFAULT_ACTIVE_FIELDS),
                        help="comma-separated field names to actually sample (Optuna's cost "
                             "scales with how many dimensions a trial samples, not with the "
                             "full catalog size - see config.TUNABLE_FIELDS for everything "
                             "available; most real campaigns vary 2-4 fields). Default is the "
                             "evidence-ranked set from scripts/harvest_optimization_ranges.py's "
                             "n_armed(Y) counts (what the original author most often actually "
                             "optimized): max_lot/lots/mult_start/grid_step, both sides.")
    parser.add_argument("--field-bounds", default=None,
                        help="per-field sampled-range overrides from the GUI parameter picker: "
                             "comma-separated 'field=lo:hi' (e.g. "
                             "'grid_step_base_pips_buy=10:40,lots_base_buy=0.01:0.05'). Replaces the "
                             "AUTHOR_RANGES default for those fields; only generic numeric fields "
                             "honor it (see search_space.suggest_config).")
    parser.add_argument("--field-overrides", default=None,
                        help="baseline value overrides for NON-optimized fields from the GUI picker: "
                             "comma-separated 'field=value' (e.g. 'gap_control=op_stop,"
                             "revers_signal_to_open_first_order=false'). Applied to each trial's config "
                             "after the baseline copy (search_space.suggest_config).")
    # DEFAULT FLIPPED 2026-08-24 (operator decision 23.08, T-139): tiered
    # constructions (step and mult per tier, tier start = knee count of the
    # tier below) are the v2 search space; --no-tune-ladder is the escape
    # back to v1 flat geometry for comparability reruns.
    parser.add_argument("--no-tune-ladder", dest="tune_ladder",
                        action="store_false",
                        help="v1 flat-geometry space: do not sample the "
                             "ladder fields (pre-24.08 campaigns' space)")
    parser.add_argument("--tune-ladder", action="store_true", default=True,
                        help="also sample the 6 static ladder fields (PLAN_CORE §3: "
                             "grid_add_pips_base, grid_level2_start_base, "
                             "grid_level2_add_pips_base, mult_start_base, "
                             "multi_lots_level2_start_base, multi_lots_level2_corr_base - "
                             "buy+sell each, see LADDER_TUNE_FIELDS) on top of whatever "
                             "--tune already lists. Without this flag campaign geometry is "
                             "unchanged and results stay comparable across campaigns "
                             "(LAB_MANUAL.md's Search space section).")
    parser.add_argument("--baseline-symbol", default=None,
                        help="load SupervisorConfig.load_best(this symbol) as the baseline for "
                             "every field NOT in --tune, instead of the EA's shipped defaults - "
                             "explore a few axes around an already-learned config")
    parser.add_argument("--skip-margin-check", action="store_true",
                        help="bypass the margin/balance-sufficiency pre-flight prune entirely - "
                             "every trial proceeds regardless of worst-case margin/floating loss "
                             "(power-user escape hatch, matches supervisor.py's own flag; loud "
                             "warning printed once)")
    parser.add_argument("--skip-validate", action="store_true",
                        help="bypass the cfg.validate() pre-flight prune (the «прунер» - EA field "
                             "validation, e.g. mult_stop<=max_open_orders) so every sampled config "
                             "runs. Distinct from --skip-margin-check (the deposit-sufficiency «Модель»). "
                             "Wasteful (unreachable configs still run) but useful for exploration.")
    parser.add_argument("--skip-dedup", action="store_true",
                        help="disable red-ocean catalog dedup (ROADMAP.md M4) - every trial "
                             "always actually runs, even if a fresh matching result already "
                             "exists in the catalog at the same param_hash+period")
    parser.add_argument("--no-adx-gate", action="store_true",
                        help="disable the ADX trend kill-switch for every trial in this campaign "
                             "(config.SupervisorConfig.use_adx_gate=False) - a REAL off switch, "
                             "not just detuning adx_trend_threshold/adx_release_threshold "
                             "(ROADMAP.md V5). Does not affect vol_ratio-based grid/lot scaling.")
    parser.add_argument("--deposit", type=float, default=10000.0)
    parser.add_argument("--skip-screen", default=None, metavar="ПРИЧИНА",
                        help="обход скрин-ворот Т41 с ПИСЬМЕННОЙ причиной "
                             "(T-065, патч B2): через main() проходит всё "
                             "запускаемое, и пуск сам стоит за воротами; "
                             "тикет возит причину из приёмки автоматически "
                             "(task_types, патч B1)")
    parser.add_argument("--leverage", type=int, default=500)
    parser.add_argument("--grace-period-days", type=int, default=21)
    parser.add_argument("--catalog-dir", default=None)
    parser.add_argument("--max-workers", type=int, default=None)
    parser.add_argument("--direction", choices=["both", "buy", "sell"], default="both")
    parser.add_argument("--remote-host", default=None, help='e.g. "worker@192.0.2.40" - enables mixed local+remote dispatch')
    parser.add_argument("--remote-repo-path", default=None, help="e.g. /home/worker/setka (parent of python_bridge/ on the remote box)")
    parser.add_argument("--remote-python", default="python3")
    parser.add_argument("--remote-cache-dir", default=None)
    parser.add_argument("--remote-max-workers", type=int, default=0)
    parser.add_argument("--check-stop-out", action="store_true",
                         help="detect (and, with --truncate-at-stop-out, act on) a real broker-style "
                              "margin-call/stop-out breach - see engine/stop_out.py")
    parser.add_argument("--account-leverage", type=int, default=500)
    parser.add_argument("--stop-out-level-percent", type=float, default=50.0)
    parser.add_argument("--enable-costs", action="store_true",
                         help="apply swap/commission per engine/costs.py's broker spec values")
    parser.add_argument("--truncate-at-stop-out", action="store_true",
                         help="make the objective/recovery_factor reflect a detected stop-out breach "
                              "(requires --check-stop-out)")
    parser.add_argument("--use-ledger-sweep", action="store_true",
                         help="piggy-bank mode: profit already withdrawn before a breach is not exposed to it")
    parser.add_argument("--force-max-spread", action="store_true",
                         help="'всегда max spread' worst-case stress: clamp every tradeable tick's spread UP to "
                              "the .set's MaxSpread ceiling (never catch a lucky tight spread); wider ticks untouched")
    parser.add_argument("--max-spread-pips", type=float, default=None,
                         help="campaign-wide MaxSpread ceiling in PIPS (default: config default 50 = gate "
                              "effectively off); required for a meaningful --force-max-spread (mode A)")
    parser.add_argument("--spread-pad-pips", type=float, default=0.0,
                         help="жёсткий спред (#18): ADD this many synthetic pips on top of every tick's real "
                              "spread (python-only stress; 0 = off). Composes with --force-max-spread as "
                              "max(real+pad, MaxSpread).")
    parser.add_argument("--enable-swap", action="store_true",
                         help="swap only (tester charges it always) - part of ENGINE_PARITY.md's control recipe")
    parser.add_argument("--enable-commission", action="store_true",
                         help="commission only (this demo tester apparently does NOT charge it)")
    parser.add_argument("--remote-mem-per-worker-mb", type=float, default=None,
                        help="PRIVATE per-worker memory prior for the remote batch_runner "
                             "admission (2026-07-29 gold swap incident): REQUIRED for window "
                             "classes far from the ~1.7GB campaign default (a 4-year gold "
                             "window balloons to 4-6GB per worker, slower than feedback learns)")
    parser.add_argument("--delay-min-ms", type=int, default=50,
                         help="execution delay lower bound; 0 with --delay-max-ms 0 = tester-like instant fills")
    parser.add_argument("--delay-max-ms", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42,
                         help="зерно сэмплера. Кампания ДЕТЕРМИНИРОВАНА: тот же "
                              "символ и то же зерно дают побитово тот же прогон "
                              "(см. PER-SYMBOL SEED DECORRELATION). До 07.08.2026 "
                              "зерно не было выведено в CLI, и повторный запуск "
                              "нельзя было отличить от реплики - контрольный "
                              "прогон Т26 полтора часа пересчитывал те же "
                              "конфиги, совпадающие до шестого знака. Чтобы "
                              "получить НЕЗАВИСИМУЮ реплику, зерно надо менять "
                              "явно")
    parser.add_argument("--sampler", choices=sorted(_SAMPLER_FACTORIES), default="tpe",
                         help="optuna sampler (I1 meta-optimization design, 2026-07-12) - "
                              "'tpe' is the unchanged default; see make_sampler()'s docstring "
                              "and OPTIMIZER_SCALING_DESIGN.md before picking another one")
    parser.add_argument("--objective", default=DEFAULT_SINGLE_OBJECTIVE,
                         choices=sorted(_SINGLE_OBJECTIVES),
                         help="ОДНОцелевой критерий отбора (T-072). Умолчание "
                              "не менялось - equity_recovery_factor, то, что "
                              "кампании оптимизировали всегда. "
                              "income_per_floor - величина, которой судит "
                              "ПРИЁМКА (ликвидационный доход на доллар "
                              "собственного пола конфига); "
                              "income_per_floor_tail - она же, но доход оценён "
                              "медианой под-периода, единственным состоятельным "
                              "оценивателем при alpha ~1.35; passport (T-215) - "
                              "та же величина, но ТОЛЬКО у конфига, прошедшего "
                              "жёсткие критерии паспорта чемпиона (обе ноги, нет "
                              "мёртвой стороны, нет стоп-аута), остальным штраф. "
                              "Разбор - "
                              "docs/FINDINGS.md, python_bridge/objective.py и "
                              "python_bridge/passport_objective.py. "
                              "Игнорируется, когда задан --objectives (>=2 "
                              "целей = фронт Парето)")
    parser.add_argument("--passport-profile", default="lab-4y",
                         help="T-233 п.1-2: ПРОФИЛЬ паспортного судьи для "
                              "--objective passport (scripts/champion_judge.py "
                              "POLICY). lab-4y - паспорт четырёх лет, как было: "
                              "окно >= 1000 дн и монстр ленты внутри окна. "
                              "fold - тот же паспорт на IS-окне фолда: окно по "
                              "длине IS при поле 360 дн, монстр ищется ВНУТРИ "
                              "окна. На окне фолда (548 дн) под lab-4y оба "
                              "оконных критерия отложены судье 4 лет, и "
                              "«паспортная кампания» судит не паспорт")
    parser.add_argument("--objectives", default=None,
                         help="multi-objective (Pareto, #27): comma-separated 2-4 of "
                              "equity_recovery_factor,net_profit,net_profit_liquidation,"
                              "equity_max_drawdown,profit_factor,sharpe_ratio,seismo_score,"
                              "income_per_floor,income_per_floor_tail (T-072),passport (T-215). "
                              "With >=2, the study becomes multi-directional "
                              "(NSGA-II) and marks a Pareto front; <2 = the usual single objective.")
    parser.add_argument("--auto-slow-verify", type=int, default=0,
                         help="fast->slow (#28): at campaign end auto-queue a slow_verify on the "
                              "SLOW reference engine for the top-N winners (or the Pareto front when "
                              "--objectives is set). 0 = off.")
    parser.add_argument("--stall-timeout-min", type=float, default=_STALL_TIMEOUT_MIN_DEFAULT,
                         help="страховочный сторож живучести (11.08.2026): если НИ ОДИН трейл "
                              "не завершился (успех, отказ, отсев или переиспользование из "
                              "картотеки) за столько минут, кампания пишет причину и выходит "
                              f"с ненулевым кодом {_WATCHDOG_EXIT_CODE}, а не висит, занимая "
                              "слот очереди. По умолчанию "
                              f"{_STALL_TIMEOUT_MIN_DEFAULT:.0f} мин - это >2x самого долгого "
                              "НАБЛЮДАВШЕГОСЯ честного трейла (1ч48м на op_stop-лестнице "
                              "GBPUSD; золото fold6, 4 года, $1M: до 4344 с). 0 = выключить")
    parser.add_argument("--personal", action="store_true",
                         help="\"личный прогон\" (2026-07-12): trials default to visibility="
                              "\"personal\" (held out of the shared catalog) unless red-ocean - "
                              "see optimize()'s personal= docstring")
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    # T-144: refuse an MSYS-mangled --remote-repo-path BEFORE any work. The
    # quiet alternative is a FAILSAFE fallback to local-only minutes later.
    _mangle = _mangled_remote_path_reason(getattr(args, "remote_repo_path", None))
    if _mangle:
        print(f"ОТКАЗ ЗАПУСКА (T-144): --remote-repo-path "
              f"{args.remote_repo_path!r} выглядит исковерканным: {_mangle}.\n"
              f"Так делает Git Bash (MSYS) с POSIX-путями в argv. Запускайте "
              f"кампании из PowerShell (правило LAB_MANUAL), либо передайте "
              f"настоящий путь фермы вида /home/worker/setka.",
              file=sys.stderr, flush=True)
        raise SystemExit(2)

    # ВОРОТА Т41 НА ПУСКЕ (T-065, патч B2): через main() проходит ВСЁ
    # запускаемое вообще - руки, тикеты очереди, replay boot_recovery.
    # Решение о пороге живёт в manager.launch_gates; здесь один вызов
    # (только скрин: ack ворот пола принимается на приёмке и в argv не
    # переезжает - см. check_screen_only) и отказ ДО какой-либо работы.
    # Сломанные ворота не имеют права ронять пуск (fail-open, тот же
    # предохранитель, что у приёмки тикета).
    try:
        from python_bridge.manager import launch_gates as _G
        _verdicts = _G.check_screen_only(args.symbol,
                                         skip_screen=args.skip_screen)
        for _line in _G.format_lines(_verdicts, _G.enforcing()):
            print(_line, file=sys.stderr, flush=True)
        if _G.enforcing() and any(v.blocks for v in _verdicts):
            raise SystemExit(2)
    except SystemExit:
        raise
    except Exception as _exc:                               # noqa: BLE001
        print(f"[ВОРОТА] СБОЙ на пуске ({_exc.__class__.__name__}: "
              f"{str(_exc)[:160]}) - продолжаю без проверки (fail-open)",
              file=sys.stderr, flush=True)

    catalog_dir = args.catalog_dir or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "run_catalog", args.symbol,
    )

    # Power-loss fail-safe (task #25): while a campaign runs, a marker file
    # holds the exact relaunch command. scripts/boot_recovery.ps1 finds it
    # after an unexpected reboot and relaunches the campaign, which resumes
    # from the optuna journal. Removed ONLY on clean completion - a crash
    # leaves it in place on purpose.
    # пер-кампанийный маркер (изоляция, прожиг 2026-07-09): раньше был один
    # _ACTIVE_CAMPAIGN.json на все кампании - параллельные перезаписывали
    # друг друга и после сбоя восстанавливалась только последняя.
    # boot_recovery.ps1 обходит ВСЕ маркеры _ACTIVE_CAMPAIGN*.json.
    marker_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "run_catalog",
        f"_ACTIVE_CAMPAIGN_{_campaign_token(catalog_dir)}.json")
    os.makedirs(os.path.dirname(marker_path), exist_ok=True)
    with open(marker_path, "w", encoding="utf-8") as f:
        json.dump({
            # module launch, NOT sys.argv[0] (a .py path breaks the package's
            # relative imports when re-executed - proven 2026-07-09 17:42)
            "launch": [sys.executable, "-m", "python_bridge.optimize_supervisor_config_fast",
                       *sys.argv[1:]],
            "cwd": os.getcwd(),
            "catalog_dir": os.path.abspath(catalog_dir),
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "pid": os.getpid(),
        }, f, indent=1)

    study, catalog = optimize(
        symbol=args.symbol,
        date_from=datetime.strptime(args.date_from, "%Y-%m-%d"),
        date_to=datetime.strptime(args.date_to, "%Y-%m-%d"),
        n_trials=args.n_trials,
        catalog_dir=catalog_dir,
        timeframe=args.timeframe,
        use_probe=args.use_probe,
        deposit=args.deposit,
        leverage=args.leverage,
        grace_period_days=args.grace_period_days,
        max_workers=args.max_workers,
        direction=args.direction,
        seed=args.seed,
        remote_host=args.remote_host,
        remote_repo_path=args.remote_repo_path,
        remote_python=args.remote_python,
        remote_cache_dir=args.remote_cache_dir,
        remote_max_workers=args.remote_max_workers,
        remote_mem_per_worker_mb=args.remote_mem_per_worker_mb,
        check_stop_out=args.check_stop_out,
        account_leverage=args.account_leverage,
        stop_out_level_percent=args.stop_out_level_percent,
        enable_costs=args.enable_costs,
        truncate_at_stop_out=args.truncate_at_stop_out,
        use_ledger_sweep=args.use_ledger_sweep,
        enable_swap=args.enable_swap,
        enable_commission=args.enable_commission,
        delay_min_ms=args.delay_min_ms,
        delay_max_ms=args.delay_max_ms,
        active_fields=_resolve_active_fields(args.tune, args.tune_ladder),
        baseline=SupervisorConfig.load_best(args.baseline_symbol) if args.baseline_symbol else None,
        field_bounds=_parse_field_bounds(args.field_bounds),
        field_overrides=_parse_field_overrides(args.field_overrides),
        skip_margin_check=args.skip_margin_check,
        skip_validate=args.skip_validate,
        use_adx_gate=not args.no_adx_gate,
        force_max_spread=args.force_max_spread,
        spread_pad_pips=args.spread_pad_pips,
        max_spread_pips=args.max_spread_pips,
        skip_dedup=args.skip_dedup,
        sampler_name=args.sampler,
        personal=args.personal,
        objectives=_parse_objectives(args.objectives),
        objective_name=args.objective,
        passport_profile=args.passport_profile,
        auto_slow_verify=args.auto_slow_verify,
        stall_timeout_min=args.stall_timeout_min,
    )

    try:
        os.remove(marker_path)
    except OSError:
        pass

    completed = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    print(f"\n{len(study.trials)} trials total, {len(completed)} completed.")
    # T-072: сколько испытаний целевая функция приёмки НЕ смогла посчитать.
    # Ноль - обычное состояние; не ноль означает, что часть ранжировки стоит на
    # штрафах, а не на измерении, и знать это надо ДО того, как из каталога
    # выберут чемпиона.
    if _gate_unavailable["n"]:
        print(f"[objective] БЕЗ ЦЕЛЕВОЙ ФУНКЦИИ ПРИЁМКИ: "
              f"{_gate_unavailable['n']} испытаний; причины: "
              + "; ".join(f"{k} x{v}" for k, v in
                          sorted(_gate_unavailable["reasons"].items(),
                                 key=lambda kv: -kv[1])), file=sys.stderr)
    # T-215 п.3: сколько испытаний срезал паспорт и за что. Ноль отказов здесь
    # - это УТВЕРЖДЕНИЕ («ворота стояли и никого не срезали»), а не отсутствие
    # ворот, поэтому строка печатается всегда, когда критерий паспортный.
    if args.objective == "passport" or "passport" in (_parse_objectives(args.objectives) or ()):
        from python_bridge import passport_objective as _po
        print(_po.summary_line(), file=sys.stderr)
    # Сколько карточек дедупликация НЕ смогла переиспользовать под текущим
    # критерием. Это не ошибка, а цена дефекта записи (T-073), и она обязана
    # быть видимой: иначе кампания молча считает то, что должна была взять
    # готовым, и выглядит просто медленной.
    print(f"[objective] переиспользуемых карточек отвергнуто как несчитаемых: "
          f"{_reuse_rejected['n']}"
          + ("; причины: " + "; ".join(
              f"{k} x{v}" for k, v in
              sorted(_reuse_rejected["reasons"].items(),
                     key=lambda kv: -kv[1]))
             if _reuse_rejected["reasons"] else ""), file=sys.stderr)
    if completed:
        try:
            best = study.best_trial  # single-objective only
            print(f"Best objective: {best.value:.4f}")
            print(f"Best params: {json.dumps(best.params, indent=2)}")
            # T-139: a champion take below 5 pips must not be read as money
            # without its cost share printed beside it.
            for line in _tiny_take_cost_lines(args.symbol, best.params):
                print(line, flush=True)
        except (RuntimeError, ValueError):
            # multi-objective study has no single best - report the Pareto front
            print(f"Pareto front: {len(study.best_trials)} non-dominated trials")
        # T-146: the edge detector's AUTOMATIC caller is the campaign's own
        # final report (an instrument nothing calls equals no instrument).
        # Best-effort: a broken report must not fail a finished campaign.
        try:
            _rep = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts", "band_edge_report.py")
            print(f"\n[bands] края полос по топу каталога "
                  f"(band_edge_report, T-146):", flush=True)
            subprocess.run([sys.executable, "-X", "utf8", _rep, catalog_dir,
                            "--top", "25"], timeout=600)
        except Exception as _exc:                           # noqa: BLE001
            print(f"[bands] band_edge_report не отработал "
                  f"({_exc.__class__.__name__}: {str(_exc)[:120]})",
                  file=sys.stderr, flush=True)
    print(f"Catalog: {catalog_dir}")

    # LOUD failure exit (2026-07-28, the fold0 burn): a campaign that
    # completed NOTHING (or tripped the mass-fail circuit breaker) must not
    # exit 0 - the manager daemon marks rc!=0 tickets "failed", which is what
    # the queue, the WF driver and the operator actually see.
    reason = _failure_reason(study.user_attrs.get("abort_reason"),
                             len(completed), len(study.trials))
    if reason:
        print(f"CAMPAIGN FAILED: {reason}", file=sys.stderr, flush=True)
        # the same channel as _voice_alert (T-483: text to assistant, voice as its fallback), crit - nothing was computed
        _voice_alert(f"Кампания {os.path.basename(catalog_dir)} провалилась: "
                     f"ни одного успешного трейла. Нужно ваше внимание.", severity="crit")
        sys.exit(2)


if __name__ == "__main__":
    main()
