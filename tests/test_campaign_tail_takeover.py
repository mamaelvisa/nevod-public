# -*- coding: utf-8 -*-
"""The tail of a campaign must not be a queue of one.

Measured incident (2026-08-12, gold fold8 of T42_XAUUSD_1M): the campaign
was admitted with remote_max_workers=1 on 11.08 at 16:50, when the farm was
still short of memory. That number was then frozen for the whole run. Its
feeder buys a buffer of trials ahead of the farm, so by 07:27 the next day
all 35 trials had been ASKED - the local pool's job source went dry, the
scheduler latched "exhausted", and the local machine (16 logical cores, 53
GB free) did nothing at all for the campaign for the next eleven hours while
ONE farm worker chewed through the buffer at ~2 hours per trial. Nine other
walk-forward drivers were queued behind that ticket.

Two rules close it, and both are tested here:
  * a dry source is not a finished campaign (tests/test_scheduler.py);
  * work the farm cannot be running belongs to whoever is free (below).
"""
from python_bridge.optimize_supervisor_config_fast import stealable_from_farm


def test_nothing_to_steal_when_the_farm_can_run_all_of_it():
    assert stealable_from_farm(["a", "b", "c"], 3) is None
    assert stealable_from_farm(["a"], 1) is None
    assert stealable_from_farm([], 4) is None


def test_takes_the_last_queued_trial_the_farm_would_reach_last():
    assert stealable_from_farm(["a", "b", "c", "d", "e"], 1) == "e"


def test_leaves_the_farm_exactly_its_own_concurrency():
    """Repeated stealing must stop at remote_max_workers, never strip the
    farm bare - an idle farm is the mirror of the bug being fixed."""
    queued = ["t1", "t2", "t3", "t4", "t5"]
    stolen = []
    while (rid := stealable_from_farm(queued, 2)) is not None:
        stolen.append(rid)
        queued.remove(rid)
    assert stolen == ["t5", "t4", "t3"]
    assert queued == ["t1", "t2"]


def test_the_fold8_case_would_have_been_taken_over():
    """The real numbers: 1 remote worker, 5 trials buffered on the farm.
    Four of the five were provably idle and stayable; only one was work."""
    queued = [f"trial{i}" for i in range(5)]
    stolen = []
    while (rid := stealable_from_farm(queued, 1)) is not None:
        stolen.append(rid)
        queued.remove(rid)
    assert len(stolen) == 4
    assert len(queued) == 1


def test_a_nonsense_worker_count_never_strips_the_queue_silently():
    assert stealable_from_farm(["a", "b"], -3) == "b"
    assert stealable_from_farm(["a", "b"], 0) == "b"
