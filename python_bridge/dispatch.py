# -*- coding: utf-8 -*-
"""Continuous cross-machine dispatch - THE fix for the FARMNODE under-load
class of failures (caught by the user three times: static shards left the
server idling behind a slow local tail, serial calibration idled it for an
hour, a failed remote batch silently dumped its half on the local box).

One shared queue; local slots and the remote feeder PULL from it - nobody
gets a fixed share, the faster machine simply eats more. The remote side
is ONE ssh session running batch_runner --watch (adaptive slots on the
box itself); configs are fed into its watched directory in small scp
batches sized to the server's free capacity, results stream back as the
watcher's stdout announces them. No per-job ssh logins (28 simultaneous
logins wedged sshd/PAM 2026-07-09 - see batch_runner's docstring).

Usage:
    from python_bridge.dispatch import RemoteSpec, run_jobs
    results, failures = run_jobs(
        jobs={key: config_dict, ...}, symbol="EURUSD",
        date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[...], local_workers=14,
        remote=RemoteSpec(),          # or None for local-only
        scratch=os.path.join(ROOT, "scratch", "myjob"),
    )
results[key] = the worker's payload dict (caller parses metrics);
failures[key] = error text. Every job lands in exactly one of the two.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shlex
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field

from . import fleet_policy as _fleet_policy
from .fleet_policy import FARM_HOST, FARM_REPO, FARM_SLOT_CEILING
from .remote.farm_pool import HEARTBEAT_MAX_AGE_SEC as POOL_MAX_AGE_SEC
from .remote.farm_pool import POOL_SUBDIR
from .remote.farm_pool import heartbeat_age_cmd as _heartbeat_age_cmd
from .remote.farm_pool import parse_heartbeat_age as _parse_heartbeat_age

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDENTITY = os.path.join(os.path.expanduser("~"), ".ssh", "remote_ed25519")
SSH_OPTS = ["-i", IDENTITY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]

# ОДНО ОБНОВЛЕНИЕ АРЕНДЫ НА ПРОЦЕСС, А НЕ НА ПОДАЧУ (13.09.2026 вечер, T-287). Каждая
# подача держала свой поток, который раз в 30 с слал LEASE отдельным scp. При parallel 60
# это шестьдесят соединений залпом каждые полминуты: sshd фермы с MaxStartups 10:30:100
# отбивал их ("drop connection #13 past MaxStartups", 279 записей за день), аренды
# протухали, watch-сессии умирали с "exit 3", задания терялись. Теперь все живые аренды
# процесса собраны в один реестр, и один поток раз в LEASE_REFRESH_SEC трогает их ОДНОЙ
# командой на хост: `touch -c a/LEASE b/LEASE ...`. -c - не создавать: пропавший файл
# значит, что сессия кончилась, и воскрешать её аренду незачем. sudo на ферме требует
# пароль, поэтому MaxStartups поднять нельзя - лечится клиент.
LEASE_REFRESH_SEC = 30.0
#: срок, после которого batch_runner считает контроллера мёртвым (--lease-timeout-sec)
LEASE_STALE_SEC = 300.0
_LEASES: dict = {}            # host -> {remote LEASE path: local LEASE path}
_LEASES_LOCK = threading.Lock()
_LEASE_THREAD: list = []      # [Thread], когда запущен
_LEASE_MISSES: dict = {}
#: host -> текст последней ошибки обновления аренды. ЗАЧЕМ ОТДЕЛЬНО (13.09 ночь):
#: аренда - единственное, чей отказ через 300 с убивает ВСЕ живые задания фермы
#: (batch_runner --lease-timeout-sec: "controller lease stale - killing in-flight"), и
#: именно её текст ошибки выбрасывался except-ом. 13.09 аренды перестали обновляться в
#: 19:55:20 (mtime LEASE на ферме), в 20:00 воркеры объявили контроллера мёртвым, 13
#: заданий AUDCAD легли с "watch session died (exit 3)" - а ПОЧЕМУ не обновлялась, не
#: знает никто. Теперь знает.
_LEASE_LAST_ERR: dict = {}


def _err_text(e: Exception) -> str:
    """Короткий текст ошибки ssh: stderr важнее класса исключения."""
    out = "%s: %s" % (type(e).__name__, e)
    for attr in ("stderr", "output"):
        raw = getattr(e, attr, None)
        if raw:
            txt = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
            if txt.strip():
                out += " | %s=%s" % (attr, txt.strip()[:300])
    return out[:500]


def lease_last_error(host: str) -> str:
    return _LEASE_LAST_ERR.get(host, "")


def lease_touch_cmd(paths) -> str:
    """Команда фермы, обновляющая ВСЕ аренды хоста разом."""
    return "touch -c " + " ".join(shlex.quote(p) for p in sorted(paths))


def register_lease(host: str, remote_path: str, local_path: str, _start: bool = True) -> None:
    with _LEASES_LOCK:
        _LEASES.setdefault(host, {})[remote_path] = local_path
        if _start and not _LEASE_THREAD:
            t = threading.Thread(target=_lease_refresher, daemon=True, name="dispatch-lease")
            _LEASE_THREAD.append(t)
            t.start()


def unregister_lease(host: str, remote_path: str) -> None:
    with _LEASES_LOCK:
        _LEASES.get(host, {}).pop(remote_path, None)


def refresh_all_leases_once(run=None) -> dict:
    """Один ssh на хост: {host: удалось ли}. `run` подменяется в тесте."""
    run = run or subprocess.run
    with _LEASES_LOCK:
        snap = {h: list(d) for h, d in _LEASES.items() if d}
    out = {}
    for host, paths in snap.items():
        try:
            run(["ssh", *SSH_OPTS, host, lease_touch_cmd(paths)], check=True,
                capture_output=True, timeout=60)
            out[host] = True
            _LEASE_LAST_ERR.pop(host, None)
        except Exception as e:  # noqa: BLE001 - a missed refresh is tolerated by the timeout margin
            out[host] = False
            _LEASE_LAST_ERR[host] = "%s (аренд в пачке: %d)" % (_err_text(e), len(paths))
    return out


def _lease_refresher() -> None:
    while True:
        time.sleep(LEASE_REFRESH_SEC)
        for host, ok in refresh_all_leases_once().items():
            m = 0 if ok else _LEASE_MISSES.get(host, 0) + 1
            _LEASE_MISSES[host] = m
            # ПЕРВЫЙ ЖЕ ПРОМАХ ГОВОРИТ ПРИЧИНУ (13.09 ночь): до правки первое слово
            # звучало на третьем промахе и без текста ошибки, а срок аренды 300 с -
            # то есть предупреждение приходило почти одновременно с гибелью заданий.
            if m in (1, 3, 10):
                print(f"[dispatch] WARNING: обновление аренды не удалось x{m} "
                      f"({host}): {lease_last_error(host)} - воркеры выйдут сами "
                      f"через {LEASE_STALE_SEC:.0f} с без обновления", flush=True)

#: KILL SWITCH for the shared job server (T-229). Set NEVOD_FARM_POOL=0 and
#: every dispatcher goes back to its own watch session with no code edit -
#: the valve the operator needs at 3am when a new server misbehaves under
#: live campaigns, and the reason the pool may be the default at all.
POOL_ENV = "NEVOD_FARM_POOL"


class LostJobsError(RuntimeError):
    """Raised when jobs were dispatched but never reported back. Carries the
    work that DID finish (`results`/`failures`) so the caller can persist it
    before re-raising - a dead remote channel must not erase finished runs."""

    def __init__(self, message: str, results: dict, failures: dict, lost: list):
        super().__init__(message)
        self.results = results
        self.failures = failures
        self.lost = lost


@dataclass
class RemoteSpec:
    # адрес и путь - из fleet_policy, единственного их дома (T-106)
    host: str = FARM_HOST
    repo_path: str = FARM_REPO
    python: str = "./venv/bin/python"
    # ПОТОЛОК СЛОТОВ, а не их число: сколько реально пойдёт, решает адаптивный
    # допуск batch_runner (память + CPU + запас на рост). Значение 28 стояло с
    # тех пор, когда у FARMNODE было 46 ГБ, и там оно НИКОГДА не связывало -
    # связывал предел по памяти, около 5-7 слотов при тогдашней оценке.
    #
    # 17.08.2026, память доведена до 188 ГиБ. `memory_worker_cap` читает объём
    # машины сам, поэтому предел по памяти уехал на ~81 слот БЕЗ единой правки,
    # и связывать стал ровно этот потолок. Замер (scripts/t003_worker_memory.py,
    # EURUSD 2022-06..2026-07, самое широкое окно кэша): предельная цена слота
    # 1589 МБ по частной памяти и 2014 МБ по системе, прирост линеен -
    # 2114 / 2104 / 2026 МБ на воркера при 1 / 4 / 8. Пик RSS одиночного
    # воркера 4806 МБ - он завышает ровно втрое, потому что mmap-страницы
    # тиков считаются каждому соседу заново, и ИМЕННО с него снималась прежняя
    # оценка «около 8400».
    #
    # 48 ПОДТВЕРЖДЕНО ЗАМЕРОМ ДО САМОГО ВЕРХА (17.08, вечер), а не выбрано
    # с запасом наугад. Лестница на ЗОЛОТЕ, самом тяжёлом окне кэша
    # (XAUUSD 2022-06..2026-07), ступени 8/16/32/48:
    #
    #     воркеров   частная память на шт   занято     с/задание   заданий/с
    #            8               2640 МБ      21 ГБ         270        0.030
    #           16               2642 МБ      43 ГБ         246        0.065
    #           32               2642 МБ      85 ГБ         298        0.107
    #           48               2642 МБ     127 ГБ         340        0.141
    #
    # Цена слота НЕ МЕНЯЕТСЯ ни на одной ступени - 2642 МБ до последней цифры,
    # и по системе то же (2646..2685 МБ на воркера). Колено по КПД на 16;
    # дальше пропускная способность всё ещё растёт, но время задания ползёт
    # (82% от лучшего на 32, 72% на 48). Память на 48 занята на 68%, свопа нет.
    #
    # ПОЧЕМУ НЕ ВЫШЕ. При 2.65 ГБ на слот и запасе под ОС с кэшем предел по
    # памяти около 59 воркеров, то есть 64 уже подходят к краю; а КПД к тому
    # моменту падает ниже 70%. 48 - последняя ступень, где обе величины ещё
    # с запасом. У FX цена слота 2.0 ГБ и колено там же, на 16, так что одно
    # число годится обоим.
    #
    # 21.08.2026 (T-124): само число переехало в `fleet_policy.FARM_SLOT_CEILING`
    # и берётся ОТТУДА. Обоснование осталось здесь, потому что здесь лежит
    # замер; но литерал в четырёх местах уже разошёлся однажды - леджер допуска
    # держал 24, когда все прочие подняли до 48, и резал ферму вдвое.
    max_workers: int = FARM_SLOT_CEILING
    # how many jobs may sit in the remote pipeline beyond running slots -
    # a small buffer so the watcher never starves between scp feeds
    #: ЗАДЕЛ ПОДАЧИ: сколько заданий держать в полёте СВЕРХ числа слотов, чтобы
    #: освободившийся воркер брал следующее сразу, а не ждал докидывания.
    #:
    #: T-201 (02.09.2026): было 4 - плоская константа, не зависящая от размера
    #: флота. Замер на живой пачке: 49 воркеров, а очередь у batch_runner - ТРИ
    #: задания; ферма разбирала работу быстрее, чем диспетчер её докидывал, и
    #: половина ядер простаивала (66 процессов на 120 ядрах, iowait 0.1, своп 0
    #: - то есть ни диск, ни память ни при чём). При 4 на 72 слота задел был бы
    #: 5 процентов флота, то есть ещё хуже.
    #:
    #: ЧЕТВЕРТЬ ФЛОТА, А НЕ БОЛЬШЕ, и вот почему: задел - это конфиги, УЖЕ
    #: отправленные на ферму и ещё не посчитанные; при обрыве пачки их работа
    #: теряется (локальный пул забирает хвост, но не мгновенно). Четверть даёт
    #: воркеру сменную работу и держит потерю обрыва в разумных рамках - тот же
    #: размен, что у семафора ssh-пула в подаче кампаний.
    feed_ahead: int = 4

    def __post_init__(self) -> None:
        if self.feed_ahead <= 4 and self.max_workers > 16:
            object.__setattr__(self, "feed_ahead",
                               max(4, self.max_workers // 4))
    cache_dir: str | None = None  # default: <repo_path>/tick_cache
    # batch_runner admission knobs (2026-07-19 multi-symbol campaigns):
    # mem_per_worker_mb MUST come from one real measured job of the same
    # window class (batch_runner's own 2026-07-13 lesson); job_timeout_sec
    # covers year-long windows that outlive the old hardcoded 1800s
    mem_per_worker_mb: float | None = None
    job_timeout_sec: int | None = None

    def cache(self) -> str:
        return self.cache_dir or f"{self.repo_path}/tick_cache"


def _ssh(spec: RemoteSpec, cmd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", *SSH_OPTS, spec.host, cmd],
                          check=True, capture_output=True, text=True, timeout=timeout)


_LIVE_TERMINAL_DIR = r"<MT5_LIVE_HOME>"


def _live_terminal_running() -> bool:
    """Есть ли на машине ЖИВОЙ боевой терминал (C:\\MT5Live).

    Дешёвая проверка по списку процессов: если боевой терминал поднят,
    локальные слоты обязаны идти кэш-путём (см. LIVE-SAFETY GATE ниже).
    При любой ошибке считаем, что живой терминал ЕСТЬ - консервативно,
    потому что цена ошибки в одну сторону это замедление счёта, а в
    другую - сорванная живая торговля.
    """
    if os.name != "nt":
        return False                      # ферма: боевого терминала нет
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='terminal64.exe'\" | "
              "ForEach-Object { $_.ExecutablePath }")
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                              "-Command", ps], capture_output=True, timeout=30)
        text = (out.stdout or b"").decode("utf-8", errors="replace").lower()
        return _LIVE_TERMINAL_DIR.lower() in text
    except Exception as e:                # noqa: BLE001
        # НАПРАВЛЕНИЕ ВЕРНОЕ: не смогли проверить - считаем, что боевой
        # терминал работает, и не трогаем его. Но молчать нельзя: если
        # проверка сломается насовсем, диспетчер навсегда уйдёт в режим
        # «только ферма» без единого слова о причине, и это будет выглядеть
        # как необъяснимая недогрузка. Тот же класс, что сайзинг по окну,
        # который молча не работал месяц (08.08.2026).
        print(f"[dispatch] ВНИМАНИЕ: не смог проверить живой терминал "
              f"({type(e).__name__}: {str(e)[:60]}) - считаю его РАБОТАЮЩИМ "
              f"и локальные воркеры не пускаю", flush=True)
        return True


def _cache_only_flags(worker_flags: list[str]) -> list[str]:
    """Отфильтровать флаги, которых нет у кэш-only воркера.

    remote_worker принимает подмножество CLI supervisor_worker: всё, что
    относится к живой подкачке данных, там бессмысленно. Неизвестный флаг
    уронил бы воркер на разборе аргументов, поэтому фильтруем явно.
    """
    # T-224 (06.09.2026): --static-mode IS supported end to end by the
    # cache-only worker (remote/remote_worker.py -> supervisor_worker
    # .run_one_trial(static_mode=...)), so dropping it here ran an ADAPTIVE
    # trial under a static card name - and the card stores the REQUESTED flags
    # (study.py _write_cards), so the swap was invisible after the fact.
    # --maxbars / --skip-validate named CLIs that no longer exist. Both sets
    # are empty now; a flag that ever lands in them is REFUSED loudly below,
    # never dropped: a run that quietly changes mode is a different number
    # wearing the same name.
    out = []
    for f in worker_flags:
        if f in _UNSUPPORTED_WITH_VALUE or f in _UNSUPPORTED_ALONE:
            raise ValueError(
                f"dispatch: {f} is not supported by the cache-only worker and must "
                f"NOT be dropped silently - the card would claim a mode the run did "
                f"not have (T-224)")
        out.append(f)
    return out


#: flags the cache-only worker cannot take. EMPTY on purpose (T-224): every
#: flag that used to sit here is either supported end to end (--static-mode)
#: or names a CLI that no longer exists (--maxbars, --skip-validate). A flag
#: added here is refused by _cache_only_flags, never dropped.
_UNSUPPORTED_WITH_VALUE: frozenset = frozenset()
_UNSUPPORTED_ALONE: frozenset = frozenset()


def _scp_retry(argv: list[str], timeout: int, attempts: int = 3) -> None:
    """Transient-failure armor for the feeder's scp calls (2026-07-28 audit):
    check=True on a bare scp meant ONE dropped connection killed the whole
    remote channel - every in-flight job got requeued to the local slots and
    the FARMNODE sat idle for the rest of the batch. A busy LAN hiccup costs a
    2s retry, not the farm. Raises only after the last attempt (the channel-
    down requeue path stays the correct response to a persistent failure)."""
    for i in range(attempts):
        try:
            subprocess.run(argv, check=True, capture_output=True, timeout=timeout)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if i == attempts - 1:
                raise
            time.sleep(2.0)


def watch_namespace(scratch: str, symbol: str, token: str | None = None) -> str:
    """Name of THIS dispatcher's remote watch dir - unique per PROCESS (T-210).

    It used to be the scratch basename alone, which is one name per STUDY, not
    per run: every sweep driver passes a CONSTANT study name and takes the
    symbol from the command line (scripts/t211_skim_sweep.py:223,
    scripts/side_lot_sweep.py:275), so a second dispatcher on another symbol
    landed in the same `dispatch_watch_study_<name>` - and the pre-launch
    `pkill` + `rm -rf` in the feeder below then shot down the FIRST one's
    batch_runner and wiped its in-flight queue. Measured 04.09.2026 on CADCHF:
    the first dispatcher lost its channel the moment the second one started
    («watch session died (exit 255)» - ssh reports a signal-killed remote
    command as 255), at any start delay, which is why it never looked like a
    start-time race.

    The pid+random tail makes the name unique even for two dispatchers on the
    same study AND the same symbol; the readable head keeps `ps` on the farm
    legible. The price is that a run no longer overwrites the previous run's
    watch dir, so small json dirs accumulate under the farm's scratch/ - the
    runner PROCESSES are still reaped by the LEASE, which is the mechanism
    that actually owns liveness (batch_runner --lease-timeout-sec).
    """
    def _safe(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9_.-]", "_", s or "")

    head = _safe(os.path.basename(os.path.normpath(scratch))) or "dispatch"
    sym = _safe(symbol)
    tail = token or f"{os.getpid()}_{uuid.uuid4().hex[:6]}"
    return f"{head}_{sym}_{tail}" if sym else f"{head}_{tail}"


def _kill_pattern(rdir: str) -> str:
    """`pkill -f` pattern that matches THIS dispatcher's remote runner only.

    Two traps, both paid for. The bracket class keeps the pattern from
    matching the cmdline of the shell that runs the pkill itself (2026-07-09
    isolation smoke). The trailing `( |$)` is T-210: `pkill -f` is a substring
    match, so a namespace that is a PREFIX of another one - and the watch dir
    appears next to `<dir>_out` on the very same command line - would reap the
    neighbour as well.
    """
    base = os.path.basename(rdir)
    return f"[{base[0]}]{base[1:]}( |$)"


def yield_shared_queue_to_farm(remote_alive: bool, remote_free: int,
                               waited_s: float,
                               yield_max_s: float = 30.0) -> bool:
    """Должен ли МЕСТНЫЙ слот уступить общую очередь ферме прямо сейчас (T-044)?

    Правило одно: пока у фермы есть СВОБОДНОЕ место в конвейере, общая
    очередь принадлежит ей. Местный воркер на тиковом символе медленнее
    фермерского - у этой машины потолок диск, - поэтому взятое им задание
    финиширует последним и держит всю кампанию.

    Вынесено из замыкания НАРОЧНО: политику надо проверять тестом, а не
    трёхчасовой кампанией. Три выхода из уступки, и каждый - предохранитель:

      * ферма мертва или её нет вовсе (remote_alive=False) - берём сами;
      * у фермы нет места (remote_free <= 0) - берём сами, иначе местные
        слоты простаивали бы всю кампанию, а не только её хвост;
      * ферма жива, но молчит дольше yield_max_s - берём сами. Без этого
        уступка превращается в стойло: достаточно, чтобы кормящий поток
        завис на scp, и кампания встала бы целиком.
    """
    return bool(remote_alive) and remote_free > 0 and waited_s < yield_max_s


#: T-179 (часть 2): ОКНА ВОЗВРАТА - сколько ждать ферму после обрыва канала
#: ПОСРЕДИ пачки, прежде чем окончательно уйти в local. Одно число на окно;
#: пустой кортеж выключает возврат и оставляет ровно поведение до T-179.
#:
#: ПОЧЕМУ ЭТО НУЖНО. Предохранитель был дверью в одну сторону: поток
#: remote_feeder запускается РОВНО ОДИН РАЗ, его except возвращает задания в
#: общую очередь, finally гасит remote_room["alive"] - и перезапускать поток
#: некому. Местные слоты доедают всю пачку, даже если ферма вернулась через
#: минуту. 30.08.2026 это стоило трёх часов: 0 строк where=remote при 383
#: посчитанных карточках и нагрузка фермы 0.77 при 120 ядрах.
#:
#: ЭТО ОКНО, А НЕ СОН: внутри окна проба идёт каждые
#: REMOTE_RETRY_PROBE_INTERVAL_SEC секунд, поэтому ферма подхватывается в
#: МОМЕНТ возврата, а не в конце паузы. 60 + 120 = три минуты суммарного
#: ожидания - ровно столько же, сколько стоит предполётная лестница на старте
#: (optimize_supervisor_config_fast.REMOTE_PREFLIGHT_RETRIES x
#: REMOTE_PREFLIGHT_SLEEP_SEC), и по той же причине: сетевая пауза 30.08
#: длилась «несколько минут».
REMOTE_RETRY_BACKOFF_SEC: tuple[float, ...] = (60.0, 120.0)
REMOTE_RETRY_PROBE_INTERVAL_SEC = 5.0
#: маркер пробы: по нему её видно в `ps`/логах фермы и по нему её ловит фейк
REMOTE_PROBE_CMD = "echo nevod-dispatch-probe"

#: T-179 (ОСТАТОК П.1): ФОНОВЫЙ ПРОБНИК - БЕЗ БЮДЖЕТА, на весь остаток прогона.
#:
#: Окна выше - это ТРИ МИНУТЫ суммарно. Ферма, вернувшаяся позже, не
#: подхватывалась никогда, и это ровно тот случай, который стоил 30.08.2026
#: трёх часов: 0 строк where=remote при 383 посчитанных карточках, нагрузка
#: FARMNODE 0.77 при 120 ядрах. Бюджет здесь не годится ПО ПОСТРОЕНИЮ - у слова
#: «позже» нет верхней границы, а цена промаха равна длине кампании.
#:
#: ЦЕНА. Один ssh раз в REMOTE_REPROBE_SEC секунд и ТОЛЬКО после смерти
#: сессии: пока канал жив, пробника не существует (он живёт в том же потоке
#: кормильца, который в это время сидит внутри _remote_session).
#:
#: СНАЧАЛА СОН, ПОТОМ ПРОБА - и это не украшение. Ферма может отвечать на ssh,
#: а её сессия умирать сразу (мёртвый batch_runner, сорванный ленивый монтаж
#: кэша) - без сна впереди «проба - сессия - смерть» крутилась бы вплотную.
#: Ровно эту карусель бюджет окон и закрывал у T-179 п.2; здесь бюджета нет,
#: поэтому её держит интервал: не больше одной попытки сессии на интервал.
REMOTE_REPROBE_SEC: float = 300.0
#: ВЫКЛЮЧАТЕЛЬ и ручка на живой машине: NEVOD_FARM_REPROBE_SEC=0 гасит фоновый
#: пробник, не трогая окна; пустой REMOTE_RETRY_BACKOFF_SEC гасит ОБА возврата
#: сразу (это единственный клапан «поведение ровно до T-179»).
REPROBE_ENV = "NEVOD_FARM_REPROBE_SEC"
#: как часто фоновый сон просыпается посмотреть, жива ли ещё общая очередь.
#: Без этого join() в конце run_jobs ждал бы до пяти минут ПОСЛЕ последнего
#: задания - тот же тихий простой, только в хвосте прогона.
REPROBE_TICK_SEC = 0.5


def farm_reprobe_interval() -> float:
    """Секунды между ФОНОВЫМИ пробами фермы; <= 0 означает «пробник выключен».

    Читается на каждом вызове, а не на импорте: ручка нужна оператору на уже
    запущенной машине через окружение, а константа модуля остаётся адресом
    правки по умолчанию (и точкой monkeypatch для тестов).
    """
    raw = os.environ.get(REPROBE_ENV)
    if raw is None or str(raw).strip() == "":
        return float(REMOTE_REPROBE_SEC)
    try:
        return float(raw)
    except (TypeError, ValueError):
        # молча взять умолчание значит выключить ручку и не сказать об этом -
        # тот же класс, что сайзинг по окну, который месяц не работал молча
        print(f"[dispatch] ВНИМАНИЕ: {REPROBE_ENV}={raw!r} - не число, "
              f"беру {REMOTE_REPROBE_SEC:.0f} с", flush=True)
        return float(REMOTE_REPROBE_SEC)


def remote_channel_alive(spec: RemoteSpec, timeout: int = 30) -> bool:
    """Отвечает ли ферма ВООБЩЕ - самая дешёвая проба, один ssh echo.

    Это НАМЕРЕННО не полная предполётная проверка (_remote_preflight в
    optimize_supervisor_config_fast: пересинк кода тарболом + материализация
    тиковых окон). Та делается один раз на старте кампании, стоит десятки
    секунд и отвечает на вопрос «годна ли ферма для этой работы». Здесь
    вопрос другой и он уже: «канал восстановился?» - код и тиковый кэш на
    ферме те же, что были минуту назад, их никто не менял.
    """
    try:
        _ssh(spec, REMOTE_PROBE_CMD, timeout=timeout)
        return True
    except Exception:  # noqa: BLE001 - любая причина означает «фермы нет»
        return False


def farm_pool_dir(spec: RemoteSpec) -> str:
    """Where the shared job server lives on THAT box (T-229).

    Built from the same constant the server uses (farm_pool.POOL_SUBDIR), so
    the two halves of the protocol cannot drift apart the way four copies of
    the slot ceiling did (fleet_policy's own founding complaint).
    """
    return f"{spec.repo_path}/{POOL_SUBDIR}"


def pool_heartbeat_age(spec: RemoteSpec, pool_dir: str,
                       timeout: int = 30) -> float | None:
    """Age of the pool's HEARTBEAT in seconds, or None if there is none.

    The command and the parsing live in farm_pool (heartbeat_age_cmd /
    parse_heartbeat_age), beside the server that writes the file: since
    T-229 п.6 the optimizer's campaign channel asks the very same question
    over its OWN ssh wiring, and a second hand-copied shell string is how a
    protocol drifts. One ssh per run_jobs call - the same cost as the T-179
    liveness probe.
    """
    try:
        out = _ssh(spec, _heartbeat_age_cmd(pool_dir), timeout=timeout).stdout
    except Exception:  # noqa: BLE001 - no answer at all means no pool
        return None
    return _parse_heartbeat_age(out)


def farm_pool_target(spec: RemoteSpec | None, farm_pool,
                     age_probe=None) -> tuple[str | None, str]:
    """Decide ONCE per run whether this dispatcher is a pool client.

    Returns (pool_dir or None, a Russian line saying why). Three ways to end
    up on today's private watch session, and all three are silent failures
    turned loud: no farm at all, the operator's kill switch, or a heartbeat
    that is missing/stale. `farm_pool=""`/False disables it for one caller.

    age_probe(spec, pool_dir) -> age|None (T-229 п.6): how the caller asks
    the farm. The optimizer's campaign path has its own ssh argv (its own
    identity file handling, its own fakes in tests) and must NOT grow a
    second copy of the DECISION - only of the transport. Omitted, the probe
    is this module's own ssh, byte for byte as before.
    """
    if spec is None:
        return None, ""
    if farm_pool is False or farm_pool == "":
        return None, "пул выключен вызывающим - обычная watch-сессия"
    if str(os.environ.get(POOL_ENV, "1")).lower() in ("0", "off", "no", "false"):
        return None, f"пул выключен через {POOL_ENV} - обычная watch-сессия"
    cand = farm_pool if isinstance(farm_pool, str) and farm_pool else farm_pool_dir(spec)
    age = (age_probe or pool_heartbeat_age)(spec, cand)
    if age is None:
        return None, "сервера заданий нет (пульса не видно) - обычная watch-сессия"
    if age > POOL_MAX_AGE_SEC:
        return None, (f"пульс сервера заданий протух ({age:.0f} с > "
                      f"{POOL_MAX_AGE_SEC:.0f}) - обычная watch-сессия")
    return cand, f"сервер заданий жив (пульс {age:.0f} с назад) - подаю в общую очередь"


def run_jobs(jobs: dict[str, dict], symbol: str, date_from: str, date_to: str,
             worker_flags: list[str], scratch: str, local_workers: int = 14,
             remote: RemoteSpec | None = None, job_timeout: int = 1800,
             progress: bool = True, remote_eligible: "set[str] | None" = None,
             telemetry: "dict | None" = None,
             on_result=None,
             allow_local_fallback: bool = True,
             job_cost=None,
             farm_pool: "str | bool | None" = None) -> tuple[dict[str, dict], dict[str, str]]:
    """remote_eligible (2026-07-19, multi-symbol campaigns): keys the REMOTE
    side may take - the cache-locality gate ("не толчея данных": a job whose
    tick window is not already on the remote box stays local instead of
    triggering a cache shuffle). None = every key. Jobs may embed their own
    __symbol__/__date_from__/__date_to__ keys (multi-symbol batch) - the
    session-level args are the fallback for jobs without them; the worker
    itself filters the meta keys out via its dataclass-fields whitelist.
    telemetry: caller-provided dict; per-job {where,seconds,ok} lands in
    telemetry["jobs"][key] for utilization/speedup measurement.
    on_result(key, payload): called the moment a job SUCCEEDS, so a caller
    can persist it immediately instead of waiting for the batch. Without it
    an interruption discards every finished job - a blackout cost a plateau
    campaign 8 of 13 completed runs on 2026-08-06.
    allow_local_fallback (T-210, 04.09.2026): may the LOCAL box take farm work
    when the remote channel dies? False = no, and it holds on EVERY branch -
    the tail is failed here instead of quietly turning into four-year
    backtests on the operator's machine (see the channel-down path below).
    T-179 (05.09.2026): with allow_local_fallback=True the fallback is no
    longer a ONE-WAY DOOR - after a channel death the dispatcher probes the
    farm for REMOTE_RETRY_BACKOFF_SEC windows and, if it answers, opens a
    FRESH watch session and resumes feeding the shared queue. T-179 п.1
    (07.09.2026): once those windows are spent a BACKGROUND probe keeps
    asking every REMOTE_REPROBE_SEC (env NEVOD_FARM_REPROBE_SEC) for the rest
    of the run - a farm that comes back at minute twenty is picked up too.
    job_cost(key, job) -> float (T-226, 05.09.2026): the caller's ESTIMATE of
    how long a job will run. Given, the shared queue is filled in DESCENDING
    cost order - longest processing time first, the classic LPT rule. Omitted,
    the queue keeps today's insertion order byte for byte.
    farm_pool (T-229, 06.09.2026): the SHARED job server's directory on the
    farm. None (the default) = look for one at the standard path and use it
    if its heartbeat is fresh; "" or False = never. When a pool is found this
    dispatcher stops opening its own batch_runner watch session and feeds a
    namespace under the pool instead - ONE admission then decides across every
    driver on the box, which is the whole point (four under-loads in one day,
    each one a driver deciding its own feed width). Everything else is
    unchanged: the same shared queue, the same T-044 yield, the same T-210
    per-process namespace, the same T-179 return-to-farm windows. With no pool
    alive every path below is byte for byte today's."""
    os.makedirs(scratch, exist_ok=True)
    # DISPATCHER PINNING (2026-07-26, AUTOMATION_CANDIDATES item B closed):
    # the dispatcher computes the engine-core hash ONCE and pins it for every
    # worker it spawns - local (env below) and remote (watch_cmd env prefix).
    # Workers verify their own on-disk core against it and REFUSE loudly on a
    # mismatch (strict) instead of silently computing on a stale core - the
    # exact "работают на старом ядре" class. NEVOD_PARENT_PID arms the orphan
    # self-reaper (a hard-killed dispatcher can run no cleanup; the child
    # watches the parent).
    from python_bridge import provenance as _prov
    _expected_core = _prov.core_sha256()
    _worker_env = {**os.environ,
                   "NEVOD_EXPECT_CORE": _expected_core,
                   "NEVOD_STRICT_PROVENANCE": "1",
                   "NEVOD_PARENT_PID": str(os.getpid())}
    results: dict[str, dict] = {}
    failures: dict[str, str] = {}
    lock = threading.Lock()
    pending: "queue.Queue[str]" = queue.Queue()
    local_only: "queue.Queue[str]" = queue.Queue()
    # ----- LPT: САМЫЕ ДОРОГИЕ ЗАДАНИЯ ПЕРВЫМИ (T-226, 05.09.2026) ----------
    #
    # Очередь наполнялась в порядке СЛОВАРЯ, а словарь драйвера собирается
    # по фолдам и плечам - и 18-месячная IS-нога оказывалась последней.
    # Замер оператора 05.09: последняя кампания плеча mts14400 - три ноги по
    # 60+ минут на трёх ядрах при 120 свободных, хвост около 40 минут.
    # Longest-processing-time-first - самое дешёвое, что вообще можно сделать
    # с хвостом: длинная нога стартует, пока ферма пуста, и короткие
    # доедаются вокруг неё вместо того, чтобы её ждать.
    #
    # ОЦЕНКА - ДЕЛО ВЫЗЫВАЮЩЕГО, и намеренно: диспетчер не знает, чем
    # отличается IS-нога от OOS, а драйвер знает. Без оценки порядок ровно
    # сегодняшний (это условие сохраняется тестом), поэтому включение LPT -
    # осознанный шаг одного драйвера, а не тихая смена поведения у всех.
    keys = list(jobs)
    #: цена задания, если вызывающий её дал: нужна ДВАЖДЫ - для порядка
    #: подачи здесь и для LPT ПОПЕРЁК драйверов на сервере заданий (T-229),
    #: куда она уезжает полем __cost__ в самом файле задания
    job_costs: dict[str, float] = {}
    if job_cost is not None:
        priced: list[tuple[float, int, str]] = []
        for i, k in enumerate(keys):
            try:
                c = float(job_cost(k, jobs[k]))
            except Exception as e:      # noqa: BLE001
                # оценщик - код вызывающего; молча превратить его поломку в
                # "цена 0" значит выключить LPT и не сказать об этом
                print(f"  [dispatch] оценка цены задания {k} упала: {e!r} - "
                      f"считаю цену нулевой", flush=True)
                c = 0.0
            if c != c:                  # NaN не сортируется - тот же случай
                c = 0.0
            job_costs[k] = c
            priced.append((c, i, k))
        # -cost, затем ИСХОДНЫЙ индекс: равные цены сохраняют порядок словаря
        ordered = [k for _c, _i, k in sorted(priced, key=lambda t: (-t[0], t[1]))]
        if ordered != keys:
            # печатается ВСЕГДА, а не под progress: это единственный след
            # того, что перестановка вообще случилась, а драйверы хвоста
            # (t136, t169) зовут run_jobs как раз с progress=False
            print("подача по цене: первые 3 задания "
                  + ", ".join(ordered[:3])
                  + f", последнее {ordered[-1]}", flush=True)
        keys = ordered
    for k in keys:
        if remote is None or remote_eligible is None or k in remote_eligible:
            pending.put(k)
        else:
            local_only.put(k)
    total = len(jobs)
    # T-210 (review, 05.09): the LOCAL slot wrote each job's config to
    # scratch/<key>.json - the study-level dir two same-study dispatchers
    # share - so with equal keys (every sweep uses 'control') dispatcher B
    # could overwrite A's config in the window between A's write and its
    # worker's json.load, and A would persist B's symbol as its own card.
    # One namespace per run_jobs call, shared by the feeder and the local
    # slots; the feeder's remote dirs hang off the same name.
    _ns_run = watch_namespace(scratch, symbol)
    local_dir = os.path.join(scratch, _ns_run, "local")
    os.makedirs(local_dir, exist_ok=True)
    # T-229: ОДИН вопрос ферме на весь прогон - "есть ли общий сервер заданий".
    # Ответ решает, куда пойдёт подача, и печатается ВСЕГДА (включая отказ):
    # молчаливое переключение подачи - ровно тот класс, которым этот файл уже
    # платил (сайзинг по окну, который месяц не работал молча).
    _pool = {"dir": None}
    if remote is not None:
        _pool["dir"], _why = farm_pool_target(remote, farm_pool)
        if _why:
            print(f"  [dispatch] {_why}", flush=True)
    # T-210: channel dead AND the local box forbidden = the shared queue is
    # CLOSED for good. Raised under the same lock that empties the queue, or a
    # local slot snatches a straggler between the two statements.
    farm_only_abort = threading.Event()
    if telemetry is not None:
        telemetry.setdefault("jobs", {})
        telemetry["started_at"] = time.time()
    done_n = [0]
    t0 = time.time()

    def note(key: str, payload: dict | None, err: str | None, where: str,
             seconds: float | None = None) -> None:
        with lock:
            if telemetry is not None:
                telemetry["jobs"][key] = {"where": where, "seconds": seconds,
                                           "ok": payload is not None,
                                           "finished_at": time.time()}
            done_n[0] += 1
            if payload is not None:
                results[key] = payload
            else:
                failures[key] = err or "?"
            if progress:
                state = "ok" if payload is not None else "FAIL"
                print(f"  [{done_n[0]}/{total}] {state} {key} ({where})", flush=True)
        # PERSIST AS YOU GO, outside the lock (2026-08-06 blackout): the
        # caller used to receive everything only when the whole batch
        # returned, so a power cut three hours in threw away every finished
        # job. A plateau campaign lost 8 of 13 completed runs that way. The
        # callback must never break the dispatcher, hence the guard.
        if payload is not None and on_result is not None:
            try:
                on_result(key, payload)
            except Exception as e:      # noqa: BLE001
                print(f"  [{key}] on_result упал: {e!r}", flush=True)

    # ----- МЕСТНЫЙ СЛОТ УСТУПАЕТ ОБЩУЮ ОЧЕРЕДЬ ФЕРМЕ (T-044, 21.08.2026) ----
    #
    # Обе стороны тянут из одной очереди `pending`, и это правильно. Но
    # местный воркер на тиковом символе МЕДЛЕННЕЕ фермерского (у этой машины
    # потолок - диск), поэтому взятые им задания финишируют последними, и
    # ферма простаивает, пока он их доедает. Кампания при этом выглядит
    # зависшей: журнал замирает, ETA растёт, воркеров на ферме не видно.
    #
    # ЗАМЕР, из-за которого это правится (fold2 золота, 21.08): на 29.8-й
    # минуте все 250 карточек написаны, ферма посчитала 224 из 250 и
    # опустела до одного воркера, а остаток доедали ДВА местных. Втрое
    # больше слотов дали не втрое, а 1.76x - разницу съел этот хвост.
    #
    # ПРАВИЛО: пока у фермы есть СВОБОДНОЕ место в конвейере, общая очередь
    # принадлежит ей; местный слот берёт оттуда, только когда ферма насыщена
    # или мертва. Очередь local_only (задания, которым НЕЛЬЗЯ на ферму) не
    # затронута - её местный слот забирает всегда и первой.
    #
    # ТРИ ПРЕДОХРАНИТЕЛЯ, потому что уступка не должна превратиться в стойло:
    #   * канал упал -> alive=False, и местный слот немедленно берёт всё;
    #   * фермы нет вовсе -> alive=False с самого начала;
    #   * ферма жива, но молчит -> уступка длится не дольше YIELD_MAX_S, и
    #     дальше местный слот берёт задание всё равно.
    remote_room = {"alive": remote is not None,
                   "free": (remote.max_workers if remote is not None else 0)}
    YIELD_MAX_S = 30.0

    #: сколько раз местный слот РЕАЛЬНО уступил задание ферме и сколько
    #: секунд на этом прождал. Без счётчика мини-прогон нечем судить:
    #: "кампания прошла" одинаково выглядит и когда правило сработало, и
    #: когда оно не сработало ни разу.
    yielded = {"n": 0, "s": 0.0, "timeouts": 0}

    #: сколько МЕСТНЫХ слотов живо прямо сейчас (T-179 п.1). Фоновому пробнику
    #: этого числа хватает, чтобы не повесить прогон: если местные слоты уже
    #: разошлись, а очередь ещё не пуста, хвост доедает пост-джойновый добор
    #: внизу - и держать его фоновым сном значило бы променять три часа
    #: простоя фермы на бесконечное ожидание.
    local_live = {"n": 0}

    def _take_shared():
        """Задание из ОБЩЕЙ очереди, уступленное ферме, пока у той есть место."""
        t_wait = time.time()
        waited_any = False
        while True:
            yielding = yield_shared_queue_to_farm(
                remote_room["alive"], remote_room["free"],
                time.time() - t_wait, YIELD_MAX_S)
            if not yielding:
                if waited_any:
                    yielded["n"] += 1
                    yielded["s"] += time.time() - t_wait
                    if time.time() - t_wait >= YIELD_MAX_S:
                        # предохранитель сработал: ферма жива, место есть, но
                        # молчит. Одна такая строка - повод смотреть канал.
                        yielded["timeouts"] += 1
                with lock:      # T-210: same lock that closes the queue
                    if farm_only_abort.is_set():
                        return None
                    try:
                        return pending.get_nowait()
                    except queue.Empty:
                        return None
            if pending.empty():
                if waited_any:
                    yielded["n"] += 1
                    yielded["s"] += time.time() - t_wait
                return None
            waited_any = True
            time.sleep(0.25)

    # ----- local slots ----------------------------------------------------
    def local_slot() -> None:
        """Тонкая обёртка: СЧИТАЕТ живые местные слоты (T-179 п.1).

        Само по себе число ничего не решает - его читает только фоновый
        пробник, и только чтобы отличить «очередь ещё кто-то доедает» от
        «доедать некому». Счётчик снимается в finally, иначе упавший слот
        навсегда оставил бы пробник ждать несуществующего соседа.
        """
        with lock:
            local_live["n"] += 1
        try:
            _local_slot_body()
        finally:
            with lock:
                local_live["n"] -= 1

    def _local_slot_body() -> None:
        while True:
            try:
                key = local_only.get_nowait()
            except queue.Empty:
                key = _take_shared()
                if key is None:
                    return
            cfg_path = os.path.join(local_dir, f"{key}.json")
            with open(cfg_path, "w") as f:
                json.dump(jobs[key], f)
            job = jobs[key]
            j_symbol = job.get("__symbol__", symbol)
            j_from = job.get("__date_from__", date_from)
            j_to = job.get("__date_to__", date_to)
            # LIVE-SAFETY GATE (2026-08-05): пока на машине живёт боевой
            # терминал, локальный воркер обязан идти ТОЛЬКО кэш-путём.
            # Обычный supervisor_worker на промахе кэша лезет в mt5_feed и
            # делит IPC с боевыми ботами - это класс -10004, а сегодня
            # воскресшие кампании запустили 19 таких воркеров поверх живой
            # торговли. remote_worker - тот же run_one_trial, но жёстко
            # require_cache=True (модуль MT5 даже не импортируется).
            if _live_terminal_running():
                cmd = [sys.executable, "-m", "python_bridge.remote.remote_worker",
                       cfg_path, j_symbol, j_from, j_to,
                       *_cache_only_flags(worker_flags)]
            else:
                cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
                       cfg_path, j_symbol, j_from, j_to, *worker_flags]
            t_job = time.time()
            try:
                res = subprocess.run(cmd, capture_output=True, text=True,
                                     timeout=job_timeout, env=_worker_env)
                if res.returncode != 0:
                    note(key, None, (res.stderr or "")[-800:], "local", time.time() - t_job)
                    continue
                note(key, json.loads(res.stdout.strip().splitlines()[-1]), None, "local",
                     time.time() - t_job)
            except Exception as e:  # noqa: BLE001
                note(key, None, repr(e), "local", time.time() - t_job)

    def _retry_note(window_i: int, window_s: float | None, waited: float | None,
                    background: bool = False) -> None:
        """Одна строка телеметрии на окно возврата (T-179).

        Без неё «ферма вернулась» проверяется только глазами по логу, а
        приёмка T-179 п.3 требует ЧИСЛА удалённых прогонов до и после.

        background=True - возврат по ФОНОВОМУ пробнику (п.1), у него нет
        окна: window=0, window_s=None. Неудачные фоновые пробы сюда НЕ
        пишутся намеренно - их может быть сколько угодно за ночь, и список
        телеметрии превратился бы в журнал; каждая из них печатается строкой.
        """
        if telemetry is None:
            return
        with lock:
            telemetry.setdefault("remote_retries", []).append(
                {"window": window_i, "window_s": window_s,
                 "returned": waited is not None, "waited_s": waited,
                 "background": background})

    def _wait_for_farm(window: float) -> float | None:
        """Ждать возврата фермы не дольше `window` секунд.

        Возвращает время ожидания, если ферма ответила, иначе None. Два
        выхода, и оба - предохранители: окно кончилось (ферма мертва
        по-настоящему) или общая очередь опустела (местные слоты всё
        разобрали - возвращать ферму не за чем).
        """
        t_w = time.time()
        while True:
            if pending.empty():
                return None
            if remote_channel_alive(remote):
                return time.time() - t_w
            left = window - (time.time() - t_w)
            if left <= 0:
                return None
            time.sleep(min(REMOTE_RETRY_PROBE_INTERVAL_SEC, left))

    def _new_return_namespace() -> str:
        """Свежее пространство имён для ПОВТОРНОЙ сессии + перепроверка пула.

        ОДИН код на оба возврата - оконный (T-179 п.2) и фоновый (остаток
        п.1). Две копии этой пары разъехались бы ровно так же, как разъехались
        четыре копии потолка слотов, из-за которых и появился fleet_policy.

        T-210: пространство ОБЯЗАНО быть новым - иначе предпусковой pkill/rm
        новой сессии снёс бы каталог мёртвой (и его `_out`-близнеца).
        T-229: ферма ответила - но ЖИВ ЛИ СЕРВЕР ЗАДАНИЙ, вопрос отдельный.
        Самая частая причина обрыва у клиента пула - смерть самого сервера, и
        повторять к нему после возврата значит висеть в пустом пространстве.
        """
        ns = watch_namespace(scratch, symbol)
        if _pool["dir"]:
            _new_dir, _why2 = farm_pool_target(remote, _pool["dir"])
            if _new_dir is None:
                print(f"  [dispatch] {_why2} (повтор после обрыва)", flush=True)
            _pool["dir"] = _new_dir
        return ns

    def _queue_still_worth_a_farm() -> bool:
        """Есть ли ещё смысл ждать ферму (T-179 п.1)?

        Три выхода, и каждый - предохранитель против ТИХОГО ПРОСТОЯ, который
        фоновый пробник иначе сам бы и создал:

          * общая очередь пуста - ферме нечего было бы считать;
          * очередь закрыта (T-210, allow_local_fallback=False) - хвост уже
            провален, ждать некого;
          * местные слоты были, но разошлись, а очередь не пуста - её доедает
            пост-джойновый добор внизу, и держать его сном значило бы повесить
            прогон целиком. Когда местных слотов НЕТ ВООБЩЕ (local_workers=0,
            правило «только ферма» при живых ботах), ждать ферму - это
            единственный способ вообще посчитать эти задания, и пробник ждёт;
            каждая проба при этом печатается строкой, чтобы ожидание было
            ВИДНО, а не выглядело зависанием.
        """
        if pending.empty() or farm_only_abort.is_set():
            return False
        if local_workers > 0 and local_live["n"] <= 0:
            return False
        return True

    def _reprobe_for_farm() -> float | None:
        """Ждать ферму БЕЗ БЮДЖЕТА - редкой пробой, до конца прогона.

        Остаток T-179 п.1. Окна возврата (п.2) - это три минуты; ферма,
        поднявшаяся позже, не подхватывалась НИКОГДА, и цена промаха равна
        не заминке, а длине кампании (30.08: около трёх часов местного счёта
        при пустой ферме на 120 ядрах).

        Возвращает время ожидания, если ферма ответила, иначе None. Живёт в
        потоке кормильца - отдельная нить была бы четвёртым владельцем
        remote_room и общей очереди; поток кормильца daemon и джойнится в
        конце run_jobs, поэтому пробник гаснет вместе с прогоном и никаких
        своих нитей не оставляет.
        """
        every = farm_reprobe_interval()
        if every <= 0:
            return None
        print(f"  [dispatch] окна возврата исчерпаны - фоновая проба фермы "
              f"каждые {every:.0f} с до конца прогона, в очереди "
              f"{pending.qsize()} job(s)", flush=True)
        t_w = time.time()
        n = 0
        while True:
            # СНАЧАЛА СОН, ПОТОМ ПРОБА (см. REMOTE_REPROBE_SEC): ферма, которая
            # отвечает на ssh, но чья сессия умирает сразу, иначе крутила бы
            # цикл вплотную - у фонового пробника нет бюджета окон, который
            # ловил эту карусель у п.2.
            end = time.time() + every
            while time.time() < end:
                if not _queue_still_worth_a_farm():
                    return None
                time.sleep(max(0.0, min(REPROBE_TICK_SEC, end - time.time())))
            if not _queue_still_worth_a_farm():
                return None
            n += 1
            if remote_channel_alive(remote):
                return time.time() - t_w
            print(f"  [dispatch] ферма всё ещё молчит (фоновая проба {n}, "
                  f"ждём {(time.time() - t_w) / 60.0:.1f} мин, в очереди "
                  f"{pending.qsize()} job(s))", flush=True)

    # ----- remote feeder: ONE watch session, pull-based feeding ------------
    def _remote_session(_ns: str, pool_dir: str | None = None
                        ) -> tuple[Exception | None, list[str]]:
        """ОДНА сессия фермы. Возвращает (err, orphans).

        ДВА АДРЕСА, ОДНА ГЕОМЕТРИЯ (T-229). pool_dir=None - сегодняшняя
        частная watch-сессия: свой batch_runner на ферме, свой каталог
        dispatch_watch_<ns>. pool_dir задан - общий сервер заданий: тот же
        каталог подачи, но ПОД ПУЛОМ, а по ssh поднимается не batch_runner,
        а тонкий --follow, который печатает завершения в том же формате.
        Всё остальное - подача пачками scp, разбор stdout, забор результатов,
        LEASE, STOP, обрыв канала - НЕ РАЗЛИЧАЕТСЯ, и это сделано нарочно:
        ветвление здесь стоило бы двух путей отказа вместо одного, а
        предохранители T-179/T-210 писались кровью ровно на этом пути.

        err=None означает «внешнему циклу делать нечего»: либо сессия
        отработала начисто, либо канал упал при allow_local_fallback=False и
        сессия САМА провалила свои задания и закрыла очередь (ветка T-210
        осталась ровно здесь и в прежнем порядке - она обязана закрывать
        очередь под тем же замком и ДО того, как finally снимет
        remote_room["alive"], иначе местный слот успеет выхватить отставшего).
        Иначе err - исключение обрыва, а orphans - задания, отданные ферме и
        не отчитавшиеся; они ЕЩЁ НЕ возвращены в очередь, потому что решение
        «повторить или отдать местным» принимает вызывающий (T-179).
        """
        # PER-DISPATCHER REMOTE NAMESPACE (2026-08-04, real collision: two
        # concurrent studies both used the single fixed `dispatch_watch`
        # dir - the pre-launch `pkill -f dispatch_watch` + `rm -rf` below
        # then killed the OTHER study's runner and wiped its in-flight
        # queue/results, and the survivor's own runner died in the return
        # fire ["watch session died (exit 4294967295)"]). Was derived from
        # the caller's scratch dir alone, which is one name per STUDY and
        # therefore SHARED by two dispatchers on different symbols - the
        # same collision, one layer down (T-210, 04.09.2026). watch_namespace
        # adds the symbol and a per-process tail, so each dispatcher only
        # ever reaps and clears ITS OWN namespace. T-179: a RETRY session gets
        # a freshly minted namespace from the caller, so the pre-launch pkill
        # below can never reach the dead runner's dir (or its `_out` twin).
        rdir = (f"{pool_dir}/{_ns}" if pool_dir
                else f"{remote.repo_path}/scratch/dispatch_watch_{_ns}")
        rout = f"{rdir}_out"
        # ...and the same for the LOCAL side: `feed/`, `remote_out/` and the
        # LEASE used to sit directly in the shared scratch dir, so two
        # dispatchers with equal job keys overwrote each other's config and
        # result files - a silent wrong-symbol result, not a loud crash.
        sess = os.path.join(scratch, _ns)
        sent: dict[str, str] = {}     # safe-name -> job key
        reported: set[str] = set()
        proc = None
        # 300 (was 120, 2026-07-26 incident): the lease refresh used to live
        # INSIDE the feeder loop, whose scp calls are allowed up to 300s - one
        # slow batched result fetch (multi-MB payloads over a busy LAN) blocked
        # the loop past 120s and the runner CORRECTLY self-exited ("watch
        # session died (exit 0) with 34 jobs unreported") mid-campaign. The
        # refresh now runs on its own daemon thread (below) so a slow scp can
        # never stale it, and the timeout has margin over any single scp.
        lease_timeout = 300.0
        lease_stop = threading.Event()
        # T-179: у ПОВТОРНОЙ сессии флаг уже погашен предыдущим finally -
        # поднимаем его заново, иначе местные слоты не уступят очередь
        # вернувшейся ферме и разберут хвост сами.
        remote_room["alive"] = True
        remote_room["free"] = remote.max_workers
        try:
            if pool_dir:
                # ПУЛ: чистить нечего и убивать некого. Пространство имён
                # свежее (pid + случайный хвост), а единственный процесс с
                # этим именем в argv - наш собственный --follow; предпусковой
                # pkill здесь только создал бы риск задеть сервер, который
                # обслуживает ЧУЖИЕ пространства.
                _ssh(remote, f"mkdir -p {rdir} {rout}")
                sess = os.path.join(scratch, _ns)
                os.makedirs(sess, exist_ok=True)
                # ДИСКОВАЯ ЦЕНА ОКНА (T-238, 06.09.2026 21:53): 13 окон профиля
                # robo пришпилили по 3.6 ГБ сайдкаров каждое и /data встал в
                # 100 процентов - допуск пула видел только память. Считается
                # ЗДЕСЬ, у клиента: тик-кэш этой машины несёт число тиков окна
                # в метаданных паркета, а ферма может ещё не иметь окна вовсе.
                # Не смогли посчитать - 0.0, и сервер переспросит СВОЙ кэш.
                # ЦЕНА ОБНУЛЯЕТСЯ, КОГДА ЗАДАНИЕ НЕ ПИШЕТ НА ДИСК (09.09.2026).
                # С флагом --no-slice-cache воркер не материализует ни срез, ни его
                # сайдкары - проверено числом: файлов на ферме 1028 до и после пяти
                # прогонов. Цена, посчитанная по числу тиков, в этом режиме ВЫДУМАНА,
                # и именно она держала марафон: пул резервировал 2.5 ГБ на задание,
                # тринадцать живых окон съедали весь запас тома, и очередь стояла при
                # свободной памяти. Ровно тот класс, о котором T-264: модуль
                # оптимизировали, счётчик остался прежним.
                if "--no-slice-cache" in list(worker_flags):
                    _disk_mb = 0.0
                    print("[dispatch] задание не пишет срез (--no-slice-cache): "
                          "дисковая цена окна объявлена нулевой", flush=True)
                else:
                    try:
                        _disk_mb = _fleet_policy.disk_mb_for(symbol, date_from, date_to)
                    except Exception as e:  # noqa: BLE001 - цена не повод рушить подачу
                        print(f"[dispatch] ВНИМАНИЕ: дисковая цена окна не "
                              f"посчиталась ({type(e).__name__}: {str(e)[:60]}) - "
                              f"объявляю 0, дисковый бюджет спросит ферму",
                              flush=True)
                        _disk_mb = 0.0
                ns_meta = {
                    "symbol": symbol, "date_from": date_from, "date_to": date_to,
                    "worker_flags": list(worker_flags) + ["--cache-dir", remote.cache()],
                    "python": remote.python,
                    "mem_per_worker_mb": remote.mem_per_worker_mb,
                    "disk_mb": _disk_mb,
                    # ЯВНОЕ «НИЧЕГО НЕ ПИШУ» (09.09.2026). Ноль в disk_mb сервер читает
                    # как «клиент не смог посчитать» и назначает цену САМ по своему
                    # кэшу - поэтому обнуления мало: марафон снова встал с «свободно
                    # 0.4 ГБ, нужно 0.9». Отдельный флаг говорит то, что ноль сказать
                    # не может: это задание не материализует ни среза, ни сайдкаров.
                    "writes_sidecars": "--no-slice-cache" not in list(worker_flags),
                    "job_timeout": remote.job_timeout_sec or job_timeout,
                    "lease_timeout_sec": lease_timeout,
                    # ПРИКОЛОТОЕ ЯДРО ЕДЕТ В КАРТОЧКЕ (2026-07-26, пункт B):
                    # у частной сессии хеш шёл префиксом env в watch_cmd, а
                    # сервер заданий поднят кем-то другим и с чужим окружением.
                    # Потеряй мы его здесь - воркеры считали бы на любом ядре,
                    # и это ровно тот отказ, который пиннинг и закрывал.
                    "expect_core": _expected_core,
                    "client_pid": os.getpid(),
                    "priority": 0,
                }
                meta_local = os.path.join(sess, "NS.meta")
                with open(meta_local, "w", encoding="utf-8") as _mf:
                    json.dump(ns_meta, _mf, ensure_ascii=False)
                _scp_retry(["scp", *SSH_OPTS, "-q", meta_local,
                            f"{remote.host}:{rdir}/NS.meta"], timeout=120)
                watch_cmd = (f"cd {remote.repo_path} && {remote.python} "
                             f"-m python_bridge.remote.farm_pool "
                             f"--follow {pool_dir} {_ns}")
            else:
                # pre-launch cleanup: kill any batch_runner ORPHANED by a prior
                # run_jobs controller that was hard-killed before the lease
                # mechanism (or older than the lease) could reap it (2026-07-20:
                # repeated campaign restarts accumulated orphans on FARMNODE, two
                # runners raced the same watch dir). NARROWED 2026-07-28 (audit):
                # the old '[b]atch_runner' pattern matched EVERY batch_runner on
                # the box - including a live campaign's own campaign_watch_* pool
                # (optimize_supervisor_config_fast), which a concurrent
                # recompute/stress_star launch would have shot down mid-flight.
                # Only our own dispatch_watch namespace is ever a leftover here.
                try:
                    # NAMESPACED (2026-08-04): must match only THIS dispatcher's
                    # runner - the bare 'dispatch_watch' pattern shot down
                    # concurrent studies. The trailing '( |$)' is the T-210 half:
                    # without it a namespace that is a PREFIX of another one
                    # still kills the neighbour - see _kill_pattern.
                    _ssh(remote, f"pkill -f '{_kill_pattern(rdir)}' || true", timeout=30)
                except Exception:  # noqa: BLE001
                    pass
                _ssh(remote, f"rm -rf {rdir} {rout} && mkdir -p {rdir} {rout}")
                runner_knobs = ""
                if remote.mem_per_worker_mb is not None:
                    runner_knobs += f" --mem-per-worker-mb {remote.mem_per_worker_mb:.0f}"
                if remote.job_timeout_sec is not None:
                    runner_knobs += f" --job-timeout {remote.job_timeout_sec}"
                runner_knobs += f" --lease-timeout-sec {lease_timeout:.0f}"
                watch_cmd = (
                    # pinning env prefix (2026-07-26 item B): batch_runner inherits
                    # these and passes them to every remote_worker it spawns - the
                    # remote engine core is verified against the DISPATCHER's hash,
                    # strict, on every job
                    f"cd {remote.repo_path} && "
                    f"NEVOD_EXPECT_CORE={_expected_core} NEVOD_STRICT_PROVENANCE=1 "
                    # T-260 (08.09): клапан «не материализовать срез» обязан ДОЕХАТЬ до
                    # фермы - иначе кампания на тысячу окон снова заполнит /data до нуля,
                    # а решение о нём принимается на этой стороне
                    + (f"NEVOD_NO_SLICE_CACHE={os.environ['NEVOD_NO_SLICE_CACHE']} "
                       if os.environ.get("NEVOD_NO_SLICE_CACHE") else "") +
                    f"{remote.python} -m python_bridge.remote.batch_runner "
                    f"{rdir} {rout} {symbol} {date_from} {date_to} "
                    f"--max-workers {remote.max_workers}{runner_knobs} "
                    f"--python {remote.python} --watch -- "
                    + " ".join(worker_flags) + f" --cache-dir {remote.cache()}"
                )
            # local LEASE file scp'd into the watch dir and refreshed every
            # cycle the feeder is alive; the runner self-exits if its mtime
            # goes stale (controller died). See batch_runner --lease-timeout-sec.
            lease_local = os.path.join(sess, "LEASE")
            os.makedirs(sess, exist_ok=True)
            with open(lease_local, "w") as _lf:
                _lf.write("1")

            def _refresh_lease_once() -> bool:
                try:
                    os.utime(lease_local, None)
                    subprocess.run(["scp", *SSH_OPTS, "-q", lease_local, f"{remote.host}:{rdir}/LEASE"],
                                   check=True, capture_output=True, timeout=60)
                    return True
                except Exception:  # noqa: BLE001 - a missed refresh is tolerated by the timeout margin
                    return False

            # ПОТОК НА ПОДАЧУ ЗАМЕНЁН ОБЩИМ РЕГИСТРОМ (13.09 вечер, см. register_lease):
            # первая посадка аренды - по-прежнему scp этой подачи, дальше её трогает один
            # поток процесса вместе с остальными, одной командой на хост.
            _refresh_lease_once()  # plant it before the runner's first poll
            register_lease(remote.host, f"{rdir}/LEASE", lease_local)
            proc = subprocess.Popen(["ssh", *SSH_OPTS, remote.host, watch_cmd],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1)
            # portable non-blocking stdout: a reader thread feeds a queue
            # (os.set_blocking doesn't cover Windows pipes on older 3.x)
            lines_q: "queue.Queue[str]" = queue.Queue()

            def _reader() -> None:
                for ln in proc.stdout:
                    lines_q.put(ln)

            threading.Thread(target=_reader, daemon=True).start()
            feed_dir = os.path.join(sess, "feed")
            os.makedirs(feed_dir, exist_ok=True)
            done_re = re.compile(r"\[batch\] \d+ (ok|FAIL) (\S+?)\.json ")
            stop_sent = False
            while True:
                # (lease refresh runs on its own thread since 2026-07-26)
                # 1) top up the remote pipeline from the SHARED queue
                capacity = remote.max_workers + remote.feed_ahead - (len(sent) - len(reported))
                # T-044: местные слоты уступают общую очередь, пока здесь есть
                # место. Публикуем ОСТАТОК ёмкости до забора, иначе уступка
                # держалась бы на числе прошлого круга.
                remote_room["free"] = max(0, capacity)
                batch: list[str] = []
                while capacity > 0 and not stop_sent:
                    try:
                        key = pending.get_nowait()
                    except queue.Empty:
                        break
                    safe = key  # keys are filesystem-safe by contract
                    payload = jobs[key]
                    if pool_dir and key in job_costs:
                        # ЦЕНА ЕДЕТ В ЗАДАНИИ (T-229). У частной сессии порядок
                        # решался ЗДЕСЬ, при наполнении очереди; у общего
                        # сервера решать поперёк драйверов может только он, а
                        # знает цену только вызывающий. Копия, а не правка
                        # jobs[key]: словарь принадлежит драйверу.
                        payload = {**payload, "__cost__": job_costs[key]}
                    with open(os.path.join(feed_dir, f"{safe}.json"), "w") as f:
                        json.dump(payload, f)
                    batch.append(f"{safe}.json")
                    sent[safe] = key
                    capacity -= 1
                if batch:
                    src = [os.path.join(feed_dir, b) for b in batch]
                    _scp_retry(["scp", *SSH_OPTS, "-q", *src,
                                f"{remote.host}:{rdir}/"], timeout=300)
                # 2) read watcher stdout for completions (via reader queue)
                newly_done: list[str] = []
                while True:
                    try:
                        line = lines_q.get_nowait()
                    except queue.Empty:
                        break
                    m = done_re.search(line)
                    if m and m.group(2) in sent and m.group(2) not in reported:
                        reported.add(m.group(2))
                        newly_done.append(m.group(2))
                # 3) fetch results for newly announced completions (batched)
                if newly_done:
                    got = os.path.join(sess, "remote_out")
                    os.makedirs(got, exist_ok=True)
                    _scp_retry(
                        ["scp", *SSH_OPTS, "-q",
                         *[f"{remote.host}:{rout}/{n}.result.json" for n in newly_done],
                         got + "/"], timeout=300)
                    for n in newly_done:
                        rp = os.path.join(got, f"{n}.result.json")
                        try:
                            payload = json.load(open(rp, encoding="utf-8"))
                        except Exception as e:  # noqa: BLE001
                            note(sent[n], None, f"result read: {e!r}", "remote")
                            continue
                        if "error" in payload:
                            note(sent[n], None, payload["error"][-800:], "remote")
                        else:
                            note(sent[n], payload, None, "remote")
                # 4) a dead watcher with unreported jobs = channel down
                #    (e.g. a worker timeout raised through batch_runner's
                #    future loop) - escalate so the except path requeues
                if proc.poll() is not None and len(sent) != len(reported):
                    raise RuntimeError(f"watch session died (exit {proc.returncode}) "
                                       f"with {len(sent) - len(reported)} jobs unreported")
                # 5) termination: queue drained AND everything sent reported.
                #    STOP delivery must not blow up the whole (successful)
                #    channel - a single slow sshd accept did exactly that on
                #    the first smoke - so: short retries, then hard fallback.
                if pending.empty() and not stop_sent and len(sent) == len(reported):
                    for _ in range(3):
                        try:
                            _ssh(remote, f"touch {rdir}/STOP", timeout=30)
                            break
                        except Exception:  # noqa: BLE001
                            time.sleep(2)
                    else:
                        # bracket-class pattern: never self-matches the shell;
                        # narrowed to our own namespace (2026-07-28 audit, same
                        # reason as the pre-launch cleanup above)
                        try:
                            _ssh(remote, f"pkill -f '{_kill_pattern(rdir)}' || true",
                                 timeout=30)
                        except Exception:  # noqa: BLE001
                            proc.kill()
                    stop_sent = True
                if stop_sent:
                    if proc.poll() is not None:
                        break
                if not batch and not newly_done:
                    time.sleep(1.5)
            return None, []
        except Exception as e:  # noqa: BLE001
            # remote channel down: whatever it was given but didn't report is
            # collected here (never lose jobs, never leave the tail unowned).
            # WHO OWNS IT NEXT depends on the caller (T-210, 04.09.2026):
            # allow_local_fallback used to govern only the initial "where do I
            # send this" decision, so a sweep launched remote-only still woke
            # three remote_worker processes on the operator's machine the
            # moment the channel died. With the flag off the tail is FAILED
            # right here, and the shared queue is closed so the never-sent
            # remainder cannot leak into a local slot (or into the post-join
            # drain) either - that branch is untouched by T-179 and must stay
            # inside this except, BEFORE the finally clears remote_room.
            # With the flag ON the orphans are merely REPORTED to the caller:
            # requeue-or-retry is the outer loop's decision now (T-179).
            orphans: list[str] = []
            with lock:
                for safe, key in sent.items():
                    if safe not in reported and key not in results and key not in failures:
                        orphans.append(key)
                if not allow_local_fallback:
                    farm_only_abort.set()
                    while True:
                        try:
                            orphans.append(pending.get_nowait())
                        except queue.Empty:
                            break
            if not allow_local_fallback:
                # note() takes the same lock - outside the block on purpose
                for key in orphans:
                    note(key, None, f"remote channel down ({e!r}) and local "
                                    f"fallback is disabled", "remote")
                print(f"  [dispatch] REMOTE CHANNEL DOWN ({e!r}) - {len(orphans)} "
                      f"job(s) FAILED, local fallback DISABLED by the caller",
                      flush=True)
                return None, []
            return e, orphans
        finally:
            # T-044: канал закончился (успехом или падением) - уступать больше
            # некому. Снимается ДО lease_stop, чтобы местные слоты не ждали
            # ферму, которой уже нет, ни одного лишнего круга.
            remote_room["alive"] = False
            remote_room["free"] = 0
            lease_stop.set()
            unregister_lease(remote.host, f"{rdir}/LEASE")
            if proc is not None and proc.poll() is None:
                try:
                    _ssh(remote, f"touch {rdir}/STOP", timeout=30)
                except Exception:  # noqa: BLE001
                    proc.kill()

    def remote_feeder() -> None:
        """ОДНА watch-сессия за раз - и ВОЗВРАТ на ферму после обрыва (T-179).

        ДВЕРЬ БЫЛА В ОДНУ СТОРОНУ, и вот механизм: этот поток запускался
        ровно один раз, его except возвращал задания в общую очередь, finally
        гасил remote_room["alive"] - и перезапускать сессию было НЕКОМУ.
        Местные слоты после этого разбирали очередь без всякой уступки, то
        есть ферма не получала работы, даже когда возвращалась через минуту.

        Теперь обрыв - это конец СЕССИИ, а не канала: осиротевшие задания
        сразу уходят в общую очередь (местные слоты не простаивают ни секунды
        - это половина правила, и она важнее), а диспетчер параллельно
        пробует ферму окнами REMOTE_RETRY_BACKOFF_SEC. Ответила - открываем
        НОВУЮ сессию в СВЕЖЕМ пространстве имён (T-210: иначе предпусковой
        pkill новой сессии смёл бы каталог мёртвой) и снова кормим ферму из
        той же очереди; местные слоты остаются при том, что уже взяли.

        Не ответила за все окна - раньше здесь была та же дверь, только на
        три минуты позже: местный добор до конца прогона. Теперь дальше идёт
        ФОНОВЫЙ ПРОБНИК (_reprobe_for_farm, остаток T-179 п.1) - один ssh раз
        в REMOTE_REPROBE_SEC секунд до конца прогона, и ферма, поднявшаяся на
        двадцатой минуте, подхватывается тем же путём.
        """
        _ns = _ns_run
        # БЮДЖЕТ НА ВЕСЬ ПРОГОН, а не на каждый обрыв. Окна тратятся из одного
        # списка, поэтому число ДОПОЛНИТЕЛЬНЫХ сессий не больше их количества.
        # Иначе ферма, которая отвечает на пробу, но чья сессия умирает сразу
        # (мёртвый batch_runner, сорванный ленивый монтаж кэша), крутила бы
        # цикл вечно - поймано первым же прогоном старых тестов.
        left = list(REMOTE_RETRY_BACKOFF_SEC)
        total = len(left)
        while True:
            err, orphans = _remote_session(_ns, _pool["dir"])
            if err is None:
                return
            # allow_local_fallback здесь всегда True: ветку False сессия
            # закрыла сама (задания провалены, общая очередь закрыта).
            with lock:
                for key in orphans:
                    pending.put(key)
            _ns = None
            if left and not pending.empty():
                print(f"  [dispatch] ФЕРМА ПОТЕРЯНА ({err!r}) - {len(orphans)} "
                      f"job(s) вернулись в общую очередь; местные слоты берут "
                      f"их, а диспетчер пробует вернуть ферму, окна "
                      + "/".join(f"{w:.0f}" for w in left) + " с", flush=True)
            while left:
                if pending.empty():
                    break               # ферме уже нечего было бы считать
                window = left.pop(0)
                i = total - len(left)
                waited = _wait_for_farm(window)
                _retry_note(i, window, waited)
                if waited is None:
                    print(f"  [dispatch] ферма не ответила за {window:.0f} с "
                          f"(окно {i} из {total})", flush=True)
                    continue
                _ns = _new_return_namespace()
                # ВОЗВРАТ ПЕЧАТАЕТСЯ ТАК ЖЕ ГРОМКО, КАК УХОД (T-179 п.2):
                # до сих пор уход был виден, а возврат - никогда.
                print(f"  [dispatch] ФЕРМА ВЕРНУЛАСЬ через {waited:.0f} с "
                      f"(окно {i} из {total}) - подача возобновлена, "
                      f"в очереди {pending.qsize()} job(s), новое пространство "
                      f"имён {_ns}", flush=True)
                break
            # ----- ФОНОВЫЙ ПРОБНИК: ферма, вернувшаяся ПОЗЖЕ окон (T-179 п.1) -
            #
            # Бюджет окон кончился - но прогон не кончился, и до сих пор
            # ровно здесь дверь захлопывалась навсегда: три минуты ожидания,
            # дальше местный добор до самого конца, даже если ферма поднялась
            # на двадцатой минуте. Теперь тот же вопрос задаётся дальше, но
            # редко (REMOTE_REPROBE_SEC) и той же пробой; ответила - открываем
            # сессию тем же путём, что и оконный возврат.
            #
            # Пустой REMOTE_RETRY_BACKOFF_SEC остаётся клапаном на ОБА
            # возврата: «поведение ровно до T-179» - это ни одной пробы.
            if _ns is None and REMOTE_RETRY_BACKOFF_SEC and not pending.empty():
                waited_bg = _reprobe_for_farm()
                if waited_bg is not None:
                    _ns = _new_return_namespace()
                    _retry_note(0, None, waited_bg, background=True)
                    print(f"  [dispatch] ФЕРМА ВЕРНУЛАСЬ через "
                          f"{waited_bg / 60.0:.1f} мин - подача на ферму "
                          f"возобновлена (пространство {_ns}), в очереди "
                          f"{pending.qsize()} job(s)", flush=True)
            if _ns is None:
                # ровно сегодняшнее поведение: хвост доедают местные слоты
                print(f"  [dispatch] REMOTE CHANNEL DOWN ({err!r}) - requeued "
                      f"{len(orphans)} jobs to local slots", flush=True)
                return

    threads = [threading.Thread(target=local_slot, daemon=True)
               for _ in range(local_workers)]
    if remote is not None:
        threads.append(threading.Thread(target=remote_feeder, daemon=True))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # a dead remote feeder may have requeued after local slots exited -
    # drain the remainder locally (correctness over elegance). T-210: this
    # drain is what actually spawned the local workers the operator saw, so
    # it obeys the same closed queue.
    if not pending.empty() and not farm_only_abort.is_set():
        drain = [threading.Thread(target=local_slot, daemon=True)
                 for _ in range(local_workers)]
        for t in drain:
            t.start()
        for t in drain:
            t.join()
    if progress:
        print(f"  [dispatch] {len(results)} ok, {len(failures)} failed "
              f"in {time.time() - t0:.0f}s", flush=True)
        # T-044: сколько раз хвост УШЁЛ на ферму вместо местного слота.
        # Печатается всегда, включая ноль: "правило не сработало ни разу" -
        # это тоже результат, и его надо видеть, а не додумывать.
        print(f"  [dispatch] уступок ферме: {yielded['n']}, "
              f"ожидания {yielded['s']:.1f} с"
              + (f", ПРЕДОХРАНИТЕЛЬ по времени сработал {yielded['timeouts']} "
                 f"раз - ферма жива, место есть, но молчит"
                 if yielded["timeouts"] else ""), flush=True)
    # FAIL LOUD on silently abandoned jobs (2026-08-04): a dead remote
    # channel requeues its jobs "to local slots" - but with
    # local_workers=0 (the standing remote-only rule while the live bots
    # run) there is no slot to drain them, and run_jobs used to return
    # "0 ok, 0 failed" as if nothing had been asked. Any job that is
    # neither a result nor a failure is a LOST job, not a success.
    lost = [k for k in jobs if k not in results and k not in failures]
    if lost:
        # PARTIAL RESULTS SURVIVE THE RAISE (2026-08-04): the first version
        # raised a bare RuntimeError, so a caller that lost 3 of 6 jobs also
        # threw away the 3 that SUCCEEDED - 984s of real farm work was
        # discarded and had to be hand-harvested out of the remote out-dir.
        # Fail loud, yes, but hand the finished work to the caller so it can
        # be persisted before the exception propagates.
        raise LostJobsError(
            f"[dispatch] {len(lost)} job(s) LOST - dispatched but never "
            f"reported (remote channel died and local_workers="
            f"{local_workers} could not drain them): {lost[:5]}"
            + (" ..." if len(lost) > 5 else ""),
            results=results, failures=failures, lost=lost)
    return results, failures
