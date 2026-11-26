# -*- coding: utf-8 -*-
"""PreToolUse hook: no edits to python_bridge/** while workers are alive.

WHY. Pool children on Windows re-import the package as they spawn, so a package
edited mid-run is not "picked up next time" - it is picked up by the NEXT CHILD,
inside a run that has already started. A one-tuple change killed eight running
drivers this way, and the damage was invisible until the results came back wrong.
The cost asymmetry is the same one the mini-run rule is built on: the edit takes
a second, the lost night takes a night.

The rule is NOT restated here. Whether a process is one of ours is answered by
python_bridge/proc_ident.py (the tested primitive, T-028, which knows that a
marker must sit in an executable position and that pool children are recognised
by kinship rather than by name), and WHICH markers name compute is read from
scripts/fleet.py. Both are single-homed on purpose: substring identification has
already produced a false picture four times in one day in this project, and once
a live process was killed on the strength of it.

Scope is deliberately narrow - only python_bridge/**. scripts/ is launched fresh
every time and logic//framework/ are MQL5 sources the python side never imports;
blocking those would be theatre, and a guard that refuses things it does not have
to teaches people to switch it off.

Escape hatch: create .claude/ALLOW_LIVE_EDIT (any content). It is a deliberate,
visible act, and it survives exactly until someone deletes it - unlike a flag
inside a session, which nobody can see afterwards.

    python -X utf8 scripts/claude_hooks/live_code_guard.py --self-test
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "scripts"))
from _hookio import PROCEED, ROOT, guarded, read_event, refuse   # noqa: E402

WATCHED = ("python_bridge",)
VALVE = os.path.join(ROOT, ".claude", "ALLOW_LIVE_EDIT")
PATH_KEYS = ("file_path", "notebook_path", "path")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")

# ДЫРА, ЗАКРЫТАЯ 20.09.2026, И НАЙДЕНА ОНА СОБСТВЕННОЙ ПРАВКОЙ. Сторож висел
# только на инструментах правки, а python_bridge можно записать и из Bash -
# скриптом, sed, перенаправлением. Так и было сделано при заведении поля
# close_basket_at_age_hours (T-362): воркеров тогда не было и по существу
# правило соблюли, но путь мимо сторожа оставался открытым, и однажды по нему
# прошли бы без проверки. Совпадения ниже нарочно ГРУБЫЕ: ложный отказ стоит
# одной строки в клапане, пропущенная правка живого кода - восьми убитых
# драйверов (инцидент, которым сторож и оплачен).
BASH_TOOLS = ("Bash", "PowerShell")
WRITE_HINTS = (
    ">", ">>", "tee ", "sed -i", "truncate", "dd ",
    "cp ", "copy ", "mv ", "move ", "rm ", "del ", "shutil",
    "os.remove", "os.rename", "os.replace", "unlink", "rmtree",
    "open(", "io.open", "write_text", "writelines", ".write(",
    "git checkout", "git restore", "git apply", "patch ", "git stash",
)


def bash_touches_watched(ev: dict) -> str | None:
    """Команда Bash, которая ПОХОЖЕ пишет в наблюдаемый пакет. Возвращает
    короткую улику для сообщения или None.

    Разбирать shell по-настоящему тут не нужно и вредно: сторож обязан быть
    громким и тупым. Условие - в команде упомянут наблюдаемый пакет И есть хоть
    один признак записи. Читающая команда (grep, sed без -i, python -c с
    печатью) ни одного из них не несёт.
    """
    ti = ev.get("tool_input")
    if not isinstance(ti, dict):
        return None
    cmd = ti.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    low = cmd.replace("\\", "/")
    if not any(w in low for w in WATCHED):
        return None
    hit = [h for h in WRITE_HINTS if h in low]
    if not hit:
        return None
    return "команда Bash с признаками записи (%s)" % ", ".join(sorted(set(hit))[:3])


def markers() -> tuple:
    """Compute markers, from their one home. Falls back to the literal set only
    if fleet.py cannot be imported at all - a guard that goes quiet because an
    import moved would be worse than a slightly stale tuple."""
    try:
        import fleet
        # SOLO_MARKERS добавлены 18.08.2026 вместе с T-105. Одиночный прогон
        # (сверка с MT5, экзамен детерминизма) не упадёт от правки движка -
        # он уже загрузил модули, - но его ЧИСЛО будет описывать код, которого
        # больше нет. Это тот же класс, что украденный файл результата (T-016):
        # прибор отвечает уверенно и не про то. Гард поэтому стережёт и их.
        return (tuple(fleet.WORKER_MARKERS) + tuple(fleet.DRIVER_MARKERS)
                + tuple(fleet.SOLO_MARKERS))
    except Exception:                                            # noqa: BLE001
        return ("remote_worker", "supervisor_worker", "batch_runner",
                "xau_kamikaze", "walk_forward", "verify_catalog_run",
                "verify_engine_determinism", "verify_portfolio_determinism",
                "t041_smoke")


def target_path(ev: dict) -> str | None:
    ti = ev.get("tool_input")
    if not isinstance(ti, dict):
        return None
    for key in PATH_KEYS:
        val = ti.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return None


def in_scope(path: str) -> bool:
    """True if the path is inside a watched package of THIS checkout."""
    try:
        full = os.path.normpath(os.path.join(ROOT, path)
                                if not os.path.isabs(path) else path)
    except Exception:                                            # noqa: BLE001
        return False
    try:
        rel = os.path.relpath(full, ROOT)
    except ValueError:                       # different drive - not ours
        return False
    if rel.startswith(".."):
        return False
    head = rel.replace("\\", "/").split("/", 1)[0]
    return head in WATCHED


def live_compute(psutil=None, **kw) -> list:
    """Workers, drivers and their pool children. psutil is injectable so the
    self-test can hand in a process table instead of hoping the machine has one
    (a guard tested only on an idle box is a guard tested on the answer 'no')."""
    try:
        from python_bridge import proc_ident
    except Exception:                                            # noqa: BLE001
        return []
    try:
        procs = list(proc_ident.our_processes(markers(), root=ROOT, psutil=psutil, **kw))
    except Exception:                                            # noqa: BLE001
        procs = []
    # T-405 (28.09): the computing SINGLETON by the feature, not by the name list SOLO_MARKERS, which went
    # stale four times (T-088, T-093, T-105, t278). A python process running a script of THIS tree's
    # scripts/, alive >= a minute and computing (scripts/solo_ident.py names the rule and its costs)
    try:
        import solo_ident
        seen = {p.pid for p in procs}
        for r in solo_ident.scan(psutil=psutil, sample_s=0.5, exclude=seen | {os.getpid()}):
            procs.append(_Solo(r))
    except Exception:                                            # noqa: BLE001
        pass
    return procs


class _Solo:
    """A feature-found singleton in the shape _message() prints."""
    def __init__(self, r: dict):
        self.pid = r["pid"]
        self.marker = "одиночка по признаку"
        self.pool_child = False
        self.cmdline = r.get("cmdline") or r.get("script") or ""


def _message(path: str, procs: list) -> str:
    rows = []
    for p in procs[:8]:
        what = p.marker or ("дочерний процесс пула" if p.pool_child else "?")
        rows.append(f"  pid {p.pid:<7} {what:<24} {p.cmdline[:90]}")
    more = "" if len(procs) <= 8 else f"\n  ... и ещё {len(procs) - 8}"
    return (
        f"ОТКАЗ: правка {path} при живом счёте.\n"
        f"На машине {len(procs)} процессов, импортирующих python_bridge:\n"
        + "\n".join(rows) + more + "\n"
        "Дочерние процессы пула на Windows переимпортируют пакет ПО ХОДУ "
        "прогона: правка попадёт в уже идущий счёт и испортит его молча "
        "(так было убито 8 драйверов одной правкой кортежа).\n"
        "Варианты: дождаться конца прогона; править в отдельной ветке/копии; "
        "или, если правка заведомо безопасна и оператор согласен - создать "
        f"файл {os.path.relpath(VALVE, ROOT)} и сказать оператору, что он создан."
    )


def body() -> int:
    ev = read_event()
    tool = ev.get("tool_name")
    if tool in EDIT_TOOLS:
        path = target_path(ev)
        if not path or not in_scope(path):
            return PROCEED
    elif tool in BASH_TOOLS:
        path = bash_touches_watched(ev)
        if not path:
            return PROCEED
    else:
        return PROCEED
    if os.path.exists(VALVE):
        return PROCEED
    procs = live_compute()
    if not procs:
        return PROCEED
    return refuse(_message(path, procs))


class _FakeProc:
    def __init__(self, pid, ppid, cmdline, create_time=1.0):
        self.info = {"pid": pid, "ppid": ppid, "cmdline": cmdline,
                     "create_time": create_time}

    def cwd(self):
        return ROOT


class _FakePsutil:
    """Just enough psutil for proc_ident.scan: a process table and our own pid."""
    def __init__(self, rows):
        self._rows = rows

    def process_iter(self, _fields=None):
        return list(self._rows)

    def Process(self, pid=None):                                 # noqa: N802
        raise RuntimeError("own_tree is not exercised by the fake table")


def self_test() -> int:
    """Assertions about the ENABLED feature. Two of them could only pass if the
    guard really consults the process table: a synthetic worker must produce a
    refusal, and the same call on an empty table must not."""
    bad = 0

    for p in ("python_bridge/orders.py",
              os.path.join(ROOT, "python_bridge", "engine", "core.py"),
              "python_bridge\\tick_cache\\__init__.py"):
        if not in_scope(p):
            print(f"ОТКАЗ: не опознан как охраняемый путь: {p}")
            bad += 1
    for p in ("scripts/fleet.py", "logic/Grid.mqh", "docs/FINDINGS.md",
              "STATE.md", "../elsewhere/python_bridge/x.py"):
        if in_scope(p):
            print(f"ОТКАЗ: посторонний путь взят под охрану: {p}")
            bad += 1

    # ДЫРА 20.09: сторож висел только на инструментах правки, а python_bridge
    # пишется и из Bash. Случаи ниже приколачивают, что признак ГРУБЫЙ, но
    # различает запись и чтение - иначе он либо пропустит правку, либо станет
    # отказывать на каждом grep и его отключат.
    for _cmd, _want in (
        ("python -c \"io.open('python_bridge/x.py','w')\"", True),
        ("echo x > python_bridge/engine/y.py", True),
        ("sed -i s/a/b/ python_bridge/config.py", True),
        ("grep -n foo python_bridge/config.py", False),
        ("sed -n 1,5p python_bridge/config.py", False),
        ("echo x > scripts/y.py", False),
    ):
        _got = bash_touches_watched({"tool_input": {"command": _cmd}}) is not None
        if _got != _want:
            print("ОТКАЗ: Bash-признак на %r дал %s, ожидалось %s" % (_cmd, _got, _want))
            bad += 1

    ev = {"tool_name": "Edit", "tool_input": {"file_path": "python_bridge/orders.py"}}
    if target_path(ev) != "python_bridge/orders.py":
        print("ОТКАЗ: путь не извлекается из tool_input")
        bad += 1

    py = os.path.join(ROOT, "python_bridge", "remote", "batch_runner.py")
    busy = _FakePsutil([
        _FakeProc(4242, 1, [sys.executable, py, "--watch"]),
        _FakeProc(4243, 4242, [sys.executable, "-c",
                               "from multiprocessing.spawn import spawn_main; "
                               "spawn_main(parent_pid=4242, pipe_handle=9)"]),
    ])
    seen = live_compute(psutil=busy, exclude_own_tree=False)
    if not seen:
        print("ОТКАЗ: живой batch_runner в таблице процессов НЕ найден - "
              "именно тот случай, ради которого хук написан")
        bad += 1
    else:
        pids = sorted(p.pid for p in seen)
        print(f"на синтетической таблице опознано процессов: {len(seen)} {pids}")
        if 4242 not in pids:
            print("ОТКАЗ: сам batch_runner не опознан")
            bad += 1
        print(_message("python_bridge/orders.py", seen).splitlines()[0])

    # ОДИНОЧКА (T-105, 18.08): сверка с MT5 и экзамен детерминизма считают в
    # своём же процессе, детей у них нет. Правка движка под ними не уронит
    # прогон - модули уже загружены, - но его число будет описывать код,
    # которого больше нет.
    solo_py = os.path.join(ROOT, "scripts", "verify_catalog_run.py")
    solo = _FakePsutil([_FakeProc(9100, 1, [sys.executable, "-X", "utf8",
                                            solo_py, "--card", "x.json"])])
    if not live_compute(psutil=solo, exclude_own_tree=False):
        print("ОТКАЗ: сверка с MT5 не опознана - правка движка под ней "
              "прошла бы молча, и её число описывало бы исчезнувший код")
        bad += 1

    idle = _FakePsutil([_FakeProc(7, 1, [sys.executable, "scripts/fleet.py",
                                         "monitor"])])
    if live_compute(psutil=idle, exclude_own_tree=False):
        print("ОТКАЗ: монитор флота посчитан счётом - правка была бы "
              "заблокирована на пустой машине")
        bad += 1

    # Отрицательный двойник к одиночке: маркер В АРГУМЕНТЕ работой не делает.
    argtrap = _FakePsutil([_FakeProc(9200, 1, [
        sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "tasks.py"),
        "--title", "verify_catalog_run"])])
    if live_compute(psutil=argtrap, exclude_own_tree=False):
        print("ОТКАЗ: маркер в аргументе посчитан счётом - капкан подстроки")
        bad += 1

    print(f"провалов: {bad}")
    if bad:
        return 1
    print("ЧИСТО: охраняет только python_bridge/**, видит воркер и его "
          "дочерний процесс, молчит на пустой машине.")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    raise SystemExit(guarded(body))
