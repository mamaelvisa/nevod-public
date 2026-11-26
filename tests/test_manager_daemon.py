# -*- coding: utf-8 -*-
"""Демон менеджера (А1 v1): запуск cmd-тикета, done/failed по коду выхода,
вытеснение по приоритету (kill+paused, резюмируемо), неприкосновенность
preemptible=False, подбор осиротевших running после блэкаута."""

import sys
import time

import psutil
import pytest

from python_bridge.manager.daemon import Daemon, build_argv
from python_bridge.manager.queue_store import QueueStore


@pytest.fixture
def q(tmp_path):
    return QueueStore(str(tmp_path))


def _sleep_ticket(q, sec, prio=0, preemptible=True):
    return q.add("cmd", {"argv": [sys.executable, "-c", f"import time; time.sleep({sec})"]},
                 priority=prio, preemptible=preemptible)


def _only_proc(d):
    """The one running process under slots=1 (the daemon keeps a registry
    since v1.5; these tests are all single-slot by construction)."""
    procs = list(d._procs.values())
    assert len(procs) <= 1, f"single-slot test saw {len(procs)} processes"
    return procs[0] if procs else None


def _wait(cond, timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.2)
    return False


def test_cmd_ticket_runs_to_done(q):
    t = q.add("cmd", {"argv": [sys.executable, "-c", "print('hi')"]})
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()  # старт
    assert q.get(t.id).state == "running"
    assert _wait(lambda: _only_proc(d).poll() is not None)
    d.step()  # reap
    assert q.get(t.id).state == "done"


def test_nonzero_exit_marks_failed_with_code(q):
    t = q.add("cmd", {"argv": [sys.executable, "-c", "import sys; sys.exit(3)"]})
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()
    assert _wait(lambda: _only_proc(d).poll() is not None)
    d.step()
    got = q.get(t.id)
    assert got.state == "failed" and "exit code 3" in got.note


def test_priority_preemption_pauses_running(q):
    low = _sleep_ticket(q, 60, prio=0)
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()
    assert q.get(low.id).state == "running"
    high = _sleep_ticket(q, 60, prio=5)
    d.step()  # preempt: kill low, start high
    assert q.get(low.id).state == "paused"
    assert q.get(high.id).state == "running"
    # низкий резюмируем и ЖДЁТ (высокий бежит)
    q.resume(low.id)
    d.step()
    assert q.get(low.id).state == "queued"
    # прибрать процесс
    from python_bridge.manager.daemon import kill_tree
    kill_tree(_only_proc(d).pid)


def test_not_preemptible_survives_higher_priority(q):
    mt5 = _sleep_ticket(q, 60, prio=0, preemptible=False)
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()
    _sleep_ticket(q, 60, prio=99)
    d.step()
    assert q.get(mt5.id).state == "running"  # не тронут
    from python_bridge.manager.daemon import kill_tree
    kill_tree(_only_proc(d).pid)


def test_build_argv_rejects_unknown_type_and_bad_cmd(q):
    bad = q.add("nonsense", {"n": 1})
    with pytest.raises(ValueError, match="неизвестный тип"):
        build_argv(bad)
    incomplete = q.add("campaign", {"n": 1})  # типизирован, но без ключей
    with pytest.raises(KeyError):
        build_argv(incomplete)
    empty = q.add("cmd", {})
    with pytest.raises(ValueError, match="argv"):
        build_argv(empty)


def test_reap_after_manual_pause_does_not_wedge_daemon(q):
    """STATE.md KNOWN ISSUE (2026-07-14): `manager pause <id>` on a ticket
    that's still RUNNING under a live daemon only rewrites the ticket's
    JSON (queue_store.pause doesn't touch the process - only the daemon's
    OWN _maybe_preempt() kills the process tree before pausing) - when
    that now-orphaned process later exits on its own, the old _reap()
    tried mark_done()/mark_failed() against a ticket already in "paused"
    (illegal: _ALLOWED["paused"] is {queued, cancelled}, not done/failed),
    queue_store raised TransitionError BEFORE the registry entry
    were reset, and every future step() repeated the exact same failing
    transition forever (_maybe_start() never ran again - the daemon looked
    alive but silently stopped dispatching). Regression: pause the ticket
    while its process is still alive, let the process exit on its own,
    then confirm step() neither raises NOR leaves the daemon stuck - and
    that a second, unrelated queued ticket gets picked up right after."""
    t = _sleep_ticket(q, 2)
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()  # start
    assert q.get(t.id).state == "running"

    q.pause(t.id)  # external CLI touch - process itself NOT killed
    assert q.get(t.id).state == "paused"

    assert _wait(lambda: _only_proc(d).poll() is not None)  # process exits on its own (sleep 2 elapses)
    d.step()  # reap - must not raise, must not leave a dangling entry
    assert not d._procs
    assert q.get(t.id).state == "paused"  # untouched by the late reap

    # daemon must still be able to dispatch new work afterward
    nxt = q.add("cmd", {"argv": [sys.executable, "-c", "print('ok')"]})
    d.step()
    assert q.get(nxt.id).state == "running"


def test_manual_pause_of_live_ticket_kills_real_subprocess(q):
    """The still-open half of the 2026-07-14 issue: `manager pause <id>`
    runs in a SEPARATE process from the daemon (no handle on its
    subprocess) and can only rewrite the ticket's JSON. If that ticket is
    the daemon's CURRENTLY RUNNING one, the real OS process must still get
    killed - on the daemon's own next step(), via _maybe_kill_disowned()
    (same kill_tree() the preemption path already uses)."""
    t = _sleep_ticket(q, 30)  # long enough to still be alive when we check
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()  # start
    assert q.get(t.id).state == "running"
    pid = _only_proc(d).pid
    assert psutil.pid_exists(pid)

    q.pause(t.id)  # external CLI touch - only JSON changes so far
    assert q.get(t.id).state == "paused"
    assert psutil.pid_exists(pid)  # process itself untouched by pause() alone

    d.step()  # daemon's own poll loop must notice and kill it for real
    assert not d._procs
    assert _wait(lambda: not psutil.pid_exists(pid))
    assert q.get(t.id).state == "paused"  # kill doesn't further alter the JSON


def test_manual_cancel_of_live_ticket_kills_real_subprocess(q):
    """Same scenario as above but with cancel(): running has no direct
    edge to cancelled (only queued|paused -> cancelled), so cancel()
    routes a running ticket through pause() first - which is also what
    signals the daemon to do the real kill."""
    t = _sleep_ticket(q, 30)
    d = Daemon(q.dir, log=lambda *a: None)
    d.step()  # start
    pid = _only_proc(d).pid
    assert psutil.pid_exists(pid)

    q.cancel(t.id)  # external CLI touch
    assert q.get(t.id).state == "cancelled"
    assert psutil.pid_exists(pid)  # not killed yet - only JSON so far

    d.step()  # daemon must notice and kill the real process
    assert not d._procs
    assert _wait(lambda: not psutil.pid_exists(pid))
    assert q.get(t.id).state == "cancelled"


def test_orphaned_running_requeued_on_daemon_boot(q):
    t = q.add("cmd", {"argv": [sys.executable, "-c", "pass"]})
    q.mark_running(t.id, owner_pid=999999999)  # PID заведомо мёртв
    d = Daemon(q.dir, log=lambda *a: None)
    # фрагмент run_forever: осиротевшие running -> queued
    import psutil
    for r in d.q.list(states=("running",)):
        if r.owner_pid is None or not psutil.pid_exists(r.owner_pid):
            d.q.pause(r.id)
            d.q.resume(r.id)
    assert q.get(t.id).state == "queued"
