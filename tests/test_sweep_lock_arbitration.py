# -*- coding: utf-8 -*-
"""The lock of scripts/test_sweep.py arbitrates between the per-commit FAST run and the nightly FULL run.

06.10.2026: the nightly full run (scheduled 04:10) was dropped. A commit at 04:08 had started a fast run, the full run found the lock taken, printed one line into the
void of pythonw, left a mark that only a fast repeat could read and exited 0. logs/test_state.json kept the red full record of 05.10 (seven tests, fixed the same
morning), the health sweep went on shouting about it, and nothing said that the night's run had not happened. The rules pinned here:

* a FULL run WAITS for the lock (bounded, well inside the scheduled task's one-hour limit) and then runs;
* when the wait runs out it fails LOUDLY (exit 3, a log line, a assistant alert) and leaves a mark that the holder obeys by running the full set when it is done;
* a later 'fast' request never erases an earlier 'full' one, and an old-style mark (the HEAD alone) still means 'fast';
* the repeat for a HEAD that moved is always the FAST one - after a half-hour full run a second full one per commit would run into the task's limit.

Nothing here runs pytest or git: the run, the lock and the HEAD are replaced.
"""
import importlib.util
import json
import os
import sys
import time
import types

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

_spec = importlib.util.spec_from_file_location("test_sweep_lock_under_test", os.path.join(ROOT, "scripts", "test_sweep.py"))
sweep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sweep)
_REAL_TAKE = sweep._lock_take                       # the Arena replaces it; the tests of the lock itself and of the holder's refresh put it back


class Arena:
    """One run of `sweep.run` in a temporary tree, with every outside thing replaced and every call written down."""

    def __init__(self, tmp_path, monkeypatch):
        self.calls, self.takes, self.drops, self.alerts, self.sleeps = [], [], [], [], []
        self.holders = []                       # what _lock_held answers call by call; '' once the list is empty
        self.always = None                      # when set, the lock is held by this text for ever
        self.head, self.tested = "aaa111", "aaa111"
        self.on_run = None                      # called with (mode, n) inside the fake pytest run
        self.clock = 0.0
        (tmp_path / "logs").mkdir()
        self.root = tmp_path
        mp = monkeypatch
        mp.setattr(sweep, "ROOT", str(tmp_path))
        mp.setattr(sweep, "LOCK", str(tmp_path / "logs" / "test_sweep.lock"))
        mp.setattr(sweep, "RERUN", str(tmp_path / "logs" / "test_sweep.rerun"))
        mp.setattr(sweep, "STATE", str(tmp_path / "logs" / "test_state.json"))
        mp.setattr(sweep, "_head", lambda: self.head)
        mp.setattr(sweep, "_last_tested_head", lambda: self.tested)
        mp.setattr(sweep, "_lock_held", self._held)
        mp.setattr(sweep, "_lock_take", lambda mode="fast": self.takes.append(mode))
        mp.setattr(sweep, "_lock_drop", lambda: self.drops.append(1))
        mp.setattr(sweep, "_run_locked", self._run_locked)
        mp.setattr(sweep.stan_alert, "notify", lambda origin, text, severity="warn", **kw: self.alerts.append((origin, severity, text)) or "stan")

    def _held(self):
        if self.always is not None:
            return self.always
        return self.holders.pop(0) if self.holders else ""

    def _run_locked(self, mode, quiet=False):
        self.calls.append(mode)
        if self.on_run:
            self.on_run(mode, len(self.calls))
        return 0

    def sleep(self, sec):
        self.clock += sec
        self.sleeps.append(sec)

    def now(self):
        self.clock += 1.0                       # every look at the clock costs a second: a wait that forgot to sleep ends at its deadline instead of hanging the guard set
        return self.clock

    def run(self, mode):
        return sweep.run(mode, sleep=self.sleep, now=self.now)

    def mark(self):
        path = self.root / "logs" / "test_sweep.rerun"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def write_state(self, full_seconds):
        (self.root / "logs" / "test_state.json").write_text(json.dumps({"full": {"seconds": full_seconds}}), encoding="utf-8")


@pytest.fixture()
def arena(tmp_path, monkeypatch):
    return Arena(tmp_path, monkeypatch)


def test_a_full_run_waits_for_a_fast_holder_and_then_runs(arena, capsys):
    arena.holders = ["pid 7, 60 с назад", "pid 7, 75 с назад", "pid 7, 90 с назад", ""]
    assert arena.run("full") == 0
    assert arena.calls == ["full"] and arena.takes == ["full"] and arena.drops == [1]
    assert arena.sleeps == [sweep.FULL_POLL_SEC] * 2                 # it slept while the holder held, and not a poll more
    assert "жду его" in capsys.readouterr().out
    assert arena.alerts == [] and arena.mark() is None


def test_a_full_run_on_a_free_lock_does_not_wait(arena, capsys):
    assert arena.run("full") == 0
    assert arena.calls == ["full"] and arena.sleeps == []
    assert "жду" not in capsys.readouterr().out


def test_a_full_run_that_cannot_get_the_lock_fails_loudly(arena):
    arena.write_state(full_seconds=1000)                              # a quick machine: the whole 20 minutes may be spent waiting
    arena.always = "pid 9, 100 с назад"
    assert arena.run("full") == 3
    assert arena.calls == [] and arena.takes == []                   # it did not run beside the holder
    assert arena.clock >= sweep.FULL_WAIT_SEC                        # it waited the whole time, not less
    assert len(arena.alerts) == 1 and arena.alerts[0][1] == "warn" and "не стартовал" in arena.alerts[0][2]
    assert "ждать больше 20 мин" in arena.alerts[0][2]                # the text names the wait that was really spent
    log = (arena.root / "logs" / "test_sweep.log").read_text(encoding="utf-8")
    assert "не стартовал" in log and "pid 9" in log
    assert "full" in arena.mark().split()[1:]                         # the holder is asked to run the full set


def test_the_wait_leaves_half_of_the_tasks_hour_for_the_run_itself():
    assert 2 * sweep.FULL_WAIT_SEC <= 3600 and sweep.FULL_POLL_SEC <= 60


def test_the_wait_budget_leaves_the_tasks_hour_for_the_run_itself():
    """The scheduler stops NevodTestSweep after one hour. 06.10: a full run took 43 minutes beside two more runs - a fixed wait of 20 minutes before it would have been cut."""
    assert sweep.full_wait_budget({"full": {"seconds": 1000}}) == sweep.FULL_WAIT_SEC                      # a quick machine: the cap
    assert sweep.full_wait_budget({"full": {"seconds": 1757}}) == pytest.approx(3600 - 300 - 1.25 * 1757)    # beside the campaign: 18 minutes
    assert sweep.full_wait_budget({"full": {"seconds": 2577}}) == pytest.approx(3600 - 300 - 1.25 * 2577)    # 06.10: 79 seconds
    assert sweep.full_wait_budget({"full": {"seconds": 3000}}) == 0.0                                       # a run that long may not wait at all
    for last in (1000, 1757, 2577):
        assert sweep.full_wait_budget({"full": {"seconds": last}}) + 1.25 * last + sweep.TASK_SPARE_SEC <= sweep.TASK_LIMIT_SEC


def test_the_wait_budget_without_a_record_or_with_a_broken_one_uses_the_default():
    default = sweep.full_wait_budget({})
    assert default == min(sweep.FULL_WAIT_SEC, sweep.TASK_LIMIT_SEC - sweep.TASK_SPARE_SEC - 1.25 * sweep.FULL_DEFAULT_SEC)
    assert sweep.full_wait_budget({"full": {"seconds": None}}) == default
    assert sweep.full_wait_budget({"full": {"seconds": "slow"}}) == default
    assert sweep.full_wait_budget({"full": None}) == default
    assert sweep.full_wait_budget(None) >= 0.0                         # reads the real state file: whatever it holds, never below zero


def test_a_full_run_whose_last_run_was_slow_does_not_wait_beside_a_holder(arena):
    arena.write_state(full_seconds=3000)
    arena.always = "pid 9, 100 с назад"
    assert arena.run("full") == 3
    assert arena.clock < 60 and arena.calls == []                      # the budget was zero: no polling, no run beside the holder
    assert "full" in arena.mark().split()[1:]                          # the holder is asked all the same
    assert "ждать больше 0 мин" in arena.alerts[0][2]                  # "20 мин" would also contain "0 мин": the whole phrase is compared


def test_a_fast_run_that_meets_a_held_lock_skips_and_leaves_a_fast_mark(arena, capsys):
    arena.always = "pid 1, 5 с назад"
    assert arena.run("fast") == 0
    assert arena.calls == [] and arena.sleeps == [] and arena.alerts == []
    assert arena.mark().split()[1:] == ["fast"]
    assert "пропускаю" in capsys.readouterr().out


def test_a_holder_obeys_a_full_request_that_arrived_during_its_fast_run(arena, capsys):
    arena.on_run = lambda mode, n: sweep._note_rerun("full") if n == 1 else None
    assert arena.run("fast") == 0
    assert arena.calls == ["fast", "full"]                           # HEAD did not move: the full run is owed on its own account
    assert arena.takes == ["fast", "full"]                           # the lock is written again, in the mode of the pass about to run
    assert "просили ПОЛНЫЙ" in capsys.readouterr().out
    assert arena.mark() is None and arena.drops == [1]


def test_a_holder_does_not_run_the_full_set_twice(arena):
    arena.on_run = lambda mode, n: sweep._note_rerun("full") if n in (1, 2) else None
    arena.run("fast")
    assert arena.calls == ["fast", "full"]                           # the second request finds the full run already done


def test_the_repeat_after_a_full_run_is_a_fast_one(arena):
    def moves_head(mode, n):
        if n == 1:
            arena.head = "bbb222"
            sweep._note_rerun("fast")
    arena.on_run = moves_head
    assert arena.run("full") == 0
    assert arena.calls == ["full", "fast"] and arena.takes == ["full", "fast"]


def test_a_repeat_for_an_unmoved_head_does_not_happen(arena):
    arena.on_run = lambda mode, n: sweep._note_rerun("fast") if n == 1 else None
    arena.run("fast")
    assert arena.calls == ["fast"] and arena.mark() is None


def test_the_repeats_stop_after_three(arena):
    def always_moves(mode, n):
        arena.head = "h%d" % n
        sweep._note_rerun("fast")
    arena.on_run = always_moves
    arena.run("fast")
    assert arena.calls == ["fast"] * 4                                # the first run and three repeats, never a fifth


def test_a_fast_request_does_not_erase_a_full_one(arena):
    sweep._note_rerun("full")
    sweep._note_rerun("fast")
    assert sweep._rerun_modes() == {"full", "fast"}


def test_a_mark_of_the_old_form_means_fast(arena):
    (arena.root / "logs" / "test_sweep.rerun").write_text("aaa111", encoding="utf-8")
    assert sweep._rerun_modes() == set()
    assert sweep._take_rerun() == set() and arena.mark() is None    # taken and removed
    assert sweep._take_rerun() is None                                # nothing left to take


# ---- the lock itself (06.10, second finding): the file, not the arbitration around it ----

@pytest.fixture()
def real_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(sweep, "LOCK", str(tmp_path / "test_sweep.lock"))
    return tmp_path / "test_sweep.lock"


def test_a_fast_lock_is_believed_for_half_an_hour_and_a_full_one_for_two_hours(real_lock):
    sweep._lock_take("fast")
    t0 = time.time()
    assert sweep._lock_held() != ""
    assert sweep._lock_held(now=t0 + sweep.LOCK_STALE_SEC - 5) != ""
    assert sweep._lock_held(now=t0 + sweep.LOCK_STALE_SEC + 5) == ""
    sweep._lock_take("full")
    t1 = time.time()
    assert sweep._lock_held(now=t1 + sweep.LOCK_STALE_SEC + 5) != ""          # a full pass runs 30-35 minutes: the fast rule called it dead
    assert sweep._lock_held(now=t1 + sweep.LOCK_STALE_FULL_SEC + 5) == ""


def test_a_lock_of_the_old_form_without_a_mode_is_a_fast_one(real_lock):
    real_lock.write_text(json.dumps({"pid": os.getpid(), "ts": time.time() - sweep.LOCK_STALE_SEC - 5}), encoding="utf-8")
    assert sweep._lock_held() == ""


def test_a_run_never_removes_a_lock_that_another_run_took_over(real_lock):
    """06.10: the first holder (three passes, 38 minutes) was believed dead, a second run took the lock, and the first one's `finally` deleted the SECOND run's lock."""
    real_lock.write_text(json.dumps({"pid": os.getpid() + 1, "ts": time.time(), "mode": "fast"}), encoding="utf-8")
    sweep._lock_drop()
    assert real_lock.exists()
    sweep._lock_take("fast")
    sweep._lock_drop()
    assert not real_lock.exists()


def test_dropping_a_missing_or_a_broken_lock_is_quiet(real_lock):
    sweep._lock_drop()                                                          # no file at all
    real_lock.write_text("{not json", encoding="utf-8")
    sweep._lock_drop()                                                          # a broken file: no reader believes it, it is not ours to judge
    assert sweep._lock_held() == ""


def test_the_lock_is_swapped_in_whole_and_leaves_no_side_file(real_lock, monkeypatch):
    swaps, real_replace = [], os.replace
    monkeypatch.setattr(sweep.os, "replace", lambda a, b: (swaps.append(b), real_replace(a, b))[1])
    sweep._lock_take("full")
    assert swaps == [str(real_lock)]                                            # a reader never meets a half-written lock and calls it free
    rec = json.loads(real_lock.read_text(encoding="utf-8"))
    assert rec["pid"] == os.getpid() and rec["mode"] == "full" and rec["ts"] > 0
    assert [p.name for p in real_lock.parent.iterdir()] == ["test_sweep.lock"]


def test_a_swap_that_windows_refuses_falls_back_to_writing_in_place(real_lock, monkeypatch):
    def refuse(src, dst):
        raise PermissionError("a reader has the lock open")
    monkeypatch.setattr(sweep.os, "replace", refuse)
    monkeypatch.setattr(sweep.time, "sleep", lambda s: None)
    sweep._lock_take("full")
    assert json.loads(real_lock.read_text(encoding="utf-8"))["mode"] == "full"
    assert [p.name for p in real_lock.parent.iterdir()] == ["test_sweep.lock"]    # and the side file is gone


def test_a_holder_restarts_the_clock_of_the_lock_before_every_pass(arena, monkeypatch):
    """06.10: one holder ran three passes of 15 minutes under ONE stamp; a second run called the lock stale and took it over."""
    ticks = iter(range(1000, 100000, 1000))
    monkeypatch.setattr(sweep, "time", types.SimpleNamespace(time=lambda: float(next(ticks)), sleep=lambda s: None))
    monkeypatch.setattr(sweep, "_lock_take", _REAL_TAKE)
    seen = []

    def on_run(mode, n):
        rec = json.loads((arena.root / "logs" / "test_sweep.lock").read_text(encoding="utf-8"))
        seen.append((rec["ts"], rec["mode"]))
        if n == 1:
            sweep._note_rerun("full")                    # a full request arrives during the first pass...
        if n == 2:
            arena.head = "bbb222"                        # ...and a commit during the second
            sweep._note_rerun("fast")

    arena.on_run = on_run
    arena.run("fast")
    assert [m for _, m in seen] == ["fast", "full", "fast"]
    assert seen[0][0] < seen[1][0] < seen[2][0]
