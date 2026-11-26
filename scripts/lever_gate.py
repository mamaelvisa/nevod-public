# -*- coding: utf-8 -*-
"""T-514: THE GATE OF THE SELECTIVE LEVER - the days on which the market alarm of the safety indicator is on, as intervals of epoch seconds in the tape's own clock.

WHY. The lever of T-514 reacts only when two things hold: the market is turbulent (this gate: at least two of the alarms vol, cusum, ticks of T-510/T-511 are on that day) AND the side's book is heavy
(the engine's own state). The engine cannot rank a day against the trailing 250 days by itself and must not be taught to: it receives the days as a config field `risk_gate_intervals`, a list of
[start, end) epoch seconds in the clock of the run documents (the hour epochs of the tape: the server clock, whose midnight is the day boundary of the daily series). THIS script is the only place
that builds them, from the SAME function the live indicator uses (scripts/safety_index.market_votes, all causal: the vote of day d sees days before d), so the backtest and the live bot cannot gate
on two different rules.

    python -X utf8 scripts/lever_gate.py --self-test
    python -X utf8 scripts/lever_gate.py --sym USDJPY --era early        # the intervals of one cell: their number, the share of the tape's days, the first ones
"""
# table:ok - the gate lists days, it does not judge a lever
# netprofit:ok - no net profit is read
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import safety_index as SI                                       # noqa: E402  the live rule: market_votes
import t510_regime_markers as T                                 # noqa: E402  the daily series of a tape and the era windows

SECONDS_DAY = 86400
MIN_VOTES = 2                   # the gate is on from this many alarms of three (the level-2 rule of T-511)
MERGE_GAP_DAYS = 3              # consecutive trading days a weekend apart are one interval


def gate_days(sym: str, tape: str):
    """(days, votes) of a leg on a tape: the day numbers (epoch // 86400 of the hourly bars) and the number of alarms on each (-1: undefined), or (None, None) when the tape has no daily series."""
    d = T.daily(sym, tape)
    if not d:
        return None, None
    votes, _r = SI.market_votes(T.range_pct(d), d["ticks"])
    return np.asarray(d["day"], dtype=np.int64), np.asarray(votes, dtype=int)


def intervals(days: np.ndarray, votes: np.ndarray, min_votes: int = MIN_VOTES, merge_gap: int = MERGE_GAP_DAYS) -> list:
    """[[start, end), ...] epoch seconds of the maximal runs of gate-on days; a day is on when its vote is defined and at least min_votes.
    CAUSAL (T-521, dw-08 F01): whether a day is gated is a function of the votes up to that day only. An on-day carries the gate through the NON-TRADING days that follow it (a weekend or a
    holiday: no row in `days`) when the next trading day is not more than merge_gap calendar days away, so an episode over a weekend is one interval and the gate stays on through the weekend.
    A TRADING day that voted off is never gated by a LATER on-day: the earlier rule merged any on-days within merge_gap calendar days, so Mon on, Tue off, Wed on gated Tuesday on the strength of Wednesday."""
    on = np.flatnonzero(votes >= min_votes)
    out: list = []
    n = len(days)
    for i in on.tolist():
        d = int(days[i])
        end = d + 1
        if i + 1 < n:
            nxt = int(days[i + 1])
            if nxt - d <= merge_gap:
                end = max(end, nxt)                                          # the non-trading days between d and the next trading day; that trading day has its own vote
        s, e = d * SECONDS_DAY, end * SECONDS_DAY
        if out and out[-1][1] >= s:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def clip(iv: list, a: int, b: int) -> list:
    """The intervals inside [a, b) (epoch seconds), cut at the ends."""
    out = []
    for s, e in iv:
        s2, e2 = max(s, a), min(e, b)
        if s2 < e2:
            out.append([s2, e2])
    return out


def gate_for(sym: str, era: str, min_votes: int = MIN_VOTES) -> list:
    """The gate intervals of one (leg, era) cell: the era's window of the corpus, the tape of the era ('duka' for early and mid, 'ours' for ours)."""
    d0, d1 = T.era_windows()[era]
    import t508_floor_levers as L
    a, b = L._ep(d0), L._ep(d1)
    days, votes = gate_days(sym, T.tape_of(era))
    if days is None:
        return []
    return clip(intervals(days, votes, min_votes), a, b)


def share_of_days(iv: list, a: int, b: int) -> float:
    """Share of the window's calendar days covered by the intervals."""
    tot = max(b - a, 1)
    return float(sum(e - s for s, e in clip(iv, a, b))) / tot


def self_test() -> int:
    rs = np.random.default_rng(11)
    n = 700
    rng = np.abs(rs.standard_normal(n)) * 0.3 + 0.6
    ticks = 1000.0 + rs.standard_normal(n) * 50.0
    rng[500:530] *= 3.0
    ticks[500:530] *= 2.0
    votes, _r = SI.market_votes(rng, ticks)
    days = np.arange(n, dtype=np.int64) + 15000
    iv = intervals(days, votes)
    assert iv == sorted(iv) and all(a < b for a, b in iv) and all(iv[i][1] <= iv[i + 1][0] for i in range(len(iv) - 1)), iv
    assert any(a <= (15000 + 510) * SECONDS_DAY < b for a, b in iv), "the jump of days 500-530 must be inside an interval"
    # causal: the votes of the first 600 days do not change when the later days are cut away
    v_cut, _r2 = SI.market_votes(rng[:600], ticks[:600])
    assert np.array_equal(votes[:600], v_cut)
    # merging: two on-days separated by a weekend (Friday 4, Monday 7 of the calendar) are one interval, a longer gap is two
    dd = np.array([4, 7, 20], dtype=np.int64)
    vv = np.array([2, 3, 2], dtype=int)
    m = intervals(dd, vv)
    assert m == [[4 * SECONDS_DAY, 8 * SECONDS_DAY], [20 * SECONDS_DAY, 21 * SECONDS_DAY]], m
    # undefined days (-1) and quiet days are off; the minimum is a parameter
    assert intervals(np.array([1, 2, 3], dtype=np.int64), np.array([-1, 1, 2], dtype=int)) == [[3 * SECONDS_DAY, 4 * SECONDS_DAY]]
    assert intervals(np.array([1, 2, 3], dtype=np.int64), np.array([-1, 1, 2], dtype=int), min_votes=1) == [[2 * SECONDS_DAY, 4 * SECONDS_DAY]]
    # clipping and the share of days
    iv2 = [[10 * SECONDS_DAY, 20 * SECONDS_DAY]]
    assert clip(iv2, 15 * SECONDS_DAY, 18 * SECONDS_DAY) == [[15 * SECONDS_DAY, 18 * SECONDS_DAY]] and clip(iv2, 20 * SECONDS_DAY, 30 * SECONDS_DAY) == []
    assert abs(share_of_days(iv2, 0, 100 * SECONDS_DAY) - 0.10) < 1e-9
    print("lever_gate self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sym")
    ap.add_argument("--era", default="early")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.sym:
        import t508_floor_levers as L
        d0, d1 = T.era_windows()[a.era]
        lo, hi = L._ep(d0), L._ep(d1)
        iv = gate_for(a.sym, a.era)
        print("%s %s: %d интервалов, %.1f%% календарных дней окна; первые: %s" % (a.sym, a.era, len(iv), 100 * share_of_days(iv, lo, hi), iv[:3]))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
