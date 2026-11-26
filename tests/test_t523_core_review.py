# -*- coding: utf-8 -*-
"""T-523: the fixes of the dw-01 review (the cloud review of the selective risk-off commit dc26dc70,
docs/reports/cloud_dw-01-riskoff-review.md; owner decision 04.10.2026: GO on R1, R2, R3, R4, R5).

Every test here is RED on the code that preceded the fix and GREEN after it - the file is the proof that the five
reproductions of the review were real and are closed. What each block pins, and the class it answers:

  R1  THE FAST WALKS MUST VISIT THE IDLE re-alignment of the op_stop ladder (the EA's second alignment call site,
      tick_core._maybe_align_on_idle). The reference runs it on every idle tick; the fast single-side walk and the
      fast interleaved driver skipped the tick (a skip candidate with no clause for it), so the rungs stayed where
      they were and later filled at another price/time. PRE-EXISTING, lever OFF. Pinned on the T-085 fill scene (the
      end state may not depend on where the tape ends), on a money scene (a rung the reference moved fills nothing),
      on the review's seeded tapes, and on the predicate against the very method it mirrors.
  R2  THE FAST INTERLEAVED DRIVER MUST VISIT EVERY TICK OF THE "Invalid stops" FALLBACK COUNTDOWN. _tp_and_hit counts
      the two ticks down once per CALL, i.e. once per visited tick; the walk did not ask for the next tick while the
      countdown ran, so the forced close landed late (00:03:00 against 00:02:30, -15.6 against -11.6). PRE-EXISTING.
  R3  A DRAIN ENDS THE OLD TAKE'S FALLBACK (mode H of the risk-off lever and the T-351 partial exit, one node:
      _maybe_partial_exit). The drain re-derives the survivors' take at that very instant; the countdown that belonged
      to the take that no longer exists force-closed them one tick later at market, reason "tp" (-11.6 instead of
      -1.96 in the review's scene). Contract chosen: RESET (stage and the stranded reopen flag), exactly what the
      flatten got in the second T-514 commit - see _maybe_partial_exit for why not "re-arm against the new take".
  R4  A STORED RESULT IS REUSABLE FOR A LEVER CONFIG ONLY IF IT SAYS THE LEVER RAN. A worker that predates the lever
      drops the unknown keys and returns the OFF run; the card is stored under the lever-ON fingerprint, so the
      fingerprint matches on every resume while the payload has no riskoff_stats - the marker the lever added so that
      this could be seen. Both reuse predicates (study resume, catalog find_reusable_result) now require it.
  R5  AN HOUR-ONLY BOUND WITH AN OFFSET IS A TIMEZONE DESIGNATOR TOO. numpy applies it (to UTC) and warns, it does
      not drop it; the guard used to anchor on hh:mm only.
"""
import json
import os
import types

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine import riskoff
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
VEC = VectorizedTickGridEngine


def _build(cls, base, is_buy=True, gates=None, quiet=False, trade_windows=None, **overrides):
    kw = dict(base, **overrides)
    if quiet:
        kw["open_positions"] = False
    return cls(EngineSettings(**kw), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
               shared_gates=gates, trade_closed_windows=trade_windows,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _run_single(cls, base, tape, **kw):
    eng = _build(cls, base, **kw)
    return eng, eng.run(tape.copy())


def _run_il(cls, runner, base, tape, quiet_sell=True, **kw):
    """The BUY engine and its cycles from the interleaved driver. The SELL side is silent by default: a flat, openable
    side makes the fast driver visit EVERY tick, which hides a missing candidate on the BUY side."""
    g = GateTimers()
    s = _build(cls, base, is_buy=False, gates=g, quiet=quiet_sell, **kw)
    l = _build(cls, base, is_buy=True, gates=g, **kw)
    _sc, lc = runner(s, l, tape.copy(), deposit=10_000.0, stop_out_level_percent=50.0)
    return l, lc


def _four(base, tape, **kw):
    """{driver: (buy engine, its cycles)}: slow and fast single-side, slow and fast interleaved (SELL side silent)."""
    out = {"slow-single": _run_single(TickGridEngine, base, tape, **kw),
           "fast-single": _run_single(VEC, base, tape, **kw),
           "slow-il": _run_il(TickGridEngine, run_interleaved, base, tape, **kw),
           "fast-il": _run_il(VEC, run_interleaved_fast, base, tape, **kw)}
    return out


def _key(cycles):
    return [(c.levels, str(c.open_time), str(c.close_time), c.close_reason, round(float(c.profit), 6), c.closed)
            for c in cycles]


def _short(cycles):
    """(levels, close time of day, reason, profit, closed) - the form the review prints."""
    return [(c.levels, (str(c.close_time)[11:19] if c.closed else ""), c.close_reason,
             round(float(c.profit), 2), c.closed) for c in cycles]


# =====================================================================================================
# R1 - the idle re-alignment of the op_stop ladder
# =====================================================================================================
#
# The scene is the T-085 FILL_SCENE of tests/test_pending_alignment_gate.py: a 401-point gap seats THREE rungs
# (lvl 2/3/4); tick 2 fills the deepest (lvl 4); the first idle tick afterwards re-aligns the two that remain
# (1.0809 / 1.0709 -> 1.0812 / 1.0712) and the latch _last_order_stop_count holds that; tick 6 fills lvl 3 and the
# next idle tick aligns again. The reference does it on the first idle tick after each fill; the fast walk used to
# skip those ticks.

R1_BASE = dict(lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0, multi_lots_level1=2,
               multi_lots_factor=1.4, multi_lots_level2=0, max_lot=0.0, mult_stop=0, max_open_orders=10,
               vol_candle_max_size=0, gap_control="op_stop", max_spread=5, gap_max_order_stop=3)
R1_T0 = pd.Timestamp("2025-01-01 00:00:00")
R1_FILL = [(1.0999, 1.1001), (1.0598, 1.0600), (1.0610, 1.0612), (1.0625, 1.0627), (1.0625, 1.0627),
           (1.0625, 1.0627), (1.0710, 1.0712), (1.0710, 1.0712), (1.0710, 1.0712)]


def _r1_tape(rows):
    return pd.DataFrame([(R1_T0 + pd.Timedelta(seconds=i), b, a) for i, (b, a) in enumerate(rows)],
                        columns=["time", "bid", "ask"])


def _book(eng):
    """Everything an alignment can move: the live orders, the pending rungs and the latch."""
    return ([(o.lvl, round(float(o.open_price), 5)) for o in eng.orders],
            [(p.lvl, round(float(p.price), 5)) for p in eng.pending_stops],
            int(eng._last_order_stop_count))


@pytest.mark.parametrize("upto", [3, 4, 5, 6, 7, 8, 9])
def test_r1_the_end_state_does_not_depend_on_where_the_tape_ends(upto):
    """The fast walk visits a tick when it is the LAST of the tape whatever the candidates say, so it used to look
    right on a tape that ended on the idle tick (5, 8 ticks) and wrong on every longer one (6, 7, 9): the rungs
    stayed at 1.0809 / 1.0709 with the latch at 0. Every prefix must agree with the reference, on both fast drivers."""
    tape = _r1_tape(R1_FILL[:upto])
    slow, _ = _run_single(TickGridEngine, R1_BASE, tape)
    fast, _ = _run_single(VEC, R1_BASE, tape)
    assert _book(fast) == _book(slow), "single-side walk, %d ticks" % upto
    il, _ = _run_il(VEC, run_interleaved_fast, R1_BASE, tape)
    assert _book(il) == _book(slow), "interleaved driver, %d ticks" % upto


def test_r1_the_fill_scene_is_not_vacuous():
    """Control of the scene: the reference aligns on the first idle tick after the fill (rungs 1.0812 / 1.0712, latch 2)
    and the fast walk is asked about it - without this the tests above could pass on a tape that never aligns."""
    tape = _r1_tape(R1_FILL[:6])
    slow, _ = _run_single(TickGridEngine, R1_BASE, tape)
    assert _book(slow) == ([(1, 1.1001), (4, 1.0612)], [(2, 1.0812), (3, 1.0712)], 2)


# the aligned rung #2 sits at 1.0812, the unaligned one at 1.0809: an ask of 1.0810 fills ONLY the unaligned one
R1_MONEY = R1_FILL + [(1.0808, 1.0810)] * 3 + [(1.0780, 1.0782)] * 3


def test_r1_a_rung_the_reference_moved_fills_nothing_in_the_fast_walks():
    """THE MONEY OF IT. The fast walk left rung #2 at 1.0809 and filled it at 1.0810, a knee the reference (rung at
    1.0812) never opened: the first cycle came back with 4 levels and +58.50 instead of 3 levels and +58.70, and every
    cycle after it is a different path."""
    tape = _r1_tape(R1_MONEY)
    out = _four(R1_BASE, tape)
    slow = _key(out["slow-single"][1])
    assert _short(out["slow-single"][1])[0][:4] == (3, "00:00:09", "tp", 58.7), "the scene lost its premise"
    for name in ("fast-single", "slow-il", "fast-il"):
        assert _key(out[name][1]) == slow, name
        assert _book(out[name][0]) == _book(out["slow-single"][0]), name


@pytest.mark.parametrize("rows_name", ["fill-6", "fill-7", "money"])
def test_r1_the_two_sided_interleaved_run_is_no_exception(rows_name):
    """The farm's own shape: BOTH sides trade on one account. A flat, openable side makes the fast driver visit every
    tick, which hides R1; a side that already holds a basket does not - on this scene the SELL side opens on tick 0 and
    sits - so the lost alignment shows here too, and the fixed driver has to equal the reference with both sides on."""
    rows = {"fill-6": R1_FILL[:6], "fill-7": R1_FILL[:7], "money": R1_MONEY}[rows_name]
    tape = _r1_tape(rows)
    slow, sc = _run_il(TickGridEngine, run_interleaved, R1_BASE, tape, quiet_sell=False)
    fast, fc = _run_il(VEC, run_interleaved_fast, R1_BASE, tape, quiet_sell=False)
    assert _key(fc) == _key(sc)
    assert _book(fast) == _book(slow)


def _r1_review_tape(seed, n=2500):
    """The tape of the review's R1 reproduction (random-walk with gap shocks), verbatim."""
    r = np.random.default_rng(seed)
    st = r.normal(0, 0.6, n) * PIP
    k = r.random(n) < 0.004
    st[k] += r.choice([-1, 1], k.sum()) * r.uniform(15, 80, k.sum()) * PIP
    t = pd.Timestamp("2025-01-06") + pd.to_timedelta(np.cumsum(r.choice([1, 5, 15, 30, 60], n)), unit="s")
    bid = 1.1 + np.cumsum(st)
    return pd.DataFrame({"time": t, "bid": bid, "ask": bid + 2 * PIP})


R1_REVIEW_BASE = dict(lots=0.01, grid_step=10, take_proffit=15, multi_lots_level1=2, multi_lots_factor=1.4,
                      mult_stop=0, max_lot=0.0, max_open_orders=12, vol_candle_max_size=0, max_spread=30,
                      take_profit_control_timing=0, gap_control="op_stop")


@pytest.mark.parametrize("seed", [0, 6, 18, 34, 1, 2, 3, 4])
def test_r1_the_review_tapes_no_longer_split(seed):
    """Seeds 0, 6, 18 and 34 split slow against fast in the review (max realized difference 9.78); 1-4 never did. The
    four paths must agree to the field."""
    tape = _r1_review_tape(seed)
    slow, sc = _run_single(TickGridEngine, R1_REVIEW_BASE, tape)
    fast, fc = _run_single(VEC, R1_REVIEW_BASE, tape)
    assert _key(fc) == _key(sc)
    assert round(fast.realized_total, 6) == round(slow.realized_total, 6)


def test_r1_the_predicate_is_the_state_test_of_the_reference_method(monkeypatch):
    """_idle_align_due is a COPY of the early-return tests of _maybe_align_on_idle (kept beside it, the reference body
    untouched so the per-tick cost of every run is unchanged). The copy must not drift: on every state of the fill scene
    it answers True exactly when the reference method goes on to align."""
    for upto in range(1, len(R1_FILL) + 1):
        eng, _ = _run_single(TickGridEngine, R1_BASE, _r1_tape(R1_FILL[:upto]))
        due = eng._idle_align_due()
        calls = []
        real = TickGridEngine._align_pending_stops

        def spy(self, time, _real=real, _calls=calls):
            _calls.append(time)
            return _real(self, time)

        monkeypatch.setattr(TickGridEngine, "_align_pending_stops", spy)
        eng._maybe_align_on_idle(R1_T0 + pd.Timedelta(seconds=upto))
        monkeypatch.setattr(TickGridEngine, "_align_pending_stops", real)
        assert due == bool(calls), "prefix of %d ticks: predicate %s, method aligned %s" % (upto, due, bool(calls))


@pytest.mark.parametrize("other", ["no_gap", "inc_lot"])
def test_r1_the_predicate_follows_gap_control(other, monkeypatch):
    """The first of the four tests of the reference method: a ladder state under another gap control (a schedule row, a
    carried-over state) is not due, and the reference does not align there either."""
    eng, _ = _run_single(TickGridEngine, R1_BASE, _r1_tape(R1_FILL[:3]))
    assert eng._idle_align_due() is True
    eng.settings.gap_control = other
    assert eng._idle_align_due() is False
    calls = []
    real = TickGridEngine._align_pending_stops
    monkeypatch.setattr(TickGridEngine, "_align_pending_stops",
                        lambda self, time: (calls.append(time), real(self, time))[1])
    eng._maybe_align_on_idle(R1_T0 + pd.Timedelta(seconds=3))
    assert calls == []


def test_r1_the_predicate_is_true_in_the_scene_and_clears_when_the_alignment_ran():
    """The two states that matter: right after the fill of the deepest rung (due) and after the idle alignment (not
    due). A predicate that were always False would pass the agreement test on a scene without a due state."""
    before, _ = _run_single(TickGridEngine, R1_BASE, _r1_tape(R1_FILL[:3]))
    assert before._idle_align_due() is True
    after, _ = _run_single(TickGridEngine, R1_BASE, _r1_tape(R1_FILL[:6]))
    assert after._idle_align_due() is False


# =====================================================================================================
# R2 - the "Invalid stops" countdown in the fast interleaved driver
# =====================================================================================================
#
# FALLBACK scene of tests/test_t514_riskoff.py: four BUY knees at the asks 1.1002 / 1.0990 / 1.0978 / 1.0966; with the
# level-1 take correction at -14 pips the fourth add puts the take (1.0962) at or under the bid (1.0964): the add that
# is made arms the fallback (stage 2). The reference closes the basket two ticks later, on tick 5.

FB_BASE = dict(lots=0.01, grid_step=10, mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
               max_spread=30)
FB_TAKE = dict(take_proffit=20, take_proffit_level1=2, take_proffit_level1_corr=-14, tp_type="tp_avg",
               multi_lots_level1=0, multi_lots_factor=1.0, take_profit_control_timing=0)
FB_T0 = pd.Timestamp("2025-01-06 00:00:00")      # Monday
FB_TICK = 30


def _fb_tape(prices):
    return pd.DataFrame({"time": [FB_T0 + pd.Timedelta(seconds=FB_TICK * k) for k in range(len(prices))],
                         "bid": prices, "ask": [round(p + 2 * PIP, 5) for p in prices]})


def _fb_tstr(tape, i):
    return str(tape["time"].values[i])


FB_FALL = [1.1000, 1.0988, 1.0976, 1.0964]
# a 10-pip move on tick 6: the booked loss shows WHICH tick the forced close took
R2_TAPE = _fb_tape(FB_FALL + [1.0955, 1.0955, 1.0945] + [1.0945] * 12)


def test_r2_the_scene_arms_the_fallback_on_the_add():
    """Control: after four ticks the book is four knees and the add armed the countdown; the reference closes by itself."""
    pre, _ = _run_single(TickGridEngine, FB_BASE, R2_TAPE.iloc[:4], **FB_TAKE)
    assert len(pre.orders) == 4 and pre._tp_invalid_stage == 2, "the add did not arm the fallback: the scene is vacuous"
    _eng, cyc = _run_single(TickGridEngine, FB_BASE, R2_TAPE, **FB_TAKE)
    assert cyc[0].close_reason == "tp" and str(cyc[0].close_time) == _fb_tstr(R2_TAPE, 5)


def test_r2_the_fast_interleaved_driver_closes_on_the_reference_tick():
    """Red before the fix: the countdown is decremented once per VISITED tick, the walk did not ask for the next tick
    while it ran, and the forced close landed on tick 6 at -15.6 instead of tick 5 at -11.6."""
    _s, slow = _run_il(TickGridEngine, run_interleaved, FB_BASE, R2_TAPE, **FB_TAKE)
    _f, fast = _run_il(VEC, run_interleaved_fast, FB_BASE, R2_TAPE, **FB_TAKE)
    assert _short(slow)[0] == (4, "00:02:30", "tp", -11.6, True), _short(slow)
    assert _key(fast) == _key(slow), "fast-il %s against slow-il %s" % (_short(fast), _short(slow))


def test_r2_the_same_scene_with_both_sides_trading():
    """The two-sided shape (the SELL side trades the same fall). Only a FLAT, openable side makes the walk visit every
    tick - a side that already holds a basket does not - so the countdown was lost here as well; both drivers must
    agree with the reference. (Why the review's R2 never showed on the lab's cards is another fact: no champion arms
    the fallback at all.)"""
    _s, slow = _run_il(TickGridEngine, run_interleaved, FB_BASE, R2_TAPE, quiet_sell=False, **FB_TAKE)
    _f, fast = _run_il(VEC, run_interleaved_fast, FB_BASE, R2_TAPE, quiet_sell=False, **FB_TAKE)
    assert _key(fast) == _key(slow)


def test_r2_the_candidate_of_the_walk_asks_for_the_countdown():
    """Source pin of the clause (the T-514 file does the same for its candidates): the orders branch of the side walk
    must return the current tick while the countdown runs."""
    import inspect
    from python_bridge.engine.tick_core_fast_interleaved import _SideWalk
    assert "_tp_invalid_stage" in inspect.getsource(_SideWalk.candidate)


# =====================================================================================================
# R3 - a drain ends the old take's fallback (mode H and the T-351 partial exit: one node)
# =====================================================================================================

R3_H = dict(riskoff_windows=[["2025-01-06T00:00:00", "2025-01-07T00:00:00"]], riskoff_book_lots=0.04,
            riskoff_keep_lots=0.02)
R3_T351 = dict(partial_exit_close_deepest=2, partial_exit_at_level=4)
# the review's scene: the 4th knee makes the book 0.04 lots (heavy) AND arms the fallback; the drain fires on the next
# tick (tick 4, 00:02:00) with the countdown half run; the survivors' fresh take is 1.1002, far above the bid 1.0955
R3_TAPE = _fb_tape(FB_FALL + [1.0955, 1.0955] + list(np.round(np.linspace(1.0957, 1.1010, 40), 5)))
R3_EXPECT = [(4, "00:20:00", "tp", -1.96, True), (1, "", None, 0.48, False)]


@pytest.mark.parametrize("lever", [R3_H, R3_T351], ids=["riskoff-H", "t351-depth"])
def test_r3_the_survivors_keep_their_take_and_close_on_it(lever):
    """The survivors are NOT force-closed a tick after the drain. Red before the fix: slow closed them on tick 5 as "tp"
    (-11.6), the fast single-side walk (which never arms the fallback) closed them on their take (-1.96), and the two
    interleaved drivers parted again over R2."""
    out = _four(FB_BASE, R3_TAPE, **dict(FB_TAKE, **lever))
    for name, (_eng, cyc) in out.items():
        assert _short(cyc) == R3_EXPECT, "%s: %s" % (name, _short(cyc))


@pytest.mark.parametrize("lever", [R3_H, R3_T351], ids=["riskoff-H", "t351-depth"])
def test_r3_the_drain_leaves_the_fallback_idle(lever):
    """State after the drain tick: no countdown, no stranded reopen flag, and the survivors' take is where a valid take
    sits (above the bid for a BUY)."""
    pre, _ = _run_single(TickGridEngine, FB_BASE, R3_TAPE.iloc[:4], **dict(FB_TAKE, **lever))
    assert pre._tp_invalid_stage == 2 and len(pre.orders) == 4, "the add did not arm the fallback: the scene is vacuous"
    eng, _ = _run_single(TickGridEngine, FB_BASE, R3_TAPE.iloc[:5], **dict(FB_TAKE, **lever))
    assert [o.lvl for o in eng.orders] == [1, 2], "the drain did not fire on tick 4: the scene is vacuous"
    assert eng._tp_invalid_stage == 0 and eng._suppress_reopen_once is False
    assert eng._tp_price(1.0955) > 1.0955


R3_BREAK = [(2, 3)]        # the trade session is closed 00:02-00:03: ticks 4 and 5 of the scene
# the break refuses the drain on ticks 4 and 5 and the fallback's forced close on tick 5, which STRANDS the reopen flag;
# the drain lands on tick 6 (the first session tick); the survivors take their profit on tick 7 (bid 1.1010)
R3_FLAG_TAPE = _fb_tape(FB_FALL + [1.0955] * 3 + [1.1010] * 4 + [1.0990] * 6)


@pytest.mark.parametrize("lever", [R3_H, R3_T351], ids=["riskoff-H", "t351-depth"])
def test_r3_the_drain_clears_a_reopen_suppression_the_trade_break_stranded(lever):
    """The survivors close on THEIR take on tick 7, a take close being a server close: the next knee has to open on that
    same tick. The stranded flag (set when the fallback fired and the break refused the close) would push it to tick 8."""
    kw = dict(FB_TAKE, **lever)
    pre, _ = _run_single(TickGridEngine, FB_BASE, R3_FLAG_TAPE.iloc[:6], trade_windows=R3_BREAK, **kw)
    assert pre._suppress_reopen_once is True and pre._tp_invalid_stage == 0 and len(pre.orders) == 4, (
        "the scene is vacuous: the break did not strand the flag")
    for name, (_eng, cyc) in {
            "slow-single": _run_single(TickGridEngine, FB_BASE, R3_FLAG_TAPE, trade_windows=R3_BREAK, **kw),
            "fast-single": _run_single(VEC, FB_BASE, R3_FLAG_TAPE, trade_windows=R3_BREAK, **kw),
            "slow-il": _run_il(TickGridEngine, run_interleaved, FB_BASE, R3_FLAG_TAPE, trade_windows=R3_BREAK, **kw),
            "fast-il": _run_il(VEC, run_interleaved_fast, FB_BASE, R3_FLAG_TAPE, trade_windows=R3_BREAK, **kw)}.items():
        assert cyc[0].close_reason == "tp" and str(cyc[0].close_time) == _fb_tstr(R3_FLAG_TAPE, 7), (name, _short(cyc))
        assert str(cyc[1].open_time) == _fb_tstr(R3_FLAG_TAPE, 7), (
            "%s: the next knee did not reopen on the take's own tick (%s)" % (name, cyc[1].open_time))


def test_r3_a_drain_that_did_not_fire_leaves_the_fallback_alone():
    """The reset belongs to a drain that FIRED. With the book below the trigger there is no drain and the countdown of
    the add must run exactly as before (the fallback is the verified EA path of task #105)."""
    kw = dict(FB_TAKE, riskoff_windows=R3_H["riskoff_windows"], riskoff_book_lots=0.06, riskoff_keep_lots=0.02)
    eng, cyc = _run_single(TickGridEngine, FB_BASE, R3_TAPE, **kw)
    assert cyc[0].close_reason == "tp" and str(cyc[0].close_time) == _fb_tstr(R3_TAPE, 5), _short(cyc)
    assert eng.riskoff_fired_drain == 0


# =====================================================================================================
# R4 - a stored result is reusable for a lever config only if it says the lever ran
# =====================================================================================================

LEVER_CFG = {"grid_step_base_pips_buy": 20, "take_proffit_base_pips_buy": 10, "lots_base_buy": 0.1,
             "riskoff_windows": [["2025-01-06T01:30:00", "2025-01-06T04:00:00"]],
             "riskoff_book_lots_base_buy": 0.5}
PLAIN_CFG = {"grid_step_base_pips_buy": 20, "take_proffit_base_pips_buy": 10, "lots_base_buy": 0.1}
WINDOW = ("2025-01-06", "2025-01-08")


def test_r4_the_marker_predicate():
    from python_bridge.catalog.fingerprint import lever_marker_missing
    stale = {"input_fp": "x", "payload": {"metrics": {"net_profit": 1.0}, "cycles": []}}
    live = {"input_fp": "x", "payload": {"metrics": {}, "riskoff_stats": {"armed": {"buy": True, "sell": False}}}}
    assert lever_marker_missing(LEVER_CFG, stale) is True
    assert lever_marker_missing(LEVER_CFG, live) is False
    # the marker key may sit on the stored dict itself (a catalog test_run)
    assert lever_marker_missing(LEVER_CFG, {"riskoff_stats": {}}) is False
    # a config that does not ask for the lever never needs it
    assert lever_marker_missing(PLAIN_CFG, stale) is False
    assert lever_marker_missing({}, stale) is False
    assert lever_marker_missing(None, stale) is False
    # a half-set neutral config is not "asking": zero thresholds, empty windows
    assert lever_marker_missing(dict(PLAIN_CFG, riskoff_windows=[], riskoff_book_lots_base_buy=0.0), stale) is False


def _card_dir(tmp_path, fp, payload):
    d = tmp_path / "cards"
    d.mkdir()
    with open(d / "arm.json", "w", encoding="utf-8") as f:
        json.dump({"study": "t", "key": "arm", "symbol": "EURUSD", "window": list(WINDOW), "worker_flags": [],
                   "payload": payload, "input_fp": fp}, f)
    return str(d)


def test_r4_study_resume_refuses_a_lever_card_without_riskoff_stats(tmp_path):
    """Red before the fix: the fingerprint of the stale card matches (it was stored under the lever-ON key), the payload
    has no riskoff_stats, and the resume answered 'reuse'."""
    from python_bridge.study import _resume_refusal, card_fingerprint
    fp = card_fingerprint("EURUSD", LEVER_CFG, *WINDOW, [])
    stale = _card_dir(tmp_path, fp, {"metrics": {"net_profit": 1.0}, "cycles": []})
    why = _resume_refusal(stale, "arm", fp, LEVER_CFG)
    assert why and "riskoff_stats" in why, why


def test_r4_study_resume_reuses_a_lever_card_that_carries_the_marker(tmp_path):
    from python_bridge.study import _resume_refusal, card_fingerprint
    fp = card_fingerprint("EURUSD", LEVER_CFG, *WINDOW, [])
    good = _card_dir(tmp_path, fp, {"metrics": {}, "cycles": [], "riskoff_stats": {"armed": {"buy": True}}})
    assert _resume_refusal(good, "arm", fp, LEVER_CFG) is None


def test_r4_study_resume_of_an_ordinary_card_is_untouched(tmp_path):
    """No lever in the config: the new clause never applies, with or without the cfg argument."""
    from python_bridge.study import _resume_refusal, card_fingerprint
    fp = card_fingerprint("EURUSD", PLAIN_CFG, *WINDOW, [])
    plain = _card_dir(tmp_path, fp, {"metrics": {}, "cycles": []})
    assert _resume_refusal(plain, "arm", fp, PLAIN_CFG) is None
    assert _resume_refusal(plain, "arm", fp) is None


def test_r4_both_study_dispatchers_pass_the_config_to_the_refusal(tmp_path, monkeypatch):
    """The two call sites (dispatch_configs, dispatch_multi_symbol) must hand the job's config to the predicate - the
    card does not store it - so a stale lever card is refused loudly there, before any worker is asked."""
    import python_bridge.study as study
    monkeypatch.setattr(study, "clamp_window_to_cache", lambda symbol, date_from, date_to, clamp=True: date_to)
    fp = study.card_fingerprint("EURUSD", LEVER_CFG, *WINDOW, [])
    cat = _card_dir(tmp_path, fp, {"metrics": {"net_profit": 1.0}, "cycles": []})
    res, refused = study.dispatch_configs("t523", {"arm": dict(LEVER_CFG)}, "EURUSD", WINDOW[0], WINDOW[1], [], cat,
                                          remote=False, clamp_to_cache=False)
    assert res == {} and "arm" in refused and "riskoff_stats" in refused["arm"], refused
    res2, failed = study.dispatch_multi_symbol("t523", {"arm": ("EURUSD", dict(LEVER_CFG))}, WINDOW[0], WINDOW[1], [],
                                               cat)
    assert res2 == {} and "arm" in failed and "riskoff_stats" in failed["arm"], failed


class _FakeCatalog:
    """The three calls find_reusable_result makes: find_by_param_hash, get_document and (through is_fresh) query."""

    def __init__(self, test_run):
        self.doc = {"test_runs": [test_run]}

    def find_by_param_hash(self, config):
        return ["run1"]

    def get_document(self, run_id):
        return self.doc

    def query(self, sql, params):
        return pd.DataFrame({"latest_period_end": [str(pd.Timestamp.now().date())]})


def test_r4_find_reusable_result_requires_the_marker_for_a_lever_config():
    from python_bridge.catalog.fingerprint import FP_KEY
    from python_bridge.catalog.freshness import find_reusable_result
    base_run = {"engine": "python", "period": list(WINDOW), FP_KEY: "FP", "net_profit": 1.0}
    assert find_reusable_result(_FakeCatalog(base_run), PLAIN_CFG, WINDOW, fingerprint="FP") is not None
    assert find_reusable_result(_FakeCatalog(base_run), LEVER_CFG, WINDOW, fingerprint="FP") is None
    marked = dict(base_run, riskoff_stats={"armed": {"buy": True}})
    assert find_reusable_result(_FakeCatalog(marked), LEVER_CFG, WINDOW, fingerprint="FP") is not None


# =====================================================================================================
# R5 - the timezone guard sees an hour-only bound
# =====================================================================================================

@pytest.mark.parametrize("bad", ["2025-01-06T04+0300", "2025-01-06T04-05", "2025-01-06 04Z", "2025-01-06T04:10+03",
                                 "2025-01-06T04:10:00-05:00"])
def test_r5_a_bound_with_an_offset_is_refused_even_without_minutes(bad):
    with pytest.raises(ValueError):
        riskoff.parse_instant(bad)
    assert riskoff.window_problems([[bad, "2025-01-06T23:00:00"]])


@pytest.mark.parametrize("good", ["2025-01-06", "2025-01-06T04", "2025-01-06 04:10", "2025-01-06T04:10:00.123",
                                  "2025-01-06T04:10:00"])
def test_r5_naive_bounds_still_pass(good):
    out = riskoff.parse_instant(good)
    assert not np.isnat(out)
