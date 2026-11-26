# -*- coding: utf-8 -*-
"""One tested answer to the question "is that process one of ours".

WHY THIS FILE EXISTS (T-028). On 2026-08-13 substring identification handed
back this session's OWN diagnostic commands as live processes four times in
one day, and on one of those false pictures a working process was killed.
scripts/fleet_heal.py is the only code in the project allowed to kill
anything, so for it the same class of error means killing the wrong thing.

The rules, and what each one is bought with:

1. argv[0] MUST BE A PYTHON INTERPRETER, matched as a WHOLE basename.
   `ssh host pkill -f remote_worker.py` mentions a worker and is not one.
   The old test was `"python" in argv[0]`, which also accepts a program
   called `python_launcher` or any path containing the word.

2. THE MARKER IS COMPARED TO A WHOLE TOKEN, IN THE RIGHT POSITION.
   Not "appears somewhere in the command line" - a python process is told
   what to run by exactly one thing: `-m MODULE`, or the first positional
   argument (a script), or `-c CODE`. Everything after that belongs to the
   program, not to us. This is what makes `python -c "import
   supervisor_worker"` and `--catalog-dir run_catalog/batch_runner` stop
   being matches: they are not in an executable position.

3. THE HUNTER IS NEVER ITS OWN PREY - not the pid, not the ancestors, and
   not the descendants. Ancestors matter because the shell that launched a
   diagnostic carries its text; descendants matter because a probe we
   spawned ourselves carries it too.

4. POOL CHILDREN ARE RECOGNISED BY KINSHIP, NOT BY NAME. A multiprocessing
   child's command line is spawn_main(parent_pid=NNN) - no script, no
   module, nothing to whitelist. It names its OWNER instead, and that link
   is stronger than ppid on Windows, where a child is not reparented when
   its owner dies and pid numbers are reused.

5. A SAME-NAMED SCRIPT FROM A FOREIGN DIRECTORY IS NOT OURS. `/opt/other/
   batch_runner.py` matched the old allowlist by basename alone. Pass
   `root=` and the script path must live under it.

OUTPUT CONVENTION (part of the task, not decoration): every human-readable
process listing prints the start time WITH A FULL DATE. Hours and minutes
alone, in a project where processes live for days, is a ready-made reading
error - a yesterday process reads as one that started this morning.

The silent-stall verdict (CPU/wall against log freshness) is NOT here: it
already lives in python_bridge/procwatch.py and has its own callers.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import time
from dataclasses import dataclass, field

# python, python3, python3.11, pythonw, pypy3 - and nothing that merely
# contains the word. The .exe suffix is stripped before this is applied.
_PYTHON_RE = re.compile(r"^(?:python|pythonw|pypy)[0-9._]*$", re.IGNORECASE)

# Interpreter flags that consume the NEXT token. Getting this list wrong in
# the "too short" direction is what would make a flag's VALUE look like the
# script being run.
_VALUE_FLAGS = frozenset({"-m", "-c", "-W", "-X", "-Q", "--check-hash-based-pycs"})

# multiprocessing writes this itself; it is the only self-description a
# spawned pool child carries.
_SPAWN_PARENT = re.compile(r"\bparent_pid=(\d+)")
_SPAWN_MARKS = ("spawn_main", "multiprocessing.spawn",
                "multiprocessing.forkserver", "--multiprocessing-fork")


def basename(token: str) -> str:
    """Last path component, splitting on BOTH separators.

    Not a nicety: this project's own root is
    `...\\Софт для тестирования\\Nevod`, so a Windows argv element is
    backslash-separated, and code that splits on "/" alone leaves the whole
    directory chain glued to the filename. fleet_heal's `_name_of` did
    exactly that, which is why a worker started by script path from this
    checkout was invisible to it (verified 2026-08-15).
    """
    return re.split(r"[\\/]", token)[-1] if token else ""


def is_python(argv) -> bool:
    """Does argv actually RUN a python interpreter?"""
    if not argv:
        return False
    name = basename(str(argv[0]))
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return bool(_PYTHON_RE.match(name))


@dataclass(frozen=True)
class Target:
    """What this interpreter was told to run.

    kind is one of:
      script  - a positional .py path            (value = the path as given)
      module  - `-m pkg.mod`                     (value = the dotted name)
      code    - `-c ...` or `-` (stdin)          (value = the code, may be "")
      repl    - no program at all                (value = "")
    Only `script` and `module` can ever carry one of our markers. `code` is
    deliberately opaque: matching a marker inside source text is precisely
    the substring mistake this module exists to end.
    """
    kind: str
    value: str = ""


def target_of(argv) -> Target:
    """The single thing a python command line says to run.

    Everything after that token is the PROGRAM's arguments and is never
    scanned - that is the whole of rule 2.
    """
    i = 1
    argv = [str(a) for a in (argv or [])]
    while i < len(argv):
        tok = argv[i]
        if tok == "-":                       # read the program from stdin
            return Target("code", "")
        if tok == "-m":
            return Target("module", argv[i + 1] if i + 1 < len(argv) else "")
        if tok == "-c":
            return Target("code", argv[i + 1] if i + 1 < len(argv) else "")
        if tok.startswith("-"):
            # `-X utf8` (two tokens) and `-Xutf8` (one) are both legal
            if tok in _VALUE_FLAGS:
                i += 2
            else:
                i += 1
            continue
        return Target("script", tok)
    return Target("repl", "")


def marker_of(argv, markers, root: str | None = None) -> str | None:
    """Which of `markers` this process runs, or None.

    A marker may be written three ways, and each answers a different need:

      "batch_runner"                    bare name - the script's file stem,
                                        or a module's last dotted segment;
      "python_bridge.manager.daemon"    a full dotted module, for when the
                                        last segment alone ("daemon") is far
                                        too generic to be safe;
      "gui/server.py"                   a path suffix, for the same reason on
                                        the script side ("server" is not a
                                        name anyone should be matching).

    `root`, when given, additionally requires a SCRIPT to live under it -
    a foreign `/opt/other/batch_runner.py` is not ours. A module cannot be
    placed this way from argv alone; see `root_ok` in `scan`, which uses
    the process's working directory for that.
    """
    if not is_python(argv):
        return None
    t = target_of(argv)
    if t.kind == "script":
        if root is not None and not under_root(t.value, root):
            return None
        norm = t.value.replace("\\", "/")
        for m in markers:
            if "/" not in m:
                continue
            tail = m.lstrip("/")
            # `== tail` matters: the GUI server is launched as a RELATIVE
            # path, `python -X utf8 gui/server.py`, so the whole target IS
            # the marker and there is no leading separator to require.
            # Demanding one dropped a live daemon from the briefing, caught
            # by running session_start right after the change (2026-08-15).
            if norm == tail or norm.endswith("/" + tail):
                return m
        stem = basename(t.value)
        if stem.lower().endswith(".py"):
            stem = stem[:-3]
        return stem if stem in markers else None
    if t.kind == "module":
        if t.value in markers:
            return t.value
        tail = t.value.rsplit(".", 1)[-1]
        return tail if tail in markers and "." in t.value else None
    return None


def under_root(path: str, root: str) -> bool:
    """Is `path` inside `root`? Case-insensitive where the OS is.

    A relative path cannot be judged from argv alone (it depends on the
    process's cwd, which argv does not carry), so it answers False rather
    than guessing - an unproven "ours" is the dangerous direction for a
    tool that kills.
    """
    if not path or not root:
        return False
    if not os.path.isabs(path):
        return False
    try:
        a = os.path.normcase(os.path.abspath(path))
        b = os.path.normcase(os.path.abspath(root))
    except (OSError, ValueError):
        return False
    return a == b or a.startswith(b.rstrip("\\/") + os.sep) or \
        a.startswith(b.rstrip("\\/") + "/")


def is_pool_child(argv) -> bool:
    """A multiprocessing worker spawned by a Pool/Process.

    Recognised by the structure multiprocessing itself writes, not by any
    name of ours - a pool child carries neither script nor module.
    """
    t = target_of(argv)
    if t.kind != "code":
        # --multiprocessing-fork can also ride a forkserver command line
        return any(m in " ".join(str(a) for a in (argv or [])) for m in _SPAWN_MARKS[-1:])
    return any(m in t.value for m in _SPAWN_MARKS)


def declared_parent(argv) -> int | None:
    """The owner pid the child itself declares.

    Stronger than ppid on Windows, where the child is NOT reparented when
    its owner dies: ppid keeps pointing at a dead number, and numbers are
    reused.
    """
    t = target_of(argv)
    text = t.value if t.kind == "code" else " ".join(str(a) for a in (argv or []))
    m = _SPAWN_PARENT.search(text or "")
    return int(m.group(1)) if m else None


@dataclass
class Proc:
    pid: int
    ppid: int
    argv: tuple = ()
    created: float = 0.0
    marker: str | None = None
    pool_child: bool = False
    declared_parent: int | None = None
    root_ok: bool | None = None      # None = could not be established
    cwd: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def cmdline(self) -> str:
        return " ".join(str(a) for a in self.argv)

    @property
    def started(self) -> _dt.datetime:
        return _dt.datetime.fromtimestamp(self.created)

    @property
    def started_str(self) -> str:
        """FULL DATE, always. See this module's output convention."""
        return self.started.strftime("%Y-%m-%d %H:%M:%S")

    def age_seconds(self, now: float | None = None) -> float:
        return max(0.0, (time.time() if now is None else now) - self.created)

    def owner(self) -> int:
        """Effective owner: what the child declares, else ppid."""
        return self.declared_parent if self.declared_parent is not None else self.ppid


def own_tree(psutil, pid: int | None = None) -> set[int]:
    """This process, everything above it, and everything below it.

    All three, and each for a measured reason. The pid and its ancestors
    because a diagnostic command carries its own filter text (three
    self-inflicted kills in one session). The descendants because a probe
    WE spawned carries it too, and a sweep that treats its own helper as
    prey is the same bug pointing the other way.
    """
    me = os.getpid() if pid is None else pid
    out = {me}
    try:
        p = psutil.Process(me)
        for a in p.parents():
            out.add(a.pid)
        for c in p.children(recursive=True):
            out.add(c.pid)
    except Exception:                                          # noqa: BLE001
        pass
    return out


def scan(markers, root: str | None = None, include_pool_children: bool = True,
         exclude_own_tree: bool = True, psutil=None) -> list[Proc]:
    """Live processes of ours. See `our_processes` for the usual entry."""
    if psutil is None:
        try:
            import psutil as _ps
            psutil = _ps
        except ImportError:                                    # pragma: no cover
            return []
    mine = own_tree(psutil) if exclude_own_tree else set()
    markers = tuple(markers)
    out: list[Proc] = []
    for p in psutil.process_iter(["pid", "ppid", "cmdline", "create_time"]):
        try:
            info = p.info
            pid = info["pid"]
            if pid in mine:
                continue
            argv = tuple(info.get("cmdline") or ())
            if not argv:
                continue
            marker = marker_of(argv, markers, root=root)
            pool = is_pool_child(argv) if include_pool_children else False
            if marker is None and not pool:
                continue
            cwd = None
            root_ok: bool | None = None
            if root is not None:
                t = target_of(argv)
                if t.kind == "script":
                    root_ok = under_root(t.value, root)
                else:
                    try:
                        cwd = p.cwd()
                        root_ok = under_root(cwd, root)
                    except Exception:                          # noqa: BLE001
                        root_ok = None     # unknown, NOT "yes"
            out.append(Proc(
                pid=pid, ppid=info.get("ppid") or 0, argv=argv,
                created=info.get("create_time") or 0.0,
                marker=marker, pool_child=pool,
                declared_parent=declared_parent(argv),
                root_ok=root_ok, cwd=cwd))
        except Exception:                                      # noqa: BLE001
            continue
    out.sort(key=lambda x: x.created)
    return out


def our_processes(markers, root: str | None = None, **kw) -> list[Proc]:
    """The entry point every caller should use.

    markers: bare names, e.g. ("batch_runner", "supervisor_worker").
    root:    the checkout a process must belong to, or None to skip that test.
    """
    return scan(markers, root=root, **kw)


def owner_alive(child: Proc, by_pid: dict) -> bool:
    """Owner exists AND is older than the child.

    The age test is what makes a REUSED pid safe: a fresh process landing
    on the dead owner's number is YOUNGER than the child it would be
    adopting, which no real parent can be.
    """
    par = by_pid.get(child.owner())
    if par is None:
        return False
    par_created = par.created if isinstance(par, Proc) else (par.get("created") or 0.0)
    return par_created <= child.created + 1.0


def main(argv=None) -> int:
    """CLI, so PowerShell can ask the same question python does.

    Exists because scripts/boot_recovery.ps1 decided "is the FARMNODE watchdog
    already up" with `CommandLine -match 'farmnode_watchdog\\.py'` - a
    substring, and one whose FALSE POSITIVE is silent in the worst way: any
    command line merely mentioning the watchdog makes boot_recovery decide
    it is already running and not start it. A guard that skips its own job
    because it found the word is exactly this task's failure class, pointed
    at startup instead of at a kill.

        python -X utf8 -m python_bridge.proc_ident farmnode_watchdog
        python -X utf8 -m python_bridge.proc_ident batch_runner --list

    Prints one pid per line (or a full-date table with --list) and exits 1
    when nothing matched, which is the shape a shell can branch on.

    THE BARE LIST CARRIES MARKER MATCHES ONLY, and that is a fix, not a
    preference (T-093, 17.08.2026). `scan` deliberately also returns POOL
    CHILDREN - anonymous multiprocessing workers that match no marker at all -
    because an unrecognised child looks like an orphan to fleet_heal and gets
    killed. For the table that is right and the row says "дитя пула". For the
    bare pid list it was wrong in the same shape as the substring match this
    module was written to replace: measured on a live machine, ALL THREE of
    `manager.daemon`, `gui/server.py` and `farmnode_watchdog` answered "9964 3468
    10380", where 3468 and 10380 were somebody's pool workers. boot_recovery
    takes the FIRST line and treats a non-empty answer as "already up" - and
    `scan` sorts by CREATION TIME, so a pool child older than the daemon comes
    first. On the boot path that means the queue daemon is not started because
    a resumed campaign's workers were mistaken for it, and nobody is told.
    Pool children are still available under --with-pool for a caller that
    genuinely wants them.
    """
    import argparse
    ap = argparse.ArgumentParser(description="найти наши процессы по маркеру")
    ap.add_argument("markers", nargs="+", help="имена: batch_runner, gui/server.py, ...")
    ap.add_argument("--root", default=None, help="каталог, которому процесс обязан принадлежать")
    ap.add_argument("--list", action="store_true", help="таблица вместо голых pid")
    ap.add_argument("--with-pool", action="store_true",
                    help="в голом списке печатать и детей пула (они не совпали "
                         "ни с одним маркером - нужно редко и осознанно)")
    a = ap.parse_args(argv)

    found = our_processes(tuple(a.markers), root=a.root)
    matched = [p for p in found if p.marker is not None]
    if a.list:
        for line in format_table(found):
            print(line)
    else:
        for p in (found if a.with_pool else matched):
            print(p.pid)
    # КОД ВОЗВРАТА ПО СОВПАВШИМ, а не по найденным: «есть ли живой демон X» и
    # «крутится ли на машине хоть какой-то наш процесс» - разные вопросы, и
    # оболочка ветвится по первому.
    return 0 if matched else 1


def format_table(procs, now: float | None = None) -> list[str]:
    """Human-readable listing. Full date on every line, by convention."""
    now = time.time() if now is None else now
    lines = [f"{'PID':>7}  {'запущен':<19}  {'живёт':>11}  что"]
    for p in procs:
        age = p.age_seconds(now)
        d, rem = divmod(int(age), 86400)
        h, rem = divmod(rem, 3600)
        m = rem // 60
        alive = (f"{d} сут {h} ч" if d else (f"{h} ч {m} мин" if h else f"{m} мин"))
        what = p.marker or ("дитя пула" if p.pool_child else "?")
        if p.pool_child and p.declared_parent:
            what += f" (владелец {p.declared_parent})"
        lines.append(f"{p.pid:>7}  {p.started_str:<19}  {alive:>11}  {what}")
    return lines


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(main())
