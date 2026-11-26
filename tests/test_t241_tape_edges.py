"""T-241 p.3: a tape that is SHORT at the head or the tail of the requested
window must show up in .quality.json, not read as spotless data.

The incident this pins (07.09.2026, docs/tasks.yaml T-241): a re-downloaded
EURUSD tape for 2025-01-01..2025-06-22 ended at 2025-04-30T23:55 - the
terminal's monthly .tkc boundary - 10 825 483 ticks instead of 14 984 349, a
quarter of the window gone. detect_gaps looked only at np.diff(times), and a
missing TAIL creates no delta, so the sidecar said gaps [] and
bad_data_percent 0.0. The determinism gate then read red for a week
(523.67 / 160 trades against the 677.83 / 183 reference) with the engine
blameless: the two runs simply saw different tapes.

Synthetic arrays only - no real tapes, no MT5.
"""

from datetime import datetime

import numpy as np
import pandas as pd

from python_bridge.tick_cache import _quality_from_gaps, _trading_seconds, detect_gaps


def _ticks(start, end, freq="30min"):
    """A dense-enough tape: 30-minute spacing stays under the 60-minute gap
    threshold, so nothing INTERNAL is ever flagged and only the edges can
    move a number in these tests."""
    return pd.date_range(start, end, freq=freq).to_numpy()


# window of the incident: 2025-01-01 (Wed) .. 2025-06-22 (Sun)
D_FROM = datetime(2025, 1, 1)
D_TO = datetime(2025, 6, 22)


def test_tail_truncated_tape_is_one_tail_gap_with_real_bad_data_percent():
    """(a) The incident's shape: the tape stops on 2025-04-30, 51 calendar
    days before date_to. Before this change: gaps [], 0.0%."""
    times = _ticks("2025-01-01T00:00:00", "2025-04-30T23:55:00")
    gaps = detect_gaps(times, date_from=D_FROM, date_to=D_TO)

    edges = [g for g in gaps if g.get("edge")]
    assert len(edges) == 1, gaps
    tail = edges[0]
    assert tail["edge"] == "tail"
    assert tail["start"].startswith("2025-04-30T23:30")   # the tape's last tick
    assert tail["end"].startswith("2025-06-22T00:00")     # date_to

    q = _quality_from_gaps("EURUSD", gaps, D_FROM, D_TO)
    assert q["bad_data_percent"] > 0.0
    # the missing stretch is 51 calendar days of a 172-day window, but both
    # halves are counted in TRADING time: ~888 trading hours of ~2952.
    expected = 100.0 * tail["trading_hours"] * 3600.0 / _trading_seconds(D_FROM, D_TO)
    assert abs(q["bad_data_percent"] - expected) < 0.01
    assert 25.0 < q["bad_data_percent"] < 35.0, q["bad_data_percent"]


def test_head_late_tape_is_a_head_gap():
    """(b) The mirror case: the tape starts 3 days into the window."""
    times = _ticks("2025-01-04T00:00:00", "2025-06-20T20:55:00")
    gaps = detect_gaps(times, date_from=D_FROM, date_to=D_TO)

    edges = [g for g in gaps if g.get("edge")]
    assert [g["edge"] for g in edges] == ["head"], gaps
    head = edges[0]
    assert head["start"].startswith("2025-01-01T00:00")
    assert head["end"].startswith("2025-01-04T00:00")
    # head first, then whatever the interior holds - the list stays sorted
    assert gaps[0] is head

    q = _quality_from_gaps("EURUSD", gaps, D_FROM, D_TO)
    assert q["bad_data_percent"] > 0.0
    # 2025-01-01..01-04 is Wed..Sat: two trading days, then the weekly
    # closure - roughly 2 of ~123 trading days, i.e. a couple of percent
    assert 1.0 < q["bad_data_percent"] < 3.0, q["bad_data_percent"]


def test_full_coverage_has_no_edge_gaps():
    """(c) A tape that reaches both bounds: nothing new appears, and
    bad_data_percent is exactly what it was without the bounds."""
    times = _ticks("2025-01-01T00:00:00", "2025-06-20T20:55:00")
    with_bounds = detect_gaps(times, date_from=D_FROM, date_to=D_TO)
    without = detect_gaps(times)

    assert [g for g in with_bounds if g.get("edge")] == []
    assert with_bounds == without
    assert (_quality_from_gaps("EURUSD", with_bounds, D_FROM, D_TO)["bad_data_percent"]
            == _quality_from_gaps("EURUSD", without, D_FROM, D_TO)["bad_data_percent"])


def test_date_to_on_sunday_with_friday_evening_last_tick_is_not_a_tail_gap():
    """(d) The false positive that would have made this feature useless: a
    window ending on a Sunday is ALWAYS served by a tape whose last tick is
    Friday evening, because the market is shut in between. The edge is
    measured in trading seconds (the weekly Fri 21:00 -> Sun 21:00 closure
    of _trading_seconds), so this stretch is worth about one minute."""
    # 2025-06-20 is a Friday, 2025-06-22 a Sunday
    times = _ticks("2025-06-16T00:00:00", "2025-06-20T20:59:00")
    gaps = detect_gaps(times, date_from=datetime(2025, 6, 16), date_to=D_TO)
    assert [g for g in gaps if g.get("edge")] == [], gaps
    assert _quality_from_gaps("EURUSD", gaps, datetime(2025, 6, 16), D_TO)["bad_data_percent"] == 0.0


def test_empty_tape_reports_the_whole_window():
    """The extreme of the same blindness: zero ticks used to return [] (the
    len < 2 early exit) and therefore 0.0% bad data."""
    gaps = detect_gaps(np.array([], dtype="datetime64[ns]"), date_from=D_FROM, date_to=D_TO)
    assert len(gaps) == 1 and gaps[0]["edge"] == "all"
    # not exactly 100: an edge is charged against the WIDE weekly closure
    # (Fri 21:00 -> Mon 00:00) while the denominator keeps the older
    # Fri 21:00 -> Sun 21:00 model, so the charge understates by those 3
    # hours a week. Understating is the intended direction.
    assert _quality_from_gaps("EURUSD", gaps, D_FROM, D_TO)["bad_data_percent"] > 95.0


def test_internal_gap_detection_is_untouched_by_the_bounds():
    """(e) The internal detector must behave identically with and without
    the bounds - same holes, same calendar duration, same weekend/daily/
    holiday rules, same bad_data_percent."""
    times = np.sort(np.concatenate([
        _ticks("2025-06-02T00:00:00", "2025-06-03T10:00:00"),
        _ticks("2025-06-03T15:00:00", "2025-06-06T20:55:00"),
    ]))
    d_from, d_to = datetime(2025, 6, 2), datetime(2025, 6, 8)

    plain = detect_gaps(times)
    bounded = detect_gaps(times, date_from=d_from, date_to=d_to)
    assert len(plain) == 1 and abs(plain[0]["duration_hours"] - 5.0) < 0.01
    assert bounded == plain            # date_to Sunday -> no tail, no head
    assert (_quality_from_gaps("EURUSD", bounded, d_from, d_to)["bad_data_percent"]
            == _quality_from_gaps("EURUSD", plain, d_from, d_to)["bad_data_percent"])


def test_internal_gaps_keep_the_calendar_measure_edges_use_trading_time():
    """The two measures live side by side on purpose: every sidecar on disk
    was written charging an internal hole its CALENDAR span, and that is
    left alone; only an edge is charged in trading seconds."""
    d_from, d_to = datetime(2025, 6, 2), datetime(2025, 6, 9)   # Mon..Mon
    internal = [{"start": "2025-06-06T20:00:00", "end": "2025-06-09T00:00:00",
                 "duration_hours": 52.0}]
    edge = [dict(internal[0], edge="tail")]   # the "edge" tag is what switches the measure

    q_internal = _quality_from_gaps("EURUSD", internal, d_from, d_to)
    q_edge = _quality_from_gaps("EURUSD", edge, d_from, d_to)
    # the same span: 52 calendar hours of a 120-trading-hour week (43.3%),
    # but only the Friday 20:00-21:00 hour of it was ever trading time - the
    # rest is the weekly closure (Fri 21:00 -> Mon 00:00) - i.e. 0.8%
    assert abs(q_internal["bad_data_percent"] - 100.0 * 52.0 / 120.0) < 0.1
    assert abs(q_edge["bad_data_percent"] - 100.0 * 1.0 / 120.0) < 0.1


def test_edge_under_the_session_boundary_minimum_is_not_reported():
    """An edge has to clear _EDGE_MIN_TRADING_HOURS (2.5h), not just the
    60-minute gap threshold: a session boundary happens once per window, so
    nothing can recognize it as routine the way _drop_routine_daily_gaps
    recognizes a repeating daily break. Measured on the working cache: an
    hour of head is XAUUSD's 01:00 open, not a short tape."""
    d_from, d_to = datetime(2025, 6, 2), datetime(2025, 6, 4)   # Mon..Wed
    two_hours_early = _ticks("2025-06-02T00:00:00", "2025-06-03T22:00:00")
    assert [g for g in detect_gaps(two_hours_early, date_from=d_from, date_to=d_to)
            if g.get("edge")] == []
    # ... four hours early is a hole
    four_hours_early = _ticks("2025-06-02T00:00:00", "2025-06-03T20:00:00")
    edges = [g for g in detect_gaps(four_hours_early, date_from=d_from, date_to=d_to)
             if g.get("edge")]
    assert len(edges) == 1 and edges[0]["edge"] == "tail"
    assert abs(edges[0]["trading_hours"] - 4.0) < 0.01


def test_monday_date_to_with_a_friday_night_tape_end_is_not_a_tail_gap():
    """The false positive the working-cache sweep actually found (2026-09-07):
    this broker's tape closes Friday ~23:55 and opens Monday 00:00, while
    _trading_seconds models the closure as Fri 21:00 -> Sun 21:00. Read
    literally that convention gap invented a 3.0h missing tail on every
    window ending on a Monday - 60+ of the 370 cached windows, each of which
    assert_data_verified would then have refused."""
    times = _ticks("2025-12-15T00:00:00", "2025-12-19T23:54:00")   # Mon..Fri
    d_from, d_to = datetime(2025, 12, 15), datetime(2025, 12, 22)  # date_to a Monday
    assert [g for g in detect_gaps(times, date_from=d_from, date_to=d_to) if g.get("edge")] == []
    # the mirror: date_from on a Saturday, tape starting Monday 00:05
    times = _ticks("2025-12-15T00:05:00", "2025-12-19T23:54:00")
    assert [g for g in detect_gaps(times, date_from=datetime(2025, 12, 13), date_to=d_to)
            if g.get("edge")] == []


def test_edge_gap_reaches_the_run_gate(tmp_path):
    """Point 3 of the order: the truncated tape must be VISIBLE where a run
    reads quality. assert_data_verified is that reader - a month-scale edge
    is an oversized non-holiday hole, so it refuses the window outright
    instead of merely warning."""
    import pytest
    from python_bridge import tick_cache

    cache_dir = str(tmp_path)
    symbol = "EURUSD"
    times = _ticks("2025-01-01T00:00:00", "2025-04-30T23:55:00")
    df = pd.DataFrame({"time": times, "bid": 1.1, "ask": 1.1002})
    path = tick_cache._cache_path(symbol, D_FROM, D_TO, cache_dir)
    df.to_parquet(path, index=False)

    # the lazy-sidecar path every load takes for a window that has none yet
    assert tick_cache.ensure_all_quality_computed(cache_dir) == 1
    q = tick_cache.load_quality(symbol, D_FROM, D_TO, cache_dir)
    assert [g["edge"] for g in q["gaps"] if g.get("edge")] == ["tail"]
    assert q["bad_data_percent"] > 25.0

    with pytest.raises(tick_cache.UnverifiedDataError, match="hole"):
        tick_cache.assert_data_verified(symbol, D_FROM, D_TO, cache_dir)
