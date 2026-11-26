"""Is a run WORKING or STALLED? Judged on the workers, never on the driver.

THE MISREADING THIS EXISTS TO KILL (13.08.2026). A run started at 19:17 was
declared "hung, zero CPU" and killed; nine minutes of work were thrown away
and one orphan then held a core for half an hour. The run was fine. A
multiprocessing DRIVER has ~0 CPU BY DESIGN - it hands out jobs and waits.
The healthy relaunch showed 0.33 s of CPU after twelve minutes, exactly the
same signature that had just been read as a corpse.

Two more traps this tool avoids on purpose, both paid for:
  * CPU AS A TOTAL SINCE START IS NOT A RATE. A worker that did an hour of
    work and then wedged still shows a big number forever. Only a DELTA
    over a measured interval says anything about now.
  * A PROCESS LIST FILTERED BY SUBSTRING FINDS THE DIAGNOSIS. This tool's
    own command line carries whatever was passed to --match, and so does
    the shell above it; both are excluded by construction.

    python -X utf8 scripts/run_health.py                  # все драйверы
    python -X utf8 scripts/run_health.py --match config_ab
    python -X utf8 scripts/run_health.py --sample 30      # окно замера
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from scripts.proc_tree import (                               # noqa: E402
    _psutil, descendants, find_orphans, snapshot)

# Below this share of one core a worker is doing nothing worth the name.
BUSY_PCT = 5.0


def _cpu_now(pid: int) -> float | None:
    psutil = _psutil()
    try:
        t = psutil.Process(pid).cpu_times()
        return t.user + t.system
    except Exception:                                         # noqa: BLE001
        return None


def measure(pids: list[int], seconds: float) -> dict[int, float]:
    """Share of one core, per pid, over a real interval."""
    a = {p: _cpu_now(p) for p in pids}
    time.sleep(seconds)
    out = {}
    for p in pids:
        b = _cpu_now(p)
        if a.get(p) is None or b is None:
            out[p] = 0.0
        else:
            out[p] = 100.0 * (b - a[p]) / seconds
    return out


def is_compute(p: dict) -> bool:
    """Процесс, который СЧИТАЕТ: дочерний процесс пула или воркер по маркеру.

    Двух видов, потому что путей запуска два. Пул multiprocessing объявляет
    родителя в своей командной строке; путь optuna (walk_forward ->
    optimize_supervisor_config_fast -> supervisor_worker) поднимает воркеров
    ОБЫЧНЫМИ подпроцессами, и признака `pool_child` у них нет вовсе.

    T-088: до 16.08.2026 этот прибор знал только первый вид. На живом
    walk_forward, жёгшем шесть ядер, `run_health.py --match walk_forward`
    отвечал «драйверов с пулом не найдено» - то есть самый частый длинный
    прогон проекта для инструмента, написанного отличать работающее от
    застрявшего, не существовал.

    Маркеры берутся из scripts/fleet.py, из их единственного дома, и
    опознание идёт по ИСПОЛНЯЕМОЙ позиции argv (python_bridge/proc_ident.py,
    T-028) - подстрока в аргументах не считается воркером.
    """
    if p.get("pool_child"):
        return True
    try:
        import fleet
        tokens = (p.get("cmd") or "").split()
        name = p.get("name") or ""
        return (fleet._is_worker_cmdline(tokens, name)
                or fleet._is_worker_cmdline(tokens, name, fleet.SOLO_MARKERS))
    except Exception:                                            # noqa: BLE001
        return False


def is_solo(p: dict) -> bool:
    """Считает В СВОЁМ процессе: сам себе воркер и сам себе драйвер (T-105).

    Такой процесс не найдёт `drivers()`, потому что тот идёт ОТ ВОРКЕРОВ ВВЕРХ
    к владельцу, а у одиночки владельца нет - он и есть работа. Пока этого
    вида не было, сверка с MT5 (самый длинный одиночный прогон проекта) была
    для прибора невидима: 17.08 он печатал «считающих прогонов не найдено» при
    живом проходе на 577 с CPU.
    """
    try:
        import fleet
        if fleet._is_worker_cmdline((p.get("cmd") or "").split(),
                                    p.get("name") or "", fleet.SOLO_MARKERS):
            return True
    except Exception:                                            # noqa: BLE001
        pass
    # T-405 (28.09): the name list is only a backup now - the feature decides (scripts/solo_ident.py)
    return p.get("pid") in _feature_solos()


_SOLO_PIDS: list = []


def _feature_solos() -> set:
    """Pids of computing singletons by the FEATURE, one scan per run of this tool."""
    if not _SOLO_PIDS:
        try:
            import solo_ident
            _SOLO_PIDS.append({r["pid"] for r in solo_ident.scan(sample_s=0.0, exclude={os.getpid()})})
        except Exception:                                        # noqa: BLE001
            _SOLO_PIDS.append(set())
    return _SOLO_PIDS[0]


def drivers(procs: list[dict], match: str | None) -> list[dict]:
    """Владелец каждого считающего процесса - БЛИЖАЙШИЙ питоновский предок.

    Идём ОТ ВОРКЕРОВ ВВЕРХ, а не от всех процессов вниз, и это не стиль.
    Первая версия правки T-088 спрашивала у каждого процесса «есть ли подо
    мной считающие» - и объявила драйвером `Explorer.EXE`, потому что на
    Windows он предок половины дерева. Прибор, написанный против ложной
    картины, немедленно нарисовал ложную картину сам.

    «Ближайший» отсекает и вторую крайность: у пути optuna над кампанией
    стоит демон очереди, а над ним ещё что-то. Демон очереди не прогон, он
    диспетчер, и печатать его как прогон значит снова считать не то.
    """
    by_pid = {p["pid"]: p for p in procs}
    owners: dict[int, int] = {}
    for p in procs:
        if not is_compute(p):
            continue
        cur = p.get("declared_parent") or p.get("ppid") or 0
        seen = {p["pid"]}
        while cur and cur in by_pid and cur not in seen:
            seen.add(cur)
            cand = by_pid[cur]
            if "python" in (cand.get("name") or "") and not is_compute(cand):
                owners[cur] = owners.get(cur, 0) + 1
                break
            cur = cand.get("declared_parent") or cand.get("ppid") or 0
    out = []
    for pid, n in owners.items():
        p = dict(by_pid[pid])
        if match and match not in p["cmd"]:
            continue
        p["workers"] = n
        out.append(p)
    # ОДИНОЧКИ - сами себе драйверы (T-105). Цикл выше идёт от воркеров вверх
    # и такой процесс не найдёт по построению: под ним никого нет. workers=0
    # здесь не «простаивает», а «работа и есть он сам», поэтому печать ниже
    # обязана их различать.
    for p in procs:
        if not is_solo(p) or p["pid"] in owners:
            continue
        if match and match not in p["cmd"]:
            continue
        q = dict(p)
        q["workers"] = 0
        q["solo"] = True
        out.append(q)
    return sorted(out, key=lambda x: x["created"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="жив прогон или застрял")
    ap.add_argument("--match", help="подстрока командной строки драйвера")
    ap.add_argument("--sample", type=float, default=20.0,
                    help="сколько секунд мерить (по умолчанию 20)")
    a = ap.parse_args(argv)

    # СТОРОЖ ФЕРМЫ - ТОЖЕ ПРОГОН, И ЕГО МОЛЧАНИЕ ЭТОТ ПРИБОР ОБЯЗАН НАЗЫВАТЬ
    # (18.09, T-229). Здесь спрашивают «что живо и считает ли», а сторож
    # недогруза 16.09 в 15:44 умер и молчал 40.9 ч: ни один раздел брифинга
    # его отсутствия не заметил, потому что ВСЕ смотрели на то, что он ПИШЕТ.
    # Мёртвый сторож не пишет ничего, и это выглядит как спокойная ферма.
    try:
        import farm_load_report                                   # noqa: E402
        line = farm_load_report.watchdog_line()
        if not farm_load_report.watchdog_ok():
            print(line)
            print()
    except Exception as exc:                                      # noqa: BLE001
        print(f"живость сторожа фермы не проверена: {str(exc)[:80]}")

    procs = snapshot(python_only=False)
    drv = drivers(procs, a.match)
    orph = find_orphans(procs)

    if not drv and not orph:
        # «Не найдено» и «нашёлся, но ничего не считает» - РАЗНЫЕ ответы, и
        # путать их здесь дороже всего (T-088). Драйвер walk-forward почти всю
        # жизнь СПИТ, ожидая, пока очередь пустит его следующий фолд: под ним
        # честно нет воркеров, а сам он жив. Прежний текст на это отвечал
        # «драйверов не найдено», и оператор читал «ничего не крутится» - при
        # том, что воркеры кампании в этот момент жгли ядра под демоном очереди.
        # СВОЁ ДЕРЕВО ИСКЛЮЧАЕТСЯ. Шапка этого файла предупреждает ровно об
        # этом («подстрока находит собственную команду»), и первая же версия
        # этой ветки в неё и попала: `--match нетакого` отвечало «процесс
        # ЕСТЬ», потому что «нетакого» лежало в моей же командной строке и в
        # оболочке надо мной. Проверено отрицательным двойником, а не на глаз.
        mine = {os.getpid()}
        by_pid = {p["pid"]: p for p in procs}
        cur = os.getpid()
        while cur in by_pid:                       # вверх по предкам
            cur = by_pid[cur].get("ppid") or 0
            if not cur or cur in mine:
                break
            mine.add(cur)
        mine |= {k["pid"] for k in descendants(os.getpid(), procs)}
        alive = [p for p in procs
                 if a.match and a.match in p["cmd"]
                 and p["pid"] not in mine and not is_compute(p)]
        if alive:
            print(f"по «{a.match}» процесс ЕСТЬ, но считающих под ним нет "
                  f"(pid {', '.join(str(p['pid']) for p in alive[:4])}).")
            print("   Это НЕ «ничего не крутится»: драйвер walk-forward спит, "
                  "пока очередь не пустит его фолд.")
            print("   Что считает на самом деле - без --match: "
                  "python -X utf8 scripts/run_health.py")
            return 0
        print("считающих прогонов не найдено" + (f" по «{a.match}»" if a.match else ""))
        return 0

    watch = [d["pid"] for d in drv]
    for d in drv:
        watch += [k["pid"] for k in descendants(d["pid"], procs) if is_compute(k)]
    watch += [p["pid"] for p in orph]
    print(f"меряю {a.sample:.0f} с ...", flush=True)
    cpu = measure(sorted(set(watch)), a.sample)

    stalled = 0
    for d in drv:
        kids = [k for k in descendants(d["pid"], procs) if is_compute(k)]
        busy = [k for k in kids if cpu.get(k["pid"], 0.0) >= BUSY_PCT]
        if d.get("solo"):
            # У одиночки работа - он сам, поэтому судить надо ЕГО загрузку, а
            # не наличие детей: «без воркеров» про сверку с MT5 было бы такой
            # же ложью, как прежнее «не найдено» (T-105).
            verdict = "РАБОТАЕТ" if cpu.get(d["pid"], 0.0) >= BUSY_PCT else "ЗАСТРЯЛ"
            if verdict == "ЗАСТРЯЛ":
                stalled += 1
        elif not kids:
            verdict = "БЕЗ ВОРКЕРОВ"
        elif busy:
            verdict = "РАБОТАЕТ"
        else:
            verdict = "ЗАСТРЯЛ"
            stalled += 1
        print()
        print(f"[{verdict}] pid={d['pid']} возраст {d['age'] / 60:.0f} мин")
        print(f"   {d['cmd'][:150]}")
        if d.get("solo"):
            # Подпись «судить по воркерам» у одиночки была бы прямой ложью:
            # воркеров нет и не будет, работа - он сам.
            print(f"   считает САМ: {cpu.get(d['pid'], 0.0):.0f}% ядра "
                  f"- воркеров у него нет по устройству, судить по этой цифре")
        else:
            print(f"   драйвер сам: {cpu.get(d['pid'], 0.0):.0f}% ядра "
                  f"- это НОРМА, судить по воркерам")
        for k in kids:
            print(f"   воркер pid={k['pid']:>6} {cpu.get(k['pid'], 0.0):>5.0f}% ядра")
        if verdict == "ЗАСТРЯЛ":
            print("   ни один воркер не считает. Смотреть лог прогона: если "
                  "последняя строка старая - это затык, а не медленный квартал.")

    if orph:
        print()
        print(f"[СИРОТЫ] {len(orph)} воркеров с мёртвым владельцем:")
        for p in orph:
            print(f"   pid={p['pid']:>6} владелец {p['declared_parent']} мёртв, "
                  f"{cpu.get(p['pid'], 0.0):>5.0f}% ядра, "
                  f"возраст {p['age'] / 60:.0f} мин")
        print("   снять: python -X utf8 scripts/stop_run.py --orphans --apply")

    return 1 if (stalled or orph) else 0


if __name__ == "__main__":
    raise SystemExit(main())
