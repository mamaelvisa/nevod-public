# -*- coding: utf-8 -*-
"""Stop a walk-forward run so it can be resumed later.

Until 2026-08-08 stopping a run meant killing PIDs by hand, in the right
order, from memory - and getting the order wrong restarts the very
campaign you are trying to end, because the driver simply moves to the
next fold. That is exactly the manual work this lab is supposed to turn
into code (user directive: "всё должно работать в виде кода").

ORDER MATTERS, and it is the whole reason this is a script:
  1. the DRIVER first (scripts/walk_forward.py ... --out-dir <run>) - while
     it lives it will queue the next fold's campaign;
  2. then the campaign owner (optimize_supervisor_config_fast) and its
     supervisor_worker children;
  3. then the run's queued/running tickets are cancelled, so the farm
     stops being asked for slots.

RESUMABLE BY DESIGN. walk_forward already resets a fold left in
campaign_failed / campaign_cancelled back to "new" when it resumes, and
finished folds keep their IS campaigns and champions. So a stop costs the
CURRENT fold's campaign and nothing that was already banked.

TARGETING. Only processes in the driver's own tree, and only those whose
command line names one of KILLABLE, are ever signalled. A run is
identified by its --out-dir, which is unique per run.

    python -X utf8 scripts/wf_stop.py run_catalog/T13R_XAUUSD
    python -X utf8 scripts/wf_stop.py run_catalog/T13R_XAUUSD --apply
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Farm address comes from fleet.py, not a second copy of the constants -
# two modules carrying their own idea of the same thing is the exact
# defect this repo spent 2026-08-08 removing from the capacity policy.
from fleet import FARM_SSH, SSH_OPTS                          # noqa: E402

from python_bridge import proc_ident                          # noqa: E402

# Only these may be signalled, and only inside the driver's tree.
KILLABLE = ("walk_forward", "optimize_supervisor_config_fast",
            "supervisor_worker", "batch_runner", "remote_worker")

GRACE_SEC = 20.0


def _procs():
    import psutil
    out = []
    for p in psutil.process_iter(["pid", "ppid", "name", "cmdline"]):
        try:
            i = p.info
            if "python" not in (i.get("name") or "").lower():
                continue
            argv = list(i.get("cmdline") or [])
            cmd = " ".join(argv)
            if cmd:
                out.append({"pid": i["pid"], "ppid": i.get("ppid") or 0,
                            "argv": argv, "cmd": cmd})
        except Exception:                                    # noqa: BLE001
            continue
    return out


def _argv_of(row) -> list:
    if isinstance(row, dict):
        return list(row.get("argv") or (row.get("cmd") or "").split())
    return (row or "").split()


def _is_killable(row) -> str | None:
    """Which killable kind this is, via python_bridge/proc_ident.py (T-028).

    A substring test would match this very script's command line and any
    shell that merely printed the word - the self-kill class that bit the
    orphan reaper three times before it was written down. The token rule
    that replaced it was still not enough: it scanned EVERY token, so
    `wf_stop.py --match batch_runner` matched on its own argument, and it
    split a Windows path on whitespace, so a worker started by script path
    from this checkout was invisible.

    Accepts a row (preferred, carries argv) or a bare command string.
    """
    return proc_ident.marker_of(_argv_of(row), KILLABLE)


def _descendants(roots: list[int], procs: list[dict]) -> list[dict]:
    by_ppid: dict[int, list[dict]] = {}
    for p in procs:
        by_ppid.setdefault(p["ppid"], []).append(p)
    out, stack, seen = [], list(roots), set(roots)
    while stack:
        for child in by_ppid.get(stack.pop(), []):
            if child["pid"] in seen:
                continue
            seen.add(child["pid"])
            out.append(child)
            stack.append(child["pid"])
    return out


def find_run(out_dir: str, procs: list[dict],
             symbol: str | None = None) -> tuple[dict | None, list[dict]]:
    """The driver, plus everything actually working for this run.

    THE DRIVER'S PROCESS TREE IS NOT ENOUGH. Measured 2026-08-08 23:30 on
    the live gold run: the driver was PID 7736, while the campaign owner
    (optimize_supervisor_config_fast) sat at PID 12744 with ppid 9356 -
    NOT a descendant. Walking the tree alone found the driver and nothing
    else, so a stop would have killed the driver and left the campaign
    plus four supervisor_worker children running as orphans. The dry run
    is what caught it.

    So the campaign owner is matched by the run's SYMBOL in its command
    line as well, and its own subtree taken from there. Its children are
    named after a temp optuna dir, not after the run, so there is no other
    thread connecting them back to it.
    """
    norm = out_dir.replace("\\", "/").rstrip("/")
    # The driver is identified by what it RUNS (T-028), not by the word
    # appearing anywhere in its command line: `wf_stop.py ... walk_forward`
    # and any shell that echoed the name used to qualify. The --out-dir
    # stays a substring test on purpose - it IS an argument, and matching
    # an argument is what distinguishes THIS run from another one.
    driver = next((p for p in procs
                   if proc_ident.marker_of(_argv_of(p), ("walk_forward",))
                   and norm in p["cmd"].replace("\\", "/")), None)

    roots = [driver["pid"]] if driver else []
    owners = []
    if symbol:
        for p in procs:
            if p is driver or not proc_ident.marker_of(
                    _argv_of(p), ("optimize_supervisor_config_fast",)):
                continue
            # whole-token symbol match: "XAUUSD" as an argument, not as a
            # fragment of some path that happens to contain it
            if symbol in p["cmd"].split():
                owners.append(p)
                roots.append(p["pid"])
    return driver, owners + _descendants(roots, procs)


def remote_victims(symbol: str) -> list[dict]:
    """Farm-side work for this run - the half a local stop never reached.

    FOUND 2026-08-09 00:25, an hour after "gold is stopped". Two XAUUSD
    processes were still alive on the farm: a batch_runner (95 min) and a
    remote_worker (60 min), both serving campaign_watch_fold5_IS. Fold 5
    is the LOOKAHEAD campaign (T29 queues fold i+1 while fold i's OOS
    runs) - so cancelling the manager ticket stopped nothing that had
    already been dispatched, and the local stop was honest about local
    processes only.

    They are not orphans either: the worker's parent batch_runner is
    alive, so the orphan reaper will never touch them. This is a distinct
    class - work whose requester is gone - and it needs its own broom.
    """
    import subprocess as sp
    probe = (r"ps -eo pid=,args= | grep -E 'remote_worker|batch_runner' "
             r"| grep -v grep")
    try:
        r = sp.run(["ssh", *SSH_OPTS, FARM_SSH, probe],
                   capture_output=True, text=True, timeout=60)
    except Exception as e:                                   # noqa: BLE001
        print(f"  ферма недоступна ({e!r}) - удалённую сторону не трогаю")
        return []
    out = []
    for ln in (r.stdout or "").splitlines():
        parts = ln.split()
        if not parts or not parts[0].isdigit():
            continue
        cmd = " ".join(parts[1:])
        # symbol as a whole argument, never as a fragment of some path
        if symbol not in cmd.split():
            continue
        if not _is_killable(cmd):
            continue
        out.append({"pid": int(parts[0]), "cmd": cmd})
    return out


def stop_remote(victims: list[dict], apply: bool) -> list[str]:
    """TERM, grace, then KILL - one ssh round-trip, PIDs re-checked there.

    The PID is verified against the command line inside the same shell
    invocation that kills it: a PID read in one round-trip and killed in
    the next can already belong to something else.
    """
    if not victims:
        return []
    if not apply:
        return [f"СНЯЛ БЫ на ферме PID {v['pid']}: {v['cmd'][:70]}" for v in victims]
    import subprocess as sp
    pids = " ".join(str(v["pid"]) for v in victims)
    script = (
        f'for p in {pids}; do '
        # ПРИЧИНА ПРОПУСКА НАЗЫВАЕТСЯ ТОЧНО (15.08.2026). Раньше обе ветки
        # печатали «командная строка не совпала», хотя обычная причина
        # другая: процесса УЖЕ НЕТ - снятый batch_runner уводит своих
        # воркеров с собой, и к этому циклу их не остаётся. Оператор,
        # прочитавший «строка не совпала» у семи процессов подряд, идёт
        # искать сирот, которых нет, или перестаёт верить инструменту.
        # Отчёт, объясняющий не ту причину, - отдельный класс ошибки, уже
        # стоивший этому проекту часов.
        f'  if ! ps -p $p >/dev/null 2>&1; then echo "УЖЕ НЕТ $p"; '
        f'  elif ps -p $p -o args= | grep -qE "remote_worker|batch_runner"; then '
        f'    kill -TERM $p && echo "TERM $p"; '
        f'  else echo "ПРОПУСК $p (командная строка не совпала - номер переиспользован)"; fi; '
        f'done; sleep 10; '
        f'for p in {pids}; do '
        f'  if ps -p $p >/dev/null 2>&1; then kill -KILL $p && echo "KILL $p"; fi; '
        f'done')
    try:
        r = sp.run(["ssh", *SSH_OPTS, FARM_SSH, script],
                   capture_output=True, text=True, timeout=120)
        return [f"ферма: {ln}" for ln in (r.stdout or "").splitlines() if ln.strip()]
    except Exception as e:                                   # noqa: BLE001
        return [f"ферма: снять не удалось ({e!r})"]


def cancel_tickets(symbol: str | None, apply: bool) -> list[str]:
    """Cancel this run's queued/running tickets so the farm is released."""
    said = []
    try:
        from python_bridge.manager.queue_store import (QueueStore,
                                                       DEFAULT_QUEUE_DIR)
        store = QueueStore(DEFAULT_QUEUE_DIR)
        for t in store.list(states=("queued", "running")):
            args = t.args if isinstance(t.args, dict) else {}
            if symbol and args.get("symbol") != symbol:
                continue
            said.append(f"{'отменяю' if apply else 'ОТМЕНИЛ БЫ'} билет {t.id} "
                        f"({args.get('symbol')})")
            if apply:
                store.cancel(t.id)
    except Exception as e:                                   # noqa: BLE001
        said.append(f"очередь недоступна: {e!r}")
    return said


def stop(pids: list[int], apply: bool) -> list[str]:
    """Terminate, wait out the grace, then kill whatever is left.

    Driver first: the caller orders the list. While the driver lives it
    queues the next fold, so killing the workers first just makes it start
    a fresh campaign on top of the corpse.
    """
    import psutil
    said = []
    if not apply:
        return [f"СНЯЛ БЫ PID {p}" for p in pids]
    alive = []
    for pid in pids:
        try:
            p = psutil.Process(pid)
            p.terminate()
            alive.append(p)
            said.append(f"terminate PID {pid}")
        except psutil.NoSuchProcess:
            said.append(f"PID {pid} уже мёртв")
        except Exception as e:                               # noqa: BLE001
            said.append(f"PID {pid}: {e!r}")
    gone, left = psutil.wait_procs(alive, timeout=GRACE_SEC)
    for p in left:
        try:
            p.kill()
            said.append(f"KILL PID {p.pid} (не ушёл за {GRACE_SEC:.0f} с)")
        except Exception:                                    # noqa: BLE001
            pass
    return said


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", help="каталог прогона, напр. run_catalog/T13R_XAUUSD")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-remote", action="store_true",
                    help="не трогать ферму (по умолчанию удалённая сторона тоже останавливается)")
    ap.add_argument("--symbol", default=None,
                    help="символ для отмены билетов; по умолчанию из имени каталога")
    a = ap.parse_args()

    # Символ из имени каталога: НЕ последний кусок (10.08.2026: у
    # T42_XAUUSD_1M последним куском оказался суффикс депозита «1M», фильтр
    # не нашёл ни владельца, ни билета, и «остановленный» прогон продолжал
    # жить третьей попыткой). Берём самый длинный кусок из заглавных букв -
    # символы у нас 6-значные, суффиксы короче.
    if a.symbol:
        symbol = a.symbol
    else:
        toks = [t for t in os.path.basename(a.out_dir.rstrip("/\\")).split("_")
                if t.isalpha() and t.isupper() and len(t) >= 6]
        symbol = toks[-1] if toks else None
        if not symbol:
            print("ВНИМАНИЕ: символ из имени каталога не выводится - передайте --symbol")
    procs = _procs()
    driver, tree = find_run(a.out_dir, procs, symbol)
    if not driver:
        print(f"драйвер прогона {a.out_dir} не найден - возможно уже остановлен")
    else:
        print(f"драйвер: PID {driver['pid']}  {driver['cmd'][:110]}")

    victims = []
    if driver:
        victims.append(driver["pid"])
    skipped = []
    for p in tree:
        name = _is_killable(p)
        (victims if name else skipped).append(p["pid"] if name else p)
    for p in skipped:
        print(f"  пропускаю PID {p['pid']} (не из списка): {p['cmd'][:80]}")
    for pid in victims:
        print(f"  под снятие: PID {pid}")

    for line in cancel_tickets(symbol, a.apply):
        print("  " + line)
    for line in stop(victims, a.apply):
        print("  " + line)
    # УДАЛЁННАЯ СТОРОНА. Без неё остановка честна только наполовину: билет
    # отменён, локальные процессы сняты, а уже разосланная на ферму партия
    # живёт дальше - именно так 09.08 00:25 пережили остановку batch_runner
    # и воркер пятого (опережающего) фолда золота.
    if not a.no_remote:
        rv = remote_victims(symbol)
        for v in rv:
            print(f"  на ферме: PID {v['pid']}  {v['cmd'][:80]}")
        for line in stop_remote(rv, a.apply):
            print("  " + line)

    if not a.apply:
        print("\nПовторить с --apply, чтобы остановить. Прогон возобновляем: "
              "готовые фолды и их чемпионы сохраняются, теряется только "
              "кампания текущего фолда.")
    else:
        print(f"\nостановлено; возобновить тем же вызовом walk_forward с "
              f"--out-dir {a.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
