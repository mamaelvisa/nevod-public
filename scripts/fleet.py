# -*- coding: utf-8 -*-
"""Fleet supervisor over BOTH machines (T17, user directive 2026-08-06).

    python -X utf8 scripts/fleet.py status      # one-shot snapshot
    python -X utf8 scripts/fleet.py capacity    # what each host should run
    python -X utf8 scripts/fleet.py monitor     # standing loop, alerts

The lab's recurring failure is not a crashed run - it is a fleet that
LOOKS busy and is not: a queue that stalled, a farm sitting idle because
admission control zeroed itself, a box swapping, a volume 3 GB from full.
Every one of those has cost a night this month. This watches for them by
name on both hosts at once, with the evidence attached, and writes a
structured journal so the next incident can be diagnosed after the fact
instead of re-enacted.

It DIAGNOSES and reports; it does not restart things. Every incident this
month needed a different fix (a code bug, a stuck process, a full disk, a
saturated volume), and a canned recovery action would have papered over
three of the four - the boot-recovery script resurrecting 8 dead
campaigns into a swap storm is exactly what that mistake looks like.
Sizing IS enforced in code, at the one place workers are actually born:
python_bridge/study.dispatch_configs, via the same fleet_policy.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# scripts/ appended LAST (nothing there may shadow another import) - for stan_alert (T-483)
sys.path.append(os.path.join(ROOT, "scripts"))

from python_bridge.fleet_policy import (  # noqa: E402
    DISK_FLOOR_GB, FARM_CACHE_DIR, FARM_HOST, IO_FULL_PCT_CEILING, Anomaly,
    HostSample, assess, host_ceiling, is_underloaded, target_workers,
    sidecar_gb_for_window, worker_gb_for_window)
import stan_alert  # noqa: E402

# T-106: был литерал на стомегабитный провод; адрес теперь один, в fleet_policy.
FARM_SSH = FARM_HOST
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
FARM_CACHE = FARM_CACHE_DIR
LOCAL_CACHE = os.path.join(ROOT, "tick_cache")
JOURNAL = os.path.join(ROOT, "logs", "fleet_journal.jsonl")
LOG = os.path.join(ROOT, "logs", "fleet.log")

# A "worker" is a process that actually burns a core on backtests. The
# markers are MODULE/SCRIPT names and must be matched as whole tokens -
# `"remote_worker" in cmdline` counts the monitor's own diagnostic, any
# shell that merely printed the word, and this file's own source. That is
# the same substring-matching bug that twice made a monitor declare a live
# process dead this session; caught here on the first run (2026-08-06).
WORKER_MARKERS = ("remote_worker", "supervisor_worker", "batch_runner",
                  "xau_kamikaze")

# A DRIVER is not a worker (2026-08-12). walk_forward sat in WORKER_MARKERS
# above, and a walk-forward driver spends most of its life ASLEEP, waiting
# for the manager queue to admit its next fold. Measured that day: nine
# drivers waiting on one blocked ticket made the monitor report
# "local: воркеров 10/7" - a machine flagged as OVERLOADED while 3 of its
# 16 logical cores were busy and 53 of 80 GB were free. Every human and
# every detector reading that line was told the box was full when it was
# 73% idle, which is exactly the state in which nobody goes looking for the
# real jam.
#
# The mirror error was in the same count: during its OOS phase a driver
# forks a REAL pool, and those children (multiprocessing spawn_main) match
# no marker at all - so a driver burning eight cores also counted as one.
# Wrong in both directions, from the same idea that a process name tells
# you what a machine is doing. Children of our own processes are counted
# below, by parentage, whatever they are called.
DRIVER_MARKERS = ("walk_forward",)

# ТРЕТИЙ ВИД: считает В СВОЁМ ЖЕ ПРОЦЕССЕ (T-105, 2026-08-17). Ни воркеров под
# ним, ни детей пула - движок крутится прямо в нём, поэтому оба прежних вида
# его не видят.
#
# ПОВОД, измеренный в тот же день. `verify_catalog_run` считал питоновскую
# сторону штормового окна - pid 3940, 577 с CPU, 983 МБ, - а `run_health.py` в
# ту же секунду печатал «считающих прогонов не найдено». Это самый длинный
# одиночный прогон в проекте, и по ответу этого прибора принимают два решения:
# можно ли править python_bridge (дочерние процессы пула переимпортируют модуль
# на лету) и свободен ли терминал. Оба были приняты бы неверно.
#
# Тот же класс, что T-088 (прибор знал только детей пула и не видел путь
# optuna) и T-093 (опознание демонов подстрокой): список видов запуска рос, а
# опознание - нет.
#
# ЧЕТВЁРТЫЙ СЛУЧАЙ ТОГО ЖЕ КЛАССА, 21.09.2026. На машине шёл портфельный
# прогон T-278 - двенадцать ног, шесть часов, 6.2 ГБ, - а run_health в ту
# же секунду печатал «считающих прогонов не найдено». Это САМЫЙ ДОРОГОЙ
# одиночный прогон проекта, и он же тот, чью цену T-278 называет долгом.
# Добавлены он и сканер архива t380_ticker_fatality (62 минуты в один
# процесс). Список растёт четвёртый раз - это лечится ПРАВИЛОМ, а не
# дописыванием имён, и правило заведено отдельной задачей.
# T-405 (28.09): ПОДСТРАХОВКА, А НЕ ИСТОЧНИК. Одиночку опознаёт ПРИЗНАК (scripts/solo_ident.py: скрипт из
# scripts/ этого дерева, живёт от минуты и считает), и сторож живого кода и run_health зовут его; список
# ниже оставлен только на случай, если признак не сработает. Дописывать в него имена больше не нужно.
SOLO_MARKERS = ("verify_catalog_run", "verify_engine_determinism",
                "verify_portfolio_determinism", "t041_smoke",
                "t278_joint_shock", "t380_ticker_fatality")

# atomic writes here are "<path>.<pid>.tmp" - the pid is what tells a live
# write from crash debris
import re as _re                                            # noqa: E402
_TMP_PID = _re.compile(r"\.(\d+)\.tmp$")


def classify_processes(procs: list) -> tuple[int, int]:
    """(workers, drivers) from [(pid, ppid, name, cmdline), ...].

    Three passes over the same snapshot, no process objects, so the rule can
    be tested against hand-written process tables:
      1. cmdline markers name the true workers and the drivers;
      2. anything descended from one of ours is compute too, whatever it is
         called - that is where a driver's OOS pool lives (spawn_main
         children carry no marker at all);
      3. a driver is never a worker, even when it is the parent of some.

    Both halves were wrong before 2026-08-12: an idle driver counted as a
    busy worker, and a driver running an eight-wide pool also counted as
    one. See DRIVER_MARKERS.
    """
    by_pid = {}
    for pid, ppid, name, cmdline in procs:
        by_pid[pid] = (ppid, name, cmdline)
    workers: set[int] = set()
    drivers: set[int] = set()
    for pid, (ppid, name, cmdline) in by_pid.items():
        if _is_worker_cmdline(cmdline or [], name or "", DRIVER_MARKERS):
            drivers.add(pid)
        elif _is_worker_cmdline(cmdline or [], name or ""):
            workers.add(pid)
    ours = workers | drivers
    for pid, (ppid, name, cmdline) in by_pid.items():
        if pid in ours or "python" not in (name or "").lower():
            continue
        # walk up to a bounded depth: deep chains are not a thing here, and
        # an unbounded walk over a corrupt table must not spin
        cur, hops = ppid, 0
        while cur in by_pid and hops < 8:
            if cur in ours:
                workers.add(pid)
                break
            cur = by_pid[cur][0]
            hops += 1
    return len(workers), len(drivers)


def _count_local_processes() -> tuple[int, int]:
    """classify_processes over the live machine, minus this process."""
    import psutil          # local, same as every other collector here
    me = os.getpid()
    rows = []
    for p in psutil.process_iter(["name", "cmdline", "pid", "ppid"]):
        try:
            if p.info["pid"] == me:
                continue
            rows.append((p.info["pid"], p.info.get("ppid") or 0,
                         p.info.get("name") or "", p.info.get("cmdline") or []))
        except Exception:   # noqa: BLE001
            continue
    return classify_processes(rows)


def _is_worker_cmdline(tokens: list, exe_name: str, markers=WORKER_MARKERS) -> bool:
    """True only if THE THING PYTHON WAS TOLD TO RUN is one of `markers`.

    Delegates to python_bridge/proc_ident.py since T-028 (2026-08-15). The
    rule tightened in one respect that matters: it used to scan EVERY token,
    so a worker path passed as an ARGUMENT to something else counted as a
    worker. Now only the executable position counts - `-m MODULE` or the
    first positional script - and everything after it belongs to the
    program. `exe_name` is kept in the signature (callers pass it) but the
    interpreter test now reads argv[0], which is the token that decides.
    """
    from python_bridge.proc_ident import marker_of
    return marker_of(tokens or [], tuple(markers)) is not None

POLL_SEC = 120
HEARTBEAT_SEC = 3600
ALERT_COOLDOWN_SEC = 20 * 60

# per-worker RAM budget. Deliberately NOT the optimistic 2.6 GB the old
# local sizing used: a gold grid cycle measured 12-26 GB during T11, and
# the honest default has to survive the heaviest study, not the lightest.
DEFAULT_PER_WORKER_GB = 4.0


def _log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _journal(rec: dict) -> None:
    rec["ts"] = time.time()
    rec["iso"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


#: журнал уборщика диска - доказательство того, что местом кто-то УПРАВЛЯЕТ
JANITOR_JOURNAL = os.path.join(ROOT, "logs", "disk_janitor.jsonl")
#: три каденции уборщика (15 мин) - если за это время он не отметился,
#: считаем, что автомата нет, и голос про диск снова нужен
JANITOR_FRESH_SEC = 45 * 60


def disk_is_managed(now: float | None = None,
                    journal: str = JANITOR_JOURNAL) -> bool:
    """Есть ли живой уборщик диска прямо сейчас.

    ЗАЧЕМ (просьба оператора, 2026-08-11). До появления уборщика DISK_LOW
    был единственным, кто замечал заканчивающееся место, и будил человека
    голосом. Теперь местом управляет автомат с полом 30 ГБ и целью 60 - он
    СОЗНАТЕЛЬНО даёт свободному месту опускаться до пола, прежде чем
    начать уборку. То есть предупреждение о диске стало срабатывать при
    полностью нормальной работе: человека зовут посмотреть на то, что уже
    решается без него.

    Молчание при этом не слепое: если журнал уборщика не обновлялся, значит
    автомата нет (снят, отключён, упал) - и голос про диск немедленно
    возвращается, потому что тогда предупреждать снова некому. Сам уборщик
    зовёт человека сам, но только когда НЕ СМОГ восстановить пол.
    """
    try:
        age = (now or time.time()) - os.path.getmtime(journal)
    except OSError:
        return False
    return age <= JANITOR_FRESH_SEC


def _alert(msg: str, severity: str = "warn") -> None:
    """T-483 (28.09.2026): a TEXT notification to the operator's assistant
    assistant via scripts/stan_alert.py; the old voice (alert_user.ps1) speaks
    only when the text path fails. Never raises."""
    _log(f"ALERT: {msg}")
    if stan_alert.notify("fleet.py", msg, severity=severity) == "lost":
        _log("  (алерт не отработал: stan_alert -> lost, logs/stan_alert.log)")


# --- collection ------------------------------------------------------------

def sample_local() -> HostSample:
    import psutil
    try:
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        disks = {}
        for path in (LOCAL_CACHE, ROOT):
            try:
                # follow the junction: the cache lives on D:, and measuring
                # C: instead is exactly why a 69 GB sweep looked like it
                # freed nothing (2026-08-06)
                real = os.path.realpath(path)
                disks[real[:3]] = psutil.disk_usage(real).free / 2**30
            except OSError:
                pass
        workers, drivers = _count_local_processes()
        # Windows has no load average; approximate with busy cores so the
        # OVERLOAD rule means the same thing on both hosts
        load = psutil.cpu_percent(interval=1.0) / 100.0 * psutil.cpu_count()
        cache_gb, cache_tmp = None, 0
        try:
            real = os.path.realpath(LOCAL_CACHE)
            tot = 0
            with os.scandir(real) as it:
                for e in it:
                    if not e.is_file():
                        continue
                    tot += e.stat().st_size
                    # DEBRIS = a tmp whose WRITER IS GONE. Counting all of
                    # them fired on the first campaign that used a cross:
                    # CADJPY needs USDJPY to convert JPY profit into account
                    # currency, and seven workers built that sidecar at once,
                    # so seven live atomic writes read as seven crashes.
                    # cache_gc has used the pid-alive test all along; the
                    # monitor was the one guessing.
                    if e.name.endswith(".tmp"):
                        m = _TMP_PID.search(e.name)
                        if m and psutil.pid_exists(int(m.group(1))):
                            continue        # writer alive - a live write
                        cache_tmp += 1
            cache_gb = tot / 2**30
        except OSError:
            pass
        return HostSample(
            name="local", cores=psutil.cpu_count(logical=False) or 1,
            load1=load, mem_total_gb=vm.total / 2**30,
            mem_avail_gb=vm.available / 2**30,
            swap_used_gb=sw.used / 2**30, disks=disks, workers=workers,
            drivers=drivers, cache_gb=cache_gb, cache_tmp=cache_tmp,
            swap_is_pressure=False)     # Windows pagefile: see HostSample
    except Exception as e:      # noqa: BLE001
        return HostSample(name="local", cores=1, reachable=False, error=repr(e))


_FARM_PROBE = r'''
import json, os, re, subprocess
out = {}
out["cores"] = os.cpu_count()
try:
    out["load1"] = float(open("/proc/loadavg").read().split()[0])
except Exception: pass
try:
    mi = {}
    for ln in open("/proc/meminfo"):
        k, v = ln.split(":", 1)
        mi[k] = float(v.strip().split()[0]) / 1048576.0   # kB -> GiB
    out["mem_total_gb"] = mi.get("MemTotal")
    out["mem_avail_gb"] = mi.get("MemAvailable")
    out["swap_used_gb"] = mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)
except Exception: pass
try:
    # avg60 of "full" stall - the metric that exposed the 2026-08-04 wedge
    for ln in open("/proc/pressure/io"):
        if ln.startswith("full"):
            out["io_full_pct"] = float(re.search(r"avg60=([\d.]+)", ln).group(1))
except Exception: pass
disks = {}
for path in ("CACHE_PATH", "/"):
    try:
        st = os.statvfs(path)
        disks[path] = st.f_bavail * st.f_frsize / 2**30
    except Exception: pass
out["disks"] = disks
try:
    tot, tmp = 0, 0
    with os.scandir("CACHE_PATH") as it:
        for e in it:
            if not e.is_file(): continue
            tot += e.stat().st_size
            if e.name.endswith(".tmp") and not _pid_alive(e.name): tmp += 1
    out["cache_gb"] = tot / 2**30
    out["cache_tmp"] = tmp
except Exception: pass
try:
    # whole-TOKEN match, same rule as the local side: a substring match
    # counts this very probe, the ssh command carrying it, and any shell
    # that merely printed the word
    ps = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True).stdout
    marks = ("remote_worker", "supervisor_worker", "batch_runner",
             "xau_kamikaze", "walk_forward")
    me = str(os.getpid())
    n = 0
    pids = []
    for ln in ps.splitlines():
        parts = ln.split()
        if not parts or parts[0] == me:
            continue
        toks, exe = parts[1:], (parts[1] if len(parts) > 1 else "")
        if "python" not in exe.rsplit("/", 1)[-1].lower():
            continue
        for t in toks:
            b = t.rsplit("/", 1)[-1]
            if (b.endswith(".py") and b[:-3] in marks) or \
               (t.startswith("python_bridge.") and t.rsplit(".", 1)[-1] in marks):
                n += 1
                pids.append(parts[0])
                break
    out["workers"] = n
    # СКОЛЬКО ВОРКЕР ЕСТ НА САМОМ ДЕЛЕ. Иначе монитор считает ёмкость по
    # умолчанию 4 ГБ, а окно CADJPY на 132M тиков стоит ~8.2 ГБ - и монитор
    # кричит UNDERLOAD про слоты, которые политика уже отвергла по памяти.
    # Ровно тот "non-incident", ради устранения которого fleet_policy и
    # заводился. Меряем, а не предполагаем.
    # ОКНО из командной строки воркера: remote_worker получает
    # "<cfg.json> SYMBOL FROM TO ...", и это ровно тот признак, по которому
    # шлюз считает память. RSS для этого не годится - тики отображены в
    # память, поэтому resident набирается медленно и ЗАНИЖАЕТ обязательство
    # (замерено 07.08: 1.77 ГБ при оценке окна 8.2 ГБ).
    win = None
    for ln in ps.splitlines():
        if "remote_worker" not in ln and "supervisor_worker" not in ln:
            continue
        t = ln.split()
        for i, x in enumerate(t):
            if x.endswith(".json") and i + 3 < len(t):
                sym, a, b = t[i + 1], t[i + 2], t[i + 3]
                if len(sym) >= 6 and a.count("-") == 2 and b.count("-") == 2:
                    win = f"{sym}:{a}:{b}"
                break
        if win:
            break
    if win:
        out["active_window"] = win
    rss = []
    for pid in pids:
        try:
            with open(f"/proc/{pid}/status") as f:
                for ln in f:
                    if ln.startswith("VmRSS:"):
                        rss.append(int(ln.split()[1]) / 1024 / 1024)  # ГБ
                        break
        except Exception:
            pass
    if rss:
        out["worker_rss_gb"] = sum(rss) / len(rss)
    # ЖИВ ЛИ САМ РАННЕР. Его счётчикам можно верить только пока он дышит:
    # иначе последняя строка законченной кампании правила бы следующей.
    # Это состояние, а не таймер - никакой константы "свежести" не нужно.
    out["runner_alive"] = any(
        "batch_runner" in ln for ln in ps.splitlines()
        if ln.split() and ln.split()[0] != me)
except Exception: pass
try:
    # ФАКТИЧЕСКАЯ КВОТА РАННЕРА. batch_runner с 13.07.2026 сам придерживает
    # слоты по обратной связи от памяти (тогда ферма ушла в своп так, что не
    # проходил даже ssh-хендшейк) и печатает решение в <out_dir>/progress.log:
    #   [batch] adaptive allowance: 5 (active 0, queued 0)
    # Монитор про эту квоту не знал и считал придержанный слот недогрузом -
    # ровно та болезнь, ради которой заводился fleet_policy («монитор кричит
    # UNDERLOAD про слоты, которые диспетчер уже отверг по памяти»), только
    # квота появилась позже общей политики. Берём цифры у того, кто их
    # принимает, вместо того чтобы гадать по таймеру.
    newest, newest_mt = None, 0.0
    for root in ("/home/worker/setka/scratch", "/data"):
        for dp, dns, fns in os.walk(root):
            if dp.count("/") - root.count("/") > 3:
                dns[:] = []
                continue
            if "progress.log" in fns:
                p = os.path.join(dp, "progress.log")
                try: mt = os.path.getmtime(p)
                except OSError: continue
                if mt > newest_mt: newest, newest_mt = p, mt
    if newest:
        last = None
        with open(newest, errors="replace") as f:
            for ln in f:
                if "adaptive allowance:" in ln: last = ln
        if last:
            m = re.search(r"allowance:\s*(\d+)\s*\(active\s*(\d+),\s*queued\s*(\d+)\)", last)
            if m:
                out["runner_allowance"] = int(m.group(1))
                out["runner_active"] = int(m.group(2))
                out["runner_queued"] = int(m.group(3))
        # ЗАВЕРШИВШИЙСЯ раннер - не то же, что убитый (20:12 09.08.2026:
        # ферма 0 из 8 шестнадцать минут, тревога, а раннер честно дописал
        # "WATCH mode finished: 24 configs" и вышел - его пакет раздан,
        # локальный хвост кампании доигрывается). Мёртвому раннеру верить
        # нельзя; завершившемуся - можно: финальная строка однозначна, а с
        # пер-прогонными токенами свежайший progress.log принадлежит
        # текущей кампании и не может править чужой.
        finished = False
        with open(newest, errors="replace") as f:
            for ln in f:
                if "WATCH mode finished" in ln: finished = True
                elif "adaptive allowance" in ln: finished = False
        if finished:
            out["runner_finished"] = True
except Exception: pass
print(json.dumps(out))
'''


def sample_farm(retries: int = 1) -> HostSample:
    """One ssh round-trip for the whole reading, with ONE retry.

    The retry is not cosmetic: the first HOST_UNREACHABLE this monitor
    ever raised (2026-08-06 11:21) was a single "connect: timed out" on
    the LAN path, cleared two minutes later, with sshd's journal showing
    no arriving connection at all and the farm's I/O pressure at zero -
    a network hiccup, not a wedge. Waking a human for that is how a
    monitor teaches people to ignore it.
    """
    try:
        probe = _FARM_PROBE.replace("CACHE_PATH", FARM_CACHE)
        r = subprocess.run(["ssh", *SSH_OPTS, FARM_SSH, "python3 -"],
                           input=probe, text=True, capture_output=True,
                           timeout=90)
        if r.returncode != 0:
            if retries > 0:
                time.sleep(5)
                return sample_farm(retries - 1)
            return HostSample(name="farm", cores=1, reachable=False,
                              error=(r.stderr or "ssh failed")[-200:])
        d = json.loads(r.stdout.strip().splitlines()[-1])
        return HostSample(name="farm", cores=d.get("cores") or 1,
                          load1=d.get("load1"),
                          mem_total_gb=d.get("mem_total_gb"),
                          mem_avail_gb=d.get("mem_avail_gb"),
                          swap_used_gb=d.get("swap_used_gb"),
                          io_full_pct=d.get("io_full_pct"),
                          disks=d.get("disks") or {},
                          workers=d.get("workers") or 0,
                          cache_gb=d.get("cache_gb"),
                          cache_tmp=d.get("cache_tmp") or 0,
                          worker_rss_gb=d.get("worker_rss_gb"),
                          active_window=d.get("active_window"),
                          runner_alive=bool(d.get("runner_alive")),
                          runner_finished=bool(d.get("runner_finished")),
                          runner_allowance=d.get("runner_allowance"),
                          runner_active=d.get("runner_active"),
                          runner_queued=d.get("runner_queued"))
    except Exception as e:      # noqa: BLE001
        if retries > 0:
            time.sleep(5)
            return sample_farm(retries - 1)
        return HostSample(name="farm", cores=1, reachable=False, error=repr(e))


def ticks_in_window(spec: str) -> int | None:
    """Tick count of a cached window, from parquet metadata (no data read).

    spec is "SYMBOL:FROM:TO" or just "SYMBOL" (widest cached window). The
    footprint of a worker follows this number, so the gate reads it rather
    than believing a hand-typed GB figure.

    ОКНО ИЩЕТСЯ ПО ПОКРЫТИЮ, А НЕ ПО ТОЧНОМУ СОВПАДЕНИЮ ДАТ (08.08.2026).
    Здесь стояло равенство обеих границ - и оно не срабатывало НИКОГДА:
    имя файла несёт окно ЗАКАЧКИ, а фолд просит своё. Золото просило
    2022-06-01..2023-12-01, в кэше лежало XAUUSD_2022-06-01_2023-12-22 -
    конец не совпал, функция вернула None, и весь сайзинг «по окну»
    молча падал на слепые 12 ГБ на воркер. Для КАЖДОГО символа и КАЖДОГО
    окна, а не только для золота.

    Цена ошибки: ферма держала 2 воркера там, где по измеренному RSS
    (1.6 ГБ) помещается 8-11, то есть вчетверо-впятеро меньше пропускной
    способности на каждой удалённой кампании с момента «починки» - и
    ровно отсюда бесконечный UNDERLOAD в мониторе.

    Берётся НАИМЕНЬШЕЕ покрывающее окно: воркер откроет самое узкое из
    подходящих, и мерить надо его, а не самый широкий файл в кэше.
    """
    import glob
    import re
    try:
        import pyarrow.parquet as pq
    except ImportError:
        return None
    parts = spec.split(":")
    sym = parts[0].upper()
    pat = re.compile(rf"^{sym}_(\d{{4}}-\d{{2}}-\d{{2}})_(\d{{4}}-\d{{2}}-\d{{2}})_")
    best = None
    for p in glob.glob(os.path.join(LOCAL_CACHE, f"{sym}_*.parquet")):
        if p.endswith("_rates.parquet"):
            continue
        m = pat.match(os.path.basename(p))
        if not m:
            continue
        if len(parts) >= 3:
            # ПОКРЫТИЕ: файл годится, если начинается не позже и кончается не
            # раньше запрошенного окна. Сравнение строк ISO-дат корректно -
            # они лексикографически упорядочены.
            if m.group(1) > parts[1] or m.group(2) < parts[2]:
                continue
            # из покрывающих берём САМОЕ УЗКОЕ (воркер откроет его)
            if best is None or os.path.getsize(p) < os.path.getsize(best):
                best = p
        elif best is None or os.path.getsize(p) > os.path.getsize(best):
            best = p                    # без дат - самое широкое окно символа
    if not best:
        return None
    try:
        return int(pq.ParquetFile(best).metadata.num_rows)
    except Exception:      # noqa: BLE001
        return None


def sidecars_present(spec: str, host: str) -> bool:
    """Does the derived mmap layer for this window already exist?

    Without this the gate charges every run for sidecars it may not need,
    and an over-cautious gate is one people route around - which is how
    the guard became optional in the first place.
    """
    sym = spec.split(":")[0].upper()
    pat = f"{sym}_*"
    if len(spec.split(":")) >= 3:
        _s, a, b = spec.split(":")[:3]
        pat = f"{sym}_{a}_{b}_*"
    if host == "local":
        import glob
        return bool(glob.glob(os.path.join(LOCAL_CACHE, pat + ".times.npy")))
    try:
        r = subprocess.run(
            ["ssh", "-n", *SSH_OPTS, FARM_SSH,
             f"ls {FARM_CACHE}/{pat}.times.npy >/dev/null 2>&1 && echo yes"],
            capture_output=True, text=True, timeout=30)
        return "yes" in (r.stdout or "")
    except Exception:      # noqa: BLE001
        return False       # unknown -> charge for them (safe direction)


def queue_depth() -> int:
    """Jobs waiting. An idle fleet with an empty queue is CORRECT - this
    number is what separates 'idle' from 'stalled', and getting it wrong
    is the lab's most repeated false alarm."""
    try:
        from python_bridge.manager.queue_store import (QueueStore,
                                                       DEFAULT_QUEUE_DIR)
        store = QueueStore(DEFAULT_QUEUE_DIR)
        return len([t for t in store.list(states=("queued", "running"))])
    except Exception:           # noqa: BLE001
        return 0


def requested_remote_workers() -> int | None:
    """Сколько удалённых воркеров ПРОСИТ текущая работа.

    Последний слой той же ошибки: даже посчитав память по окну, монитор
    сравнивает с тем, что МОЖЕТ машина, а не с тем, что ХОЧЕТ работа. После
    того как walk_forward стал сам ограничивать себя по окну (3 воркера на
    CADJPY), ферма при 4 работающих из 6 "возможных" продолжала числиться
    недогруженной - хотя больше просто никто не просил.

    UNDERLOAD должен значить «работа хочет больше, и машина может», а не
    «у машины есть свободная память». Возвращаем None, если работы нет или
    она не удалённая: тогда потолок остаётся машинным.
    """
    try:
        from python_bridge.manager.queue_store import (QueueStore,
                                                       DEFAULT_QUEUE_DIR)
        store = QueueStore(DEFAULT_QUEUE_DIR)
        want = [int(t.args.get("remote_max_workers") or 0)
                for t in store.list(states=("queued", "running"))
                if isinstance(t.args, dict) and t.args.get("remote")]
        want = [w for w in want if w > 0]
        return sum(want) if want else None
    except Exception:           # noqa: BLE001
        return None


def requested_local_workers() -> int | None:
    """Сколько ЛОКАЛЬНЫХ воркеров просит текущая работа.

    Зеркало requested_remote_workers, которого не хватало. Ферму спрашивали
    «сколько хочет работа», а локальную машину судили по ядрам - и она
    вечно числилась недогруженной.

    Замер 08.08.2026 22:51: монитор объявил «в очереди 1, воркеров 4 из 7»,
    а задача кампании в тот же миг несла max_workers=4 при четырёх живых
    воркерах. Недостача ровно ноль; вся тревога была из-за того, что потолок
    брался от железа, а не от запроса. Кампания сама выбирает себе локальный
    предел по памяти окна (walk_forward._local_slots), то есть число уже
    посчитано тем, кто знает окно - остаётся его не игнорировать.

    None означает «работа не заявляет локальной потребности»: тогда потолок
    остаётся машинным, как раньше.
    """
    try:
        from python_bridge.manager.queue_store import (QueueStore,
                                                       DEFAULT_QUEUE_DIR)
        store = QueueStore(DEFAULT_QUEUE_DIR)
        want = [int(t.args.get("max_workers") or 0)
                for t in store.list(states=("queued", "running"))
                if isinstance(t.args, dict)]
        want = [w for w in want if w > 0]
        return sum(want) if want else None
    except Exception:           # noqa: BLE001
        return None


# --- presentation ----------------------------------------------------------

def _fmt(s: HostSample, cap, qd: int) -> str:
    if not s.reachable:
        return f"  {s.name:6}: НЕДОСТУПНА ({s.error})"
    free = s.cache_disk_free_gb
    return (f"  {s.name:6}: воркеров {s.workers}/{cap.target} "
            f"{'' if not s.drivers else f'(+{s.drivers} драйверов ждут) '}"
            f"(упор: {cap.limited_by}) | ядер {s.cores} | загрузка "
            f"{s.load1:.0f} | память {s.mem_avail_gb:.0f}/{s.mem_total_gb:.0f} ГБ"
            f"{'' if not s.swap_used_gb else f' | своп {s.swap_used_gb:.1f} ГБ'}"
            f" | диск {free:.0f} ГБ"
            f"{'' if s.io_full_pct is None else f' | в/в {s.io_full_pct:.0f}%'}")


def _per_worker(s: HostSample, fallback: float) -> float:
    """Сколько ЭТОТ воркер ест на самом деле, если есть кого измерить.

    Умолчание 4 ГБ описывает средний прогон, а не текущий. Окно CADJPY на
    132M тиков стоит ~8.2 ГБ: шлюз это знает и даёт 4 слота, а монитор без
    измерения рисует 12 и кричит UNDERLOAD про слоты, которые политика уже
    отвергла. Это ровно тот "non-incident", ради устранения которого
    fleet_policy и заводился - только спор шёл не между константами, а
    между константой и реальностью.

    Берём МАКСИМУМ из умолчания и измеренного: воркер, который ещё
    разогревается, не должен занизить оценку (уже подводило 06.08 - RSS,
    снятый через две минуты после старта, недооценил на треть).
    """
    if s.workers and s.active_window:
        try:
            # ticks может быть None (среза нет в ЛОКАЛЬНОМ кэше - он на
            # ферме). Отдаём как есть: worker_gb_for_window сама вернёт
            # консервативные 12 ГБ на неизвестное окно, ровно как это делает
            # шлюз ("окно не найдено в кэше -> 12.0 ГБ на воркер"). Монитор и
            # шлюз обязаны отвечать ОДИНАКОВО - иначе они спорят, а спор двух
            # оценок и есть тот "non-incident", ради которого политика общая.
            return max(fallback, worker_gb_for_window(ticks_in_window(s.active_window)))
        except Exception:      # noqa: BLE001
            pass
    # RSS оставлен как справочная величина, но для ЁМКОСТИ не годится:
    # mmap-тики делают resident меньше реального обязательства.
    return fallback


def snapshot(per_worker_gb: float) -> tuple[list, list[Anomaly], int]:
    samples = [sample_local(), sample_farm()]
    qd = queue_depth()
    rows, anomalies = [], []
    want_remote = requested_remote_workers()
    want_local = requested_local_workers()
    for s in samples:
        ceiling = host_ceiling(s.name)
        # потолок ограничен ещё и ЗАПРОСОМ работы: машина может больше, но
        # если никто не просит, это не недогруз (см. requested_remote_workers)
        if s.name == "farm" and want_remote:
            ceiling = min(ceiling, want_remote)
        # ТО ЖЕ для локальной машины. Спрашивали только ферму, а локальную
        # судили по ядрам - отсюда вечное «4 из 7» при ровно четырёх
        # запрошенных воркерах (08.08.2026).
        if s.name == "local" and want_local:
            ceiling = min(ceiling, want_local)
        cap = target_workers(s, _per_worker(s, per_worker_gb), cap=ceiling)
        rows.append((s, cap))
        anomalies.extend(assess(s, cap, qd))
    return rows, anomalies, qd


def cmd_status(args) -> None:
    rows, anomalies, qd = snapshot(args.per_worker_gb)
    print(f"ФЛОТ на {time.strftime('%H:%M:%S')} | в очереди: {qd}")
    for s, cap in rows:
        print(_fmt(s, cap, qd))
    if anomalies:
        print("\nНАЙДЕНО:")
        for a in anomalies:
            mark = {"alarm": "!!", "warn": " !", "info": "  "}[a.severity]
            print(f" {mark} [{a.code}] {a.host}: {a.detail}")
    else:
        print("\nаномалий нет")


def cmd_capacity(args) -> None:
    for s in (sample_local(), sample_farm()):
        cap = target_workers(s, args.per_worker_gb, cap=host_ceiling(s.name))
        print(f"{s.name}: цель {cap.target} воркеров, упор в "
              f"{cap.limited_by} ({cap.detail})")


def cmd_gate(args) -> None:
    """ASK BEFORE YOU LAUNCH. Exit 0 = there is room, exit 2 = there is not.

    Written after doing the same thing wrong twice in one day (2026-08-06):
    both times I checked capacity by eye, launched over ssh, and drove the
    farm into the documented I/O wedge - io full 40%, then 84%, against a
    20% ceiling. The guard existed in kmk_launch.py; raw ssh bypassed it,
    which means the guard was optional, which means it was not a guard.

    A check a human has to remember is a check that fails. This one answers
    with an exit code so a script cannot ignore it and a person cannot
    forget to read it:

        python -X utf8 scripts/fleet.py gate --host farm --per-worker-gb 4 \
            && <launch>          # runs only if the fleet has room
    """
    per_gb = args.per_worker_gb
    if args.window:
        # MEASURE the window instead of trusting a typed number. The wedge
        # of 2026-08-06 came from budgeting 3.4-year runs with a six-month
        # window's figure.
        ticks = ticks_in_window(args.window)
        per_gb = worker_gb_for_window(ticks, adx_layer=args.adx)
        n = f"{ticks / 1e6:.0f}M тиков" if ticks else "окно не найдено в кэше"
        print(f"[gate] окно {args.window}: {n} -> {per_gb:.1f} ГБ на воркер"
              f"{' (с ADX-слоем)' if args.adx else ''}")
    s = sample_local() if args.host == "local" else sample_farm()
    cap = target_workers(s, per_gb, cap=8 if args.host == "local" else 24)
    if not s.reachable:
        print(f"ОТКАЗ: {args.host} недоступна ({s.error})")
        sys.exit(2)
    reasons = []
    if s.io_full_pct is not None and s.io_full_pct > IO_FULL_PCT_CEILING:
        reasons.append(f"стойло в/в {s.io_full_pct:.0f}% > "
                       f"{IO_FULL_PCT_CEILING:.0f}% - узкое место ДИСК, "
                       f"свободные ядра тут ни при чём")
    free = s.cache_disk_free_gb
    if free is not None and free < DISK_FLOOR_GB:
        reasons.append(f"свободно {free:.0f} ГБ < пол {DISK_FLOOR_GB:.0f}")
    elif free is not None and args.window:
        # A window opened for the FIRST time materializes its mmap sidecars.
        # Measured: a 271M-tick gold slice grew /data by ~9 GB, taking free
        # space from 26 to 18. Cores and RAM were never the issue there.
        # Check whether the layer already exists before charging for it -
        # a gate that always assumes the worst gets routed around.
        need = 0.0 if sidecars_present(args.window, args.host) else \
            sidecar_gb_for_window(ticks_in_window(args.window))
        if need > 0.5 and free - need < DISK_FLOOR_GB:
            reasons.append(
                f"окну нужно ~{need:.0f} ГБ под сайдкары, останется "
                f"{free - need:.0f} ГБ < пол {DISK_FLOOR_GB:.0f} "
                f"(если слой уже построен - расхода не будет)")
    if cap.available < args.want:
        reasons.append(f"свободных слотов {cap.available} < нужно {args.want} "
                       f"(работает {s.workers} из {cap.target}, упор: "
                       f"{cap.limited_by})")
    if reasons:
        print(f"ОТКАЗ добавлять нагрузку на {args.host}:")
        for r in reasons:
            print(f"  - {r}")
        sys.exit(2)
    print(f"МОЖНО: {args.host} свободно {cap.available} слотов из "
          f"{cap.target} (упор: {cap.limited_by}), "
          f"в/в {s.io_full_pct if s.io_full_pct is not None else 0:.0f}%, "
          f"память {s.mem_avail_gb:.0f} ГБ")


_WATCHED_SOURCES = (
    os.path.join(ROOT, "python_bridge", "fleet_policy.py"),
    os.path.abspath(__file__),
)


def _source_stamp() -> tuple:
    """Отпечаток кода, по которому монитор понимает, что устарел."""
    out = []
    for p in _WATCHED_SOURCES:
        try: out.append(os.path.getmtime(p))
        except OSError: out.append(0.0)
    return tuple(out)


def _reexec_if_stale(stamp: tuple) -> None:
    """Перезапустить СЕБЯ, если политика изменилась.

    ЗАЧЕМ. Монитор живёт сутками и держит код в памяти с момента запуска.
    08.08.2026 я поднял грацию недогруза, а работающий монитор продолжал
    судить по старой константе - и «починка» существовала только в файле.
    Единственным способом её применить был мой ручной перезапуск, то есть
    ровно та ручная работа, которой быть не должно (директива пользователя
    08.08: «всё должно работать в виде кода, а не в ручном режиме»).

    Перезапуск, а не importlib.reload: перезагрузка модуля оставила бы уже
    импортированные имена (assess, is_underloaded) указывать на старые
    объекты - получилась бы половина новой политики и половина старой, что
    хуже честного старого кода. Секундомеры «сколько держится» при этом
    обнуляются - они живут минуты, и потерять их дешевле, чем судить флот
    вчерашним правилом.
    """
    if _source_stamp() == stamp:
        return
    _log("политика флота изменилась - перезапускаю себя, чтобы судить "
         "по текущему коду")
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, "-X", "utf8", *sys.argv])


def anomaly_transitions(state: set, prev: set, clearing: dict,
                        misses_to_clear: int = 2) -> tuple:
    """Which anomalies to report as opened/cleared, with clearing debounced.

    ЗАЧЕМ (03:46 09.08.2026). Граница предупреждения DISK_LOW - голый порог
    (свободно < пол*2): уборщик освобождает чуть-чуть, кампании тут же
    съедают, и свободное место колеблется вокруг 30 ГБ - «открыто/снято/
    открыто» за четыре минуты, три уведомления при нуле информации. Та же
    болезнь, что лечила грация UNDERLOAD на ВХОДЕ; это зеркало на ВЫХОДЕ,
    и сделано оно здесь обобщённо, а не гистерезисом в каждом пороге
    политики - дебаунс получают сразу все классы аномалий: «снято»
    объявляется только после отсутствия misses_to_clear опросов подряд.
    Вернувшаяся внутри окна аномалия тиха - она просто и не уходила.

    Возвращает (opened, cleared, new_prev, new_clearing). new_prev содержит
    всё ОТКРЫТОЕ: присутствующее сейчас плюс отсутствующее, но ещё внутри
    окна дебаунса.
    """
    opened = [k for k in state if k not in prev]
    cleared = []
    new_clearing = {}
    for k in prev:
        if k in state:
            continue
        misses = clearing.get(k, 0) + 1
        if misses >= misses_to_clear:
            cleared.append(k)
        else:
            new_clearing[k] = misses
    new_prev = set(state) | set(new_clearing)
    return opened, cleared, new_prev, new_clearing


def cmd_monitor(args) -> None:
    _log(f"монитор флота запущен (опрос {POLL_SEC}с, "
         f"{args.per_worker_gb} ГБ на воркер)")
    stamp = _source_stamp()
    last_alert: dict = {}
    last_beat = 0.0
    prev_state: dict = {}
    clearing: dict = {}         # (host, code) -> consecutive polls absent
    underload_since: dict = {}
    overload_since: dict = {}
    unreachable_streak: dict = {}
    while True:
        _reexec_if_stale(stamp)
        try:
            rows, anomalies, qd = snapshot(args.per_worker_gb)
        except Exception as e:  # noqa: BLE001
            _log(f"опрос сорвался: {e!r}")
            time.sleep(POLL_SEC)
            continue

        now = time.time()
        # track how long an underload has persisted - a momentary dip
        # between two campaign stages is not an incident, 15 minutes is.
        # Same for the opposite side: the load reading is an instantaneous
        # cpu_percent x cores on Windows, so a ramping pool's I/O burst reads
        # as an overload for one poll and clears on the next.
        for s, cap in rows:
            key = s.name
            # ТО ЖЕ определение, что у assess(), а не своя копия условия.
            # Копия не знала про квоту раннера и заводила секундомер на
            # состоянии, которое assess() аномалией не считал (08.08.2026).
            if is_underloaded(s, cap, qd):
                underload_since.setdefault(key, now)
            else:
                underload_since.pop(key, None)
            if s.reachable and s.load1 is not None and s.cores and s.load1 > s.cores * 1.5:
                overload_since.setdefault(key, now)
            else:
                overload_since.pop(key, None)

        anomalies = []
        for s, cap in rows:
            idle_for = (now - underload_since[s.name]) if s.name in underload_since else None
            busy_for = (now - overload_since[s.name]) if s.name in overload_since else None
            anomalies.extend(assess(s, cap, qd, idle_since_sec=idle_for,
                                    overload_since_sec=busy_for))

        # A host is only ALARMING when it has been unreachable for two
        # consecutive polls (~4 min). One failed connect is a network
        # hiccup - see sample_farm's note on the 11:21 false alarm. The
        # anomaly is still opened and logged the first time; only the
        # audible escalation waits for confirmation.
        for s, _c in rows:
            if s.reachable:
                unreachable_streak.pop(s.name, None)
            else:
                unreachable_streak[s.name] = unreachable_streak.get(s.name, 0) + 1
        for a in anomalies:
            if a.code == "HOST_UNREACHABLE" and unreachable_streak.get(a.host, 0) < 2:
                a.severity = "warn"
                a.detail += " (первый промах - жду подтверждения)"

        # STATE-TRANSITION reporting (standing-monitor directive): report
        # when a condition APPEARS or CLEARS, not every poll.
        #
        # CLEARING IS DEBOUNCED (2026-08-09 03:46). DISK_LOW's warn boundary
        # is a plain threshold (free < floor*2): the healer frees a little,
        # the campaigns eat it back, and free oscillates around 30 GB -
        # fired/cleared/fired within four minutes, three notifications for
        # zero information. Same disease the UNDERLOAD grace fixed on the
        # ENTRY side; this is the mirror on the EXIT side, and it is done
        # here generically instead of per-threshold hysteresis in the
        # policy, so every anomaly class gets it at once: a condition is
        # declared "снято" only after staying absent for two consecutive
        # polls (~4 min). Re-appearing within that window is silent - the
        # anomaly was simply never gone.
        state = {(a.host, a.code): a for a in anomalies}
        opened, cleared, prev_state, clearing = anomaly_transitions(
            set(state), set(prev_state), clearing)
        for k in opened:
            a = state[k]
            _log(f"[{a.code}] {a.host}: {a.detail}")
            _journal({"ev": "anomaly_open", "code": a.code, "host": a.host,
                      "sev": a.severity, "detail": a.detail, "queue": qd})
            if a.severity == "alarm" and now - last_alert.get(k, 0) > ALERT_COOLDOWN_SEC:
                # ТОЛЬКО ЛОКАЛЬНЫЙ ТОМ (поймано на первом же запуске
                # 2026-08-11): уборщик управляет диском ЭТОЙ машины и
                # ничего не знает о ферме. Без проверки хоста первая же
                # тревога, которую подавила эта ветка, оказалась настоящей -
                # на ферме оставался 1 ГБ и воркеры там не стартовали.
                if (a.code == "DISK_LOW" and a.host == "local"
                        and disk_is_managed(now)):
                    # место расходуется штатно и убирается автоматом - в
                    # журнал пишем, голосом не будим (см. disk_is_managed)
                    _log(f"[{a.code}] {a.host}: голос подавлен - уборщик диска "
                         f"жив и сам держит пол")
                    _journal({"ev": "alert_suppressed", "code": a.code,
                              "host": a.host, "why": "disk_janitor alive"})
                else:
                    _alert(f"Флот: {a.code} на {a.host}. {a.detail}")
                    last_alert[k] = now
        for k in cleared:
            _log(f"[{k[1]}] {k[0]}: снято")
            _journal({"ev": "anomaly_clear", "code": k[1], "host": k[0]})

        if now - last_beat >= HEARTBEAT_SEC:
            last_beat = now
            parts = [f"очередь {qd}"]
            for s, cap in rows:
                parts.append(f"{s.name} {s.workers}/{cap.target}"
                             + ("" if s.reachable else " НЕДОСТУПНА"))
            _log("пульс: " + ", ".join(parts))
            _journal({"ev": "heartbeat", "queue": qd,
                      "hosts": [{"name": s.name, "workers": s.workers,
                                 "target": c.target, "limited_by": c.limited_by,
                                 "mem_avail_gb": s.mem_avail_gb,
                                 "disk_free_gb": s.cache_disk_free_gb,
                                 "io_full_pct": s.io_full_pct,
                                 "cache_gb": s.cache_gb,
                                 "cache_tmp": s.cache_tmp,
                                 "load1": s.load1, "reachable": s.reachable}
                                for s, c in rows]})
        time.sleep(POLL_SEC)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=("status", "capacity", "monitor", "gate"))
    ap.add_argument("--per-worker-gb", type=float, default=DEFAULT_PER_WORKER_GB)
    ap.add_argument("--host", choices=("local", "farm"), default="farm",
                    help="gate only: which machine to ask")
    ap.add_argument("--want", type=int, default=1,
                    help="gate only: how many slots you are about to take")
    ap.add_argument("--window", default=None,
                    help="gate only: SYMBOL or SYMBOL:FROM:TO - the per-worker "
                         "RAM budget is MEASURED from this window's tick count "
                         "instead of being typed by hand (the 2026-08-06 wedge "
                         "came from reusing a six-month figure on 3.4 years)")
    ap.add_argument("--adx", action="store_true",
                    help="gate only: the run carries the H1/ADX layer, which "
                         "multiplies the tick-window footprint several times")
    args = ap.parse_args()
    {"status": cmd_status, "capacity": cmd_capacity,
     "monitor": cmd_monitor, "gate": cmd_gate}[args.cmd](args)


if __name__ == "__main__":
    main()
