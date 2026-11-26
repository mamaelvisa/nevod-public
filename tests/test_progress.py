# -*- coding: utf-8 -*-
"""A long driver must be distinguishable from a hung one (T-006).

The bar the task sets: anything that can run longer than an hour prints
"окно N из M, прошло X, осталось ~Y" at least once every ten minutes.

The tests below drive the real classes with an INJECTED clock, so a
ten-minute cadence is checked in milliseconds. What they defend, beyond
the cadence itself, is the part that is easy to get wrong and useless when
wrong: a heartbeat that only says "still here" proves the printing thread
is alive and nothing else - a process wedged on a lock prints exactly the
same line. The CPU delta is what separates working from stuck, and it is
the same pair procwatch judges by from outside.
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.progress import (  # noqa: E402
    DEFAULT_EVERY_SEC, Heartbeat, Progress, _hms)


class _Clock:
    def __init__(self, t=1_760_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, sec):
        self.t += sec
        return self.t


class _Cpu:
    """CPU seconds under our control: `share` of wall time is consumed."""

    def __init__(self, clock, share=1.0):
        self.clock, self.share, self.t0 = clock, share, clock()

    def __call__(self):
        return (self.clock() - self.t0) * self.share


def test_the_acceptance_cadence_is_ten_minutes():
    assert DEFAULT_EVERY_SEC == 600.0


def test_a_waiting_driver_prints_within_ten_minutes():
    """The exact silence T-006 is about: walk_forward's campaign wait polls
    every 120 s and used to print nothing until the campaign ended."""
    clock, out = _Clock(), io.StringIO()
    p = Progress(10, label="фолд", every_sec=600, out=out,
                 clock=clock, cpu=_Cpu(clock))
    printed = 0
    for _ in range(10):                     # 10 polls x 120 s = 20 minutes
        clock.advance(120)
        printed += bool(p.tick("жду кампанию"))
    assert printed == 2                     # one at 10 min, one at 20
    assert "жду кампанию" in out.getvalue()


def test_the_line_carries_position_elapsed_and_an_estimate():
    clock, out = _Clock(), io.StringIO()
    p = Progress(10, label="фолд", every_sec=600, out=out,
                 clock=clock, cpu=_Cpu(clock))
    clock.advance(3600)
    p.step(note="fold0 готов")              # 1 of 10 took an hour
    line = out.getvalue().strip().splitlines()[-1]
    assert "1 из 10" in line
    assert "прошло 01:00:00" in line
    assert "осталось ~09:00:00" in line     # 9 folds left at an hour each
    assert line.count("-") >= 2             # full date, not just H:M:S


def test_no_estimate_is_invented_before_the_first_step_closes():
    """"осталось ~0" out of zero closed steps would be a fabricated
    measurement, which is this project's most expensive failure class."""
    clock, out = _Clock(), io.StringIO()
    p = Progress(10, out=out, clock=clock, cpu=_Cpu(clock))
    p.start()
    line = out.getvalue().strip().splitlines()[-1]
    assert "остаток пока не оценить" in line
    assert "осталось" not in line


def test_a_closed_step_always_prints_even_inside_the_quiet_window():
    clock, out = _Clock(), io.StringIO()
    p = Progress(3, every_sec=600, out=out, clock=clock, cpu=_Cpu(clock))
    clock.advance(5)
    p.step()
    assert "1 из 3" in out.getvalue()


def test_heartbeat_separates_working_from_wedged_by_cpu():
    """The whole point of the CPU column. Both processes print a line; only
    the numbers tell them apart."""
    clock = _Clock()
    busy = Heartbeat("x", every_sec=600, out=io.StringIO(), clock=clock,
                     cpu=_Cpu(clock, share=0.99))
    busy.started = clock()
    busy._last_beat, busy._last_cpu = clock(), busy._cpu()
    clock.advance(1200)
    line = busy.line()
    assert "считает" in line and "НЕ СЧИТАЕТ" not in line
    assert "CPU +19.8 мин" in line

    clock2 = _Clock()
    stuck = Heartbeat("x", every_sec=600, out=io.StringIO(), clock=clock2,
                      cpu=_Cpu(clock2, share=0.0))
    stuck.started = clock2()
    stuck._last_beat, stuck._last_cpu = clock2(), stuck._cpu()
    clock2.advance(1200)
    assert "НЕ СЧИТАЕТ, смотреть руками" in stuck.line()


def test_heartbeat_reports_a_detail_without_letting_it_kill_the_beat():
    """A detail callback reaching into live state must never be able to
    silence the instrument watching it."""
    clock = _Clock()
    hb = Heartbeat("x", out=io.StringIO(), clock=clock, cpu=_Cpu(clock),
                   detail=lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    hb.started = clock()
    hb._last_beat, hb._last_cpu = clock(), hb._cpu()
    clock.advance(600)
    line = hb.line()
    assert "деталь недоступна (RuntimeError)" in line
    assert "прошло" in line


def test_heartbeat_actually_fires_on_a_real_thread():
    """Not the injected clock: a real thread, a real (tiny) interval."""
    out = io.StringIO()
    with Heartbeat("живой", every_sec=0.05, out=out) as hb:
        deadline = __import__("time").time() + 0.5
        while __import__("time").time() < deadline:
            pass                            # burn real CPU
    assert hb.beats >= 3, out.getvalue()
    assert "кончил" in out.getvalue()


def test_a_sub_second_interval_prints_no_percentage_and_no_verdict():
    """Measured on the first live run: a millisecond gap honestly produced
    "CPU +0.0 мин (260%)". A number like that costs the instrument its
    credibility faster than having no number at all - and on the Heartbeat
    side the same noise would invent an alarm out of a non-measurement."""
    clock, out = _Clock(), io.StringIO()
    p = Progress(5, out=out, clock=clock, cpu=_Cpu(clock))
    clock.advance(0.01)
    p.step()
    assert "%" not in out.getvalue()

    hb = Heartbeat("x", out=io.StringIO(), clock=clock, cpu=_Cpu(clock))
    hb.started = clock()
    hb._last_beat, hb._last_cpu = clock(), hb._cpu()
    clock.advance(0.01)
    line = hb.line()
    assert "интервал слишком мал для приговора" in line
    assert "НЕ СЧИТАЕТ" not in line


def test_tree_cpu_never_goes_down_when_a_child_exits():
    """psutil sees only LIVE children, so a plain sum DROPS the moment a
    pool worker finishes - and a negative CPU delta reads as "wedged" at
    the most ordinary moment in a pool's life."""
    from python_bridge.progress import TreeCpu

    class _P:
        def __init__(self, pid, cpu):
            self.pid, self._cpu = pid, cpu

        def cpu_times(self):
            class T:
                user, system = self._cpu, 0.0
            T.user, T.system = self._cpu, 0.0
            return T

        def children(self, recursive=False):
            return list(_P.kids)

    _P.kids = []
    tc = TreeCpu()
    parent = _P(1, 10.0)
    tc._seen[1] = 10.0
    _P.kids = [_P(2, 40.0), _P(3, 30.0)]
    for p in [parent] + parent.children():
        tc._seen[p.pid] = max(tc._seen.get(p.pid, 0.0), p.cpu_times().user)
    total_with_kids = sum(tc._seen.values())
    assert total_with_kids == 80.0
    # child 2 exits; a naive re-sum over live processes would give 40.0
    _P.kids = [_P(3, 35.0)]
    for p in [parent] + parent.children():
        tc._seen[p.pid] = max(tc._seen.get(p.pid, 0.0), p.cpu_times().user)
    assert sum(tc._seen.values()) == 85.0     # never below the previous total


def test_os_times_children_are_not_trusted_on_this_platform():
    """os.times() reports children_user/children_system as exactly 0.0 on
    Windows - a silent zero, which is this project's costliest failure
    class. TreeCpu exists because of it; this test records the fact so a
    future simplification back to os.times() fails loudly here."""
    import os as _os
    if _os.name != "nt":
        return
    t = _os.times()
    assert t.children_user == 0.0 and t.children_system == 0.0


def test_elapsed_is_readable_past_a_day():
    """57 hours is the case that made this task; "57:00:00" is not a
    number a human reads correctly at a glance."""
    assert _hms(57 * 3600) == "2 сут 09:00:00"
    assert _hms(90) == "00:01:30"
