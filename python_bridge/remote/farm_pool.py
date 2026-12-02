# -*- coding: utf-8 -*-
"""T-229: ONE farm-side job server - every driver feeds the SAME queue and a
SINGLE admission keeps the box at its global ceiling.

THE DIAGNOSIS (established 06.09.2026, not re-derived here). Every driver
decided its own feed width: the walk-forward ladder fed 8 slots campaign by
campaign, the real-money profile one leg at a time, the judges sequentially
(T-198), a second seed ran vacuously. So a 120-core farm that fits ~20
four-year FX workers (8.6 GB each, T-212) sat at 3-8 workers for hours while
work was queued somewhere else. Every fix so far was per driver (LPT T-226
p.1, batched campaigns p.4, per-symbol instances) - the shape of the defect
is structural: FEEDING BELONGS TO THE DRIVERS, and nobody sees all the
available work at once.

WHY A NEW MODULE AND NOT `batch_runner --serve`. batch_runner's watch loop is
not a loop over namespaces that happens to have one namespace - its whole
state IS the namespace: `args.configs_dir`/`args.out_dir` are baked into
`run_one`, the session symbol/window come from the command line, STOP/LEASE/
`seen`/`queue` are single-valued, and the loop EXITS when its queue drains.
Generalising that means rewriting the 460-line `main()` - the exact code
every live campaign on the farm is running right now (T-169's 96-leg
recompute, T-215, the T-226 batched campaigns). The admission ARITHMETIC is
the valuable half and it is already module-level and pure, so this module
imports it verbatim (`refill_budget`, `memory_worker_cap`,
`update_mem_estimate`, `classify_worker_death`) and adds what a server needs:
many namespaces, a global memory budget, LPT across namespaces, and a loop
that never exits on an empty queue. batch_runner keeps working, unedited, for
every client that does not find a pool.

THE PROTOCOL (all of it is files - no daemon port, no rpc):

    <repo>/scratch/farm_pool/
        HEARTBEAT              server-written every cycle: json + mtime.
                               A client checks its AGE over ssh and falls
                               back to today's private watch session if it
                               is stale. That is the whole liveness contract.
        <ns>/NS.meta           the client's session card: symbol, window,
                               worker flags, python, cache dir, the memory
                               PRIOR for this window class (fleet_policy
                               .mem_per_worker_for), job timeout, priority,
                               and the dispatcher's expected engine-core hash.
        <ns>/<key>.json        one job (the config dict), optionally with
                               "__cost__" - the caller's LPT estimate, which
                               orders the queue ACROSS namespaces.
        <ns>/LEASE             refreshed by the client; a stale lease means
                               the client died and its workers are reaped.
        <ns>/STOP              client is done feeding; the ns closes once its
                               jobs finish.
        <ns>_out/<key>.result.json   exactly where run_jobs already looks.
        <ns>_out/progress.log  one line per finished job, in batch_runner's
                               format, so the client's existing stdout parser
                               works unchanged (see --follow).

MEMORY IS A BUDGET, NOT A SLOT COUNT. The whole point of one admission is
that a four-year FX job (8.6 GB, T-212) and a gold leg (2.5 GB) are not the
same slot: the server commits each job's DECLARED price against one global
budget and admits while the sum fits. The declared price is a PRIOR and a
FLOOR - real peaks ratchet it up per namespace (batch_runner's 2026-07-26
OOM-storm lesson), a kill escalates it x1.5, and nothing ever talks it back
down below what the caller declared (the 2026-07-29 survivor-bias lesson).

AND SO IS DISK (T-238, 06.09.2026 21:53). A window costs bytes on /data the
first time it is touched: the engine materializes mmap sidecars, 24 bytes per
tick (times + bid + ask, three 8-byte arrays). Thirteen four-year robo windows
were admitted at once, each pinning ~3.6 GB, and a 158 GB volume carrying
118 GB of tape hit 100 percent - four hands failed while the admission, which
sees memory only, kept saying yes. So the ledger has a second column:

    * a job carries the DISK price of its window (`disk_mb` in NS.meta, or
      per job `__disk_mb__`), computed as ticks x 24 bytes;
    * the unit of the disk ledger is the WINDOW, not the job - ten legs of one
      window share one set of sidecars, so the second leg costs nothing;
    * a window whose sidecars ALREADY stand costs nothing either: that space
      is already missing from the free-space reading, and counting it would
      reserve the same gigabytes twice;
    * admission needs `free - RESERVE - outstanding >= this window's price`.

WHILE A SET IS BEING BUILT the same bytes are counted twice - free space is
already falling and the promise is still held, because a partial set is not a
usable window. That is deliberate and it is the safe direction: it over-reserves
by at most one window for the minute or two the build takes, and it corrects
itself the moment the third .npy lands.

A DISK REFUSAL IS A SKIP, NEVER A HEAD BLOCK, and that is the one asymmetry
with memory. Memory comes back when jobs finish, so holding the head until the
fleet drains is right (see HEAD_RESERVE_SEC). Sidecars OUTLIVE the job that
built them - draining the farm frees nothing - so blocking the queue on a
window that needs disk would idle the whole box until a human or the janitor
turned up. The queue flows around it and the ДИСК line says, once a minute,
which window is waiting and for how many gigabytes.

    python3 -m python_bridge.remote.farm_pool --serve
    python3 -m python_bridge.remote.farm_pool --follow <pool_dir> <ns>
    python3 -m python_bridge.remote.farm_pool --status
"""
from __future__ import annotations


import argparse
import json
import os
import subprocess

from . import memcap          # предел памяти на воркера (09.09.2026)
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .batch_runner import (classify_worker_death, memory_worker_cap,
                           refill_budget, update_mem_estimate)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: pool location RELATIVE to a repo root - the client builds the remote path
#: from RemoteSpec.repo_path with the same constant (dispatch.farm_pool_dir)
POOL_SUBDIR = "scratch/farm_pool"
HEARTBEAT_NAME = "HEARTBEAT"
NS_META = "NS.meta"
STOP_NAME = "STOP"
LEASE_NAME = "LEASE"
DEAD_NAME = "DEAD"
#: written by the server when a namespace finishes cleanly. Without it a
#: closed namespace is re-registered on the very next scan (its directory and
#: NS.meta are still there) and every job it ever ran is run AGAIN - and the
#: same on a server restart, which is why the marker is a FILE and not a set
#: in memory.
CLOSED_NAME = "CLOSED"
PROGRESS_NAME = "progress.log"
RESULT_SUFFIX = ".result.json"

#: how stale a heartbeat may be before a client stops trusting the pool.
#: The server rewrites it every cycle (~1 s), so 90 s is ~90 missed cycles -
#: long enough to survive a paused server under load, short enough that a
#: dead server never strands a driver: the client just runs today's path.
HEARTBEAT_MAX_AGE_SEC = 90.0

#: cores left unclaimed so the box stays answerable (same as batch_runner)
RESERVE_CORES = 2
#: fraction of TOTAL ram the pool may commit; the rest is the OS + the
#: tick-mmap page cache (batch_runner's MEM_FRACTION, same reasoning).
#: 10.09.2026: доля опущена с 0.85 до 0.64, чтобы БЮДЖЕТ ПУЛА СОВПАЛ С ПОТОЛКОМ
#: ГРУППЫ. Ночью они разъехались: пул считал бюджет по 160 ГБ и впускал двадцать
#: восемь заданий, а слайс воркеров держит 140 - группа упиралась в свой потолок и
#: вместо счёта ползала в реклейме при давлении 84-94%. Две независимые величины,
#: описывающие одно и то же, обязаны быть согласованы, иначе меньшая просто
#: превращает работу в буксование.
MEM_FRACTION = 0.64
#: запас под потолком группы: слайс не должен упираться в memory.high, иначе вместо
#: счёта начинается реклейм (инцидент 10.09, давление 84-94%)
SLICE_HEADROOM_MB = 6144.0
#: СКОЛЬКО ЛЕНТ ДЕРЖАТЬ СВЕРХ ТЕХ, ЧТО В ПОЛЁТЕ - запас на переход между ногами.
#: Это НОГИ, а не мегабайты, и не длина окна: обе величины меняются от кампании к
#: кампании, и каждый раз, когда их зашивали числом, оно устаревало на следующей же
#: (12 месяцев -> 24). Объём считается по тому, что реально считается сейчас.
TAPE_SPARE_LEGS = 1

#: нижняя граница цены слота: ниже неё допуск становится бессмысленно плотным, и
#: всплеск рождений перестаёт помещаться даже с разводкой. Не защита от беглеца -
#: для него есть кап cgroup; это защита от деления на почти ноль.
MIN_SLOT_MB = 900.0
#: live MemAvailable floor below which nothing new starts, whatever the
#: static budget says (batch_runner's AVAIL_FLOOR_MB, same incident)
AVAIL_FLOOR_MB = 6144.0
#: ниже этого числа живых воркеров фактическая цена по ядру не берётся: на первых
#: воркерах общая лента ложится на них целиком и цена выходит вдвое завышенной
KERNEL_PRICE_MIN_ACTIVE = 6
#: ДАВЛЕНИЕ ПАМЯТИ КАК ОБРАТНАЯ СВЯЗЬ (09.09.2026, вопрос оператора «почему сто
#: процентов времени работаем на половине памяти»). Статический резерв по ПИКУ на
#: каждое задание оставляет половину машины пустой: пики разнесены во времени, а
#: бронируются так, будто совпадают. Практика решает это иначе - пускать по
#: СРЕДНЕМУ и следить за живым давлением: /proc/pressure/memory показывает, сколько
#: процентов времени процессы ЖДУТ памяти. Ноль означает «памяти хватает всем»;
#: заметная величина появляется ДО того, как машина начнёт свопить.
#: Порог опущен с 5% до 2% ПОСЛЕ ИНЦИДЕНТА 09.09: на пяти процентах тормоз сработал
#: 19 раз и всё равно опоздал - он держит только НОВЫХ, а сорок уже работающих вышли
#: на пик вместе и увели машину в своп (avg300 давления дошло до 17.9%). Два процента
#: дают запас на реакцию; вторая половина защиты - групповой потолок слайса.
MEM_PSI_CEILING = 2.0
#: РОЖДЕНИЕ ВОРКЕРА ДОРОЖЕ ЕГО ЖИЗНИ (10.09.2026, наблюдение оператора «переполнение
#: ловим только на старте, в остальное время занято 30-90 ГБ»). Замер на живой ферме:
#: зрелый воркер держит ровно 1.6 ГБ, а в первые 2-8 секунд - от 2.4 до 4.9, втрое
#: больше. В эти секунды сосуществуют кадр pandas и массивы numpy, потом кадр уходит.
#: Значит опасен не воркер, а ОДНОВРЕМЕННОСТЬ РОЖДЕНИЙ: пятнадцать зрелых стоят 24 ГБ,
#: а пятнадцать новорождённых - под семьдесят. Резервировать пик каждому из-за этого
#: значит платить за секунды памятью на часы; правильнее развести старты во времени.
START_BURST_MAX = 3
START_BURST_SEC = 15.0
MEM_PSI_PATH = "/proc/pressure/memory"
#: shared tick-mmap block accounting: one physical block per window class,
#: counted ONCE, exactly as batch_runner does it
SHARED_BYTES_PER_TICK = 24
#: ANTI-STARVATION. Admission skips a job that does not fit and takes the
#: next that does - otherwise one 9 GB leg would idle the farm behind it.
#: But pure skipping starves the big job forever on a busy pool, so once the
#: HEAD of the queue has been blocked this long, the server admits nothing
#: else until it fits: the fleet drains around it and the big job goes in.
HEAD_RESERVE_SEC = 120.0
#: one pulse line per this many seconds (admission lines are per decision)
PULSE_EVERY_SEC = 60.0
#: how often the disk ledger re-asks the volume (T-238). Free space moves in
#: minutes, not in cycles, and every probe is a statvfs plus a stat per live
#: window: at 1 Hz that is pure noise on a busy /data. Admission works off the
#: cached snapshot and subtracts what it admits itself in between.
DISK_PROBE_EVERY_SEC = 15.0
#: a window refused for disk repeats its line at most this often - it may wait
#: for hours, and a per-cycle line would bury the log it is written into
DISK_WAIT_LOG_EVERY_SEC = 60.0


def pool_dir_for(repo_root: str) -> str:
    return os.path.join(repo_root, *POOL_SUBDIR.split("/"))


# ---------------------------------------------------------------------------
# resource sampling - injectable so the whole server is testable without psutil
# ---------------------------------------------------------------------------
def psutil_sample() -> dict:
    """(total_mb, avail_mb, ncpu, busy_cores) of THIS box.

    Returns an unconstrained sample when psutil is missing: the server then
    rides on the ceiling and the caller's priors alone, which is the same
    degradation batch_runner accepts (`if psutil is None: return cap`).
    """
    try:
        import psutil
    except ImportError:
        return {"total_mb": float("inf"), "avail_mb": float("inf"),
                "ncpu": os.cpu_count() or 1, "busy_cores": 0.0}
    ncpu = psutil.cpu_count() or 1
    return {"total_mb": psutil.virtual_memory().total / (1024 * 1024),
            "avail_mb": psutil.virtual_memory().available / (1024 * 1024),
            "ncpu": ncpu,
            "busy_cores": psutil.cpu_percent(interval=None) / 100.0 * ncpu}


def disk_sample(path: str) -> dict:
    """(free_mb, total_mb) of the volume holding `path`.

    Injectable for the same reason `psutil_sample` is: the whole disk ledger
    must be drivable from a test without a farm and without a full volume.
    An unmeasurable path returns an INFINITE volume - degrading to today's
    behaviour (memory-only admission) rather than freezing the farm on a
    probe that broke.
    """
    import shutil
    try:
        u = shutil.disk_usage(path)
    except OSError:
        return {"free_mb": float("inf"), "total_mb": float("inf"), "path": path}
    return {"free_mb": u.free / (1024.0 * 1024.0),
            "total_mb": u.total / (1024.0 * 1024.0), "path": path}


def cache_dir_of(meta: dict) -> str | None:
    """Where THIS namespace's sidecars will be written.

    The card does not carry the cache dir as a field - it carries the worker's
    argv, and `--cache-dir <dir>` is in it (both clients append it verbatim).
    Read from there rather than adding a field nobody would remember to fill:
    the flag is what the worker actually obeys, so it is the source that must
    answer.
    """
    explicit = meta.get("cache_dir")
    if explicit:
        return str(explicit)
    flags = [str(x) for x in (meta.get("worker_flags") or [])]
    for i, f in enumerate(flags):
        if f == "--cache-dir" and i + 1 < len(flags):
            return flags[i + 1]
        if f.startswith("--cache-dir="):
            return f.split("=", 1)[1]
    return None


@dataclass
class PooledJob:
    """One config offered by one client. `cost` orders the queue (LPT),
    `mem_mb` buys the slot (the global memory budget), `window` + `disk_mb`
    buy the sidecars (the global disk budget, T-238)."""
    ns: str
    name: str                    # "<key>.json", as the client wrote it
    cost: float
    mem_mb: float
    priority: int
    seq: int
    queued_at: float = 0.0
    #: (symbol, date_from, date_to) - the UNIT of the disk ledger. Taken from
    #: NS.meta unless the job overrides it (the multi-symbol contract), so two
    #: legs of one window are one disk cost and not two.
    window: tuple = ()
    disk_mb: float = 0.0


@dataclass
class Namespace:
    """One client session. Its memory estimate is per-namespace on purpose:
    two clients on the pool are usually two different WINDOW CLASSES, and a
    gold leg's peak must not talk the FX prior down (or up)."""
    name: str
    path: str
    out_path: str
    meta: dict = field(default_factory=dict)
    #: CLIENT-DECLARED CEILING on this namespace's CONCURRENT jobs, 0 = none
    #: (T-229 п.6). The pool decides how many jobs fit the box; a client may
    #: additionally decide how many of them may be ITS OWN - which is what
    #: `--remote-max-workers N` means once a campaign feeds a shared queue:
    #: an upper bound on the campaign's width, not the size of a session.
    #: Never a floor and never a reservation - it can only refuse.
    max_running: int = 0
    #: СКОЛЬЗЯЩЕЕ ОКНО НАБЛЮДЁННЫХ ПИКОВ (13.09, требование оператора). Память
    #: воркера непостоянна, и цена слота обязана идти за распределением, а не за
    #: худшим случаем за всю сессию: иначе одно тяжёлое задание режет память
    #: крупными кусками, которые потом стоят незаполненными. worst_seen_mb ниже
    #: остаётся - но как ПАМЯТЬ О СОБЫТИИ для журнала, а не как вечный пол цены.
    recent_peaks: list = field(default_factory=list)
    #: НАБЛЮДЁННЫЕ ПИКИ RSS - отдельно от приватных (13.09 ночь). Цена допуска считает
    #: приватную память, а предел cgroup ядро проверяет по RSS, в который входит общая
    #: лента: смешение этих двух чисел придушило воркеров до 2% процессора.
    #: ЖИВЁТ ТУТ ДЛЯ ЖУРНАЛА И ТЕСТОВ, а предел берётся из ОБЩЕЙ памяти пула по семье
    #: (FarmPool.rss_hist): у марафона каждое окно - своё пространство имён с ОДНИМ
    #: заданием, поэтому здешний список на момент запуска воркера пуст всегда (14.09).
    rss_peaks: list = field(default_factory=list)
    prior_mb: float = 0.0
    mem_mb: float = 0.0
    #: DISK price of this namespace's window, MB (T-238). 0.0 means the client
    #: declared nothing AND the farm's own cache could not price it - then this
    #: namespace is invisible to the disk ledger, exactly as before T-238, and
    #: the server says so once by name instead of pretending it is free.
    disk_mb: float = 0.0
    cache_dir: str | None = None
    worst_seen_mb: float = 0.0
    seen: set = field(default_factory=set)
    running: set = field(default_factory=set)
    done: int = 0
    kills: int = 0
    stopped: bool = False
    dead: bool = False


#: где ядро держит счёт группы воркеров (тот же слайс, что ставит memcap)
SLICE_CURRENT = ("/sys/fs/cgroup/user.slice/user-%d.slice/user@%d.service"
                 "/nevod.slice/nevod-workers.slice/memory.current")


SLICE_HIGH = ("/sys/fs/cgroup/user.slice/user-%d.slice/user@%d.service"
              "/nevod.slice/nevod-workers.slice/memory.high")
SLICE_STAT = ("/sys/fs/cgroup/user.slice/user-%d.slice/user@%d.service"
              "/nevod.slice/nevod-workers.slice/memory.stat")


def _slice_read(path_tpl: str) -> str:
    try:
        uid = os.getuid()
    except AttributeError:              # не Linux - спрашивать нечего
        return ""
    try:
        with open(path_tpl % (uid, uid), encoding="ascii") as fh:
            return fh.read()
    except OSError:
        return ""


def slice_ceiling_mb() -> float:
    """memory.high группы воркеров, МБ. 0 - потолка нет или спросить не удалось.

    ЗАЧЕМ (урок 10.09): бюджет пула и потолок группы описывают ОДНО И ТО ЖЕ и обязаны
    быть согласованы. Когда они разъехались, пул впускал двадцать восемь заданий на
    группу, которая держит меньше, и ферма вместо счёта ползала в реклейме."""
    raw = _slice_read(SLICE_HIGH).strip()
    if not raw or raw == "max":
        return 0.0
    try:
        return float(raw) / (1024.0 * 1024.0)
    except ValueError:
        return 0.0


def slice_anon_mb() -> float:
    """ПРИВАТНАЯ память группы воркеров, МБ - то есть их собственная.

    ПОЧЕМУ НЕ memory.current (14.09): тот несёт ещё и страничный кэш, тронутый
    воркерами, а кэш общий и вытесняемый. Замер: сумма RssAnon по 24 воркерам сошлась
    с anon слайса (103.0 против 103.7 ГБ), тогда как current был 107.5."""
    for line in _slice_read(SLICE_STAT).splitlines():
        if line.startswith("anon "):
            try:
                return float(line.split()[1]) / (1024.0 * 1024.0)
            except (IndexError, ValueError):
                return 0.0
    return 0.0


def slice_charge_mb() -> float:
    """Сколько ядро записало на группу воркеров, МБ. 0 - спросить не удалось.

    ЭТО НЕ ТО ЖЕ, ЧТО СУММА ПРИВАТНЫХ (14.09): ядро пишет на группу и страницы кэша,
    тронутые первыми, то есть общую ленту. Разница измерена живьём - 183 ГБ на машине
    против 116 по учёту пула при 54 воркерах."""
    try:
        uid = os.getuid()
    except AttributeError:              # не Linux - спрашивать нечего
        return 0.0
    try:
        with open(SLICE_CURRENT % (uid, uid), encoding="ascii") as fh:
            return float(fh.read().strip()) / (1024.0 * 1024.0)
    except (OSError, ValueError):
        return 0.0


def kernel_price_mb(charge_mb: float, active: int, declared_mb: float) -> float:
    """Цена слота по факту: что ядро списало на группу, делённое на живых воркеров.

    Возвращается ПОЛ для допуска - максимум из объявленной цены и фактической. Пока
    воркеров мало, замер шумный (общая лента ложится на первого), поэтому ниже
    KERNEL_PRICE_MIN_ACTIVE фактическая цена не берётся вовсе."""
    if active < KERNEL_PRICE_MIN_ACTIVE or charge_mb <= 0:
        return float(declared_mb or 0.0)
    return max(float(declared_mb or 0.0), charge_mb / float(active))


#: меньше этого числа наблюдений - истории семьи не верим вовсе: неизвестность
#: не есть замер, и щедрость тут ничем не обоснована
MEM_FAMILY_MIN = 5


def price_family(ns_name: str, meta: dict | None = None, cfg: dict | None = None) -> str:
    """Семья ДЛЯ ЦЕНЫ: нога И ДЛИНА ОКНА, а не нога одна.

    ПОЧЕМУ НЕ ПРОСТО family() (T-293, 15.09). Докстрока family() опирается на
    допущение "окна одной ноги - одной длины", и оно было верным ровно до 15.09:
    в эту ночь один и тот же символ посчитан и на 24-месячных окнах, и на
    12-месячных. Память от длины окна зависит СИЛЬНО - плато 12-месячного воркера
    1 846 МБ против 4 454 у 24-месячного, - поэтому смешивать их в одной истории
    цены нельзя. Для ЦЕНЫ ДОПУСКА смесь опасна в одну сторону: 24-месячное задание,
    оценённое по 12-месячным наблюдениям, недобронирует память - ровно тот отказ,
    которым трижды кончались прежние попытки.

    ПОПРАВКА 16.09 (T-327), И ОНА ОТМЕНЯЕТ ОДНО УТВЕРЖДЕНИЕ ВЫШЕ. Здесь стояло: "для
    ПРЕДЕЛА cgroup такая смесь была бы безобидна, слишком щедрый предел никого не
    убивает". Ошибка ходит В ОБЕ СТОРОНЫ, и вторая сторона убивает: замер, снятый с
    КОРОТКОГО окна, делает предел слишком ТЕСНЫМ для длинного. Замерено 16.09:
    четырёхлетнее задание по AUDNZD убито сигналом 9 четыре раза подряд на 846, 830,
    853 и 853 секунде; у скоупа стояли memory.max 2 410 МБ и memory.high 1 607 МБ при
    461 171 событии торможения, тогда как объявленная цена задания была 10 744 МБ.
    Предел пришёл из семьи study_t294_live_AUDNZD, куда первым лёг пик МЕСЯЧНОГО
    мини-прогона того же исследования: собственный мини задал потолок четырём годам.
    Поэтому история пиков RSS с 16.09 ключуется ТОЙ ЖЕ ценовой семьёй (см. места
    записи и чтения rss_hist). Для дневного марафона это не меняет ничего - у него
    все окна одной ноги одной длины, и семья лишь получает суффикс "@12m", - то есть
    выигрыш T-287 сохраняется в точности; меняется только смешанное исследование.

    Длина округляется до месяцев: соседние окна одной кампании отличаются на дни,
    и дробить историю по ним значило бы не иметь истории вовсе.
    """
    base = family(ns_name)
    m = (meta or {})
    # ЗАДАНИЕ ВПРАВЕ ПЕРЕКРЫТЬ ОКНО, И ТОГДА СЕМЬЯ СЧИТАЕТСЯ ПО НЕМУ (найдено
    # враждебным разбором 15.09). Многосимвольный договор (__symbol__/__date_from__/
    # __date_to__) уже учтён в window_of по той же причине: пространство имён, кормящее
    # девять символов, выглядело бы одним окном. Для марафона это ничего не меняет - у
    # него задание на пространство одно, - а для dispatch_configs с несколькими
    # символами ценовая семья без этого склеивала бы РАЗНЫЕ ноги в одну историю.
    c = cfg or {}
    sym = c.get("__symbol__")
    if sym:
        base = "%s@%s" % (base, str(sym).upper())
    a = str(c.get("__date_from__", m.get("date_from") or "") or "")
    b = str(c.get("__date_to__", m.get("date_to") or "") or "")
    try:
        import datetime as _dt
        d0 = _dt.date.fromisoformat(a)
        d1 = _dt.date.fromisoformat(b)
        months = int(round((d1 - d0).days / 30.44))
    except (ValueError, TypeError):
        return base            # окна не назвали - пусть будет общая семья, как раньше
    if months <= 0:
        return base
    return "%s@%dm" % (base, months)


def family(ns_name: str) -> str:
    """Семья пространств имён: study и символ без pid и хэша подачи.

    ЗАЧЕМ (14.09.2026). Предел памяти воркера считается от ИЗМЕРЕННОГО пика RSS, но у
    марафона каждое окно - отдельное пространство имён с ОДНИМ заданием: его личная
    история пиков пуста ровно в тот момент, когда предел назначается. Замер обязан
    переживать окно, поэтому пул помнит пики по семье: study_t260_daily_AUDCAD_53024_f95ee0
    -> study_t260_daily_AUDCAD. Символ в имени есть, и это правильный уровень: ленты
    разных ног разной длины, а окна одной ноги - одной."""
    parts = str(ns_name or "").rsplit("_", 2)
    return parts[0] if len(parts) == 3 else str(ns_name or "")


class FarmPool:
    """The server. `cycle()` is one turn of the loop and does the whole job -
    tests drive it turn by turn; `serve()` is `while True: cycle()`."""

    def __init__(self, pool_dir: str, ceiling: int = 0,
                 sampler=None, runner=None, log=None, clock=None,
                 mem_fraction: float = MEM_FRACTION,
                 avail_floor_mb: float = AVAIL_FLOOR_MB,
                 head_reserve_sec: float = HEAD_RESERVE_SEC,
                 pulse_every_sec: float = PULSE_EVERY_SEC,
                 python: str | None = None,
                 disk_sampler=None, sidecar_probe=None,
                 disk_reserve_mb: float | None = None,
                 disk_probe_every_sec: float = DISK_PROBE_EVERY_SEC) -> None:
        if not ceiling:
            try:
                from ..fleet_policy import FARM_SLOT_CEILING
                ceiling = FARM_SLOT_CEILING
            except Exception:                                    # noqa: BLE001
                ceiling = max(4, min((os.cpu_count() or 4) - 2, 48))
        if disk_reserve_mb is None:
            try:
                from ..fleet_policy import FARM_DISK_RESERVE_GB
                disk_reserve_mb = FARM_DISK_RESERVE_GB * 1024.0
            except Exception:                                    # noqa: BLE001
                disk_reserve_mb = 20.0 * 1024.0
        self.pool_dir = pool_dir
        self.ceiling = int(ceiling)
        self.sample = sampler or psutil_sample
        self.runner = runner or default_runner
        self.clock = clock or time.time
        self.mem_fraction = mem_fraction
        self.avail_floor_mb = avail_floor_mb
        self.head_reserve_sec = head_reserve_sec
        self.pulse_every_sec = pulse_every_sec
        self.python = python or sys.executable
        self.ns: dict[str, Namespace] = {}
        self.queue: list[PooledJob] = []
        self.futures: dict = {}
        self.shared_mb = 0.0
        #: {символ: объём его ленты, МБ} - заполняется замерами воркеров (14.09).
        #: Пустой словарь означает "замеров ещё нет", и тогда работает shared_mb.
        self.tape_by_symbol: dict[str, float] = {}
        #: пики RSS по СЕМЬЕ пространств имён - от них считается предел cgroup
        #: воркера (14.09): личная история окна пуста, когда предел назначается
        self.rss_hist: dict = {}
        #: НАБЛЮДЕНИЯ ПРИВАТНОЙ ПАМЯТИ ПО СЕМЬЕ (T-293, 15.09). Скользящий высокий
        #: квантиль уже считает update_mem_estimate - ему просто давали НЕ ТОТ
        #: список: ns.recent_peaks принадлежит пространству имён, а у марафона
        #: оно живёт ОДНО задание, поэтому в списке всегда ровно одно число и
        #: квантиль вырождается в него самого. Пул честно вычислял верную цену
        #: каждым заданием ("цена слота 6000 -> 2606 МБ") и тут же её терял.
        #: Замер по журналу, 1 933 наблюдения: p90 последних сорока у EURGBP
        #: 2 287 МБ, у EURCHF 4 654 - разброс вдвое, одна константа не может
        #: быть права для обеих.
        self.recent_by_family: dict = {}
        #: время старта каждого задания - по нему считается «новорождённость»
        self.started_at: dict = {}
        self.high_water = 0
        self.seq = 0
        self.done_total = 0
        self.head_blocked_since = 0.0
        self.last_pulse = 0.0
        self.stop_requested = False
        # -- disk ledger (T-238) -------------------------------------------
        self.disk_sample = disk_sampler or disk_sample
        self.sidecar_probe = sidecar_probe or self._sidecars_on_disk
        self.disk_reserve_mb = float(disk_reserve_mb)
        self.disk_probe_every_sec = float(disk_probe_every_sec)
        #: window -> MB of sidecars this server has committed and NOT yet seen
        #: land. It empties itself: an entry whose sidecars now stand is paid
        #: for by the free-space reading, and an entry with nothing running is
        #: nobody's promise any more.
        self.live_windows: dict[tuple, float] = {}
        self.disk_waiting: dict[tuple, float] = {}    # window -> last logged at
        self._disk: dict = {"free_mb": float("inf"), "total_mb": float("inf"),
                            "path": pool_dir}
        self._disk_at = 0.0
        #: ONE probe per window per cycle. Without it a queue of 200 trials
        #: blocked on disk would stat the cache 200 times a second - the exact
        #: kind of self-inflicted I/O the 2026-08-04 farm incident was made of.
        self._probe_cache: dict[tuple, bool] = {}
        # ЗАМКА НЕТ И НЕ НУЖНО: очередь, futures и состояние пространств имён
        # трогает ТОЛЬКО поток цикла (scan / reap / admit / heartbeat). Потоки
        # воркеров пишут каждый в свой файл результата и ничего общего не
        # правят - см. _run_guarded.
        self._pool = ThreadPoolExecutor(max_workers=max(4, self.ceiling))
        self._logf = log or self._default_log
        os.makedirs(self.pool_dir, exist_ok=True)

    # -- logging -----------------------------------------------------------
    def _default_log(self, msg: str) -> None:
        print(time.strftime("%H:%M:%S ") + msg, flush=True)

    def log(self, msg: str) -> None:
        try:
            self._logf(msg)
        except Exception:                                        # noqa: BLE001
            pass

    # -- namespace discovery ------------------------------------------------
    def _ns_dirs(self) -> list[str]:
        try:
            names = sorted(os.listdir(self.pool_dir))
        except OSError:
            return []
        out = []
        for n in names:
            if n.endswith("_out") or n.startswith(".") or n == HEARTBEAT_NAME:
                continue
            if n in (STOP_NAME, "server.log"):
                continue
            if os.path.isdir(os.path.join(self.pool_dir, n)):
                out.append(n)
        return out

    def _read_meta(self, path: str) -> dict | None:
        try:
            with open(os.path.join(path, NS_META), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            # NOT an error: the client scp's NS.json before its first job, and
            # a namespace whose card has not landed yet is simply not ready.
            # The card is deliberately NOT a *.json name: a job key "NS" would
            # otherwise write NS.json and be eaten as the card.
            return None
        return meta if isinstance(meta, dict) else None

    def scan(self) -> None:
        """Register new namespaces, take new jobs, reap dead clients."""
        for name in self._ns_dirs():
            path = os.path.join(self.pool_dir, name)
            if os.path.exists(os.path.join(path, DEAD_NAME)):
                continue
            if os.path.exists(os.path.join(path, CLOSED_NAME)):
                continue
            ns = self.ns.get(name)
            if ns is None:
                meta = self._read_meta(path)
                if meta is None:
                    continue
                prior = float(meta.get("mem_per_worker_mb") or 0.0)
                if prior <= 0.0:
                    prior = self._unknown_window_price()
                try:
                    max_running = max(0, int(meta.get("max_running") or 0))
                except (TypeError, ValueError):
                    max_running = 0
                cache_dir = cache_dir_of(meta)
                disk_mb = self._window_disk_price(meta, cache_dir)
                # ЦЕНА РОЖДАЕТСЯ ИЗ ЗАМЕРОВ СЕМЬИ, А ОБЪЯВЛЕННАЯ - ПОТОЛОК (T-293,
                # 15.09). Это min, а НЕ max, и намеренно: у ноги, которой в нынешней
                # кампании нет, история старая и короткая (USDCAD 14 наблюдений с
                # ценой 8 444 МБ, NZDCAD 26 с 8 571) - max дал бы старой истории
                # поднять цену, min оставляет ей объявленную. Поднять цену вправе
                # только ядро (job_price_mb) и кил - события, а не средние.
                seed = self.family_price_mb(price_family(name, meta))
                start_mb = min(prior, seed) if seed > 0 else prior
                ns = Namespace(name=name, path=path, out_path=path + "_out",
                               meta=meta, max_running=max_running,
                               prior_mb=prior, mem_mb=start_mb,
                               disk_mb=disk_mb, cache_dir=cache_dir)
                self.ns[name] = ns
                os.makedirs(ns.out_path, exist_ok=True)
                self.log("ПОДКЛЮЧЁН: %s (%s %s..%s, цена слота %.0f МБ %s, диск "
                         "%.1f ГБ, приоритет %d)"
                         % (name, meta.get("symbol", "?"),
                            meta.get("date_from", "?"), meta.get("date_to", "?"),
                            start_mb,
                            ("по семье, объявлено %.0f" % prior) if start_mb < prior
                            else "объявленная", disk_mb / 1024.0,
                            int(meta.get("priority") or 0)))
                if disk_mb <= 0.0:
                    # NOT silent: a namespace the disk ledger cannot see is
                    # exactly the pre-T-238 farm, and the whole incident was
                    # that nobody could name what was filling the volume.
                    self.log("ДИСК: %s не объявил disk_mb и цены по кэшу нет - "
                             "окно не учитывается в дисковом бюджете" % name)
            if ns.dead:
                continue
            if self._client_gone(ns):
                self._reap_namespace(ns)
                continue
            self._take_new_jobs(ns)
            if os.path.exists(os.path.join(ns.path, STOP_NAME)):
                ns.stopped = True

    def _unknown_window_price(self) -> float:
        try:
            from ..fleet_policy import slot_mb_for_ticks
            return slot_mb_for_ticks(None)
        except Exception:                                        # noqa: BLE001
            # the same four-year FX price slot_mb_for_ticks(None) returns,
            # kept in step by hand because this branch exists precisely for
            # when the import above cannot run (T-222 refit 07.09: 8900 -> 8000)
            return 8000.0

    # -- disk ledger (T-238) -------------------------------------------------
    @staticmethod
    def window_of(meta: dict, cfg: dict | None = None) -> tuple:
        """(symbol, date_from, date_to) - the key the disk ledger counts by.

        A job may override the session window (`__symbol__`/`__date_from__`/
        `__date_to__`, the multi-symbol contract), and the OVERRIDE is what
        gets its sidecars built - so it is what the ledger must key on, or a
        campaign feeding nine symbols through one namespace would look like
        one window and pin nine.
        """
        cfg = cfg or {}
        return (str(cfg.get("__symbol__", meta.get("symbol") or "?")),
                str(cfg.get("__date_from__", meta.get("date_from") or "?")),
                str(cfg.get("__date_to__", meta.get("date_to") or "?")))

    def _window_disk_price(self, meta: dict, cache_dir: str | None) -> float:
        """MB of sidecars this window will pin: the LARGER of two answers.

        The client prices the window from ITS OWN cache, and that answer is the
        only one available for a window the farm has not got yet - the first
        touch of a new window is exactly the expensive case. But the client's
        cache may hold a different (smaller) covering window, or none at all,
        in which case it declares the unknown-window prior of 2.24 GB - and
        UNDER-declaring disk is the direction that fills the volume. So ask the
        source that must answer as well - the farm's own parquet metadata, the
        file the sidecars will actually be built from - and take the larger.
        Both silent means 0.0 = "invisible", which the caller announces by name.
        """
        # «НИЧЕГО НЕ ПИШУ» - ЭТО ОТВЕТ, А НЕ МОЛЧАНИЕ (09.09.2026). Ноль в disk_mb
        # означает «не смог посчитать», и тогда сервер спрашивает свой кэш - это
        # правильно и оплачено ночью заполненного тома. Но задание с
        # --no-slice-cache не строит сайдкаров вовсе, и цена по кэшу для него
        # ВЫДУМАНА: очередь стояла с «свободно 0.4 ГБ, нужно 0.9» при 150 ГБ
        # свободной памяти. Клиент теперь говорит это отдельным полем, и только
        # ЯВНОЕ False снимает цену - отсутствие поля по-прежнему значит «пишет».
        if meta.get("writes_sidecars") is False:
            return 0.0
        try:
            declared = float(meta.get("disk_mb") or 0.0)
        except (TypeError, ValueError):
            declared = 0.0
        return max(declared, self._farm_side_price(meta, cache_dir))

    def _farm_side_price(self, meta: dict, cache_dir: str | None) -> float:
        """What the FARM's own cache says this window's sidecars will cost."""
        try:
            from ..fleet_policy import covering_parquet, disk_mb_for
            sym, dfrom, dto = self.window_of(meta)
            if sym == "?" or dfrom == "?" or dto == "?":
                return 0.0
            # disk_mb_for prices an UNKNOWN window as four-year FX; here that
            # would be a guess about a window the farm has never seen, so an
            # absent parquet stays "invisible" rather than becoming a 2.3 GB
            # phantom that could stall the queue on a disk that is fine.
            if covering_parquet(sym, dfrom, dto, cache_dir=cache_dir) is None:
                return 0.0
            return float(disk_mb_for(sym, dfrom, dto, cache_dir=cache_dir))
        except Exception:                                        # noqa: BLE001
            return 0.0

    def _sidecars_on_disk(self, window: tuple, cache_dir: str | None) -> bool:
        """Do this window's sidecars ALREADY stand? (default probe)"""
        try:
            from ..fleet_policy import sidecars_present_mb
            sym, dfrom, dto = window
            return sidecars_present_mb(sym, dfrom, dto, cache_dir=cache_dir) > 0.0
        except Exception:                                        # noqa: BLE001
            return False

    def disk_path(self) -> str:
        """The volume the ledger watches: the cache the workers write into.

        ONE VOLUME, DELIBERATELY. On the farm every namespace carries the same
        `--cache-dir /data/tick_cache`, and that is the volume that filled.
        A pool spanning two real volumes would need a ledger per volume; that
        is not built, and this comment is the marker for the day it is needed.
        Falls back to the pool dir so the probe always has something to ask.
        """
        for ns in self.ns.values():
            if ns.cache_dir and os.path.isdir(ns.cache_dir):
                return ns.cache_dir
        try:
            from ..fleet_policy import FARM_CACHE_DIR
            if os.path.isdir(FARM_CACHE_DIR):
                return FARM_CACHE_DIR
        except Exception:                                        # noqa: BLE001
            pass
        return self.pool_dir

    def disk_free_mb(self, force: bool = False) -> float:
        now = self.clock()
        if force or now - self._disk_at >= self.disk_probe_every_sec:
            self._disk = self.disk_sample(self.disk_path())
            self._disk_at = now
        return float(self._disk.get("free_mb") or 0.0)

    def _sidecars_present(self, window: tuple) -> bool:
        """The probe, memoized for the length of ONE cycle."""
        hit = self._probe_cache.get(window)
        if hit is None:
            try:
                hit = bool(self.sidecar_probe(window, self._cache_dir_for(window)))
            except Exception:                                    # noqa: BLE001
                # a probe that cannot answer must not be read as "already
                # there": that would hand out the space twice
                hit = False
            self._probe_cache[window] = hit
        return hit

    def _refresh_live_windows(self) -> None:
        """Drop every promise that is no longer outstanding.

        Two ways a commitment ends, and both must be checked every cycle or
        the ledger only ever grows: the sidecars LANDED (free space now shows
        them - keeping the entry would charge twice), or nothing of that window
        is running any more (a failed or finished job promises nothing).
        """
        running = {j.window for j in self.futures.values()}
        for key in list(self.live_windows):
            if key not in running:
                del self.live_windows[key]
                continue
            if self._sidecars_present(key):
                del self.live_windows[key]
        # a window that left the queue is no longer waiting for disk - the
        # heartbeat's `disk_waiting` is a live list, not a history
        queued = {j.window for j in self.queue}
        for key in list(self.disk_waiting):
            if key not in queued:
                del self.disk_waiting[key]

    def _cache_dir_for(self, window: tuple) -> str | None:
        for ns in self.ns.values():
            if ns.cache_dir and self.window_of(ns.meta) == window:
                return ns.cache_dir
        for ns in self.ns.values():
            if ns.cache_dir:
                return ns.cache_dir
        return None

    def committed_disk_mb(self) -> float:
        return sum(self.live_windows.values())

    def _disk_need(self, job: PooledJob) -> float:
        """NEW bytes this job would put on the volume, MB.

        Zero in three cases, and every one of them is the point of the ledger:
        the namespace is invisible (declared nothing), the window is already
        promised by an admitted job, or its sidecars already stand.
        """
        if job.disk_mb <= 0.0 or not job.window:
            return 0.0
        if job.window in self.live_windows:
            return 0.0
        if self._sidecars_present(job.window):
            return 0.0
        return float(job.disk_mb)

    def _client_gone(self, ns: Namespace) -> bool:
        """A stale LEASE means the client process died (T-210/T-179 keep the
        same mechanism on the private path). Only enforced once the lease has
        actually been seen, so a hand-fed namespace is never reaped."""
        timeout = float(ns.meta.get("lease_timeout_sec") or 0.0)
        if timeout <= 0:
            return False
        try:
            age = self.clock() - os.path.getmtime(os.path.join(ns.path, LEASE_NAME))
        except OSError:
            return False
        return age > timeout

    def _reap_namespace(self, ns: Namespace) -> None:
        ns.dead = True
        killed = self._kill_ns_workers(ns)
        try:
            with open(os.path.join(ns.path, DEAD_NAME), "w") as f:
                f.write("lease\n")
        except OSError:
            pass
        self.queue = [j for j in self.queue if j.ns != ns.name]
        self.log("КЛИЕНТ УМЕР: %s - аренда просрочена, снял %d воркер(ов), "
                 "оставшиеся задания сняты с очереди" % (ns.name, killed))

    def _kill_ns_workers(self, ns: Namespace) -> int:
        """Kill this namespace's workers by cmdline: every worker's argv
        carries the config path, which carries the namespace dir - the same
        trick batch_runner uses for its own orphans."""
        try:
            import psutil
        except ImportError:
            return 0
        n = 0
        try:
            me = psutil.Process()
            for ch in me.children(recursive=True):
                try:
                    cl = " ".join(ch.cmdline())
                except psutil.Error:
                    continue
                if ns.path in cl or (os.sep + ns.name + os.sep) in cl:
                    try:
                        ch.kill()
                        n += 1
                    except psutil.Error:
                        pass
        except Exception:                                        # noqa: BLE001
            return n
        return n

    def _take_new_jobs(self, ns: Namespace) -> None:
        try:
            names = sorted(os.listdir(ns.path))
        except OSError:
            return
        base_priority = int(ns.meta.get("priority") or 0)
        for n in names:
            if not n.endswith(".json") or n == NS_META or n in ns.seen:
                continue
            # RESTART IDEMPOTENCE: a server that comes back finds the feed
            # files still there. A job whose result is already published is
            # done - re-running it would burn a farm slot to overwrite an
            # answer the client may already have fetched.
            if os.path.exists(os.path.join(
                    ns.out_path, n.replace(".json", RESULT_SUFFIX))):
                ns.seen.add(n)
                continue
            try:
                with open(os.path.join(ns.path, n), encoding="utf-8") as f:
                    cfg = json.load(f)
            except (OSError, ValueError):
                # PARTIAL WRITE, NOT A BAD JOB: scp lands the bytes in place,
                # so a file caught mid-copy parses as garbage. Leaving it OUT
                # of `seen` retries it next cycle - marking it seen would drop
                # a real job for a transient read.
                continue
            ns.seen.add(n)
            self.seq += 1
            cost = 0.0
            try:
                cost = float(cfg.get("__cost__") or 0.0)
            except (TypeError, ValueError):
                cost = 0.0
            window = self.window_of(ns.meta, cfg)
            disk_mb = ns.disk_mb
            if window != self.window_of(ns.meta):
                # THE JOB MOVED THE WINDOW, so the namespace's declared price
                # is about a different one. Re-price from the farm's own cache;
                # if it cannot say, the namespace price is a prior - never 0,
                # which would make the override a way past the disk budget.
                priced = self._window_disk_price(
                    {"symbol": window[0], "date_from": window[1],
                     "date_to": window[2]}, ns.cache_dir)
                disk_mb = priced or ns.disk_mb
            try:
                if cfg.get("__disk_mb__") is not None:
                    disk_mb = float(cfg["__disk_mb__"])
            except (TypeError, ValueError):
                pass
            self.queue.append(PooledJob(
                ns=ns.name, name=n, cost=cost, mem_mb=ns.mem_mb,
                priority=base_priority, seq=self.seq, queued_at=self.clock(),
                window=window, disk_mb=float(disk_mb)))

    # -- admission ----------------------------------------------------------
    def mem_pressure(self) -> float | None:
        """Доля времени за последние 10 с, когда процессы ЖДАЛИ памяти (PSI some).

        None - файла нет (не Linux или ядро без PSI): тогда решает только прежний
        порог по MemAvailable, то есть поведение не меняется."""
        try:
            with open(MEM_PSI_PATH, encoding="ascii") as fh:
                for line in fh:
                    if line.startswith("some"):
                        for tok in line.split():
                            if tok.startswith("avg10="):
                                return float(tok.split("=", 1)[1])
        except (OSError, ValueError):
            return None
        return None


    def committed_mb(self) -> float:
        """Сколько памяти уже отдано работающим - ПО ЦЕНЕ ЯДРА, а не по объявленной.

        ВТОРАЯ ПОЛОВИНА ПОПРАВКИ 14.09, найденная промахом собственного предсказания.
        Сперва цена по ядру применялась только к НОВОМУ заданию, а занятое по-прежнему
        суммировалось по объявленной - и пул спокойно набрал те же 55 воркеров: 55 x 2 200
        это 121 ГБ при бюджете 120.8, всё сходится по учёту и не сходится на машине, где
        те же 55 держали 187 ГБ. Пока занятое считается моделью, потолок бюджета стоит не
        там, где память."""
        price = float(getattr(self, "_kernel_price", 0.0) or 0.0)
        return sum(max(float(j.mem_mb or 0.0), price) for j in self.futures.values())

    def tape_mb_of(self, symbol: str) -> float:
        """Объём ленты символа, МБ - по числу тиков, которое прислал воркер."""
        return float(getattr(self, "tape_by_symbol", {}).get(symbol, 0.0))

    def tape_working_set_mb(self) -> float:
        """Сколько ленты ОБЯЗАНО жить в кэше прямо сейчас.

        СЧИТАЕТСЯ ПО ПОЛЁТУ, А НЕ КОНСТАНТОЙ (требование оператора 14.09: длину окна
        уже зашивали числом, и оно устаревало на следующей кампании). Берутся символы,
        чьи задания выполняются, по ОДНОЙ ленте на символ - воркеры разных окон одного
        символа читают один и тот же файл, - плюс запас в TAPE_SPARE_LEGS самых крупных
        лент на переход между ногами. Пока замеров нет, поведение прежнее: один общий
        блок shared_mb.

        Вытеснить этот набор значит уйти читать ленту с диска: 178 МБ/с против 4.0 ГБ/с
        из памяти (замер 08.09), то есть обвал скорости вместо экономии памяти."""
        known = getattr(self, "tape_by_symbol", None)
        if not known:
            return float(self.shared_mb)
        syms = set()
        for j in self.futures.values():
            w = getattr(j, "window", None)
            if w:
                syms.add(w[0])
        need = sum(self.tape_mb_of(s) for s in syms)
        spare = sorted(known.values(), reverse=True)[:max(0, TAPE_SPARE_LEGS)]
        return need + sum(spare)

    def budget_mb(self, total_mb: float, avail_mb: float = None,
                  committed_mb: float = None) -> float:
        """Верхняя граница занятого: живой замер, ограниченный потолком группы.

        ЖИВОЙ ЗАМЕР ЗАМЕЩАЕТ ДОЛЮ, А НЕ СПОРИТ С НЕЙ. Доля от общей памяти - догадка о
        том, сколько "можно"; когда машину можно спросить, догадка не нужна. И замер
        обязан уметь ОПУСКАТЬ бюджет, а не только поднимать: если машину заняли чужой
        работой, доля об этом не знает и продолжит впускать. 14.09 она давала 121 ГБ
        при 83 ГБ доступных сверх занятого - запрещала то, что машина разрешала.

        ПОТОЛОК ГРУППЫ ЖЁСТКИЙ СВЕРХУ - урок 10.09: бюджет выше memory.high слайса
        покупает не счёт, а реклейм."""
        if total_mb == float("inf"):
            return float("inf")
        # ПОТОЛОК ПО ФИЗИЧЕСКОЙ ПАМЯТИ, И ОН НЕ ЛИШНИЙ (найден тестом T-229 сразу после
        # правки): живой бюджет складывает занятое с доступным, и если MemAvailable не
        # успевает отразить только что допущенных - а в тесте он вообще постоянен, - то
        # бюджет РАСТЁТ ВМЕСТЕ с занятым, и это положительная обратная связь. Машина не
        # может отдать больше, чем у неё есть, минус тот же живой пол.
        hard_cap = total_mb - self.avail_floor_mb
        if avail_mb is not None and committed_mb is not None:
            # СКОЛЬКО ВОРКЕРЫ ЗАНИМАЮТ НА САМОМ ДЕЛЕ, а не сколько им обещано:
            # committed это сумма ЦЕН (резерв), и она выше факта - 14.09 резерв был
            # 116.8 ГБ при 103 ГБ приватной памяти группы. Сложив резерв с доступным,
            # мы посчитали бы эту разницу дважды и раздули бюджет на ровном месте.
            held = slice_anon_mb() or float(committed_mb)
            base = (held + float(avail_mb)
                    - self.tape_working_set_mb() - self.avail_floor_mb)
        else:
            base = total_mb * self.mem_fraction - self.shared_mb
        base = min(base, hard_cap)
        # ПОКА ЛЕНТА НЕ ЗАМЕРЕНА - ОСТАЁТСЯ СТАРАЯ ДОЛЯ. Живой бюджет вычитает рабочий
        # набор ленты, а он берётся из замеров воркеров (tape_by_symbol). Пока их нет,
        # прибор не знает, сколько оставить под страничный кэш, и щедрость тут ничем не
        # обоснована: доля 0.64 была подобрана под потолок группы и служит осторожной
        # оценкой ровно на это время. С первым же замером ограничение снимается само.
        if not getattr(self, "tape_by_symbol", None):
            base = min(base, total_mb * self.mem_fraction - self.shared_mb)
        ceiling = slice_ceiling_mb()
        if ceiling > 0:
            base = min(base, ceiling - SLICE_HEADROOM_MB - self.shared_mb)
        return max(0.0, base)

    def ordered_queue(self) -> list[PooledJob]:
        """LPT ACROSS NAMESPACES - the whole reason one queue beats five.

        Priority first (a client may declare itself background), then the
        LONGEST job, then arrival. Equal costs keep arrival order, so a
        client that declares no cost at all is fed exactly in the order it
        wrote its files - today's behaviour, unchanged.
        """
        return sorted(self.queue, key=lambda j: (-j.priority, -j.cost, j.seq))

    def family_price_mb(self, fam: str) -> float:
        """Цена слота по замерам СЕМЬИ - ТОЙ ЖЕ формулой, что и обратная связь.

        Формула (окно keep=20, квантиль 0.9, запас 1.15) живёт в ОДНОМ месте -
        update_mem_estimate, - и здесь не повторяется: литерал, размноженный в два
        места, расходится молча, и потолок воркеров в этом проекте так размножался
        дважды. 0.0 означает "наблюдений мало, верить нечему".
        """
        xs = (self.recent_by_family or {}).get(fam) or []
        if len(xs) < MEM_FAMILY_MIN:
            return 0.0
        price, _worst = update_mem_estimate(0.0, xs[-1], worst_seen_mb=0.0,
                                            recent=list(xs[:-1]))
        # НИЖНИЙ ПОЛ ОБЯЗАН БЫТЬ И ЗДЕСЬ (найдено враждебным разбором 15.09). В
        # _feedback стоит new = max(new, MIN_SLOT_MB), а у семенной цены пола не было:
        # формула объявлена одной, но применялась по-разному, и семья с лёгкой историей
        # могла родить цену ниже 900 МБ - допуск стал бы делить бюджет почти на ноль.
        # Асимметрия двух путей, называющих себя одной формулой, - это и есть дефект.
        return max(float(price), MIN_SLOT_MB)

    def job_price_mb(self, job: PooledJob) -> float:
        """Цена задания для допуска: объявленная, но не ниже замеренной ядром."""
        return max(float(job.mem_mb or 0.0), float(getattr(self, "_kernel_price", 0.0) or 0.0))

    def _refusal(self, job: PooledJob, active: int, allow: int,
                 committed: float, budget: float, avail: float) -> str | None:
        if active >= allow:
            return "слоты (%d из %d)" % (active, allow)
        price = self.job_price_mb(job)
        if committed + price > budget:
            return ("бюджет памяти (нужно %.0f МБ по ядру, свободно %.0f)"
                    % (price, max(0.0, budget - committed)))
        if avail - price < self.avail_floor_mb:
            return ("живая память (доступно %.0f МБ, нужно %.0f по ядру, пол %.0f)"
                    % (avail, price, self.avail_floor_mb))
        return None

    def _log_disk_wait(self, job: PooledJob, need: float, free: float,
                       committed_disk: float) -> None:
        """The DISK refusal line - deliberately not the memory one.

        The 06.09 incident was diagnosed by hand from `df` because nothing in
        the server's log connected "the volume is full" to "these windows did
        it". This line names the window, what it wants and what is left, so
        the morning after reads itself.
        """
        now = self.clock()
        last = self.disk_waiting.get(job.window)
        if last is not None and now - last < DISK_WAIT_LOG_EVERY_SEC:
            return
        self.disk_waiting[job.window] = now
        self.log("ДИСК: окно %s %s..%s ждёт - свободно %.1f ГБ, нужно %.1f ГБ "
                 "(на томе %s %.1f ГБ, запас %.0f ГБ, живых окон %d на %.1f ГБ)"
                 % (job.window[0], job.window[1], job.window[2],
                    max(0.0, free - self.disk_reserve_mb - committed_disk) / 1024.0,
                    need / 1024.0, self._disk.get("path", "?"), free / 1024.0,
                    self.disk_reserve_mb / 1024.0,
                    len(self.live_windows), committed_disk / 1024.0))

    def admit(self) -> int:
        s = self.sample()
        active = len(self.futures)
        ncpu = int(s.get("ncpu") or 1)
        foreign = max(0.0, float(s.get("busy_cores") or 0.0) - active)
        cpu_cap = int(ncpu - RESERVE_CORES - foreign)
        allow = max(1, min(self.ceiling, cpu_cap)) if ncpu > 1 else self.ceiling
        total_mb = float(s.get("total_mb") or 0.0)
        avail_mb = float(s.get("avail_mb") or 0.0)
        committed = self.committed_mb()
        budget = self.budget_mb(total_mb, avail_mb, committed)
        # ЦЕНА ПО ЯДРУ КАК ПОЛ (14.09): модель приватной памяти занижала цену в 1.5 раза,
        # пул допускал 54 воркера на машину, которая держит 40, и кампания перестала
        # выдавать результаты вовсе при 99% процессора
        # ЦЕНА СЛОТА ПО ПРИВАТНОЙ ПАМЯТИ ГРУППЫ, А НЕ ПО ЕЁ ЗАРЯДУ (14.09): заряд
        # включает страничный кэш ленты, который общий и вытесняемый, и цена начинает
        # расти от того, что воркеру не принадлежит. anon - это ровно их собственное.
        self._kernel_price = kernel_price_mb(slice_anon_mb() or slice_charge_mb(),
                                             active, 0.0)
        self._probe_cache = {}          # one probe per window per cycle
        self._refresh_live_windows()
        disk_free = self.disk_free_mb()
        committed_disk = self.committed_disk_mb()
        # RAMP LIMIT, borrowed whole from batch_runner (T-184 + the 2026-07-29
        # swap incident): growth above the proven high-water mark is +2 per
        # cycle, replacing finished workers is free.
        room = refill_budget(active, allow, self.high_water)
        admitted = 0
        if avail_mb < self.avail_floor_mb:
            room = 0                    # emergency brake: no NEW admissions
        # РАЗВОДИМ РОЖДЕНИЯ (10.09): пока в первых секундах жизни сидит START_BURST_MAX
        # воркеров, новых не пускаем, сколько бы памяти ни было свободно. Это не про
        # бюджет, а про ПИК: он длится секунды и складывается, если стартовать пачкой.
        if self.newborns() >= START_BURST_MAX:
            room = 0
        psi = self.mem_pressure()
        if psi is not None and psi > MEM_PSI_CEILING:
            # ДАВЛЕНИЕ ВЫШЕ ПОРОГА - НЕ ПУСКАЕМ НОВЫХ, но и не трогаем работающих:
            # это тормоз, а не убийство. Свободная память может при этом выглядеть
            # достаточной - давление приходит раньше, чем кончается MemAvailable.
            if room:
                self.log("ДАВЛЕНИЕ ПАМЯТИ %.1f%% выше порога %.1f%% - новых не пускаю "
                         "(занято %d, доступно %.0f ГБ)"
                         % (psi, MEM_PSI_CEILING, active, avail_mb / 1024.0))
            room = 0
        ordered = self.ordered_queue()
        now = self.clock()
        head_blocked = False
        for i, job in enumerate(ordered):
            if admitted >= room:
                break
            ns = self.ns.get(job.ns)
            if ns is None or ns.dead:
                if job in self.queue:
                    self.queue.remove(job)
                continue
            # THE CLIENT'S OWN CEILING IS A SKIP, NEVER A HEAD BLOCK (T-229
            # п.6). It is not the farm refusing - it is this client saying
            # "no more than N of mine at once", so the queue must flow AROUND
            # it. Counted as a head block it would arm the anti-starvation
            # reserve and a campaign with 200 queued trials and a width of 12
            # would freeze the whole farm two minutes later.
            if ns.max_running and len(ns.running) >= ns.max_running:
                continue
            # RE-PRICE BEFORE THE CHECK, not after: feedback may have raised
            # this namespace's price since the job was queued, and checking
            # the stale price would admit a worker the budget cannot hold.
            job.mem_mb = ns.mem_mb
            # DISK FIRST, AND AS A SKIP (T-238). Not a head block: sidecars
            # outlive the job that built them, so draining the fleet frees
            # nothing and holding the queue here would idle the whole farm
            # until a human or the janitor turns up. See the module docstring.
            need_disk = self._disk_need(job)
            if need_disk > 0.0 and \
                    disk_free - self.disk_reserve_mb - committed_disk < need_disk:
                self._log_disk_wait(job, need_disk, disk_free, committed_disk)
                continue
            why = self._refusal(job, active + admitted, allow,
                                committed, budget, avail_mb)
            if why is not None:
                if i == 0:
                    head_blocked = True
                    if not self.head_blocked_since:
                        self.head_blocked_since = now
                        self.log("ОЖИДАНИЕ: %s/%s ждёт места - %s"
                                 % (job.ns, job.name, why))
                    elif now - self.head_blocked_since > self.head_reserve_sec:
                        # ANTI-STARVATION: the biggest job has waited long
                        # enough; stop feeding around it and let the fleet
                        # drain until it fits.
                        self.log("БРОНЬ: %s/%s ждёт %.0f с - новых допусков "
                                 "нет, пока не освободится %.0f МБ"
                                 % (job.ns, job.name,
                                    now - self.head_blocked_since, job.mem_mb))
                        break
                continue
            self._submit(ns, job)
            committed += job.mem_mb
            avail_mb -= job.mem_mb
            if need_disk > 0.0:
                # the promise is made HERE, not at the check: an admitted
                # window is pinned until its sidecars land, and the next job
                # in this very cycle must already see it as paid for
                self.live_windows[job.window] = need_disk
                committed_disk += need_disk
                self.disk_waiting.pop(job.window, None)
            admitted += 1
            self.log("ДОПУСК: %s/%s цена %.0f с, память %.0f МБ, диск %.1f ГБ "
                     "- занято %d из %d слотов, память %.0f из %.0f ГБ, "
                     "диск свободно %.1f ГБ, в очереди %d"
                     % (job.ns, job.name, job.cost, job.mem_mb,
                        need_disk / 1024.0, active + admitted, allow,
                        committed / 1024.0,
                        budget / 1024.0 if budget != float("inf") else -1.0,
                        ((disk_free - committed_disk) / 1024.0
                         if disk_free != float("inf") else -1.0),
                        len(self.queue)))
        if not head_blocked:
            self.head_blocked_since = 0.0
        if len(self.futures) > self.high_water:
            self.high_water = len(self.futures)
        return admitted

    def _submit(self, ns: Namespace, job: PooledJob) -> None:
        self.queue.remove(job)
        ns.running.add(job.name)
        fut = self._pool.submit(self._run_guarded, ns, job)
        self.futures[fut] = job
        self.started_at[fut] = self.clock()

    def newborns(self, now: float = None) -> int:
        """Сколько воркеров моложе START_BURST_SEC - то есть сидят в своём пике."""
        now = self.clock() if now is None else now
        live = set(self.futures)
        return sum(1 for f, t in self.started_at.items()
                   if f in live and now - t < START_BURST_SEC)

    def _run_guarded(self, ns: Namespace, job: PooledJob) -> dict:
        try:
            return self.runner(self, ns, job) or {}
        except Exception as e:                                   # noqa: BLE001
            # a runner that raises must not take the server down with it -
            # the job is reported failed and the slot comes back
            self.write_result(ns, job, {"error": "runner: %r" % (e,)})
            return {"ok": False, "secs": 0.0, "error": repr(e)}

    # -- results ------------------------------------------------------------
    def write_result(self, ns: Namespace, job: PooledJob, payload: dict) -> str:
        """Atomic publish into `<ns>_out/` - the client's poller must never
        scp a half-written result (batch_runner's own rule)."""
        os.makedirs(ns.out_path, exist_ok=True)
        out = os.path.join(ns.out_path, job.name.replace(".json", RESULT_SUFFIX))
        tmp = out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp, out)
        return out

    def announce(self, ns: Namespace, job: PooledJob, ok: bool, secs: float) -> None:
        """One line into `<ns>_out/progress.log` in batch_runner's EXACT
        format - that is what lets the client's existing stdout parser (and
        --follow, which just echoes this file) work unchanged."""
        line = ("[batch] %d %s %s (%.0fs)"
                % (ns.done, "ok" if ok else "FAIL", job.name, secs))
        try:
            os.makedirs(ns.out_path, exist_ok=True)
            with open(os.path.join(ns.out_path, PROGRESS_NAME), "a",
                      encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def reap(self) -> int:
        finished = [f for f in self.futures if f.done()]
        for fut in finished:
            job = self.futures.pop(fut)
            ns = self.ns.get(job.ns)
            try:
                info = fut.result() or {}
            except Exception as e:                               # noqa: BLE001
                info = {"ok": False, "secs": 0.0, "error": repr(e)}
            if ns is None:
                continue
            ns.running.discard(job.name)
            ns.done += 1
            self.done_total += 1
            ok = bool(info.get("ok"))
            secs = float(info.get("secs") or 0.0)
            self.announce(ns, job, ok, secs)
            self._feedback(ns, info)
            self.log("ГОТОВО: %s/%s за %.0f с - %s (посчитано всего %d)"
                     % (job.ns, job.name, secs, "ok" if ok else "ОШИБКА",
                        self.done_total))
        self._close_finished_namespaces()
        return len(finished)

    def _feedback(self, ns: Namespace, info: dict) -> None:
        """Ratchet this namespace's price by what really happened.

        Same two directions batch_runner learned the hard way: a kill means
        the estimate under-reserved (escalate x1.5 at once), a measured peak
        replaces the guess - but never BELOW the caller's declared prior,
        because light configs finish first and their modest peaks would
        re-inflate the fleet just in time for the heavy ones to balloon.
        """
        killed = info.get("killed")
        if killed:
            ns.kills += 1
            new = ns.mem_mb * 1.5
            self.log("!! %s: %s (кил #%d) - цена слота %.0f -> %.0f МБ"
                     % (ns.name, killed, ns.kills, ns.mem_mb, new))
            ns.mem_mb = new
            ns.worst_seen_mb = max(ns.worst_seen_mb, new / 1.15)
            return
        peak = float(info.get("peak_mb") or 0.0)
        ticks = int(info.get("tick_count") or 0)
        reported_private = float(info.get("private_mb") or 0.0)
        if peak <= 0 and reported_private <= 0:
            return
        shared = ticks * SHARED_BYTES_PER_TICK / (1024 * 1024)
        if shared > self.shared_mb:
            self.shared_mb = shared
        # ЛЕНТА ЗАПОМИНАЕТСЯ ПО СИМВОЛУ (14.09). Прежде хранился один максимум и
        # вычитался из бюджета однократно, как будто лента в машине одна; в полёте же
        # несколько ног, у каждой своя. Теперь рабочий набор считается по тем символам,
        # что реально считаются, и едет за кампанией сам - без числа про длину окна.
        _w = self.window_of(ns.meta) if getattr(ns, "meta", None) else None
        _sym = _w[0] if _w else None
        if _sym and shared > 0:
            if not hasattr(self, "tape_by_symbol"):
                self.tape_by_symbol = {}
            if shared > self.tape_by_symbol.get(_sym, 0.0):
                self.tape_by_symbol[_sym] = shared
        # ИЗМЕРЕННАЯ ПРИВАТНАЯ ПАМЯТЬ БЬЁТ ВЫЧИСЛЕННУЮ (13.09, T-281). Прежде приватная
        # получалась вычитанием ОЦЕНКИ общего блока (24 байта на тик) из пика RSS, и
        # оценка была неполной: она покрывает основную ленту, а воркер держит ещё ленту
        # конверсионной пары, бары и производные слои. Итог был виден числом: пул
        # резервировал 116.8 ГБ там, где машина занимала 36, и ферма стояла при 12%
        # процессора. Воркер теперь меряет Pss_Anon сам и присылает - вычитать нечего.
        # Точечность замера покрыта событийными защитами (кап cgroup, кил, живой пол).
        private = (max(300.0, reported_private) if reported_private > 0
                   else max(300.0, peak - shared))
        # пики RSS запоминаются ОТДЕЛЬНО: от них считается предел cgroup (13.09 ночь).
        # И ПО СЕМЬЕ, А НЕ ПО ОКНУ (14.09): пространство имён живёт одно задание, значит
        # его собственная история пуста ровно тогда, когда предел и назначается.
        # СЕМЬЯ ПИКОВ - ЦЕНОВАЯ, А НЕ ПРОСТО НОГА (T-327, 16.09). См. поправку в
        # докстроке price_family: смесь длин окна для предела cgroup НЕ безобидна.
        if peak > 0:
            ns.rss_peaks.append(peak)
            del ns.rss_peaks[:-20]
            fam = self.rss_hist.setdefault(
                price_family(ns.name, getattr(ns, "meta", None)), [])
            fam.append(peak)
            del fam[:-40]
        # СПИСОК НАБЛЮДЕНИЙ - СЕМЕЙНЫЙ (T-293, 15.09): у марафона пространство имён
        # живёт одно задание, и личный список всегда длиной в единицу. ns.recent_peaks
        # остаётся заполняться для журнала и тестов, как и обещано в его комментарии.
        ns.recent_peaks.append(float(private))
        del ns.recent_peaks[:-20]
        new, worst = update_mem_estimate(ns.mem_mb, private,
                                         worst_seen_mb=ns.worst_seen_mb,
                                         recent=self.recent_by_family.setdefault(
                                             price_family(ns.name, getattr(ns, "meta", None)),
                                             []))
        # ХРОНИЧЕСКИЙ НЕДОГРУЗ ЖИЛ ИМЕННО ЗДЕСЬ (12.09, требование оператора: «поднимаем
        # потолок на воркера, а потом сутки наблюдаем недогруз 70%»). Объявленная
        # драйвером цена была НЕСНИЖАЕМЫМ полом: марафон объявляет 6 000 МБ, воркер по
        # факту держит ~1 600 приватных, и бюджет резервировал вчетверо больше нужного -
        # 20 воркеров вместо 75 при том же железе. Замер приходил, но опустить цену не мог.
        # Прежнее обоснование («лёгкие конфиги финишируют первыми и сдуют цену как раз
        # перед тяжёлыми») закрыто ДРУГИМИ средствами, которых в тот день не было:
        # worst_seen_mb помнит худший пик ЭТОГО пространства имён и уже участвует в
        # update_mem_estimate; кап cgroup на воркера убивает беглеца, а не машину, и
        # берётся он из ИЗМЕРЕННОГО ПИКА RSS (ns.rss_peaks, memcap.limits_mb) - а вот
        # написанное здесь 12.09 "берётся из объявленной цены, то есть остаётся щедрым"
        # 13.09 опровергнуто машиной: цена стала приватной памятью, ядро считает RSS с
        # общей лентой, и предел 2 x 2 600 душил воркера с расходом 5 419 МБ до 2%
        # процессора (1 004 762 придушивания, опыт A/B дал 2% -> 91%); разводка
        # рождений держит всплеск первых секунд; живой пол avail_floor_mb стоит вторыми
        # воротами. Поэтому пол теперь - ХУДШИЙ НАБЛЮДЁННЫЙ пик, а не чужая догадка.
        new = max(new, MIN_SLOT_MB)
        if abs(new - ns.mem_mb) > 1.0:
            self.log("память по факту: %s пик %.0f МБ (общий блок %.0f -> "
                     "частная %.0f) - цена слота %.0f -> %.0f МБ"
                     % (ns.name, peak, shared, private, ns.mem_mb, new))
        ns.mem_mb, ns.worst_seen_mb = new, worst

    def _close_finished_namespaces(self) -> None:
        for ns in list(self.ns.values()):
            if ns.dead or not ns.stopped or ns.running:
                continue
            if any(j.ns == ns.name for j in self.queue):
                continue
            self.log("ЗАКРЫТО: %s - клиент отдал STOP, посчитано %d"
                     % (ns.name, ns.done))
            try:
                with open(os.path.join(ns.path, CLOSED_NAME), "w") as f:
                    f.write("%d\n" % ns.done)
            except OSError:
                pass
            # the OUT dir stays: the client may still be fetching results.
            # Only tracking stops (the disk janitor owns the directories).
            del self.ns[ns.name]

    # -- heartbeat ----------------------------------------------------------
    def heartbeat(self) -> dict:
        s = self.sample()
        active = len(self.futures)
        total_mb = float(s.get("total_mb") or 0.0)
        committed = self.committed_mb()
        budget = self.budget_mb(total_mb, float(s.get("avail_mb") or 0.0), committed)
        disk_free = self.disk_free_mb()
        rec = {
            "ts": self.clock(),
            "pid": os.getpid(),
            "active": active,
            "ceiling": self.ceiling,
            "free_slots": max(0, self.ceiling - active),
            "committed_mb": round(committed, 1),
            "budget_mb": None if budget == float("inf") else round(budget, 1),
            "avail_mb": round(float(s.get("avail_mb") or 0.0), 1),
            "queued": len(self.queue),
            "namespaces": sorted(self.ns),
            "done_total": self.done_total,
            # T-238: the disk column of the ledger, so `--status` answers
            # "why is the queue not moving" without an ssh and a df
            "disk_path": self._disk.get("path"),
            "disk_free_mb": None if disk_free == float("inf") else round(disk_free, 1),
            "disk_reserve_mb": round(self.disk_reserve_mb, 1),
            "disk_committed_mb": round(self.committed_disk_mb(), 1),
            "disk_live_windows": len(self.live_windows),
            "disk_waiting": sorted(" ".join(str(x) for x in w)
                                   for w in self.disk_waiting),
        }
        tmp = os.path.join(self.pool_dir, HEARTBEAT_NAME + ".tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(rec, f)
            os.replace(tmp, os.path.join(self.pool_dir, HEARTBEAT_NAME))
        except OSError as e:
            self.log("ПУЛЬС НЕ ЗАПИСАН: %r - клиенты уйдут на свои сессии" % (e,))
        now = self.clock()
        if now - self.last_pulse >= self.pulse_every_sec:
            self.last_pulse = now
            self.log("ПУЛЬС: занято %d из %d слотов (свободно %d), память "
                     "%.0f из %.0f ГБ, диск свободно %.1f ГБ (живых окон %d "
                     "на %.1f ГБ, ждут диска %d), пространств %d, в очереди "
                     "%d, посчитано %d"
                     % (active, self.ceiling, rec["free_slots"],
                        committed / 1024.0,
                        (budget / 1024.0) if budget != float("inf") else -1.0,
                        (disk_free / 1024.0) if disk_free != float("inf") else -1.0,
                        rec["disk_live_windows"],
                        rec["disk_committed_mb"] / 1024.0,
                        len(rec["disk_waiting"]),
                        len(self.ns), len(self.queue), self.done_total))
        return rec

    # -- the loop -----------------------------------------------------------
    def cycle(self) -> None:
        self.scan()
        self.reap()
        self.admit()
        self.heartbeat()

    def serve(self, interval: float = 1.0) -> int:
        self.log("СЕРВЕР ЗАДАНИЙ ФЕРМЫ поднят: %s, потолок %d слотов, "
                 "доля памяти %.0f процентов, пол живой памяти %.0f МБ, "
                 "дисковый запас %.0f ГБ на томе %s. "
                 "Пустая очередь - НЕ повод выходить."
                 % (self.pool_dir, self.ceiling, self.mem_fraction * 100.0,
                    self.avail_floor_mb, self.disk_reserve_mb / 1024.0,
                    self.disk_path()))
        while not self.stop_requested:
            if os.path.exists(os.path.join(self.pool_dir, STOP_NAME)):
                self.log("СЕРВЕР ОСТАНОВЛЕН: в корне пула лежит STOP "
                         "(в работе %d заданий - дожидаюсь)" % len(self.futures))
                break
            try:
                self.cycle()
            except Exception as e:                               # noqa: BLE001
                # a server that dies on one bad namespace is worse than no
                # server: the clients would all fall back at once
                self.log("оборот упал: %r - продолжаю" % (e,))
            time.sleep(interval)
        while self.futures:
            self.reap()
            time.sleep(0.5)
        self._pool.shutdown(wait=True)
        self.log("сервер закончил: посчитано %d заданий" % self.done_total)
        return 0


# ---------------------------------------------------------------------------
# the real worker launch (mirrors batch_runner.run_one, per-namespace)
# ---------------------------------------------------------------------------
def default_runner(pool: FarmPool, ns: Namespace, job: PooledJob) -> dict:
    """Run one config through remote_worker and publish its result.

    Everything that differs per namespace comes from NS.json: the symbol and
    window (a job may still override them with __symbol__/__date_from__/
    __date_to__, the multi-symbol contract), the worker flags, the python,
    and - importantly - the DISPATCHER's expected engine-core hash, so the
    2026-07-26 provenance pinning survives the move to a shared server.
    """
    cfg_path = os.path.join(ns.path, job.name)
    meta = ns.meta
    symbol = meta.get("symbol") or "?"
    date_from = meta.get("date_from") or "?"
    date_to = meta.get("date_to") or "?"
    flags = [str(x) for x in (meta.get("worker_flags") or [])]
    try:
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        symbol = cfg.get("__symbol__", symbol)
        date_from = cfg.get("__date_from__", date_from)
        date_to = cfg.get("__date_to__", date_to)
    except (OSError, ValueError):
        pass                        # malformed json fails loudly in the worker
    python = meta.get("python") or pool.python
    cmd = [python, "-m", "python_bridge.remote.remote_worker",
           cfg_path, symbol, date_from, date_to, *flags]
    if sys.platform.startswith("linux"):
        cmd = [python, "-m", "python_bridge.remote._pdeath", *cmd]
    env = {**os.environ, "NEVOD_PARENT_PID": str(os.getpid())}
    if meta.get("expect_core"):
        env["NEVOD_EXPECT_CORE"] = str(meta["expect_core"])
        env["NEVOD_STRICT_PROVENANCE"] = "1"
    timeout = float(meta.get("job_timeout") or 10800)
    t = time.time()
    # ПРЕДЕЛ НА ВОРКЕРА (09.09.2026): задание считается в собственной группе с
    # MemoryHigh/MemoryMax, поэтому переподписка безопасна - беглец падает один, а
    # задание идемпотентно и пересчитается. Машина без systemd-run получает команду
    # как есть.
    # ПРЕДЕЛ ОТ ИЗМЕРЕННОГО ПИКА RSS, А НЕ ОТ ЦЕНЫ ДОПУСКА (13.09 ночь, см. memcap),
    # и пики берутся ПО СЕМЬЕ пространств имён (14.09): у марафона окно = своё
    # пространство имён с одним заданием, и его личная история пуста всегда.
    _peaks = pool.rss_hist.get(price_family(ns.name, meta)) or ns.rss_peaks
    # приватное плато этого пространства имён и оценка общей ленты - реклейм-независимый
    # спрос (14.09): предел от одного пика тянул бы сам себя вниз
    _priv = sorted(float(x) for x in (ns.recent_peaks or []) if x and float(x) > 0)
    _priv90 = _priv[min(len(_priv) - 1, int(len(_priv) * 0.9))] if _priv else 0.0
    _hi, _mx = memcap.limits_mb(float(meta.get("mem_per_worker_mb") or 0), _peaks,
                                private_mb=_priv90, shared_mb=pool.shared_mb)
    cmd = memcap.wrap(cmd, None, high_mb=_hi, max_mb=_mx)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        pool.write_result(ns, job, {"error": "timeout after %.0fs" % timeout})
        return {"ok": False, "secs": time.time() - t}
    secs = time.time() - t
    if res.returncode != 0:
        death = classify_worker_death(res.returncode, res.stderr or "")
        if death:
            pool.write_result(ns, job, {"error": death, "killed": True})
            return {"ok": False, "secs": secs, "killed": death}
        pool.write_result(ns, job, {"error": (res.stderr or "")[-2000:]})
        return {"ok": False, "secs": secs}
    line = (res.stdout or "").strip().splitlines()
    payload_line = line[-1] if line else "{}"
    out = os.path.join(ns.out_path, job.name.replace(".json", RESULT_SUFFIX))
    tmp = out + ".tmp"
    os.makedirs(ns.out_path, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(payload_line)
    os.replace(tmp, out)
    info = {"ok": True, "secs": secs}
    try:
        pl = json.loads(payload_line)
        info["peak_mb"] = float(pl.get("peak_memory_mb") or 0.0)
        info["tick_count"] = int(pl.get("tick_count") or 0)
    except Exception:                                            # noqa: BLE001
        pass
    return info


# ---------------------------------------------------------------------------
# --follow: the client's ONE ssh session (replaces the private watch session)
# ---------------------------------------------------------------------------
def follow(pool_dir: str, ns_name: str, poll: float = 1.0,
           scan_every: float = 15.0, out=None, clock=time.time,
           max_seconds: float = 0.0) -> int:
    """Echo this namespace's completions to stdout and exit when it is done.

    WHY A FOLLOWER AND NOT A POLLING CLIENT. Today's client reads completions
    from the stdout of ONE ssh session (28 per-job logins wedged sshd/PAM on
    2026-07-09 - batch_runner's founding incident). A client polling the pool
    over ssh would recreate exactly that churn. So the shape is kept: one ssh
    session per client, and what it runs is this - a process that tails the
    server's progress.log and prints it verbatim, in batch_runner's format,
    so `run_jobs` parses it with the regex it already has.

    Exit condition mirrors the watch loop: the client dropped STOP AND every
    job it fed has a result. The directory scan is the safety net for a
    progress line lost to a truncated write - a missed line would otherwise
    hang the client until its own channel timeout.
    """
    out = out or sys.stdout
    ns_dir = os.path.join(pool_dir, ns_name)
    out_dir = ns_dir + "_out"
    progress = os.path.join(out_dir, PROGRESS_NAME)
    announced: set = set()
    pos = 0
    n = 0
    t0 = clock()
    last_scan = 0.0
    while True:
        try:
            with open(progress, encoding="utf-8", errors="replace") as f:
                f.seek(pos)
                while True:
                    # readline + tell, НЕ итерация по файлу: итерация читает
                    # блоками вперёд и запрещает tell(), а смещение, посчитанное
                    # по длине строки, разъезжается на первом же переводе строк.
                    # Хвост без перевода строки дочитывается следующим оборотом -
                    # сервер как раз дописывает эту строку.
                    line = f.readline()
                    if not line.endswith("\n"):
                        break
                    pos = f.tell()
                    parts = line.split()
                    name = parts[3] if len(parts) > 3 else ""
                    if name and name not in announced:
                        announced.add(name)
                        n += 1
                        out.write(line)
                        out.flush()
        except OSError:
            pass
        now = clock()
        if now - last_scan >= scan_every:
            last_scan = now
            try:
                for fn in sorted(os.listdir(out_dir)):
                    if not fn.endswith(RESULT_SUFFIX):
                        continue
                    name = fn[:-len(RESULT_SUFFIX)] + ".json"
                    if name in announced:
                        continue
                    announced.add(name)
                    n += 1
                    out.write("[batch] %d ok %s (0s)\n" % (n, name))
                    out.flush()
            except OSError:
                pass
        if os.path.exists(os.path.join(ns_dir, DEAD_NAME)):
            out.write("[pool] пространство %s снято сервером\n" % ns_name)
            out.flush()
            return 3
        if os.path.exists(os.path.join(ns_dir, STOP_NAME)):
            try:
                fed = {f for f in os.listdir(ns_dir)
                       if f.endswith(".json") and f != NS_META}
            except OSError:
                fed = set()
            if fed <= announced:
                return 0
        if max_seconds and clock() - t0 > max_seconds:
            return 4
        time.sleep(poll)


def heartbeat_age_cmd(pool_dir: str) -> str:
    """The ONE shell command every client uses to ask "is the pool alive".

    THE AGE IS COMPUTED ON THE FARM, deliberately: `date` and `stat` run in
    the same shell on the same clock, so no skew between the client's box and
    the server can turn a live pool into a dead one (or the reverse).

    Arithmetic expansion, not `expr`: `expr 0` exits 1, and dispatch's `_ssh`
    runs with check=True - a heartbeat written THIS second would have raised.

    It lives HERE, beside the server that writes the file, because there are
    now two clients asking it (dispatch.run_jobs and the optimizer's campaign
    channel, T-229 п.6) and a second hand-copied shell string is exactly how
    the slot ceiling ended up with four different values.
    """
    return (f"if [ -f {pool_dir}/{HEARTBEAT_NAME} ]; then "
            f"echo $(( $(date +%s) - $(stat -c %Y {pool_dir}/{HEARTBEAT_NAME}) )); "
            f"else echo -1; fi")


def parse_heartbeat_age(stdout: str | None) -> float | None:
    """Seconds since the heartbeat was written, or None if there is no pool.

    -1 is the server-less answer of the command above; anything unparseable
    (an ssh banner, an empty pipe, a shell error) is also "no pool" - the
    client's fallback is today's private watch session, so an unreadable
    answer must never read as a live server.
    """
    out = (stdout or "").split()
    if not out:
        return None
    try:
        age = float(out[-1])
    except (TypeError, ValueError):
        return None
    return age if age >= 0 else None


def read_heartbeat(pool_dir: str) -> dict | None:
    try:
        with open(os.path.join(pool_dir, HEARTBEAT_NAME), encoding="utf-8") as f:
            rec = json.load(f)
        return rec if isinstance(rec, dict) else None
    except (OSError, ValueError):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--serve", action="store_true",
                    help="поднять сервер заданий (не выходит на пустой очереди)")
    ap.add_argument("--follow", nargs=2, metavar=("POOL", "NS"),
                    help="печатать завершения одного пространства имён")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--pool-dir", default=None)
    ap.add_argument("--max-workers", type=int, default=0,
                    help="потолок слотов; по умолчанию fleet_policy.FARM_SLOT_CEILING")
    ap.add_argument("--python", default=None)
    ap.add_argument("--interval", type=float, default=1.0)
    # T-238: the ONLY way to exercise the disk ledger on the live farm without
    # actually filling /data - raise the reserve until the budget is below the
    # sum of two real windows and watch the second one wait. The default is
    # fleet_policy.FARM_DISK_RESERVE_GB and the watchdog never passes this.
    ap.add_argument("--disk-reserve-gb", type=float, default=None,
                    help="дисковый запас, ГБ (по умолчанию fleet_policy"
                         ".FARM_DISK_RESERVE_GB); поднять для мини-прогона")
    a = ap.parse_args(argv)
    if a.follow:
        return follow(a.follow[0], a.follow[1])
    pool_dir = a.pool_dir or pool_dir_for(ROOT)
    if a.status:
        rec = read_heartbeat(pool_dir)
        if not rec:
            print("пула нет: %s не читается" % os.path.join(pool_dir, HEARTBEAT_NAME))
            return 1
        age = time.time() - float(rec.get("ts") or 0)
        print("пул жив %.0f с назад: занято %s из %s, свободно %s, в очереди %s, "
              "пространств %d, посчитано %s"
              % (age, rec.get("active"), rec.get("ceiling"),
                 rec.get("free_slots"), rec.get("queued"),
                 len(rec.get("namespaces") or []), rec.get("done_total")))
        # T-238: the disk column, so "почему очередь стоит" is answered here
        # and not by an ssh and a df at two in the morning
        free = rec.get("disk_free_mb")
        waiting = rec.get("disk_waiting") or []
        print("диск %s: свободно %s ГБ, запас %.0f ГБ, живых окон %s на %.1f ГБ, "
              "ждут диска %d%s"
              % (rec.get("disk_path") or "?",
                 "-1" if free is None else "%.1f" % (float(free) / 1024.0),
                 float(rec.get("disk_reserve_mb") or 0.0) / 1024.0,
                 rec.get("disk_live_windows"),
                 float(rec.get("disk_committed_mb") or 0.0) / 1024.0,
                 len(waiting),
                 (": " + "; ".join(waiting)) if waiting else ""))
        return 0 if age <= HEARTBEAT_MAX_AGE_SEC else 1
    if a.serve:
        reserve = (None if a.disk_reserve_gb is None
                   else max(0.0, a.disk_reserve_gb) * 1024.0)
        return FarmPool(pool_dir, ceiling=a.max_workers, python=a.python,
                        disk_reserve_mb=reserve).serve(interval=a.interval)
    ap.error("нужен --serve, --follow или --status")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
