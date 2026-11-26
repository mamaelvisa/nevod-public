# -*- coding: utf-8 -*-
"""Жив ли процесс по образцу - БЕЗ того, чтобы найти собственную диагностику.

ИНЦИДЕНТ 11.09.2026, ценой в пять часов простоя фермы. Сторож марафона искал строку
't260_daily_runner' в командных строках python-процессов. Драйвер закончил работу в
02:40, а сторож ещё пять часов докладывал «драйвер жив»: искомая подстрока лежала в ЕГО
СОБСТВЕННОЙ командной строке (сторож запущен как `python -c "... 't260_daily_runner'
..."`). Ферма всё это время стояла пустая, и никто об этом не знал.

Класс известен и записан раньше («подстрока находит твою же диагностику»), но прежняя
формулировка не помогла: она предупреждала, а не отказывала. Поэтому здесь прибор, а не
правило. Исключаются ТРИ вещи:
  * собственный pid и pid родителя - самый частый случай;
  * процессы, чья командная строка содержит имя этого модуля (вложенный опрос);
  * по желанию - любой pid, названный вызывающим.

ЧЕГО ПРИБОР НЕ ДЕЛАЕТ. Не отличает двух одинаковых драйверов друг от друга и не знает,
СЧИТАЕТ ли найденный процесс или висит: живость это не работа. Для второго есть
run_health.py и свежесть карточек - и именно её надо спрашивать, когда живость уже
подтверждена.

    python -X utf8 scripts/proc_alive.py t260_daily_runner
    python -X utf8 scripts/proc_alive.py --self-test
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SELF_MARK = "proc_alive"


def _list_processes() -> list:
    """[(pid, командная строка)] всех python-процессов машины."""
    if os.name != "nt":
        try:
            out = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True,
                                 text=True, timeout=60).stdout
        except Exception:                                      # noqa: BLE001
            return []
        rows = []
        for ln in out.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            pid, _, cmd = ln.partition(" ")
            try:
                rows.append((int(pid), cmd.strip()))
            except ValueError:
                continue
        return rows
    cmd = ("Get-CimInstance Win32_Process | Select-Object ProcessId,CommandLine "
           "| ConvertTo-Json -Depth 3")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=120).stdout
        data = json.loads(out or "[]")
    except Exception:                                          # noqa: BLE001
        return []
    if isinstance(data, dict):
        data = [data]
    return [(int(p.get("ProcessId") or 0), str(p.get("CommandLine") or "")) for p in data]


def find(pattern: str, exclude_pids=(), rows=None) -> list:
    """[(pid, cmd)] чужих процессов, чья командная строка содержит образец.

    Исключается собственный процесс, его родитель, всё, что несёт имя этого модуля,
    и явно названные вызывающим pid."""
    skip = {os.getpid()}
    try:
        skip.add(os.getppid())
    except Exception:                                          # noqa: BLE001
        pass
    skip.update(int(x) for x in exclude_pids)
    out = []
    for pid, cmd in (rows if rows is not None else _list_processes()):
        if pid in skip or not cmd:
            continue
        if SELF_MARK in cmd:
            continue
        if pattern in cmd:
            out.append((pid, cmd))
    return out


def alive(pattern: str, exclude_pids=(), rows=None) -> bool:
    return bool(find(pattern, exclude_pids, rows))


def self_test() -> int:
    me = os.getpid()
    rows = [(me, "python -c \"ищем t260_daily_runner\""),
            (me + 1, "python -X utf8 scripts/proc_alive.py t260_daily_runner"),
            (me + 2, "python -X utf8 -u scripts/t260_daily_runner.py --symbols EURCAD"),
            (me + 3, "python -X utf8 scripts/other.py")]
    got = find("t260_daily_runner", rows=rows)
    assert [p for p, _ in got] == [me + 2], got
    # СОБСТВЕННЫЙ ПРОЦЕСС НЕ СЧИТАЕТСЯ ЖИВЫМ ДРАЙВЕРОМ - это и был инцидент
    assert not alive("t260_daily_runner", rows=[(me, "python -c \"t260_daily_runner\"")])
    # ВЛОЖЕННЫЙ ОПРОС тоже не считается
    assert not alive("t260_daily_runner",
                     rows=[(me + 9, "python scripts/proc_alive.py t260_daily_runner")])
    # ЯВНО НАЗВАННЫЙ pid исключается
    assert not alive("t260_daily_runner", exclude_pids=(me + 2,), rows=rows)
    # ПУСТАЯ КОМАНДНАЯ СТРОКА не роняет прибор
    assert find("x", rows=[(1, None), (2, "")]) == []
    # НАСТОЯЩИЙ ОПРОС МАШИНЫ обязан работать и не находить сам себя
    assert not alive(SELF_MARK), "прибор нашёл сам себя на живой машине"
    print("самопроверка proc_alive: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pattern", nargs="?", help="образец в командной строке")
    ap.add_argument("--quiet", action="store_true", help="только код возврата")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.pattern:
        ap.error("нужен образец (или --self-test)")
    hits = find(a.pattern)
    if not a.quiet:
        if hits:
            print("живых процессов по образцу «%s»: %d" % (a.pattern, len(hits)))
            for pid, cmd in hits[:8]:
                print("  pid %-8s %s" % (pid, cmd[:120]))
        else:
            print("по образцу «%s» живых процессов нет (сам прибор не в счёт)" % a.pattern)
    return 0 if hits else 1


if __name__ == "__main__":
    sys.exit(main())
