# -*- coding: utf-8 -*-
"""run_after: the two mistakes every hand-written waiter made.

A long job must leave a log (the T39 exact run died after two days with
nothing recorded) and must not be launched into a machine that cannot
hold it (that is most likely what killed it).
"""

import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    path = os.path.join(ROOT, "scripts", "run_after.py")
    spec = importlib.util.spec_from_file_location("run_after_ut", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ra = _load()


# --- the self-match trap ---------------------------------------------------

def test_waiter_never_matches_itself(monkeypatch):
    """A waiter whose own command line contains the pattern waits forever -
    exactly the bug that stalled wf_repair for an hour."""
    class Fake:
        def __init__(self, pid, cl):
            self.info = {"pid": pid, "name": "python.exe", "cmdline": cl}

    me = os.getpid()
    fakes = [
        Fake(me, ["python", "scripts/run_after.py", "--wait-pattern",
                  "block_bootstrap"]),                       # myself
        Fake(4242, ["python", "scripts/run_after.py", "--wait-pattern",
                    "block_bootstrap"]),                     # another waiter
        Fake(777, ["python", "scripts/block_bootstrap.py", "--paths", "30"]),
    ]
    import psutil
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: fakes)
    assert ra.matching_pids("block_bootstrap") == [777]


def test_unknown_process_list_fails_closed(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "psutil":
            raise ImportError("no psutil")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    # -1 sentinel: "I cannot tell" must never be read as "nothing running"
    assert ra.matching_pids("anything") == [-1]


# --- the log ---------------------------------------------------------------

def test_every_step_is_logged(tmp_path):
    log = str(tmp_path / "j.log")
    ra.log_line(log, "жду")
    ra.log_line(log, "запуск")
    body = open(log, encoding="utf-8").read()
    assert "жду" in body and "запуск" in body
    assert body.count("[run_after") == 2


def test_logging_failure_never_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "makedirs",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    ra.log_line(str(tmp_path / "nodir" / "x.log"), "всё равно продолжаем")


# --- the command actually runs and its output lands in the log -------------

def test_command_output_goes_into_the_same_log(tmp_path, monkeypatch):
    log = str(tmp_path / "run.log")
    monkeypatch.setattr(sys, "argv", [
        "run_after.py", "--log", log, "--min-free-gb", "0", "--",
        sys.executable, "-c", "print('РАБОТА ПОШЛА')"])
    rc = ra.main()
    body = open(log, encoding="utf-8").read()
    assert rc == 0
    assert "РАБОТА ПОШЛА" in body, "вывод команды обязан попасть в лог"
    assert "команда завершилась с кодом 0" in body


def test_nonzero_exit_is_reported(tmp_path, monkeypatch):
    log = str(tmp_path / "run.log")
    monkeypatch.setattr(sys, "argv", [
        "run_after.py", "--log", log, "--", sys.executable, "-c",
        "import sys; sys.exit(7)"])
    assert ra.main() == 7
    assert "кодом 7" in open(log, encoding="utf-8").read()


def test_empty_command_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv",
                        ["run_after.py", "--log", str(tmp_path / "x.log")])
    assert ra.main() == 2


# --- the memory gate -------------------------------------------------------

def test_short_memory_delays_the_launch(tmp_path, monkeypatch):
    log = str(tmp_path / "run.log")
    frees = iter([5.0, 5.0, 50.0])
    monkeypatch.setattr(ra, "free_gb", lambda: next(frees))
    monkeypatch.setattr(ra.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", [
        "run_after.py", "--log", log, "--min-free-gb", "20", "--poll-sec", "0",
        "--", sys.executable, "-c", "print('ok')"])
    assert ra.main() == 0
    body = open(log, encoding="utf-8").read()
    assert "жду" in body and "запускаю" in body


def test_gate_gives_up_instead_of_waiting_forever(tmp_path, monkeypatch):
    log = str(tmp_path / "run.log")
    monkeypatch.setattr(ra, "free_gb", lambda: 1.0)
    monkeypatch.setattr(ra.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", [
        "run_after.py", "--log", log, "--min-free-gb", "20",
        "--max-wait-hours", "0", "--poll-sec", "0", "--",
        sys.executable, "-c", "print('НЕ ДОЛЖНО ЗАПУСТИТЬСЯ')"])
    assert ra.main() == 5
    assert "НЕ ДОЛЖНО ЗАПУСТИТЬСЯ" not in open(log, encoding="utf-8").read()


def test_unmeasurable_memory_does_not_block_forever(tmp_path, monkeypatch):
    log = str(tmp_path / "run.log")
    monkeypatch.setattr(ra, "free_gb", lambda: float("nan"))
    monkeypatch.setattr(sys, "argv", [
        "run_after.py", "--log", log, "--min-free-gb", "20", "--",
        sys.executable, "-c", "print('ok')"])
    assert ra.main() == 0
    assert "без ворот памяти" in open(log, encoding="utf-8").read()
