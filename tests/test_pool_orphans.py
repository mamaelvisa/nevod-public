"""Regression: the healer must SEE a multiprocessing pool child.

WHAT BROKE (13.08.2026). fleet_heal decided what a worker is by looking for
a script (`.../supervisor_worker.py`) or a module (`python_bridge.X`) token
on the command line. A pool child on Windows carries neither - only

    python -X utf8 -c "from multiprocessing.spawn import spawn_main;
    spawn_main(parent_pid=14060, pipe_handle=556)" --multiprocessing-fork

so every pool worker in the lab was invisible to the reaper. The healer
printed "без живого владельца: 0" while four orphans sat on the machine,
one of them holding a full core for seven hours, and a PowerShell chain
was wedged behind them the whole time. The sensor did not fail loudly - it
reported the all-clear, which is the expensive way for a sensor to fail.

The first test below is the one that would have caught it, and it needs no
processes at all: it feeds the detector the LITERAL command line that fooled
it. The second proves the whole loop on real processes - a real pool, a
parent killed the wrong way, orphans found and stopped.
"""
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts import fleet_heal, proc_tree                     # noqa: E402

# The exact shape multiprocessing writes on Windows. Kept verbatim on
# purpose: the point of the test is that no name-based rule can match it.
POOL_CMD = ('C:\\Python310\\python.exe -X utf8 -c '
            'from multiprocessing.spawn import spawn_main; '
            'spawn_main(parent_pid=14060, pipe_handle=556) '
            '--multiprocessing-fork')
DRIVER_CMD = ('C:\\Python310\\python.exe -X utf8 -u scripts/config_ab.py '
              'run_catalog/T42_XAUUSD_1M/fold7_IS 73730c78 XAUUSD --workers 2')


def _proc(pid, cmd, created, ppid=1):
    """A row shaped like fleet_heal.local_processes() returns."""
    return {"pid": pid, "ppid": ppid, "cmd": cmd, "created": created,
            "age": 9999.0,
            "pool_child": proc_tree.is_pool_child(cmd),
            "declared_parent": proc_tree.declared_parent(cmd)}


def test_pool_child_is_recognised_at_all():
    assert proc_tree.is_pool_child(POOL_CMD)
    assert proc_tree.declared_parent(POOL_CMD) == 14060
    # a driver is not a pool child, and declares nobody
    assert not proc_tree.is_pool_child(DRIVER_CMD)
    assert proc_tree.declared_parent(DRIVER_CMD) is None
    # AND THIS IS THE ROOT CAUSE, pinned so it cannot be re-introduced: the
    # name-based whitelist returns None here, so any detector routed only
    # through it is blind to the entire class no matter what else it checks.
    assert fleet_heal._name_of(POOL_CMD) is None


def test_healer_sees_orphaned_pool_child():
    """THE REGRESSION. Owner absent from the process list -> orphan."""
    procs = [_proc(19888, POOL_CMD, created=1000.0)]
    found = fleet_heal.find_local_orphans(procs)
    assert [p["pid"] for p in found] == [19888]


def test_healer_leaves_a_live_pool_alone():
    """Owner present and older -> not an orphan. No false positives, or the
    reaper starts eating running campaigns."""
    procs = [_proc(14060, DRIVER_CMD, created=1000.0),
             _proc(19888, POOL_CMD, created=1500.0, ppid=14060)]
    assert fleet_heal.find_local_orphans(procs) == []


def test_recycled_owner_pid_does_not_rescue_an_orphan():
    """A fresh process landing on the dead owner's number is YOUNGER than
    the child it would be adopting. On Windows ppid keeps pointing at a dead
    number and numbers are reused, so age is the only thing separating a
    real parent from a coincidence."""
    procs = [_proc(14060, DRIVER_CMD, created=5000.0),      # started LATER
             _proc(19888, POOL_CMD, created=1000.0)]
    assert [p["pid"] for p in fleet_heal.find_local_orphans(procs)] == [19888]


def test_grace_window_is_a_filter_not_a_verdict():
    """A young orphan is still an orphan.

    The grace window exists so a PERIODIC reaper does not race a pool that
    is still starting. It must never be read as "nothing is there": the
    first live trial of the sweep printed "сирот пулов нет" while two
    children of a just-killed driver were standing right in front of it,
    ninety seconds too young to report. A sweep run right after a step
    therefore passes a small min_age - the owner is gone, so age proves
    nothing.
    """
    procs = [_proc(19888, POOL_CMD, created=1000.0)]
    procs[0]["age"] = 8.0
    assert proc_tree.find_orphans(procs, min_age=120.0) == []
    assert [p["pid"] for p in proc_tree.find_orphans(procs, min_age=5.0)] == [19888]


def test_kill_refuses_the_untouchables():
    """The forbidden list is checked on the raw command line, before any
    name logic - a pool child of the LIVE BOT must never be reapable."""
    assert proc_tree.forbidden("C:\\MT5Live\\terminal64.exe /portable")
    lines = proc_tree.kill_verified(
        [{"pid": 1, "cmd": "python terminal64 something"}], apply=True,
        log=lambda *_: None)
    assert lines[0] == 0                                    # nothing killed


# --- the whole loop, on real processes --------------------------------------

DRIVER_SRC = """
import multiprocessing as mp, sys, time

def work(_):
    time.sleep(600)
    return 0

if __name__ == "__main__":
    mp.freeze_support()
    with mp.Pool(2) as pool:
        pool.map(work, [1, 2])
"""


def _kill(pids):
    import psutil
    for pid in pids:
        try:
            psutil.Process(pid).kill()
        except Exception:                                     # noqa: BLE001
            pass


def test_stop_tree_leaves_nothing_behind(tmp_path):
    """Kill the driver the WRONG way -> orphans appear and are found.
    Then stop a second driver the RIGHT way -> nothing is left."""
    psutil = pytest.importorskip("psutil")
    src = tmp_path / "driver.py"
    src.write_text(DRIVER_SRC, encoding="utf-8")

    def start():
        p = subprocess.Popen([sys.executable, "-X", "utf8", str(src)])
        for _ in range(100):                                  # wait for the pool
            time.sleep(0.2)
            kids = [q for q in proc_tree.snapshot()
                    if q["declared_parent"] == p.pid]
            if len(kids) >= 2:
                return p, [k["pid"] for k in kids]
        _kill([p.pid])
        pytest.skip("пул не поднялся - машина слишком занята")

    # --- the wrong way ------------------------------------------------------
    drv, kids = start()
    try:
        psutil.Process(drv.pid).kill()
        time.sleep(1.5)
        assert all(psutil.pid_exists(k) for k in kids), "дети умерли сами - тест не о том"
        orph = {p["pid"] for p in proc_tree.find_orphans(min_age=0.0)}
        assert set(kids) <= orph, "сироты не найдены - датчик снова слеп"
        proc_tree.kill_verified(
            [p for p in proc_tree.find_orphans(min_age=0.0) if p["pid"] in kids],
            apply=True, log=lambda *_: None)
        time.sleep(1.0)
        assert not any(psutil.pid_exists(k) for k in kids)
    finally:
        _kill(kids + [drv.pid])

    # --- the right way ------------------------------------------------------
    drv, kids = start()
    try:
        proc_tree.stop_tree(drv.pid, apply=True, log=lambda *_: None,
                            settle_sec=0.7)
        time.sleep(0.5)
        left = [k for k in kids if psutil.pid_exists(k)]
        assert not left, f"stop_tree оставил живых: {left}"
        assert not psutil.pid_exists(drv.pid)
    finally:
        _kill(kids + [drv.pid])
