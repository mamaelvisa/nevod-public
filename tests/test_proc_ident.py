# -*- coding: utf-8 -*-
"""Process identification, tested on hand-written process tables.

Every trap below is a real one. Four of them are named in T-028's spec
because substring identification produced them for real on 2026-08-13; the
fifth (a Windows path with spaces) was found on 2026-08-15 by running
fleet_heal's own matchers against this checkout's path and watching them
return None for a worker started by script path.

The tables are hand-written on purpose: a test that samples the live
machine only proves what happens to be running at the time, and the cases
that matter are the ones that are NOT running.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.proc_ident import (  # noqa: E402
    Proc, basename, declared_parent, format_table, is_pool_child, is_python,
    marker_of, owner_alive, scan, target_of, under_root)

KILLABLE = ("remote_worker", "supervisor_worker", "batch_runner")
OWNERS = ("batch_runner", "study", "dispatch", "walk_forward",
          "optimize_supervisor_config_fast")

# This checkout. The spaces and the Cyrillic are the point.
WIN_ROOT = r"<REPO>"
NIX_ROOT = "/home/worker/setka"


# --------------------------------------------------------------- basics --

def test_the_interpreter_is_matched_as_a_whole_name():
    assert is_python([r"C:\Python313\python.exe", "-m", "x"])
    assert is_python(["/usr/bin/python3.11", "s.py"])
    assert is_python([r"C:\Python310\pythonw.exe", "s.py"])
    assert is_python(["/home/worker/setka/venv/bin/python", "s.py"])
    # the old test was `"python" in argv[0]`
    assert not is_python(["/usr/local/bin/python_launcher", "s.py"])
    assert not is_python([r"C:\python_tools\runner.exe", "s.py"])
    assert not is_python(["bash", "-c", "python x.py"])
    assert not is_python([])


def test_basename_splits_on_both_separators():
    assert basename(WIN_ROOT + r"\scripts\wf_stop.py") == "wf_stop.py"
    assert basename("/home/worker/setka/python_bridge/remote/batch_runner.py") == "batch_runner.py"
    assert basename("plain.py") == "plain.py"


def test_target_is_the_one_thing_python_was_told_to_run():
    def t(argv):
        r = target_of(argv)
        return (r.kind, r.value)

    assert t(["python", "-m", "python_bridge.remote.batch_runner", "a", "b"]) \
        == ("module", "python_bridge.remote.batch_runner")
    assert t(["python", "-X", "utf8", "s.py", "--flag", "v"]) == ("script", "s.py")
    assert t(["python", "-Xutf8", "s.py"]) == ("script", "s.py")
    assert t(["python", "-c", "print(1)"]) == ("code", "print(1)")
    assert t(["python", "-"]) == ("code", "")
    assert t(["python"]) == ("repl", "")
    # -X consumes its value; the value must never be taken for the script
    assert t(["python", "-X", "utf8"]) == ("repl", "")


# ------------------------------------------------------- the five traps --

def test_trap_bash_c_carrying_the_script_name_in_its_text():
    """`bash -c "... supervisor_worker.py ..."` is not a worker."""
    argv = ["bash", "-c", "echo starting supervisor_worker.py"]
    assert marker_of(argv, KILLABLE) is None


def test_trap_python_c_with_the_module_name_in_the_source():
    """argv[0] IS python here, so rule 1 does not save us - rule 2 does.
    Code is opaque: a marker inside source text is not an executable
    position."""
    argv = ["python", "-c", "import python_bridge.loadtest.supervisor_worker as w; w.main()"]
    assert marker_of(argv, KILLABLE) is None
    argv = ["python", "-c", "print('batch_runner')"]
    assert marker_of(argv, KILLABLE) is None


def test_trap_a_same_named_script_from_a_foreign_directory():
    """The old allowlist matched by basename alone and would have killed
    a stranger's batch_runner.py on the shared farm box."""
    ours = ["/home/worker/setka/venv/bin/python", "/home/worker/setka/python_bridge/remote/batch_runner.py"]
    theirs = ["/usr/bin/python3", "/opt/other/batch_runner.py"]
    assert marker_of(ours, KILLABLE) == "batch_runner"
    assert marker_of(theirs, KILLABLE) == "batch_runner"      # by name alone, yes
    assert marker_of(ours, KILLABLE, root=NIX_ROOT) == "batch_runner"
    assert marker_of(theirs, KILLABLE, root=NIX_ROOT) is None  # by root, no


def test_trap_a_spawn_main_child_carries_no_marker_and_is_found_by_kinship():
    argv = ["python", "-X", "utf8", "-c",
            "from multiprocessing.spawn import spawn_main; "
            "spawn_main(parent_pid=14060, pipe_handle=556)",
            "--multiprocessing-fork"]
    assert marker_of(argv, KILLABLE) is None      # no name to whitelist, ever
    assert is_pool_child(argv)
    assert declared_parent(argv) == 14060


def test_trap_a_windows_path_with_spaces_is_still_our_script():
    """fleet_heal._name_of returned None for exactly this shape, because it
    split the command line on whitespace and on "/" only. A worker started
    by script path from this checkout was invisible to the reaper."""
    argv = [r"C:\Python313\python.exe", "-X", "utf8",
            WIN_ROOT + r"\python_bridge\loadtest\supervisor_worker.py", "cfg.json"]
    assert marker_of(argv, KILLABLE) == "supervisor_worker"
    assert marker_of(argv, KILLABLE, root=WIN_ROOT) == "supervisor_worker"
    owner = [r"C:\Python313\python.exe", WIN_ROOT + r"\scripts\walk_forward.py"]
    assert marker_of(owner, OWNERS, root=WIN_ROOT) == "walk_forward"


def test_trap_the_hunter_looking_for_its_own_command():
    """`ssh host pkill -f remote_worker.py` and `stop_run.py --match
    batch_runner` both carry the name they hunt."""
    assert marker_of(["ssh", "host", "pkill", "-f", "remote_worker.py"], KILLABLE) is None
    hunter = ["python", "scripts/wf_stop.py", "--match", "batch_runner"]
    assert marker_of(hunter, KILLABLE) is None    # the marker is an ARGUMENT


def test_a_marker_appearing_as_a_program_argument_is_not_a_match():
    argv = ["python", "-m", "python_bridge.manager", "add",
            "--catalog-dir", "run_catalog/batch_runner"]
    assert marker_of(argv, KILLABLE) is None


# ------------------------------------------------------------ positives --

def test_the_shapes_this_project_actually_launches():
    cases = [
        (["python", "-X", "utf8", "-m", "python_bridge.loadtest.supervisor_worker",
          "cfg.json", "EURUSD"], KILLABLE, "supervisor_worker"),
        (["/home/worker/setka/venv/bin/python", "-m", "python_bridge.remote.batch_runner",
          "in", "out"], KILLABLE, "batch_runner"),
        (["python", "-X", "utf8", "-m", "python_bridge.optimize_supervisor_config_fast",
          "EURUSD", "2025-01-01", "2025-06-01"], OWNERS,
         "optimize_supervisor_config_fast"),
        (["/usr/bin/python3", "/home/worker/setka/python_bridge/remote/remote_worker.py"],
         KILLABLE, "remote_worker"),
    ]
    for argv, markers, expect in cases:
        assert marker_of(argv, markers) == expect, argv


def test_a_bare_module_name_without_a_package_still_matches():
    assert marker_of(["python", "-m", "batch_runner"], KILLABLE) == "batch_runner"


def test_a_marker_can_be_a_path_suffix_when_the_stem_is_too_generic():
    """"server" is not a name anyone should be matching on; "gui/server.py"
    is. Same on the module side: "daemon" versus the full dotted path."""
    watched = ("gui/server.py", "python_bridge.manager.daemon")
    assert marker_of(["python", WIN_ROOT + r"\gui\server.py"], watched) == "gui/server.py"
    assert marker_of(["python", "/home/worker/setka/gui/server.py"], watched) == "gui/server.py"
    assert marker_of(["python", "/opt/app/server.py"], watched) is None
    # THE LIVE SHAPE: the GUI server runs as a RELATIVE path, so the whole
    # target equals the marker with no leading separator. Requiring one
    # dropped a running daemon out of the briefing (2026-08-15).
    assert marker_of(["python", "-X", "utf8", "gui/server.py"], watched) == "gui/server.py"
    assert marker_of(["python", r"gui\server.py"], watched) == "gui/server.py"
    assert marker_of(["python", "notgui/server.py"], watched) is None
    assert marker_of(["python", "-m", "python_bridge.manager.daemon"], watched) \
        == "python_bridge.manager.daemon"
    assert marker_of(["python", "-m", "other.daemon"], watched) is None


def test_a_wrapper_naming_its_child_matches_only_the_wrapper():
    """procwatch had to ORDER its table so wrappers came first, because
    `run_after.py --log t39_exact_joint.log` carries its child's name.
    With the executable-position rule that ordering stops mattering: the
    child's name is an ARGUMENT and can never be the target."""
    argv = ["python", "-X", "utf8", "scripts/run_after.py",
            "--log", "logs/t39_exact_joint.log", "--", "python", "x.py"]
    watched = ("t39_exact_joint", "run_after")
    assert marker_of(argv, watched) == "run_after"


def test_under_root_refuses_to_guess_from_a_relative_path():
    """A relative path depends on the process's cwd, which argv does not
    carry. For a tool that kills, an unproven "ours" must answer no."""
    assert under_root(WIN_ROOT + r"\scripts\x.py", WIN_ROOT)
    assert not under_root(r"scripts\x.py", WIN_ROOT)
    assert not under_root("/home/worker/other/x.py", NIX_ROOT)
    assert under_root("/home/worker/setka/x.py", NIX_ROOT)
    # a sibling directory whose name merely starts with the root's
    assert not under_root("/home/worker/setka_old/x.py", NIX_ROOT)


# ------------------------------------------------------------- kinship --

def test_a_reused_pid_cannot_adopt_an_older_child():
    """The owner link's age test. A fresh process landing on the dead
    owner's number is YOUNGER than the child it would be adopting."""
    child = Proc(pid=200, ppid=100, created=1000.0, declared_parent=100)
    real_owner = {100: Proc(pid=100, ppid=1, created=900.0)}
    impostor = {100: Proc(pid=100, ppid=1, created=1500.0)}
    assert owner_alive(child, real_owner)
    assert not owner_alive(child, impostor)
    assert not owner_alive(child, {})


def test_the_declared_owner_beats_ppid():
    """On Windows a child is not reparented when its owner dies: ppid keeps
    pointing at a dead number."""
    child = Proc(pid=200, ppid=4, created=1000.0, declared_parent=100)
    assert child.owner() == 100
    assert Proc(pid=201, ppid=7, created=1.0).owner() == 7


# ----------------------------------------------------------- own tree ---

class _FakePs:
    """Just enough psutil for scan(): a hand-written process table."""

    class _P:
        def __init__(self, row):
            self.info = row
            self.pid = row["pid"]

        def cwd(self):
            return self.info.get("cwd") or "/"

    def __init__(self, rows, me, ancestors=(), children=()):
        self.rows = rows
        self._me, self._anc, self._kids = me, ancestors, children

    def process_iter(self, _fields):
        return [self._P(r) for r in self.rows]

    def Process(self, pid):                                  # noqa: N802
        ps = self

        class _Self:
            def parents(self_inner):
                return [ps._P({"pid": p}) for p in ps._anc]

            def children(self_inner, recursive=False):
                return [ps._P({"pid": p}) for p in ps._kids]
        return _Self()


def _row(pid, argv, ppid=1, created=1000.0, cwd=None):
    return {"pid": pid, "ppid": ppid, "cmdline": argv,
            "create_time": created, "cwd": cwd}


def test_scan_excludes_the_hunter_its_ancestors_and_its_children(monkeypatch):
    """All three. The descendant case is the one the older tools missed: a
    probe WE spawned carries the marker too."""
    me = os.getpid()
    rows = [
        _row(me, ["python", "-m", "python_bridge.remote.batch_runner"]),
        _row(555, ["python", "-m", "python_bridge.remote.batch_runner"]),   # ancestor
        _row(777, ["python", "-m", "python_bridge.remote.batch_runner"]),   # our child
        _row(999, ["python", "-m", "python_bridge.remote.batch_runner"]),   # a real one
    ]
    fake = _FakePs(rows, me, ancestors=(555,), children=(777,))
    found = scan(KILLABLE, psutil=fake)
    assert [p.pid for p in found] == [999]


def test_scan_marks_root_unknown_rather_than_true_when_cwd_is_unreadable():
    """The dangerous direction for a tool that kills is a confident yes."""
    class _Blind(_FakePs):
        class _P(_FakePs._P):
            def cwd(self):
                raise PermissionError("nope")

    rows = [_row(999, ["python", "-m", "python_bridge.remote.batch_runner"])]
    found = scan(KILLABLE, root=NIX_ROOT, psutil=_Blind(rows, os.getpid()))
    assert len(found) == 1
    assert found[0].root_ok is None       # not False, and above all not True


def test_scan_places_a_module_process_by_its_working_directory():
    rows = [_row(999, ["python", "-m", "python_bridge.remote.batch_runner"],
                 cwd=NIX_ROOT),
            _row(998, ["python", "-m", "python_bridge.remote.batch_runner"],
                 cwd="/opt/somebody_else")]
    found = {p.pid: p for p in scan(KILLABLE, root=NIX_ROOT,
                                    psutil=_FakePs(rows, os.getpid()))}
    assert found[999].root_ok is True
    assert found[998].root_ok is False


def test_scan_finds_pool_children_that_carry_no_marker():
    rows = [_row(999, ["python", "-c",
                       "from multiprocessing.spawn import spawn_main; "
                       "spawn_main(parent_pid=14060, pipe_handle=556)"])]
    (p,) = scan(KILLABLE, psutil=_FakePs(rows, os.getpid()))
    assert p.marker is None and p.pool_child and p.declared_parent == 14060


# -------------------------------------------------- output convention ---

def test_every_listed_process_prints_a_full_date():
    """Hours and minutes alone age a yesterday process by a day - the
    reading error that is already in FINDINGS."""
    yesterday = time.time() - 26 * 3600
    p = Proc(pid=11924, ppid=1, argv=("python", "-m", "x"), created=yesterday,
             marker="batch_runner")
    assert len(p.started_str) == 19 and p.started_str[4] == "-"
    body = format_table([p])[1]
    assert p.started.strftime("%Y-%m-%d") in body
    assert "1 сут" in body
