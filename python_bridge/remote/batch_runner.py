"""Batch driver that runs ON the remote box itself: one SSH session in,
then a local ProcessPoolExecutor fans the configs out across N slots with
continuous per-slot dispatch (a slot picks the next config the moment it
frees up - the "no wave joins" scheduling the 2026-07-09 recompute asked
for, without opening N SSH connections).

Born from a real failure: 28 simultaneous ssh/scp logins (one per remote
slot, per-job) wedged sshd/PAM - 28 authenticated `sshd: worker@notty` sessions
sat for 11+ minutes without their exec channels ever spawning the command
(auth.log showed the logind session churn; remote/README.md's MaxStartups
caveat, now with data). One session + a remote-local pool sidesteps the
whole class.

Usage (invoked over ssh by scripts/recompute_top.py):
    python3 -m python_bridge.remote.batch_runner <configs_dir> <out_dir>
        <symbol> <date_from> <date_to> --max-workers 28 [worker flags...]

Every <configs_dir>/*.json becomes one remote_worker subprocess; its stdout
payload is written to <out_dir>/<name>.result.json (last line = the payload,
same contract as remote_worker itself). Progress lines go to stdout so the
dispatching side can stream them - AND to <out_dir>/progress.log (2026-07-13,
see below), since stdout alone only exists as long as the ssh pipe carrying
it stays up.

Real incident (2026-07-13): a wide-window (2022-06-today) batch dispatched
in PLAIN (non-watch) mode via 32 --max-workers had NO resource awareness
at all - ThreadPoolExecutor just launches max_workers concurrent jobs
immediately, no memory/CPU check ever. Against this window's real
~5.5-20GB-per-job footprint and FARMNODE's 48GB RAM, the box swapped hard
enough that even NEW ssh connections stopped completing their handshake
(ping still worked - only sshd was starved) and did not recover in over an
hour, needing a physical power cycle. Two fixes:
1. Plain mode is now GONE - every call goes through the watch-mode loop
   below (real adaptive CPU/memory admission), even for a one-shot finite
   batch: stage every config up front, drop a file named STOP right after,
   and watch mode drains its queue and exits exactly like a plain batch
   would, just with real admission control.
2. MEM_PER_WORKER_MB (was hardcoded 1700, calibrated on 1-24 month
   campaign trials) is now a --mem-per-worker-mb override - a caller
   dispatching a very different window size (this project's own
   scripts/complete_cards_batch.py, for one) MUST pass a figure based on
   one real measured job for ITS window, not trust the 1.7GB campaign-era
   default, which would itself have under-reserved by ~3x against this
   window's real footprint."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor


def refill_budget(active: int, allow: int, high_water: int,
                  ramp: int = 2) -> int:
    """Сколько воркеров можно допустить в ЭТОМ обороте цикла.

    ЗАЧЕМ ОТДЕЛЬНАЯ ВЕЛИЧИНА, замер 31.08 на живой кампании. Ограничитель
    разгона стоял безусловным: не более +2 допусков за оборот, против
    инцидента со свопом 29.07 (16 золотых воркеров раздулись разом до
    обратной связи). Расчёт был на разгон за 30-60 секунд.
    Но задания коротки - 16.4 секунды, - и флот НИКОГДА не разгоняется: он
    всё время лишь ЗАМЕЩАЕТ закончившихся, и равновесие садится там, где
    скорость допуска равна скорости завершения. Измерено: 22 задания в
    минуту, средний флот 6 воркеров при разрешённых 48 и 120 ядрах. Отсюда
    оборот цикла 5.5 секунды вместо задуманной одной, и +2 за оборот дают
    потолок пропускной способности в ВОСЬМУЮ часть фермы.

    РАЗЛИЧЕНИЕ, которое всё чинит: ограничитель обязан сдерживать РОСТ флота
    выше уже проверенного уровня, а не ЗАМЕЩЕНИЕ закончившихся. Слот, на
    котором только что отработал воркер, уже доказал, что память на этом
    размере флота есть - занять его снова не значит рискнуть. Поэтому
    возврат к достигнутому максимуму свободен, а выше него - прежние +2.
    Защита 29.07 цела: `allow` продолжает считаться по живой памяти каждый
    оборот, и при раздувании он падает, а вместе с ним и min(allow, hw).
    """
    refill = max(0, min(allow, high_water) - max(0, active))
    return max(0, refill + max(0, ramp))


def memory_worker_cap(total_mb: float, per_worker_mb: float, fraction: float = 0.80,
                      shared_mb: float = 0.0) -> int:
    """Max concurrent workers that fit while reserving each worker's
    estimate against TOTAL ram (not live-available) and leaving (1-fraction)
    of ram for the OS + tick-mmap page cache. See _allowance's comment for
    the 2026-07-19 swap-thrash incident this shape prevents.

    shared_mb (2026-07-28, user: "при 40 воркерах RAM максимум 60%, шейпер
    посмелее"): the tick window is ONE physical mmap block shared by every
    worker on the box, but each worker's measured peak RSS counts the
    shared pages it touched as its own - so a raw-RSS estimate double-
    counts the block N times and strands half the ram. The caller passes
    the known shared-block size (tick_count x 24 bytes: times/bid/ask
    float64+datetime64); it is budgeted ONCE, and per_worker_mb here must
    then be the PRIVATE estimate (peak minus the shared block)."""
    budget = total_mb * fraction - shared_mb
    return max(1, int(budget / max(per_worker_mb, 1.0)))


def update_mem_estimate(current_mb: float, observed_peak_mb: float,
                        margin: float = 1.15,
                        worst_seen_mb: float = 0.0,
                        recent: list | None = None,
                        keep: int = 20,
                        quantile: float = 0.9) -> tuple[float, float]:
    """FEEDBACK memory calibration (2026-07-26 OOM-storm fix + same-day
    underload fix): the per-worker estimate must never be a trusted constant
    again - in EITHER direction. The caller's figure is a PRIOR; real
    observed peaks replace it:

      estimate := max(worst observed peak so far, this peak) x margin

    Converges DOWN from a pessimistic prior (the 46GB/120-core FARMNODE sat at
    6 slots on a worst-case 6.1GB prior while typical jobs peaked 2-3GB -
    ~5% CPU), converges UP from an optimistic one (the 900MB thin-data-era
    prior admitted ~30 workers with a real 6GB peak - OOM storm), and never
    drops below the worst peak actually seen this session. Returns
    (new_estimate_mb, new_worst_seen_mb).

    ПАМЯТЬ ВОРКЕРА - ВЕЛИЧИНА НЕПОСТОЯННАЯ (13.09.2026, требование оператора:
    «чтобы опять не нарезать память крупными кусками, которые будут стоять
    незаполненными»). Правило выше берёт ХУДШИЙ пик за всю сессию как вечный пол:
    одно тяжёлое задание - и каждый следующий воркер оплачивается по нему, хотя
    типовой держит втрое меньше. Замер 13.09: приватных 1 597 МБ при пике RSS 6 431,
    и разница - общие страницы, которые с новым воркером не дорожают.
    Поэтому при переданном `recent` цена считается по СКОЛЬЗЯЩЕМУ высокому квантилю
    последних наблюдений: тяжёлое задание поднимает цену, пока оно свежо, и отпускает
    её по мере накопления обычных. Что НЕ меняется: кил по-прежнему взлетает сразу
    (у вызывающего), а нижний предел цены и кап cgroup стоят там же, где стояли -
    защита от беглеца остаётся событийной, а не средней.
    Без `recent` поведение прежнее: старый вызывающий ничего не замечает."""
    if observed_peak_mb and observed_peak_mb > 0:
        worst = max(worst_seen_mb, observed_peak_mb)
        if recent is not None:
            recent.append(float(observed_peak_mb))
            del recent[:-keep]
            ordered = sorted(recent)
            idx = min(len(ordered) - 1, int(len(ordered) * quantile))
            return ordered[idx] * margin, worst
        return worst * margin, worst
    return (max(current_mb, worst_seen_mb * margin) if worst_seen_mb else current_mb,
            worst_seen_mb)


def slice_events() -> dict | None:
    """memory.events СЛАЙСА воркеров - счётчики, пережившие смерть скоупа.

    ПОЧЕМУ СЛАЙС, А НЕ СКОУП (проверено на живой ферме 16.09). Скоуп воркера
    называется run-<хэш>.scope, а не по имени задания, и systemd убирает его,
    как только последний процесс вышел: к моменту разбора смерти читать там
    уже нечего. Слайс nevod-workers.slice стоит всё время и копит те же
    счётчики, поэтому РАЗНИЦА его счётчиков до и после смерти отвечает на
    вопрос "была ли это память" без гонки.
    """
    try:
        uid = os.getuid()                                  # только Linux-ферма
    except AttributeError:
        return None
    from python_bridge.remote import memcap
    path = ("/sys/fs/cgroup/user.slice/user-%d.slice/user@%d.service/"
            "nevod.slice/%s/memory.events" % (uid, uid, memcap.SLICE))
    try:
        out = {}
        with open(path) as f:
            for line in f:
                k, _, v = line.strip().partition(" ")
                if k and v.isdigit():
                    out[k] = int(v)
        return out or None
    except OSError:
        return None


def events_delta(before: dict | None, after: dict | None) -> dict:
    """Прирост счётчиков; отсутствие замера - пустой словарь, а не нули."""
    if not before or not after:
        return {}
    return {k: after.get(k, 0) - before.get(k, 0) for k in after}


def classify_worker_death(returncode: int, stderr_tail: str,
                          delta: dict | None = None) -> str | None:
    """Отличить УБИТОГО воркера от обычной ошибки - и сказать, ПО ЧЕМУ убит.

    2026-07-26: воркеры, убитые OOM, оставляли rc=-9 и один баннер в stderr -
    записывались как невнятные 'errors' и разбирались руками часами.

    16.09.2026 (T-327 п.2): прежняя редакция на любой отрицательный код писала
    "OOM killer suspected" - ДОГАДКУ, и пул на её основании поднимал цену слота.
    В инциденте того же дня догадка была ЛОЖНОЙ: воркеров резал не OOM-killer, а
    собственный memory.high их скоупа (461 171 событие торможения при memory.max
    2 410 МБ), и подъём цены лечил не ту болезнь. Теперь причина берётся из
    РАЗНИЦЫ memory.events слайса воркеров, а когда замера нет - так и говорится.
    Возвращает причину для убитого воркера, None для обычного отказа.
    """
    killed = returncode < 0 or returncode == 137
    if not killed:
        low = (stderr_tail or "").lower()
        if "memoryerror" in low or "cannot allocate memory" in low:
            return "MemoryError in worker"
        return None
    sig = -returncode if returncode < 0 else 9
    if delta:
        oom = int(delta.get("oom_kill", 0) or 0)
        mx = int(delta.get("max", 0) or 0)
        hi = int(delta.get("high", 0) or 0)
        if oom > 0:
            return ("killed by signal %d: OOM inside the cgroup (oom_kill +%d, "
                    "max +%d, high +%d)" % (sig, oom, mx, hi))
        if mx > 0:
            return ("killed by signal %d: hit memory.max (+%d), no oom_kill "
                    "(high +%d)" % (sig, mx, hi))
        return ("killed by signal %d OUTSIDE the memory limit: slice counters "
                "did not move (oom_kill 0, max 0, high +%d) - do NOT raise the "
                "slot price on this" % (sig, hi))
    return ("killed by signal %d, cause NOT established (memory.events "
            "unreadable)" % sig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("configs_dir")
    ap.add_argument("out_dir")
    ap.add_argument("symbol")
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    # Потолок берётся ИЗ МАШИНЫ, а не из константы (17.08.2026). Прежние 28
    # были подобраны под FARMNODE с 46 ГБ, где потолок не связывал вовсе -
    # связывал предел по памяти. После апгрейда до 188 ГиБ связывать стал он,
    # причём одинаково на коробке о 120 потоках и на ноутбуке о четырёх.
    # Обоснование числа 48 и замер, которым оно получено, - в комментарии у
    # RemoteSpec.max_workers (dispatch.py). Здесь та же величина, но урезанная
    # по ядрам, чтобы запуск руками на маленькой машине не просил невозможного.
    ap.add_argument("--max-workers", type=int,
                    default=max(4, min((os.cpu_count() or 4) - 2, 48)))
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--watch", action="store_true",
                    help="continuous mode (task #15): keep scanning configs_dir for new "
                         "*.json until a file named STOP appears there - a campaign feeds "
                         "configs one at a time over ONE ssh session instead of per-slot "
                         "logins (28 simultaneous logins wedged sshd/PAM on 2026-07-09). "
                         "Without this flag, configs_dir is scanned exactly ONCE up front "
                         "(a one-shot finite batch) - but still drains through the SAME "
                         "adaptive admission loop below (2026-07-13 fix), not a bare "
                         "unthrottled ThreadPoolExecutor.")
    ap.add_argument("--job-timeout", type=int, default=1800,
                     help="per-job subprocess timeout, seconds - year-long windows "
                          "outlive the old hardcoded 1800s (2026-07-19)")
    ap.add_argument("--mem-per-worker-mb", type=float, default=None,
                     help="calibrated on 1-24 month campaign trials - a caller dispatching "
                          "a very different window size MUST override this with a figure "
                          "based on one real measured job's peak RSS for ITS window, or "
                          "admission will under- or over-reserve (2026-07-13: the untouched "
                          "1700 default would have under-reserved ~3x against a 2022-06-today "
                          "window's real ~5.5GB/job footprint).")
    ap.add_argument("--lease-timeout-sec", type=float, default=0.0,
                     help="controller-liveness lease (2026-07-20 orphan fix): if >0, the "
                          "controller refreshes <configs_dir>/LEASE; once that file has been "
                          "seen, a mtime older than this many seconds means the controller "
                          "died (its python was hard-killed, so its finally-cleanup never ran "
                          "and - on Windows - the ssh child never propagated SIGHUP here). The "
                          "watch loop then shuts down its pool and exits instead of orphaning. "
                          "0 = disabled (a one-shot/manual batch with no controller).")
    args, worker_flags = ap.parse_known_args()
    # parse_known_args keeps a literal "--" separator in the unknown list -
    # forwarding it makes the worker's argparse treat every flag after it
    # as a positional ("unrecognized arguments", the first batch's failure)
    worker_flags = [f for f in worker_flags if f != "--"]

    os.makedirs(args.out_dir, exist_ok=True)
    t0 = time.time()

    # Local progress log (2026-07-13): stdout only ever reaches the CALLING
    # machine as long as the ssh pipe carrying it stays alive - when FARMNODE
    # went unresponsive under memory pressure, every line of progress
    # vanished with the dead connection, leaving no way to tell how far the
    # run got. Tee everything here too, so a dropped ssh session still
    # leaves a forensic trail ON this box.
    progress_path = os.path.join(args.out_dir, "progress.log")
    progress_f = open(progress_path, "a", buffering=1)  # noqa: SIM115 - lives for the whole run
    _fail_count = [0]  # mutable cell for run_one (threads) - see FAIL detail surfacing

    def _log(msg: str) -> None:
        print(msg, flush=True)
        progress_f.write(msg + "\n")

    def run_one(name: str) -> tuple[str, bool, float]:
        cfg_path = os.path.join(args.configs_dir, name)
        # Multi-symbol batches (2026-07-19, user request: "не по очереди
        # тикер за тикером, а грузить все машины"): a job json may embed
        # its OWN symbol/window as __symbol__/__date_from__/__date_to__
        # keys - remote_worker's SupervisorConfig construction filters
        # unknown keys out by dataclass fields, so the SAME file serves as
        # both the cfg and the routing metadata. Absent keys fall back to
        # the session-level positional args (bit-compatible with every
        # pre-existing single-symbol campaign).
        job_symbol, job_from, job_to = args.symbol, args.date_from, args.date_to
        try:
            with open(cfg_path, encoding="utf-8") as jf:
                meta = json.load(jf)
            job_symbol = meta.get("__symbol__", job_symbol)
            job_from = meta.get("__date_from__", job_from)
            job_to = meta.get("__date_to__", job_to)
        except Exception:  # noqa: BLE001 - malformed json fails in the worker with a real error
            pass
        cmd = [args.python, "-m", "python_bridge.remote.remote_worker",
               cfg_path, job_symbol, job_from, job_to, *worker_flags]
        # KERNEL-ENFORCED ORPHAN PREVENTION (2026-08-08). NEVOD_PARENT_PID
        # below gives the worker a way to notice a dead parent, but only
        # where it looks - and it does not look during a 10-30 min engine
        # pass (see the namespace-cleanup comment further down). That hole
        # cost nine orphaned workers and 85% farm I/O this morning. The shim
        # arms PR_SET_PDEATHSIG and then execs, so argv stays the worker's
        # own and every command-line matcher downstream is unaffected.
        if sys.platform.startswith("linux"):
            cmd = [args.python, "-m", "python_bridge.remote._pdeath", *cmd]
        t = time.time()
        out_path = os.path.join(args.out_dir, name.replace(".json", ".result.json"))
        tmp_path = out_path + ".tmp"
        env = {**os.environ, "NEVOD_PARENT_PID": str(os.getpid())}  # orphan self-reaping
        # СЧЁТЧИКИ ПАМЯТИ ДО ЗАПУСКА: разбор смерти сравнит их с теми, что после,
        # и скажет причину замером, а не догадкой (T-327 п.2).
        ev_before = slice_events()
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=args.job_timeout,
                                 env=env)
        except subprocess.TimeoutExpired:
            # ONE slow job must not take the pool down with it. Before this
            # (2026-07-23 night) a single year-long op_stop job that ran past
            # --job-timeout raised out of the worker thread and killed the
            # whole run: 17 of 97 jobs were simply never executed, and the
            # failure was only visible as a traceback at the end of the log.
            with open(tmp_path, "w") as f:
                json.dump({"error": f"timeout after {args.job_timeout}s"}, f)
            os.replace(tmp_path, out_path)
            return name, False, time.time() - t
        with open(tmp_path, "w") as f:
            if res.returncode != 0:
                death = classify_worker_death(
                    res.returncode, res.stderr or "",
                    events_delta(ev_before, slice_events()))
                if death:
                    # a KILL is a resource event, not a config error - record it
                    # honestly AND feed it back to admission (see _on_worker_killed)
                    avail = _avail_mb()
                    json.dump({"error": f"{death}; MemAvailable={avail:.0f}MB at reap",
                               "killed": True}, f)
                    _on_worker_killed(name, death)
                else:
                    json.dump({"error": (res.stderr or "")[-2000:]}, f)
                    # SURFACE the error (2026-07-28, the fold0 burn: 107 FAILs
                    # logged as bare "FAIL <name> (1s)" while the shared root
                    # cause sat in result files nobody read until a manual
                    # repro hours later). First failure + every 25th: one
                    # line of actual stderr into the progress stream.
                    _fail_count[0] += 1
                    if _fail_count[0] == 1 or _fail_count[0] % 25 == 0:
                        _tail = [ln.strip() for ln in (res.stderr or "").strip().splitlines() if ln.strip()]
                        _log(f"[batch] FAIL detail (#{_fail_count[0]}): "
                             f"{(_tail[-1] if _tail else '(empty stderr)')[:300]}")
            else:
                payload_line = res.stdout.strip().splitlines()[-1]
                f.write(payload_line)
                # FEEDBACK calibration: ratchet the admission estimate to the
                # worst real peak seen this session (2026-07-26 OOM-storm fix).
                # tick_count rides along so the shared mmap block can be
                # separated out of the RSS peak (see memory_worker_cap).
                try:
                    _pl = json.loads(payload_line)
                    peak = float(_pl.get("peak_memory_mb") or 0)
                    _on_worker_peak(peak, int(_pl.get("tick_count") or 0))
                except Exception:  # noqa: BLE001 - a payload without a peak is fine
                    pass
        # atomic publish - the campaign's poller must never fetch a
        # half-written result
        os.replace(tmp_path, out_path)
        return name, res.returncode == 0, time.time() - t

    # ADAPTIVE slot count (2026-07-09, the user's MT5-tester policy;
    # widened 2026-07-13 to cover the one-shot/non-watch case too, see
    # module docstring): --max-workers is the CEILING, the actual number
    # of in-flight workers breathes with the box's real load - a couple
    # of cores stay reserved, a new worker starts only while the
    # NEIGHBOURS' cpu (total minus our ~1 core/worker) and available RAM
    # leave room, so a foreign app on the FARMNODE is yielded to by simply
    # not replacing finished workers.
    try:
        import psutil
        psutil.cpu_percent(interval=None)  # prime
    except ImportError:
        psutil = None
    RESERVE_CORES = 2
    # LIVE estimate (2026-07-26): starts from the caller's figure but is a
    # mutable cell ratcheted UP by real observed peaks and by kill events -
    # never again a trusted constant (the 900MB-vs-6GB OOM storm).
    # --mem-per-worker-mb given explicitly = the caller KNOWS this window
    # class (2026-07-29 third-swap-narrowly-avoided): the prior becomes
    # AUTHORITATIVE - the live dyn_cap upside (built against underload on
    # LIGHT jobs) must not out-vote it on ballooning heavy jobs whose real
    # peak arrives 10-30min later than admission. No flag = old behavior
    # (1700 default prior + hybrid upside).
    _prior_authoritative = args.mem_per_worker_mb is not None
    if args.mem_per_worker_mb is None:
        args.mem_per_worker_mb = 1700.0
    # SHARED-BLOCK SEED (2026-07-29 06:50, fourth gold exhaustion): before
    # the FIRST trial completes (hours on heavy windows) the feedback knows
    # nothing about the shared tick-mmap block, so the static cap admits
    # budget/private = 7-8 workers where (budget - 7.2GB shared)/private = 5
    # actually fit. The runner can measure the block up front: the window's
    # .times/.bid/.ask sidecars sit in its own cache dir. Seed shared_mb
    # from the largest times.npy of this symbol x3 before the first
    # admission cycle.
    _seed_shared = 0.0
    try:
        _cd = None
        for _i, _f in enumerate(worker_flags):
            if _f == "--cache-dir" and _i + 1 < len(worker_flags):
                _cd = worker_flags[_i + 1]
        if _cd and os.path.isdir(_cd):
            import glob as _glob
            _sizes = [os.path.getsize(p) for p in
                      _glob.glob(os.path.join(_cd, f"{args.symbol}_*.parquet.times.npy"))]
            if _sizes:
                _seed_shared = max(_sizes) * 3 / (1024 * 1024)
    except OSError:
        pass
    mem_state = {"per_worker_mb": args.mem_per_worker_mb, "worst_seen_mb": 0.0, "kills": 0,
                 # shared tick-mmap block accounting (2026-07-28 "шейпер
                 # посмелее"): the block is physical ONCE regardless of
                 # worker count; per-worker admission runs on the PRIVATE
                 # remainder. Grows monotonically to the largest window seen.
                 "shared_mb": _seed_shared}
    _SHARED_BYTES_PER_TICK = 24  # times(8) + bid(8) + ask(8), mmap sidecars
    _mem_lock = __import__("threading").Lock()

    def _avail_mb() -> float:
        if psutil is None:
            return float("inf")
        return psutil.virtual_memory().available / (1024 * 1024)

    def _on_worker_peak(peak_mb: float, tick_count: int = 0) -> None:
        with _mem_lock:
            shared = tick_count * _SHARED_BYTES_PER_TICK / (1024 * 1024)
            if shared > mem_state["shared_mb"]:
                mem_state["shared_mb"] = shared
            # private = measured peak minus the shared block this job mapped;
            # floor at 300MB (interpreter+engine base) so a tiny window can't
            # talk the estimate down to nothing.
            private = max(300.0, peak_mb - shared) if peak_mb > 0 else 0.0
            new, worst = update_mem_estimate(mem_state["per_worker_mb"], private,
                                             worst_seen_mb=mem_state["worst_seen_mb"])
            if _prior_authoritative and new < args.mem_per_worker_mb:
                # SURVIVOR BIAS (2026-07-29 06:30, third gold exhaustion):
                # light configs finish FIRST and their modest peaks talked
                # the estimate down to ~2.9GB, admission re-inflated the
                # fleet to 8-9, and the heavy op_stop monsters - hours from
                # reporting - ballooned into 46/46+swap-full. An explicit
                # caller prior is a FLOOR as well as a ceiling: feedback may
                # only push it UP (kill escalation), never down.
                new = args.mem_per_worker_mb
            if abs(new - mem_state["per_worker_mb"]) > 1.0:
                _log(f"[batch] memory feedback: worker peaked {peak_mb:.0f}MB "
                     f"(shared block {shared:.0f}MB -> private {private:.0f}MB, worst "
                     f"{worst:.0f}) - admission estimate {mem_state['per_worker_mb']:.0f} "
                     f"-> {new:.0f}MB/worker private")
            mem_state["per_worker_mb"] = new
            mem_state["worst_seen_mb"] = worst

    def _on_worker_killed(name: str, death: str) -> None:
        # a kill means the CURRENT estimate under-reserved: escalate hard
        # (x1.5) so the very next admission cycle sheds slots, instead of
        # feeding the OOM killer a steady stream of victims. The escalated
        # figure is also pinned as worst_seen so a subsequent LIGHT job's
        # feedback cannot immediately talk the estimate back down.
        with _mem_lock:
            mem_state["kills"] += 1
            new = mem_state["per_worker_mb"] * 1.5
            _log(f"[batch] !! {name}: {death} (kill #{mem_state['kills']}) - "
                 f"admission estimate {mem_state['per_worker_mb']:.0f} -> {new:.0f}MB")
            mem_state["per_worker_mb"] = new
            mem_state["worst_seen_mb"] = max(mem_state["worst_seen_mb"], new / 1.15)
    # Fraction of TOTAL ram the pool may reserve; the rest is left for the
    # OS AND the tick-mmap page cache (the working set every worker streams
    # its ticks from - see docs/RESOURCE_SCHEDULING_PLAN.md). 0.85 on 46GB
    # leaves ~7GB, above a multi-symbol year set's ~6GB working set so it
    # stays resident instead of being evicted into swap. With the campaign's
    # 1.1x calib margin this admits ~11 year-workers (real peak 3.3GB, so
    # actual use ~36GB of 48, ~12GB genuinely free - the reservation is
    # deliberately looser than real to protect denser-grid configs).
    MEM_FRACTION = 0.85

    # Floor of LIVE MemAvailable below which NO new worker starts regardless
    # of the static math (2026-07-26): when the estimate is still wrong-low
    # (first jobs of a new data vintage), already-running workers BALLOON and
    # available memory shows it - this floor stops the bleeding before the
    # OOM killer does. 6GB ~ one dense-year worker + page-cache headroom.
    AVAIL_FLOOR_MB = 6144.0

    def _allowance(active: int) -> int:
        cap = args.max_workers
        if psutil is None:
            return cap
        ncpu = psutil.cpu_count() or 1
        busy_cores = psutil.cpu_percent(interval=None) / 100.0 * ncpu
        foreign = max(0.0, busy_cores - active)
        cpu_cap = int(ncpu - RESERVE_CORES - foreign)
        # RESERVE THE FULL PER-WORKER ESTIMATE against TOTAL ram, not what's
        # live-available (2026-07-19 swap-thrash incident): a year job starts
        # ~300MB and GROWS to ~3.3GB over its ~18min life, so at admission
        # time `available` still looks roomy and the old formula kept
        # admitting - 30 workers landed on 46GB, ballooned together, and
        # swap-thrashed the box SSH-unreachable. Committing each running
        # worker's full estimate up front (independent of its current,
        # not-yet-grown RSS) is exactly what loadtest/scheduler.py's
        # _committed_memory_mb does; batch_runner had drifted from it.
        total_mb = psutil.virtual_memory().total / (1024 * 1024)
        with _mem_lock:
            per_worker = mem_state["per_worker_mb"]
            shared_mb = mem_state["shared_mb"]
        mem_cap = memory_worker_cap(total_mb, per_worker, MEM_FRACTION, shared_mb)
        # HYBRID live admission (2026-07-26 underload fix): the static model
        # above commits the FULL estimate per slot against total ram - safe,
        # but with a worst-case estimate it strands a 120-core box at ~5
        # slots while typical jobs use half the estimate. The live model
        # measures reality: every RUNNING child reserves what it may still
        # GROW BY (estimate - current RSS, the 2026-07-19 balloon lesson),
        # and a NEW slot is admitted only while available memory minus the
        # floor minus that growth reserve still fits one more FULL estimate.
        # Light jobs -> real headroom -> more slots than the static model;
        # ballooning jobs -> growth reserve eats the headroom -> admissions
        # stop before the OOM killer moves. The static cap stays as the
        # lower bound (never admit LESS than the committed model allows).
        dyn_cap = mem_cap
        try:
            me = psutil.Process()
            growth_reserve = 0.0
            for ch in me.children(recursive=True):
                try:
                    rss = ch.memory_info().rss / (1024 * 1024)
                    # a child's RSS counts the SHARED mmap pages it touched -
                    # subtract the block to get its private usage, then
                    # reserve only the private growth still ahead of it
                    # (2026-07-28 shared-block accounting; before this the
                    # shared GB was re-reserved once per child and admission
                    # froze at ~60% real RAM).
                    private_used = max(0.0, rss - shared_mb)
                    growth_reserve += max(0.0, per_worker - private_used)
                except psutil.Error:
                    growth_reserve += per_worker  # can't read -> assume full growth ahead
            # shared_mb subtracted from live headroom too (2026-07-29 swap
            # incident, gold 302M-tick window): MemAvailable counts the
            # tick-mmap page cache as reclaimable, but evicting the block
            # the workers are actively streaming IS the thrash - treat it
            # as pinned, never as admission headroom.
            headroom = _avail_mb() - shared_mb - AVAIL_FLOOR_MB - growth_reserve
            dyn_cap = active + max(0, int(headroom / max(per_worker, 1.0)))
        except Exception:  # noqa: BLE001 - live model is an optimisation, never a crash
            pass
        # live floor: growth of the RUNNING workers must be able to stop
        # admission even when the static estimate is (still) too optimistic
        if _avail_mb() < AVAIL_FLOOR_MB:
            return min(active, max(1, min(cap, cpu_cap, mem_cap)))  # no NEW admissions
        if _prior_authoritative:
            # caller-supplied prior is a CEILING, not a hint - the STATIC
            # cap alone decides (2026-07-29 02:40 fix: keeping dyn_cap in
            # the min() was a DOWNWARD RATCHET - on heavy windows the live
            # headroom is permanently negative once the fleet is resident,
            # so allowance tracked `active` and the fleet decayed to 1
            # worker as trials finished, never re-admitting). The
            # AVAIL_FLOOR emergency brake above still halts admissions when
            # the box is genuinely out of memory.
            return max(1, min(cap, cpu_cap, mem_cap))
        return max(1, min(cap, cpu_cap, max(mem_cap, dyn_cap)))  # never fully starve

    # NAMESPACE SELF-CLEANUP at start (2026-07-29, the orphan-worker night):
    # a hard-killed runner leaves its remote_workers computing for nobody -
    # their parent-liveness check does not fire during a 10-30min engine
    # pass, and three generations of orphans strangled 40+GB while the
    # fresh runner starved at allowance 0-1. Every worker's argv carries
    # this runner's configs_dir, so kill exactly OUR namespace's strays
    # before taking any slots. Linux-only (the remote box).
    if sys.platform.startswith("linux"):
        ns = os.path.basename(os.path.normpath(args.configs_dir))
        subprocess.run(["pkill", "-9", "-f", f"remote_worker .*{ns}"],
                       capture_output=True)

    continuous = args.watch
    mode_desc = "WATCH mode" if continuous else "one-shot mode"
    _log(f"[batch] {mode_desc}, ceiling {args.max_workers} slots (adaptive, "
         f"{mem_state['per_worker_mb']:.0f}MB/worker initial estimate, live feedback ON, "
         f"avail-floor {AVAIL_FLOOR_MB:.0f}MB) - {args.configs_dir}"
         + (", drop a file named STOP there to finish" if continuous else ""))

    done = 0
    seen: set = set()
    queue: list = []
    futures: dict = {}
    stopping = not continuous  # one-shot: scan once below, never wait for a STOP marker
    fleet_high_water = 0
    last_allow = -1
    lease_path = os.path.join(args.configs_dir, "LEASE")
    lease_seen = False
    orphaned = False

    def _controller_gone() -> bool:
        # only enforce once the controller has proven it uses the lease (so a
        # manual/one-shot batch with no lease writer is never killed); after
        # that, a stale mtime means the controller process is gone.
        nonlocal lease_seen
        if args.lease_timeout_sec <= 0:
            return False
        try:
            age = time.time() - os.path.getmtime(lease_path)
        except OSError:
            return False  # not created yet -> controller hasn't leased yet
        lease_seen = True
        return age > args.lease_timeout_sec

    with ThreadPoolExecutor(max_workers=args.max_workers) as pool:
        first_pass = True
        while True:
            if continuous and _controller_gone():
                _log(f"[batch] controller lease stale (> {args.lease_timeout_sec:.0f}s) - "
                     f"controller died; killing {len(futures)} in-flight worker(s) + exiting")
                # kill the child remote_worker subprocesses so the pool's
                # blocked subprocess.run calls return at once (else the with-
                # block's shutdown(wait=True) would sit for up to job_timeout)
                # AND so we never leave THEM orphaned in turn.
                try:
                    import psutil as _ps
                    me = _ps.Process()
                    for ch in me.children(recursive=True):
                        try:
                            ch.kill()
                        except _ps.Error:
                            pass
                except Exception:  # noqa: BLE001 - psutil missing or race; still exit below
                    pass
                orphaned = True
                break
            if continuous or first_pass:
                try:
                    names = os.listdir(args.configs_dir)
                except OSError:
                    names = []
                if continuous and "STOP" in names:
                    stopping = True
                for name in sorted(names):
                    if name.endswith(".json") and name not in seen:
                        seen.add(name)
                        queue.append(name)
                first_pass = False
            for fut in [f for f in futures if f.done()]:
                name, ok, secs = fut.result()
                del futures[fut]
                done += 1
                _log(f"[batch] {done} {'ok' if ok else 'FAIL'} {name} ({secs:.0f}s)")
            allow = _allowance(len(futures))
            if allow != last_allow:
                _log(f"[batch] adaptive allowance: {allow} (active {len(futures)}, queued {len(queue)})")
                last_allow = allow
            # RAMP LIMIT (2026-07-29 swap incident): the old loop submitted
            # the WHOLE allowance in one burst before a single worker had
            # reported a real peak - on a fresh window class the estimate is
            # still the caller's prior, and 16 concurrently ballooning gold
            # workers hit swap before feedback could shrink the allowance.
            # Max +2 admissions per 1s cycle: the fleet ramps in ~30-60s and
            # every cycle re-reads the live headroom and the ratcheting
            # estimate on the way up.
            # T-184: ограничитель сдерживает РОСТ, а не замещение. См.
            # refill_budget - там числа замера, из-за которого это правится.
            budget = refill_budget(len(futures), allow, fleet_high_water)
            submitted_this_cycle = 0
            while queue and len(futures) < allow and submitted_this_cycle < budget:
                name = queue.pop(0)
                futures[pool.submit(run_one, name)] = name
                submitted_this_cycle += 1
            if len(futures) > fleet_high_water:
                fleet_high_water = len(futures)
            if stopping and not futures and not queue:
                break
            time.sleep(1.0)
    tail = "orphan-exit (controller gone)" if orphaned else f"{mode_desc} finished"
    _log(f"[batch] {tail}: {done} configs in {time.time() - t0:.0f}s")
    progress_f.close()
    if orphaned:
        os._exit(0)  # hard exit: children already killed; skip any atexit that could hang


if __name__ == "__main__":
    main()
