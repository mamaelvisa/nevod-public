# -*- coding: utf-8 -*-
"""Tests for restart_chain.py's chaining/ledger orchestration (ROADMAP.md
B3). Deliberately does NOT exercise single_symbol_run_segment/
basket_run_segment (those wrap real, expensive engine runs and translate
already-tested machinery - engine/stop_out.py, engine/portfolio.py - into
this module's contract; that translation has no interesting logic of its
own to unit-test beyond "does it call the right function with the right
args", which isn't worth a real tick-data fixture). Instead every test
here drives run_restart_chain() against a fully scripted fake
`run_segment` callable with KNOWN, hand-verified P&L, so the chaining
control flow (where the next segment starts, when the chain stops, why)
and the cumulative-ledger arithmetic (the actual honesty-critical number)
are both checked exactly, independent of any engine behavior."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from python_bridge.restart_chain import SegmentOutcome, run_restart_chain


def _make_fake_run_segment(plan: list[dict]):
    """plan[i] describes the i-th call's scripted outcome:
        {"stopped_out": True, "hours": N, "active_balance": X, "withdrawn": Y}
        {"stopped_out": False, "active_balance": X, "withdrawn": Y}
    A stop-out's breach_time is always seg_from + hours(N) (so the caller
    can hand-compute exactly where the next segment should resume from).
    A clean finish's date_to is always seg_to, unmodified, as the real
    adapters' contract requires. Returns (run_segment, calls) - `calls`
    records the (seg_from, seg_to, seg_deposit) args of every invocation,
    for asserting the orchestrator advanced the cursor correctly."""
    calls: list[tuple] = []

    def _run(seg_from: datetime, seg_to: datetime, seg_deposit: float) -> SegmentOutcome:
        calls.append((seg_from, seg_to, seg_deposit))
        step = plan[len(calls) - 1]
        withdrawn = step.get("withdrawn", 0.0)
        if step["stopped_out"]:
            breach = seg_from + timedelta(hours=step["hours"])
            return SegmentOutcome(
                date_from=seg_from, date_to=breach, deposit=seg_deposit,
                stopped_out=True, breach_time=breach,
                ending_active_balance=step["active_balance"], withdrawn_profit=withdrawn,
            )
        return SegmentOutcome(
            date_from=seg_from, date_to=seg_to, deposit=seg_deposit,
            stopped_out=False, breach_time=None,
            ending_active_balance=step["active_balance"], withdrawn_profit=withdrawn,
        )

    return _run, calls


DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 6, 1)  # 151 days = 3624 hours
DEPOSIT = 10000.0


def test_never_stops_out_is_one_clean_segment_no_restart():
    plan = [{"stopped_out": False, "active_balance": 12000.0, "withdrawn": 0.0}]
    run_segment, calls = _make_fake_run_segment(plan)

    result = run_restart_chain(run_segment, DATE_FROM, DATE_TO, DEPOSIT)

    assert len(calls) == 1
    assert calls[0] == (DATE_FROM, DATE_TO, DEPOSIT)
    assert result.stop_reason == "clean_finish"
    assert result.num_segments == 1
    assert result.num_restarts == 0
    assert result.segments[0].stopped_out is False

    # hand-verified cumulative math: one $10000 deposit in, $12000 out.
    assert result.total_capital_deployed_usd == 10000.0
    assert result.total_realized_usd == 12000.0
    assert result.cumulative_net_result_usd == pytest.approx(2000.0)
    assert result.is_net_positive is True


def test_stops_out_once_then_finishes_clean():
    plan = [
        {"stopped_out": True, "hours": 24 * 30, "active_balance": 500.0, "withdrawn": 0.0},
        {"stopped_out": False, "active_balance": 15000.0, "withdrawn": 1000.0},
    ]
    run_segment, calls = _make_fake_run_segment(plan)

    result = run_restart_chain(run_segment, DATE_FROM, DATE_TO, DEPOSIT)

    assert len(calls) == 2
    # segment 2 must resume from segment 1's breach_time, NOT date_from again.
    expected_breach = DATE_FROM + timedelta(hours=24 * 30)
    assert calls[1] == (expected_breach, DATE_TO, DEPOSIT)
    assert result.stop_reason == "clean_finish"
    assert result.num_segments == 2
    assert result.num_restarts == 1
    assert result.segments[0].stopped_out is True
    assert result.segments[0].breach_time == expected_breach
    assert result.segments[1].stopped_out is False

    # hand-verified: two $10000 deposits ($20000 total capital). Segment 1
    # is destroyed at $500 (a real, realized ~$9500 loss). Segment 2 ends
    # at $15000 active + $1000 piggy = $16000. Realized total $16500.
    assert result.total_capital_deployed_usd == 20000.0
    assert result.total_realized_usd == pytest.approx(16500.0)
    assert result.cumulative_net_result_usd == pytest.approx(-3500.0)
    # THE crux of the honesty requirement: segment 2 alone looks like a
    # $6000 winner ($15000 + $1000 - $10000), but the CHAIN as a whole is
    # net-negative once segment 1's realized loss is counted against it.
    assert result.is_net_positive is False
    assert result.segments[1].segment_net_usd == pytest.approx(6000.0)
    assert result.cumulative_net_result_usd < result.segments[1].segment_net_usd


def test_piggy_survives_a_stop_out_but_chain_can_still_be_net_negative():
    """Ledger-sweep honesty case: segment 1 stops out with its active
    balance almost wiped out, but $3000 was already banked to piggy before
    the breach - total_safe_wealth-style survival. The cumulative verdict
    must still account for the segment's real loss net of that banked
    amount, not just report "$3000 was safe" as if that made the segment
    a win."""
    plan = [
        {"stopped_out": True, "hours": 10, "active_balance": 100.0, "withdrawn": 3000.0},
        {"stopped_out": False, "active_balance": 10500.0, "withdrawn": 0.0},
    ]
    run_segment, _ = _make_fake_run_segment(plan)

    result = run_restart_chain(run_segment, DATE_FROM, DATE_TO, DEPOSIT)

    seg1, seg2 = result.segments
    assert seg1.segment_net_usd == pytest.approx(100.0 + 3000.0 - 10000.0)  # -6900
    assert seg2.segment_net_usd == pytest.approx(10500.0 + 0.0 - 10000.0)   # +500

    # the sum of per-segment nets must equal the chain's own cumulative
    # verdict number - this is the equivalence the module docstring claims.
    assert sum(s.segment_net_usd for s in result.segments) == pytest.approx(result.cumulative_net_result_usd)
    assert result.cumulative_net_result_usd == pytest.approx(-6400.0)
    assert result.is_net_positive is False


def test_repeated_stop_outs_hit_the_iteration_cap_cleanly():
    plan = [
        {"stopped_out": True, "hours": 24, "active_balance": 200.0, "withdrawn": 0.0}
        for _ in range(10)
    ]
    run_segment, calls = _make_fake_run_segment(plan)

    result = run_restart_chain(run_segment, DATE_FROM, DATE_TO, DEPOSIT, max_segments=5)

    assert len(calls) == 5  # capped, never ran the remaining scripted segments
    assert result.stop_reason == "max_segments_reached"
    assert result.num_segments == 5
    assert result.num_restarts == 4
    assert all(s.stopped_out for s in result.segments)

    # every restart loses ~$9800 net; the cumulative verdict must reflect
    # ALL 5 realized losses, not just the last one.
    assert result.total_capital_deployed_usd == 50000.0
    assert result.total_realized_usd == pytest.approx(1000.0)  # 5 * 200
    assert result.cumulative_net_result_usd == pytest.approx(-49000.0)
    assert result.is_net_positive is False
    assert "max_segments_reached" in result.verdict_text
    assert "NET NEGATIVE" in result.verdict_text


def test_degenerate_segment_length_stops_the_chain_before_running_it():
    # window is 216 hours; segment 1 stops out after 215 hours, leaving
    # only 1 hour remaining - below min_segment_hours=2.0, so the chain
    # must stop WITHOUT attempting a second (meaningless) segment.
    short_date_to = DATE_FROM + timedelta(hours=216)
    plan = [
        {"stopped_out": True, "hours": 215, "active_balance": 50.0, "withdrawn": 0.0},
        {"stopped_out": True, "hours": 1, "active_balance": 10.0, "withdrawn": 0.0},  # must never be called
    ]
    run_segment, calls = _make_fake_run_segment(plan)

    result = run_restart_chain(
        run_segment, DATE_FROM, short_date_to, DEPOSIT, min_segment_hours=2.0,
    )

    assert len(calls) == 1  # the second, degenerate segment was never run
    assert result.stop_reason == "degenerate_segment"
    assert result.num_segments == 1
    assert result.segments[0].stopped_out is True


def test_run_segment_must_restart_at_the_same_base_deposit():
    def _bad_run(seg_from, seg_to, seg_deposit):
        return SegmentOutcome(
            date_from=seg_from, date_to=seg_from + timedelta(hours=1), deposit=seg_deposit * 2,
            stopped_out=True, breach_time=seg_from + timedelta(hours=1),
            ending_active_balance=0.0, withdrawn_profit=0.0,
        )

    with pytest.raises(ValueError, match="SAME base deposit"):
        run_restart_chain(_bad_run, DATE_FROM, DATE_TO, DEPOSIT)


def test_stopped_out_without_a_breach_time_is_rejected():
    def _bad_run(seg_from, seg_to, seg_deposit):
        return SegmentOutcome(
            date_from=seg_from, date_to=seg_to, deposit=seg_deposit,
            stopped_out=True, breach_time=None,
            ending_active_balance=0.0, withdrawn_profit=0.0,
        )

    with pytest.raises(ValueError, match="breach_time=None"):
        run_restart_chain(_bad_run, DATE_FROM, DATE_TO, DEPOSIT)


def test_non_advancing_breach_time_is_rejected():
    def _bad_run(seg_from, seg_to, seg_deposit):
        return SegmentOutcome(
            date_from=seg_from, date_to=seg_from, deposit=seg_deposit,
            stopped_out=True, breach_time=seg_from,  # no progress at all
            ending_active_balance=0.0, withdrawn_profit=0.0,
        )

    with pytest.raises(ValueError, match="does not advance"):
        run_restart_chain(_bad_run, DATE_FROM, DATE_TO, DEPOSIT)


def test_date_to_must_be_after_date_from():
    run_segment, _ = _make_fake_run_segment([])
    with pytest.raises(ValueError, match="date_to"):
        run_restart_chain(run_segment, DATE_TO, DATE_FROM, DEPOSIT)


def test_max_segments_must_be_at_least_one():
    run_segment, _ = _make_fake_run_segment([])
    with pytest.raises(ValueError, match="max_segments"):
        run_restart_chain(run_segment, DATE_FROM, DATE_TO, DEPOSIT, max_segments=0)
