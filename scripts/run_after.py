# -*- coding: utf-8 -*-
"""Run a command AFTER another job finishes, with a log and a memory gate.

WHY THIS IS A TOOL AND NOT A ONE-LINER (2026-08-12). The same waiter was
hand-written three times in one day - wait for a driver, wait for a
recompute, wait for a bootstrap - and each hand-written version repeated
the same two mistakes:

  * NO LOG. The T39 exact run lived two days and died without writing its
    result. Nothing recorded why: it had been launched detached with its
    output going nowhere, so the post-mortem had literally no material.
    A long run without a log is a run whose failure cannot be diagnosed.
  * NO RESOURCE GATE. It most likely died of memory pressure the moment
    eight drivers and a bootstrap were started next to it. Launching a
    heavy job the instant a slot frees, without asking whether the
    machine can hold it, is how the previous one was lost.

So: wait for the predecessor, then WAIT FOR THE MACHINE, then launch with
stdout and stderr in a file. Every step announces itself in the same log,
so the next post-mortem starts with material instead of guesses.

    python -X utf8 scripts/run_after.py --wait-pattern block_bootstrap \\
        --log logs/t39_exact_joint.log --min-free-gb 20 \\
        -- python -X utf8 -u scripts/t39_exact_joint.py

The predecessor is named by a COMMAND-LINE PATTERN, not a pid, because a
pid is gone the moment the thing restarts, and because a pattern is what
an operator actually knows ("the bootstrap"). Own pid and other run_after
processes are excluded - a waiter that matches itself waits forever
(that exact bug cost an hour on 2026-08-11).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def matching_pids(pattern: str) -> list:
    """Live python processes whose command line contains `pattern`.

    Excludes this process and any other run_after: the waiter must never
    count itself as the job it is waiting for.
    """
    try:
        import psutil
    except Exception:                                   # noqa: BLE001
        return [-1]                                     # unknown: fail closed
    me = os.getpid()
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.info["pid"] == me:
                continue
            if not (p.info.get("name") or "").lower().startswith("python"):
                continue
            cl = " ".join(p.info.get("cmdline") or [])
            if "run_after" in cl:
                continue
            if pattern in cl:
                out.append(p.info["pid"])
        except Exception:                               # noqa: BLE001
            continue
    return out


def free_gb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / 2**30
    except Exception:                                   # noqa: BLE001
        return float("nan")


def log_line(path: str, msg: str) -> None:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[run_after {stamp}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass            # логирование не имеет права остановить запуск


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wait-pattern", default=None,
                    help="ждать, пока живы процессы с этой подстрокой в "
                         "командной строке (например block_bootstrap)")
    ap.add_argument("--log", required=True,
                    help="файл, куда пишутся и ожидание, и вывод команды")
    ap.add_argument("--min-free-gb", type=float, default=0.0,
                    help="не запускать, пока свободной памяти меньше")
    ap.add_argument("--poll-sec", type=float, default=120.0)
    ap.add_argument("--max-wait-hours", type=float, default=72.0,
                    help="сдаться и сказать об этом, а не ждать вечно")
    ap.add_argument("cmd", nargs=argparse.REMAINDER,
                    help="-- команда для запуска")
    a = ap.parse_args()

    cmd = [c for c in a.cmd if c != "--"]
    if not cmd:
        print("нечего запускать: команда после -- пуста")
        return 2

    deadline = time.time() + a.max_wait_hours * 3600
    if a.wait_pattern:
        pids = matching_pids(a.wait_pattern)
        if pids == [-1]:
            log_line(a.log, "psutil недоступен - ждать не умею, ОТКАЗ "
                            "(запуск вслепую поверх живой работы опаснее)")
            return 3
        log_line(a.log, f"жду завершения '{a.wait_pattern}': "
                        f"{len(pids)} процесс(ов) {pids[:5]}")
        while pids:
            if time.time() > deadline:
                log_line(a.log, f"предшественник живёт дольше "
                                f"{a.max_wait_hours:g} ч - сдаюсь, НЕ запускаю")
                return 4
            time.sleep(a.poll_sec)
            pids = matching_pids(a.wait_pattern)
        log_line(a.log, f"'{a.wait_pattern}' завершился")

    if a.min_free_gb > 0:
        while True:
            free = free_gb()
            if free != free:                            # NaN
                log_line(a.log, "свободную память не измерить - запускаю "
                                "без ворот памяти")
                break
            if free >= a.min_free_gb:
                log_line(a.log, f"памяти {free:.1f} ГБ >= порога "
                                f"{a.min_free_gb:g} - запускаю")
                break
            if time.time() > deadline:
                log_line(a.log, f"памяти так и не набралось "
                                f"({free:.1f} ГБ < {a.min_free_gb:g}) - "
                                f"сдаюсь, НЕ запускаю")
                return 5
            log_line(a.log, f"памяти {free:.1f} ГБ < порога "
                            f"{a.min_free_gb:g} - жду")
            time.sleep(a.poll_sec)

    log_line(a.log, "запуск: " + " ".join(cmd))
    t0 = time.time()
    # ВЫВОД ДОЧЕРНЕГО - В UTF-8 ПРИНУДИТЕЛЬНО. Без этого python на Windows
    # пишет в cp1251, лог получается смесью кодировок, и русские строки в
    # нём нечитаемы ровно тогда, когда они нужны - при разборе аварии. Тот
    # же класс, на котором run_jobs падал UnicodeDecodeError, читая stderr
    # воркера.
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    with open(a.log, "a", encoding="utf-8") as fh:
        rc = subprocess.call(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT,
                             env=env)
    log_line(a.log, f"команда завершилась с кодом {rc} за "
                    f"{(time.time() - t0) / 60:.1f} мин")
    return rc


if __name__ == "__main__":
    sys.exit(main())
