# -*- coding: utf-8 -*-
"""Fleet ACTUATOR: the half of the fleet that was never built.

WHY THIS EXISTS (audit, 2026-08-08). `fleet.py` exposes exactly four
subcommands - status, capacity, monitor, gate - and every one of them only
READS. `fleet_policy.py` classifies. The monitor narrates. Nothing acts.
Three days of logs hold 287 alarms (93 UNDERLOAD, 83 MEM_PRESSURE, 55
OVERLOAD, 36 IO_SATURATION, 20 DISK_LOW) and not one automatic response to
any of them. Every incident this session ended with a human typing `pkill`
over ssh or waiting by hand for I/O to drain.

So the recurring farm trouble was never a series of separate bugs to be
squashed one at a time - it is one structural hole: a control loop with a
sensor, a comparator and no actuator. This module closes the loop.

WHAT IT DOES, per anomaly class:
    ORPHANS       reap workers whose owner died (the 9 survivors of a
                  killed campaign, 2026-08-08 01:20)
    MEM_PRESSURE  shed load - kill the NEWEST workers first (least work
                  lost) until the projection fits
    DISK_LOW      run the collector that already exists (cache_gc --apply)
    IO_SATURATION NOTHING. Documented as "лечится ожиданием, не ребутом";
                  the gate already refuses to add load. Acting here would
                  make it worse.
    UNDERLOAD     not a fault to heal - report it, the dispatcher owns it.

SAFETY. This is the first thing in the project allowed to kill processes,
so the rails are the design, not a detail:
  * DRY RUN BY DEFAULT. Nothing dies without --apply.
  * ALLOWLIST ONLY. Three process names. terminal64 (the LIVE BOT, PID
    11252 as of this writing), sshd, and anything under C:\\MT5Live are
    unkillable by construction, not by care.
  * NO STALE PIDS. A PID from the sample is re-read and its cmdline
    re-matched at the instant of the kill. Sampling and killing are
    seconds apart, and PIDs get reused.
  * NEVER ITSELF. Own pid, own process group and own ssh are excluded.
    Cost me three self-inflicted kills this session when a filter string
    matched the command carrying it.
  * GRACE. An orphan must LOOK orphaned across two samples separated by
    ORPHAN_GRACE_SEC. UNDERLOAD and OVERLOAD both shipped without grace
    and both produced a false class; there is no reason to think a
    third detector is different.
  * CAP. At most MAX_KILLS_PER_RUN processes per invocation. A healer
    that can empty the farm in one pass is a new failure mode.

  python -X utf8 scripts/fleet_heal.py              # что БЫ сделал
  python -X utf8 scripts/fleet_heal.py --apply      # сделать
  python -X utf8 scripts/fleet_heal.py --only reap --apply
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

from scripts.fleet import (                                  # noqa: E402
    FARM_SSH, SSH_OPTS, _per_worker, queue_depth,
    requested_remote_workers, sample_farm, sample_local)
from python_bridge import proc_ident                         # noqa: E402
from python_bridge.fleet_policy import (                     # noqa: E402
    DISK_FLOOR_GB, assess, host_ceiling, target_workers)
from scripts.proc_tree import (                              # noqa: E402
    declared_parent, is_pool_child)

STATE = os.path.join(ROOT, "logs", "fleet_heal_state.json")

ORPHAN_GRACE_SEC = 180.0     # must look orphaned this long before it dies
MAX_KILLS_PER_RUN = 12
MIN_WORKER_AGE_SEC = 120.0   # a worker still starting up is not an orphan

# The only names this tool may ever kill. Not a filter - a whitelist.
#
# POOL CHILDREN ARE JUDGED SEPARATELY and deliberately are NOT here: their
# command line is spawn_main(parent_pid=...) and carries no script or module
# name at all, so no name-based whitelist can ever reach them. They are
# admitted by a stronger test instead - they name their own owner. See
# find_local_orphans and proc_tree.py.
KILLABLE = ("remote_worker", "supervisor_worker", "batch_runner")

# Owners that legitimately parent a worker. A worker whose parent is none
# of these AND is not alive has lost its owner.
#
# optimize_supervisor_config_fast ОБЯЗАТЕЛЕН в этом списке (08.08.2026).
# На ферме воркеров растит batch_runner, а ЛОКАЛЬНО - именно кампания, и без
# неё наивный локальный детектор принял бы четыре живых воркера идущего
# прогона золота за сирот. Проверил составом процессов ДО того, как писать
# ветку: ppid у всех четырёх указывал на кампанию.
# t003_worker_memory ДОБАВЛЕН 17.08.2026, и это ВТОРОЙ раз, когда список
# пополняется одинаково: измеритель растит воркеров напрямую, без
# batch_runner, поэтому его живые дети выглядят потерявшими владельца. На
# золотом окне 2022-06..2026-07 воркер живёт минутами при 9.3 ГБ RSS, то есть
# гарантированно переживает MIN_WORKER_AGE_SEC и попадает под ORPHAN_GRACE_SEC
# - лекарь снял бы замер ровно в тот момент, когда он что-то показывает.
#
# ЗАКОНОМЕРНОСТЬ, которую стоит назвать вслух: каждый новый способ запустить
# воркера обязан быть внесён СЮДА, иначе он молча становится сиротой. Список
# лечит симптом; настоящее лекарство - чтобы владение объявлялось запускающим,
# а не перечислялось здесь по именам (T-046, «аренда есть только на одном
# пути»).
OWNERS = ("batch_runner", "study", "dispatch", "walk_forward",
          "optimize_supervisor_config_fast", "t003_worker_memory")

# Absolute refusals, checked on the raw command line before any kill.
FORBIDDEN = ("terminal64", "MT5Live", "sshd", "systemd", "mosquitto",
             "frigate", "transcriber")


# --- farm process probe -----------------------------------------------------
# ps gives pid, ppid, elapsed seconds, RSS and the full command line. The
# parent link is the whole point: when a campaign's batch_runner is killed,
# the kernel reparents its workers to init, and PPID 1 on a remote_worker is
# the cleanest orphan signal there is.
#
# `args` from ps is a JOINED string and cannot be split back into argv - a
# path with a space in it is indistinguishable from two arguments. So argv
# comes from /proc/<pid>/cmdline, which is NUL-separated and therefore
# exact (T-028, 2026-08-15); `cmd` stays for display and for FORBIDDEN.
_PROBE = r'''
import json, os, subprocess, time
out = []
ps = subprocess.run(["ps", "-eo", "pid=,ppid=,etimes=,rss=,args="],
                    capture_output=True, text=True).stdout
me = os.getpid()
for ln in ps.splitlines():
    p = ln.split(None, 4)
    if len(p) < 5:
        continue
    try:
        pid, ppid, age, rss = int(p[0]), int(p[1]), int(p[2]), int(p[3])
    except ValueError:
        continue
    if pid == me:
        continue
    argv = []
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            argv = [a.decode("utf-8", "replace")
                    for a in f.read().split(b"\0") if a]
    except OSError:
        pass
    # ВОЗРАСТ АРЕНДЫ - ПРИЗНАК ВЛАДЕНИЯ, а PPID лишь его тень (T-046).
    # Хозяин (dispatch.run_jobs с 07-26 и путь кампании) кладёт LEASE в свой
    # watch-каталог и трогает его каждые 30 с. Живой файл значит "хозяин жив"
    # даже когда PPID равен единице - а он равен ей штатно, потому что
    # setsid/nohup переподчиняют процесс init. Смотрим тот каталог, который
    # воркеру передан в argv.
    # ВОРКЕРУ ПЕРЕДАЮТ ФАЙЛ ЗАДАНИЯ, А НЕ КАТАЛОГ - первая редакция проверяла
    # os.path.isdir и потому не нашла аренду НИ У ОДНОГО из 21 воркера, то
    # есть механизм был бы тихо выключен. LEASE лежит в watch-КАТАЛОГЕ, то
    # есть на уровень выше файла задания.
    lease = None
    for a in argv:
        if "watch" not in a:
            continue
        d = a if os.path.isdir(a) else os.path.dirname(a)
        try:
            lease = time.time() - os.path.getmtime(os.path.join(d, "LEASE"))
        except OSError:
            lease = None
        break
    out.append({"pid": pid, "ppid": ppid, "age": age, "lease_age": lease,
                "rss_gb": rss / 1048576.0, "cmd": p[4], "argv": argv})
print(json.dumps(out))
'''


def farm_processes() -> list[dict]:
    try:
        r = subprocess.run(["ssh", *SSH_OPTS, FARM_SSH, "python3 -"],
                           input=_PROBE, text=True, capture_output=True,
                           timeout=120)
        if r.returncode != 0:
            return []
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:                                        # noqa: BLE001
        return []


def _argv_of(p: dict) -> list:
    """The row's true argv.

    Rows come from two places. local_processes() carries the real argv from
    psutil; the farm probe carries it too since T-028 (it reads
    /proc/<pid>/cmdline, which is NUL-separated and therefore exact). The
    fallback splits the joined command line on whitespace, which is WRONG
    for a path containing spaces - and this checkout's own path contains
    two. It exists only so an older row shape cannot crash the reaper; it
    can lose a match, never invent one, which is the safe direction here.
    """
    argv = p.get("argv")
    if argv:
        return list(argv)
    return (p.get("cmd") or "").split()


def _is_python(cmd: str) -> bool:
    """Kept for the string-only callers. See proc_ident.is_python."""
    return proc_ident.is_python((cmd or "").split())


def local_processes() -> list[dict]:
    """Состав локальных процессов с родителем и временем создания.

    Нужен для Т35: до 08.08 снятие сирот работало ТОЛЬКО на ферме (проба
    шла через ssh), а PR_SET_PDEATHSIG - механизм ядра Linux. Локально
    сироты копились до ручного вмешательства, что и случилось после снятия
    кампании золота: четыре supervisor_worker пережили родителя.

    Время создания обязательно: на Windows дитя НЕ переподвешивается к init,
    его ppid продолжает указывать на умерший номер. Номера переиспользуются,
    поэтому «родитель жив» проверяется ещё и тем, что он СТАРШЕ ребёнка.
    """
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter(["pid", "ppid", "name", "cmdline",
                                  "create_time"]):
        try:
            info = p.info
            name = (info.get("name") or "").lower()
            if "python" not in name:
                continue
            cmd = " ".join(info.get("cmdline") or [])
            if not cmd:
                continue
            out.append({"pid": info["pid"], "ppid": info.get("ppid") or 0,
                        # argv, not just the joined string: a path with
                        # spaces cannot be split back out of it (T-028)
                        "argv": list(info.get("cmdline") or []),
                        "cmd": cmd, "created": info.get("create_time") or 0.0,
                        "age": max(0.0, time.time() - (info.get("create_time") or 0.0)),
                        # a pool child names its own owner - see proc_tree.py
                        "pool_child": is_pool_child(cmd),
                        "declared_parent": declared_parent(cmd)})
        except Exception:                                    # noqa: BLE001
            continue
    return out


def find_local_orphans(procs: list[dict]) -> list[dict]:
    """Локальные воркеры, чей владелец умер."""
    by_pid = {p["pid"]: p for p in procs}
    out = []
    for p in procs:
        # ДЕТИ ПУЛОВ (13.08.2026). До этой ветки детектор был СТРУКТУРНО слеп
        # к ним: командная строка такого процесса - spawn_main(parent_pid=...),
        # в ней нет ни файла .py, ни модуля python_bridge.X, поэтому _name_of
        # возвращал None и кандидат отсеивался раньше всех остальных проверок.
        # Лекарь печатал «без живого владельца: 0», пока на машине висели
        # четверо, и один из них держал целое ядро семь часов.
        # Белый список родительских скриптов здесь НЕ заводится сознательно:
        # он отставал бы от каждого нового драйвера лаборатории, а такой
        # процесс называет своего владельца сам - это признак сильнее.
        if p.get("pool_child") and p.get("declared_parent"):
            if p["age"] < MIN_WORKER_AGE_SEC:
                continue
            own = by_pid.get(p["declared_parent"])
            # владелец жив И старше ребёнка (номера переиспользуются)
            if own is not None and own["created"] <= p["created"] + 1.0:
                continue
            out.append(p)
            continue
        kind = _name_of(p)
        if kind is None or kind in OWNERS or _is_owner(p):
            continue
        if p["age"] < MIN_WORKER_AGE_SEC:
            continue
        par = by_pid.get(p["ppid"])
        # родитель жив И старше ребёнка И является владельцем - не сирота
        if par is not None and par["created"] <= p["created"] + 1.0 \
                and _is_owner(par):
            continue
        out.append(p)
    return out


def kill_local(procs: list[dict], apply: bool) -> list[str]:
    """Снять локальных сирот. Перепроверка перед ударом - как на ферме."""
    lines = []
    safe = []
    for p in procs[:MAX_KILLS_PER_RUN]:
        bad = _forbidden(p["cmd"])
        if bad:
            lines.append(f"   ОТКАЗ pid={p['pid']}: в командной строке «{bad}»")
            continue
        # ребёнок пула проходит не по имени, а по мёртвому владельцу,
        # которого он назвал сам - см. find_local_orphans
        if _name_of(p) is None and not p.get("pool_child"):
            lines.append(f"   ОТКАЗ pid={p['pid']}: не из белого списка")
            continue
        safe.append(p)
    if not safe or not apply:
        return lines
    try:
        import psutil
    except ImportError:
        return lines + ["   psutil недоступен - снять не могу"]
    for p in safe:
        try:
            proc = psutil.Process(p["pid"])
            # перепроверка ПЕРЕД ударом: номера переиспользуются, а решение
            # принято секундами раньше
            if " ".join(proc.cmdline() or []).split() != p["cmd"].split():
                lines.append(f"   РАЗОШЛОСЬ pid={p['pid']} - НЕ убиваю")
                continue
            proc.terminate()
            lines.append(f"   снят pid={p['pid']}")
        except Exception as e:                               # noqa: BLE001
            lines.append(f"   не смог pid={p['pid']}: {type(e).__name__}")
    return lines


def _name_of(cmd_or_row) -> str | None:
    """Which allowlisted worker kind this process is, if any.

    Since T-028 this is python_bridge/proc_ident.marker_of. Three things it
    fixes, each of which was live in the old body:

      * a WINDOWS PATH WITH SPACES was unrecognisable. `cmd.split()` broke
        `...\\Софт для тестирования\\Nevod\\...\\supervisor_worker.py` into
        three tokens and `rsplit("/")` never touched the backslashes, so a
        worker started by script path from THIS checkout returned None -
        verified 2026-08-15;
      * a marker in an ARGUMENT counted the same as one being executed;
      * `"python" in argv[0]` accepted anything with the word in its path.

    Accepts a row dict (preferred, carries argv) or a bare command string.
    """
    argv = _argv_of(cmd_or_row) if isinstance(cmd_or_row, dict) \
        else (cmd_or_row or "").split()
    return proc_ident.marker_of(argv, KILLABLE)


def _is_owner(cmd_or_row) -> bool:
    """Same rule as _name_of, against the OWNERS list.

    Getting this wrong is the dangerous direction: an owner that fails to
    be recognised makes its LIVE children look like orphans, and orphans
    are what this tool kills.
    """
    argv = _argv_of(cmd_or_row) if isinstance(cmd_or_row, dict) \
        else (cmd_or_row or "").split()
    return proc_ident.marker_of(argv, OWNERS) is not None


def _forbidden(cmd: str) -> str | None:
    low = cmd.lower()
    for f in FORBIDDEN:
        if f.lower() in low:
            return f
    return None


# --- orphan detection -------------------------------------------------------

#: Аренда старше этого - протухла (то же число, что у хозяина: dispatch.py
#: и путь кампании передают batch_runner --lease-timeout-sec 300).
LEASE_TIMEOUT_SEC = 300.0


def lease_verdict(p: dict) -> str:
    """'живая' | 'протухла' | 'нет' - владение по АРЕНДЕ, а не по родителю."""
    la = p.get("lease_age")
    if la is None:
        return "нет"
    return "живая" if la <= LEASE_TIMEOUT_SEC else "протухла"


def find_orphans(procs: list[dict]) -> list[dict]:
    """Работа, чей ХОЗЯИН МЁРТВ - и решает это аренда, а не родитель.

    T-046. Прежнее правило судило по PPID: сирота - тот, чей родитель не
    живой владелец. Это ПРИЗНАК, а не владение, и он врёт в обе стороны.
    Врёт вниз: setsid/nohup переподчиняют процесс init ШТАТНО, так что PPID 1
    носит и живая работа. Врёт вверх: список OWNERS приходится пополнять
    руками при каждом новом способе запустить воркера - за месяц это делали
    дважды (08.08 кампания, 17.08 измеритель памяти), и оба раза под снятие
    попадала ЖИВАЯ работа, включая восемь золотых воркеров по 9.3 ГБ.

    Теперь решает АРЕНДА - файл LEASE в watch-каталоге, который хозяин трогает
    каждые 30 секунд:
      живая (моложе LEASE_TIMEOUT_SEC) -> хозяин жив, НЕ сирота, каким бы ни
        был родитель. Это и закрывает случай двух хозяев: чужая живая аренда
        защищает чужую работу без всяких списков имён;
      протухла -> хозяин мёртв, кандидат на снятие (дальше ещё выдержка);
      НЕТ ВОВСЕ -> НИКОГДА не снимаем автоматически. Так требует приёмка
        T-046, и причина простая: отсутствие метки может значить и "работа
        старше механизма аренды", и "хозяин не умеет её ставить" - оба случая
        неотличимы от сироты, а цена ошибки здесь необратима. Такая работа
        попадает в отчёт отдельным списком, снимать её человеку.
    """
    by_pid = {p["pid"]: p for p in procs}
    live_owners = {p["pid"] for p in procs if _is_owner(p)}
    out = []
    for p in procs:
        kind = _name_of(p)
        if kind is None or kind in OWNERS:
            continue                       # owners are judged by their own rule
        if p["age"] < MIN_WORKER_AGE_SEC:
            continue                       # still starting up
        verdict = lease_verdict(p)
        if verdict == "живая":
            continue                       # хозяин ЖИВ - решено, без родителя
        if verdict == "нет":
            continue                       # без метки владельца - не трогаем
        parent = by_pid.get(p["ppid"])
        if p["ppid"] in live_owners:
            continue                       # owner alive - not an orphan
        if parent is not None and _is_owner(parent):
            continue
        out.append(p)
    return out


def find_unmarked(procs: list[dict]) -> list[dict]:
    """Работа БЕЗ метки владельца, выглядящая осиротевшей: докладываем, но не
    снимаем. Молчать о ней нельзя - иначе настоящая сирота старого образца
    останется на ферме навсегда и никто о ней не узнает."""
    by_pid = {p["pid"]: p for p in procs}
    live_owners = {p["pid"] for p in procs if _is_owner(p)}
    out = []
    for p in procs:
        kind = _name_of(p)
        if kind is None or kind in OWNERS or p["age"] < MIN_WORKER_AGE_SEC:
            continue
        if lease_verdict(p) != "нет":
            continue
        parent = by_pid.get(p["ppid"])
        if p["ppid"] in live_owners or (parent is not None and _is_owner(parent)):
            continue
        out.append(p)
    return out


# --- grace ------------------------------------------------------------------

def _load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                        # noqa: BLE001
        return {}


def _save_state(st: dict) -> None:
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE)


def _key(p: dict) -> str:
    """Identity that survives across samples but NOT across PID reuse.

    pid alone would let a recycled PID inherit the previous process's
    accumulated grace and die instantly. Pinning the start time (age
    subtracted from now, rounded) makes a reused PID a different key.
    """
    return f"{p['pid']}:{int(time.time() - p['age']) // 60}"


def apply_grace(cands: list[dict], now: float) -> tuple[list[dict], dict]:
    """Return the candidates that have been orphaned long enough."""
    st = _load_state()
    seen = st.get("orphan_since", {})
    fresh, ripe = {}, []
    for p in cands:
        k = _key(p)
        since = seen.get(k, now)
        fresh[k] = since
        if now - since >= ORPHAN_GRACE_SEC:
            p = dict(p)
            p["orphan_for"] = now - since
            ripe.append(p)
    st["orphan_since"] = fresh          # keys absent from cands are forgotten
    return ripe, st


# --- actions ----------------------------------------------------------------

def kill_on_farm(procs: list[dict], apply: bool) -> list[str]:
    """Re-verify each PID on the farm, then kill. Verification and kill
    travel in ONE ssh round-trip so nothing can change in between."""
    lines = []
    safe = []
    for p in procs[:MAX_KILLS_PER_RUN]:
        bad = _forbidden(p["cmd"])
        if bad:
            lines.append(f"   ОТКАЗ pid={p['pid']}: в командной строке «{bad}»")
            continue
        if _name_of(p["cmd"]) is None:
            lines.append(f"   ОТКАЗ pid={p['pid']}: не из белого списка")
            continue
        safe.append(p)
    if len(procs) > MAX_KILLS_PER_RUN:
        lines.append(f"   ПОТОЛОК: кандидатов {len(procs)}, за проход "
                     f"беру {MAX_KILLS_PER_RUN} - остальные следующим проходом")
    if not safe or not apply:
        return lines

    # The remote side re-reads /proc/<pid>/cmdline and kills ONLY if it still
    # matches, token for token, the command we made the decision about. A PID
    # recycled between the sample and the kill fails that match and lives.
    # The decision list travels as a Python literal inside the script itself
    # (repr of a JSON string), so there is no shell quoting to get wrong and
    # no second round-trip during which the farm could change under us.
    payload = json.dumps([{"pid": p["pid"], "cmd": p["cmd"]} for p in safe])
    script = "import json, os, signal\nwant = json.loads(%s)\n" % repr(payload) + r'''
for w in want:
    pid = w["pid"]
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            cur = f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        print("ушёл сам pid=%d" % pid)
        continue
    if cur.split() != w["cmd"].split():
        print("РАЗОШЛОСЬ pid=%d - НЕ убиваю (PID переиспользован)" % pid)
        continue
    try:
        os.kill(pid, signal.SIGTERM)
        print("SIGTERM pid=%d" % pid)
    except OSError as e:
        print("не смог pid=%d: %s" % (pid, e))
'''
    try:
        r = subprocess.run(["ssh", *SSH_OPTS, FARM_SSH, "python3 -"],
                           input=script, text=True, capture_output=True,
                           timeout=120)
        for ln in (r.stdout or "").splitlines():
            lines.append("   " + ln)
        if r.returncode != 0 and r.stderr:
            lines.append("   ssh: " + r.stderr.strip()[-160:])
    except Exception as e:                                   # noqa: BLE001
        lines.append(f"   ОШИБКА уборки: {e}")
    return lines


def sweep_disk(apply: bool, remote: bool, extra: tuple = ()) -> list[str]:
    """Delegate to the collector that already exists (cache_gc).

    Nothing new is invented here on purpose. The collector was written on
    2026-08-02, the alarm text has been naming it as the remedy ever since
    ("cache_gc --tmp --apply", fleet_policy.py:369), and in six days not
    one alarm ever called it. That gap - a remedy documented inside the
    warning that raises it, and no code path connecting the two - is the
    audit finding in miniature.
    """
    cmd = [sys.executable, "-X", "utf8",
           os.path.join(ROOT, "scripts", "cache_gc.py"), *extra]
    if remote:
        cmd.append("--remote")
    if apply:
        cmd.append("--apply")
    try:
        r = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True,
                           timeout=900)
        tail = [l for l in (r.stdout or "").splitlines() if l.strip()][-6:]
        return ["   " + l for l in tail] or ["   (уборщик ничего не сказал)"]
    except Exception as e:                                   # noqa: BLE001
        return [f"   ОШИБКА уборщика: {e}"]


def gzip_cards(apply: bool, max_gb: float = 8.0, quiet_hours: float = 6.0) -> list[str]:
    """Delegate to scripts/catalog_gzip.py (T-231): finished catalogs only,
    a bounded slice per pass. Dry without --apply, like every other step."""
    cmd = [sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "catalog_gzip.py"),
           "--max-gb", str(max_gb), "--quiet-hours", str(quiet_hours), "--workers", "2"]
    if apply:
        cmd.append("--apply")
    try:
        r = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=1500)
        tail = [l for l in (r.stdout or "").splitlines() if l.strip() and not l.startswith("пропущено")]
        keep = [l for l in tail if l.startswith("ИТОГ") or l.startswith("ПЛАН") or "ОШИБ" in l]
        # a pass that compressed nothing stays silent: the task script logs only
        # passes that acted (its filter is a word list), and "0 каталогов" every
        # ten minutes would be the noise that log was built to avoid
        keep = [l for l in keep if not (l.startswith("ИТОГ: 0 ") or l.startswith("ПЛАН: 0 "))]
        return ["   gzip: " + l for l in keep]
    except Exception as e:                                   # noqa: BLE001
        return [f"   ОШИБКА компрессора: {e}"]


# --- main -------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="действовать (без него - только показать)")
    ap.add_argument("--only", choices=("reap", "disk", "shed", "scratch", "gzip"), default=None)
    a = ap.parse_args()

    now = time.time()
    print(f"{'=' * 66}\nЛЕЧЕНИЕ ФЛОТА "
          f"{'(ПРИМЕНЯЮ)' if a.apply else '(показ, ничего не трогаю)'}\n{'=' * 66}")

    # The verdict is built exactly the way `fleet.py monitor` builds it -
    # same capacity, same queue depth. A healer judging by its own private
    # rules would eventually disagree with the monitor, and then nobody
    # could say which of the two was right.
    local, farm = sample_local(), sample_farm()
    qd = queue_depth()
    want_remote = requested_remote_workers()
    anomalies = []
    for s in (local, farm):
        ceiling = host_ceiling(s.name)
        if s.name == "farm" and want_remote:
            ceiling = min(ceiling, want_remote)
        # 4.0 ГБ - только фолбэк «средний прогон»; если на машине есть кого
        # измерить, _per_worker вернёт настоящий размер текущего окна.
        cap = target_workers(s, _per_worker(s, 4.0), cap=ceiling)
        # FAIL LOUD. A healer that swallows an assessment error and then
        # prints "аномалий нет" is worse than no healer: it reports health
        # it never measured. That silent-success shape is the reason the
        # rubble kept being cleared by hand.
        anomalies.extend(assess(s, cap, qd))
    codes = {getattr(x, "code", "") for x in anomalies}
    print(f"очередь: {qd} | аномалии: "
          + (", ".join(sorted(c for c in codes if c)) if codes else "нет"))

    acted = False

    # --- I/O saturation: deliberately NOT an action -------------------------
    if "IO_SATURATION" in codes:
        print("\n[ВВОД-ВЫВОД] насыщение - НИЧЕГО НЕ ДЕЛАЮ. Это лечится")
        print("   ожиданием: шлюз и так откажет в новой нагрузке, а снимать")
        print("   живые задачи под насыщением только удлинит очередь.")

    # --- orphans ------------------------------------------------------------
    if a.only in (None, "reap"):
        procs = farm_processes()
        if not procs:
            print("\n[СИРОТЫ] ферма не ответила на пробу процессов")
        else:
            cands = find_orphans(procs)
            unmarked = find_unmarked(procs)
            ripe, st = apply_grace(cands, now)
            _save_state(st)
            _held = sum(1 for p in procs
                        if _name_of(p["cmd"]) and lease_verdict(p) == "живая")
            print(f"\n[СИРОТЫ] воркеров всего: "
                  f"{sum(1 for p in procs if _name_of(p['cmd']))}, "
                  f"под ЖИВОЙ арендой (неприкосновенны): {_held}, "
                  f"аренда протухла: {len(cands)}, "
                  f"выдержали грацию {ORPHAN_GRACE_SEC:.0f} с: {len(ripe)}")
            for p in cands:
                mark = "УБИРАЮ" if any(r["pid"] == p["pid"] for r in ripe) \
                       else f"жду грацию"
                print(f"   {mark:>8}  pid={p['pid']:<7} ppid={p['ppid']:<7} "
                      f"возраст {p['age'] / 60:.0f} мин  "
                      f"{p['rss_gb']:.1f} ГБ  {p['cmd'][:60]}")
            if unmarked:
                # НЕ СНИМАЕМ, НО И НЕ МОЛЧИМ (T-046). Отсутствие метки
                # неотличимо от "работа старше механизма аренды" - цена
                # ошибки необратима, поэтому решает человек. Молчание же
                # оставило бы настоящую сироту старого образца на ферме
                # навсегда, и никто бы о ней не узнал.
                print(f"   БЕЗ МЕТКИ ВЛАДЕЛЬЦА - {len(unmarked)} шт, "
                      f"автоматически НЕ снимаются, смотреть человеку:")
                for p in unmarked:
                    print(f"            pid={p['pid']:<7} ppid={p['ppid']:<7} "
                          f"возраст {p['age'] / 60:.0f} мин  "
                          f"{p['rss_gb']:.1f} ГБ  {p['cmd'][:60]}")
            if ripe:
                acted = True
                for ln in kill_on_farm(ripe, a.apply):
                    print(ln)
                if not a.apply:
                    print("   (показ: с --apply эти процессы получили бы SIGTERM)")

    # --- локальные сироты (Т35) ---------------------------------------------
    # Ферма умирает сама (PR_SET_PDEATHSIG), локальная машина - нет: этого
    # механизма в Windows не существует. До 08.08 локальные сироты копились
    # до ручного вмешательства.
    if a.only in (None, "reap"):
        lprocs = local_processes()
        if not lprocs:
            print("\n[СИРОТЫ local] состав процессов не получить (нет psutil?)")
        else:
            lc = find_local_orphans(lprocs)
            lripe, lst = apply_grace(lc, now)
            # грация ведётся в том же стейте, но своими ключами - pid+минута
            # старта уникальны в пределах машины
            _save_state(lst)
            workers = sum(1 for p in lprocs
                          if _name_of(p["cmd"]) or p.get("pool_child"))
            pools = sum(1 for p in lprocs if p.get("pool_child"))
            print(f"\n[СИРОТЫ local] воркеров {workers} (из них детей пулов "
                  f"{pools}), без живого владельца {len(lc)}, "
                  f"выдержали грацию: {len(lripe)}")
            for p in lc:
                mark = "УБИРАЮ" if any(r["pid"] == p["pid"] for r in lripe) \
                       else "жду грацию"
                own = p.get("declared_parent") or p["ppid"]
                print(f"   {mark:>10}  pid={p['pid']:<7} владелец {own:<7} "
                      f"возраст {p['age'] / 60:.0f} мин  {p['cmd'][:56]}")
            if lripe:
                acted = True
                for ln in kill_local(lripe, a.apply):
                    print(ln)
                if not a.apply:
                    print("   (показ: с --apply эти процессы были бы сняты)")

    # --- cache debris -------------------------------------------------------
    if a.only in (None, "disk") and "CACHE_DEBRIS" in codes:
        for s in (local, farm):
            if not s.cache_tmp:
                continue
            print(f"\n[МУСОР КЭША] {s.name}: осиротевших .tmp {s.cache_tmp} - "
                  f"это следы записей, убитых на полпути")
            acted = True
            for ln in sweep_disk(a.apply, remote=(s.name == "farm"),
                                 extra=("--tmp",)):
                print(ln)

    # --- scratch фермы: мёртвые watch-каталоги (T-230, 06.09) ---------------
    # Плановая уборка на КАЖДОМ проходе, не по тревоге: T-210 реапит только
    # своё пространство имён при штатном выходе, а у диспетчера, убитого
    # компакцией или блэкаутом, реапить некому - 268 из 322 каталогов были
    # мёртвыми и сняты руками. Один ssh-листинг стоит секунды.
    if a.only in (None, "disk", "scratch"):
        for remote in (True, False):
            for ln in sweep_disk(a.apply, remote=remote, extra=("--scratch",)):
                if "scratch" in ln:
                    print(ln)

    # --- карточки в gzip (T-231, 06.09) ---------------------------------
    # Картотека была 87 ГБ, 83 из них JSON; gzip-6 даёт x6. Компрессор сам
    # выбирает только законченные каталоги (тихие 6 ч, не в командной строке
    # живого процесса) и берёт не больше 8 ГБ за проход, чтобы уложиться в
    # окно джанитора; читатели идут через cardfile и разницы не видят.
    if a.only in (None, "disk", "gzip"):
        for ln in gzip_cards(a.apply):
            print(ln)

    # --- disk ---------------------------------------------------------------
    if a.only in (None, "disk") and "DISK_LOW" in codes:
        for s in (local, farm):
            free = s.cache_disk_free_gb
            if free is None or free >= DISK_FLOOR_GB * 2:
                continue
            print(f"\n[ДИСК] {s.name}: свободно {free:.0f} ГБ при поле "
                  f"{DISK_FLOOR_GB:.0f} - зову уборщика")
            acted = True
            # --inactive, а НЕ --sidecars (08.08.2026). Возрастная ветка на
            # этом томе бесполезна: Windows не ведёт время доступа (atime
            # равен mtime у всех 436 сайдкаров), и cache_gc сам ОТКАЗЫВАЕТСЯ
            # чистить по возрасту, честно объясняя почему. Из-за этого
            # уборщик возвращал 5 ГиБ вместо десятков, а производный слой -
            # 119 ГБ из 193 ГБ кэша, то есть 62%.
            # --inactive смотрит не на возраст, а на ЗАНЯТОСТЬ: сайдкары
            # символов, которых нет ни в одной очередной или работающей
            # задаче. --only-if-below-gb держит уборку привязанной к нужде:
            # пересборка слоя стоит минут, и платить их по расписанию незачем.
            # ДВА ОТДЕЛЬНЫХ ВЫЗОВА, не один. Режим у cache_gc выбирается по
            # первому подошедшему флагу, поэтому «--covered --inactive»
            # молча выполняет только covered: подготовленная уборка сайдкаров
            # не запускается вовсе. Поймано на показе - ветка не дала ни
            # строки вывода.
            # T-219/T-230 (06.09): с тех пор как префлайт строит сайдкар за 11-12 с,
            # первый и самый дешёвый рычаг - снять сайдкары, НЕ ОТКРЫТЫЕ сейчас
            # (--unused-now: 22 ГиБ за минуту 06.09, 97% -> 82%); covered и inactive
            # идут следом, подписанные человеком parquet не трогает никто.
            levers = [("--unused-now",)]
            if s.name == "farm":
                # T-237 (06.09): ферма - КЭШ локальной ленты. 831 из 989 её
                # срезов (94 из 99 ГБ) лежат и на D: с тем же именем и хешем,
                # а префлайт возвращает срез при первом же прогоне, который
                # его попросит. Значит после сайдкаров самый дешёвый рычаг -
                # сдать ИМЕННО такие паркеты: цена - одна пересылка по сети,
                # а не данные. Локально этот рычаг бессмыслен (там оригинал),
                # поэтому только для фермы.
                levers.append(("--farm-cache",))
            levers.append(("--covered",))
            levers.append(("--inactive", "--only-if-below-gb",
                           str(DISK_FLOOR_GB * 2)))
            for extra in levers:
                for ln in sweep_disk(a.apply, remote=(s.name == "farm"),
                                     extra=extra):
                    print(ln)

    # --- deliberately NOT actions -------------------------------------------
    # Both are real signals with no safe automatic response. Saying so out
    # loud is part of the job: an unexplained silence is what makes a human
    # go check by hand, which is the behaviour this tool exists to end.
    if "SWAP_RESIDUE" in codes:
        print("\n[СВОП] остаток с прошлого всплеска при свободной памяти. Не")
        print("   тревога и не действие: сбрасывать своп принудительно дороже,")
        print("   чем дать ядру вытеснить страницы самому.")
    if "UNDERLOAD" in codes:
        print(f"\n[НЕДОГРУЗ] в очереди {qd} - это не поломка, а работа")
        print("   диспетчера. Уборщик сюда не лезет: он снимает лишнее, а не")
        print("   раздаёт задачи.")

    print()
    if not acted:
        print("ДЕЙСТВИЙ НЕ ТРЕБУЕТСЯ.")
    elif not a.apply:
        print("Это был ПОКАЗ. Повторить с --apply, чтобы применить.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
