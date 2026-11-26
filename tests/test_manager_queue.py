# -*- coding: utf-8 -*-
"""Файловая очередь менеджера (А1, TESTER_CONCEPT §7): жизненный цикл
тикета, порядок выдачи, ETA, устойчивость list() к мусорным файлам."""

import json
import os

import pytest

from python_bridge.manager.queue_store import QueueStore, TransitionError


@pytest.fixture
def q(tmp_path):
    return QueueStore(str(tmp_path))


def test_add_list_ordering_by_priority_then_fifo(q):
    a = q.add("bench", {"x": 1}, priority=0)
    b = q.add("campaign", {"y": 2}, priority=5)
    c = q.add("bench", {"z": 3}, priority=0)
    ids = [t.id for t in q.list(states=("queued",))]
    assert ids == [b.id, a.id, c.id]  # приоритет, затем FIFO


def test_lifecycle_and_forbidden_transitions(q):
    t = q.add("bench", {})
    q.mark_running(t.id, owner_pid=123)
    assert q.get(t.id).owner_pid == 123
    q.mark_done(t.id)
    done = q.get(t.id)
    assert done.state == "done" and done.finished_at and done.owner_pid is None
    with pytest.raises(TransitionError):
        q.mark_running(t.id, owner_pid=1)  # done - терминальное
    with pytest.raises(TransitionError):
        q.cancel(t.id)


def test_pause_resume_running_ticket(q):
    t = q.add("campaign", {}, priority=1)
    q.mark_running(t.id, owner_pid=42)
    q.pause(t.id)   # демон убил процесс - задача резюмируема
    assert q.get(t.id).state == "paused"
    assert q.get(t.id).owner_pid is None
    q.resume(t.id)
    assert q.get(t.id).state == "queued"
    # история хранит весь путь
    events = [e for _, e in q.get(t.id).history]
    assert events == ["queued", "running pid=42", "paused", "resumed"]


def test_failed_can_be_requeued(q):
    t = q.add("bench", {})
    q.mark_running(t.id, 1)
    q.mark_failed(t.id, "OOM")
    assert q.get(t.id).note == "OOM"
    q.requeue_failed(t.id)
    assert q.get(t.id).state == "queued"


def test_next_runnable_respects_machine_and_priority(q):
    local_only = q.add("verify_mt5", {}, priority=9, machines=["local"], preemptible=False)
    farm = q.add("campaign", {}, priority=1, machines=["local", "farmnode"])
    assert q.next_runnable("farmnode").id == farm.id
    assert q.next_runnable("local").id == local_only.id
    q.mark_running(local_only.id, 1)
    assert q.next_runnable("local").id == farm.id
    assert not q.get(local_only.id).preemptible


def test_priority_change_reorders(q):
    a = q.add("bench", {}, priority=0)
    b = q.add("bench", {}, priority=0)
    q.set_priority(b.id, 10)
    assert q.next_runnable("local").id == b.id


def test_eta_median_of_done_same_type(q, monkeypatch):
    import python_bridge.manager.queue_store as qs
    now = [1000.0]
    monkeypatch.setattr(qs.time, "time", lambda: now[0])
    for dur in (10.0, 20.0, 90.0):
        t = q.add("bench", {})
        q.mark_running(t.id, 1)
        now[0] += dur
        q.mark_done(t.id)
    other = q.add("campaign", {})
    q.mark_running(other.id, 1)
    now[0] += 500
    q.mark_done(other.id)
    assert q.eta_sec("bench") == 20.0
    assert q.eta_sec("campaign") == 500.0
    assert q.eta_sec("recompute") is None


def test_list_survives_garbage_files_and_status_counts(q, tmp_path):
    t = q.add("bench", {})
    (tmp_path / "garbage.json").write_text("{broken", encoding="utf-8")
    (tmp_path / "alien.txt").write_text("x", encoding="utf-8")
    assert [x.id for x in q.list()] == [t.id]
    s = q.status()
    assert s["counts"]["queued"] == 1
    assert s["queued"][0]["id"] == t.id
