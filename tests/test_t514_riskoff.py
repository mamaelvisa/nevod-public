# -*- coding: utf-8 -*-
"""T-514: SELECTIVE RISK-OFF - the engine lever driven by a causal per-day gate.

A list of [start, end) windows (riskoff_windows) is the gate; while it is on AND a
side's live open volume has reached riskoff_book_lots, the side performs ONE
reaction. keep == 0 is mode F (flatten: the whole side closes at market, cycle
close_reason "riskoff"); keep > 0 is mode H (drain: the outermost knees close until
the open volume is <= keep, through the T-351 machinery).

Every test here guards an INSTRUMENT, not arithmetic, so the whole file carries the
guard marker - an instrument nothing calls is the same as no instrument. What is
pinned, and the incident class each item answers:

  * OFF IS INERT, BYTE FOR BYTE, on every driver (slow, fast single-side, slow and
    fast interleaved), against the run that never mentions the fields - and the
    machinery is never even ENTERED while off (the T-351 lesson: "looks inert" is
    not "is inert").
  * ARMED WITH NO GATE EQUALS OFF. A threshold with an empty window list, and a
    window list with a zero threshold, trade exactly like the control.
  * THE REACTION IS WHAT THE SPEC SAYS, checked against first principles and not
    against another run of the same code: the flatten realizes the floating of the
    book the OFF run held at that tick; the drain closes exactly the outermost
    knees down to keep; the survivors keep their take; the adds do not re-buy.
  * THE WALKS SEE THE LEVER. T-362 (the age close) skipped the vectorized walks and
    that became the T-477 incident, where a config came back as a copy of its own
    control. Slow, fast single-side and both interleaved drivers must agree - in
    plain mode and in the pending-ladder mode, with and without a trade break.
  * THE GATE IS A STATE PREDICATE. A window that opens on a light book never fires;
    a book that turns heavy inside the window fires right after the add. A window is
    half-open (the tick AT its end is outside), a window without a tick changes
    nothing, two windows in sequence fire once each (an add inside the first, an
    opening on a heavy book for the second), and the age close wins a same-tick tie.
  * THE FLATTEN LEAVES A FLAT SIDE IN EVERY RESPECT (independent review, concern 2):
    the "Invalid stops" fallback armed by the add that made the book heavy, and a
    reopen suppression stranded by a trade break, die with the basket - otherwise the
    next basket's first knee is force-closed a tick after its birth.
  * THE TRADE BREAK IS MODELED: the reaction is refused inside the symbol's break and
    lands on the first in-session tick.
  * CARRY-OVER CONTINUES THE LEVER (the ladder floor rides in the T-351 tuple).
  * LIVE REFUSES, static mode zeroes, validate() refuses a half-set config and a book
    below four first lots of the armed side (the churn floor).
"""
import dataclasses
import hashlib
import inspect

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine import riskoff
from python_bridge.engine.basket_state import apply_side_state, export_side_state
from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.curves import curve_arrays
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import (EngineSettings, riskoff_fields_set)
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-06 00:00:00")        # Monday
TICK_SEC = 30
VEC = VectorizedTickGridEngine


# --- scaffolding ---------------------------------------------------------------

def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy=True, cls=TickGridEngine, gates=None, trade_windows=None,
            costs=False, **overrides):
    kw = {}
    if costs:
        kw = dict(swap_settings=SwapSettings(), commission_settings=CommissionSettings())
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates, trade_closed_windows=trade_windows,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), **kw)


def _tape(down_ticks=900, flat_ticks=400, up_ticks=1800, step_pips=0.25, sign=-1):
    """A smooth fall (sign=-1; a rise for sign=+1, the SELL side's mirror), a
    shelf, then a full return: the ladder gets deep, the lever has time to act,
    and the basket then has time to close on its take."""
    rows, sec, px = [], 0, 1.1000
    for _ in range(down_ticks):
        px += sign * step_pips * PIP
        rows.append((sec, px)); sec += TICK_SEC
    for _ in range(flat_ticks):
        rows.append((sec, px)); sec += TICK_SEC
    for _ in range(up_ticks):
        px -= sign * step_pips * PIP
        rows.append((sec, px)); sec += TICK_SEC
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=s), b, b + 2 * PIP) for s, b in rows],
        columns=["time", "bid", "ask"])


def _gap_tape():
    """A shallow dive, a 120-pip GAP (arms the op_stop pending ladder), a long slow
    descent: the lever has to act while the pending machinery is live, i.e.
    through _pending_skip_candidate and the shared _pending_mode_step."""
    rows, s, px = [(0, 1.1000)], TICK_SEC, 1.1000
    for _ in range(60):
        px -= 0.25 * PIP
        rows.append((s, px)); s += TICK_SEC
    px -= 120 * PIP
    rows.append((s, px)); s += TICK_SEC
    for _ in range(1500):
        px -= 0.25 * PIP
        rows.append((s, px)); s += TICK_SEC
    for _ in range(200):
        rows.append((s, px)); s += TICK_SEC
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def _iso(tape, i):
    """Tick i's time as the ISO string a window is written in."""
    return str(tape["time"].values[i])[:19]


def _tstr(tape, i):
    """Tick i's time exactly as the engine prints it in cycles and events."""
    return str(tape["time"].values[i])


def _window(tape, first_tick, last_tick):
    return [[_iso(tape, first_tick), _iso(tape, last_tick)]]


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(float(c.profit), 9), c.closed, c.close_reason) for c in cycles]


def _steps(buf):
    """A margin/lot curve as the STEP FUNCTION it is: only the points where the
    value changes. The single-side fast run() anchors margin_curve with
    (times[0], 0.0) before anything opens and the reference loop does not - a
    pre-existing, harmless difference that a point-by-point comparison would
    misread as a divergence."""
    t, v = curve_arrays(buf)
    out, prev = [], 0.0
    for tt, xx in zip(t.tolist(), v.tolist()):
        xx = round(float(xx), 9)
        if xx != prev:
            out.append((tt, xx))
            prev = xx
    return out


def _float_curve(eng):
    _t, v = curve_arrays(eng.floating_pnl_curve)
    return np.asarray(v, dtype=float)


def _dump(eng, cycles) -> str:
    """Everything observable about a run, at full precision (no rounding):
    cycles, money, gate denials and the three curves."""
    lines = [repr(dataclasses.asdict(c)) for c in cycles]
    lines.append("realized %r swap %r commission %r"
                 % (eng.realized_total, eng.swap_paid, eng.commission_paid))
    lines.append("denials %r" % sorted(eng.gate_denials.items()))
    for name in ("floating_pnl_curve", "margin_curve", "lot_curve"):
        t, v = curve_arrays(getattr(eng, name))
        lines.append(name + " " + "|".join("%s %r" % (a, float(b))
                                           for a, b in zip(t.tolist(), v.tolist())))
    lines.append("orders %r" % [(o.lvl, o.open_price, o.lot) for o in eng.orders])
    return "\n".join(lines)


def _sha(text) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _run_single(is_buy, cls, tape, **kw):
    eng = _engine(is_buy=is_buy, cls=cls, **kw)
    return eng, eng.run(tape.copy())


def _run_il(cls, runner, tape, quiet_sell=False, **kw):
    """Both sides on one account. quiet_sell switches the SELL side's trading off
    (open_positions=False): a flat, openable side makes the fast driver visit EVERY
    tick, which would hide a missing candidate on the BUY side - a test of the
    driver's candidates needs the other side silent."""
    g = GateTimers()
    s = _engine(is_buy=False, cls=cls, gates=g,
                **dict(kw, **({"open_positions": False} if quiet_sell else {})))
    l = _engine(is_buy=True, cls=cls, gates=g, **kw)
    sc, lc = runner(s, l, tape.copy(), deposit=10_000.0, stop_out_level_percent=50.0)
    return s, l, sc, lc


def _four_drivers(tape, **over):
    """{driver: (buy engine, its cycles)} - one config on the slow and the fast
    single-side engines and on the slow and the fast interleaved drivers (the
    interleaved ones run both sides on one account; the SELL side is not looked at).
    Tape lengths in the tests that use this stay short: the interleaved pair is the
    expensive half."""
    out = {}
    for name, cls in (("slow-single", TickGridEngine), ("fast-single", VEC)):
        out[name] = _run_single(True, cls, tape, **over)
    for name, cls, runner in (("slow-il", TickGridEngine, run_interleaved),
                              ("fast-il", VEC, run_interleaved_fast)):
        _s, l, _sc, lc = _run_il(cls, runner, tape, **over)
        out[name] = (l, lc)
    return out


def _tick_index(tape, ts):
    """The index of the tick whose time is `ts` (a timestamp or an engine time string)."""
    return int(np.flatnonzero(tape["time"].values == np.datetime64(ts))[0])


def _assert_parity(slow, fast, slow_cycles, fast_cycles, label):
    assert _key(slow_cycles) == _key(fast_cycles), label + ": cycles diverged"
    assert slow.riskoff_events == fast.riskoff_events, label + ": events diverged"
    assert round(slow.realized_total, 6) == round(fast.realized_total, 6), label
    assert (slow.riskoff_fired_flatten, slow.riskoff_fired_drain) == \
        (fast.riskoff_fired_flatten, fast.riskoff_fired_drain), label
    assert _steps(slow.margin_curve) == _steps(fast.margin_curve), label + ": margin curve"
    assert _steps(slow.lot_curve) == _steps(fast.lot_curve), label + ": lot curve"
    a, b = _float_curve(slow), _float_curve(fast)
    assert len(a) == len(b), label + ": floating curve length"
    # 1e-6 is the INSTRUMENT's own limit: the fast engine rebuilds the floating from
    # a segment (lot sum, weighted price sum), the reference adds order by order, and
    # with the lever OFF they already differ by ~1e-9 (see test_t351_partial_exit).
    # The error this tolerance exists to catch is of another order - a tick that
    # records the POST-reaction floating is hundreds of units off.
    assert float(np.max(np.abs(a - b))) < 1e-6, label + ": floating curve"


# --- the scenario -------------------------------------------------------------
#
# Buy side on _tape(): the OFF ladder reaches 0.76 lots at tick ~448 (10 knees) and
# 1.14 lots at ~04:37. The gate window opens at tick 500 (04:10:00), when the book
# is heavy, and stays open through the rest of the fall, the shelf and the return.

K0 = 500                         # the tick the gate window opens on
BOOK = 0.76
KEEP = 0.22


def _scenario(mode, tape=None, **extra):
    tape = _tape() if tape is None else tape
    over = dict(riskoff_windows=_window(tape, K0, len(tape) - 1),
                riskoff_book_lots=BOOK, riskoff_keep_lots=(0.0 if mode == "F" else KEEP))
    over.update(extra)
    return tape, over


def _book_before(tape, tick, is_buy=True, **kw):
    """The OFF engine's open book as the tick-`tick` step finds it: the state after
    ticks 0..tick-1 (zero execution delay)."""
    eng = _engine(is_buy=is_buy, **kw)
    eng.run(tape.iloc[:tick].copy())
    return list(eng.orders)


# --- 1. OFF is inert, byte for byte ----------------------------------------------

_NOT_ARMED = {
    "defaults": dict(riskoff_windows=[], riskoff_book_lots=0.0, riskoff_keep_lots=0.0),
    # a threshold with no gate: nothing can ever open, so it must trade as the control
    "armed_empty_windows": dict(riskoff_windows=[], riskoff_book_lots=BOOK,
                                riskoff_keep_lots=0.0),
    "armed_empty_windows_drain": dict(riskoff_windows=[], riskoff_book_lots=BOOK,
                                      riskoff_keep_lots=KEEP),
    # a gate with no threshold: no side is armed, so it must trade as the control
    "windows_without_threshold": dict(
        riskoff_windows=[["2025-01-06T04:10:00", "2025-01-06T12:00:00"]],
        riskoff_book_lots=0.0, riskoff_keep_lots=0.0),
}

_DRIVERS = ("slow-single", "fast-single", "slow-interleaved", "fast-interleaved")


def _dumps(driver, tape, **kw):
    """{label: dump} for the sides this driver produces."""
    if driver in ("slow-single", "fast-single"):
        cls = TickGridEngine if driver == "slow-single" else VEC
        out = {}
        for is_buy in (True, False):
            eng, cyc = _run_single(is_buy, cls, tape, costs=True, **kw)
            out["buy" if is_buy else "sell"] = _dump(eng, cyc)
        return out
    cls, runner = ((TickGridEngine, run_interleaved) if driver == "slow-interleaved"
                   else (VEC, run_interleaved_fast))
    s, l, sc, lc = _run_il(cls, runner, tape, costs=True, **kw)
    return {"sell": _dump(s, sc), "buy": _dump(l, lc)}


@pytest.mark.parametrize("driver", _DRIVERS)
def test_off_is_byte_identical_to_a_run_that_never_mentions_the_fields(driver):
    """The control is an engine built WITHOUT the fields; each subject is built with
    them at a not-armed value (the defaults, a threshold with no gate, a gate with no
    threshold). Every observable byte must match - cycles, money, gate denials, the
    floating/margin/lot curves, the open book - on this driver, both sides, with swap
    and commission charged. A shorter tape than the scenarios use (the ladder still
    reaches the book threshold, so the armed-but-gateless variants are meaningful)."""
    tape = _tape(down_ticks=700, flat_ticks=100, up_ticks=900)
    control = _dumps(driver, tape)
    for side in control:
        assert "riskoff" not in control[side], "the control run closed a basket by risk-off"
    for name in sorted(_NOT_ARMED):
        subject = _dumps(driver, tape, **_NOT_ARMED[name])
        for side in control:
            assert _sha(control[side]) == _sha(subject[side]), (driver, name, side)


@pytest.mark.parametrize("driver", _DRIVERS)
def test_off_never_enters_the_machinery(driver, monkeypatch):
    """OFF must not merely LOOK inert: not one risk-off helper may run. A lever that
    is 'bit-identical when off' only because its work happens to net out is the
    class T-351's acceptance warned about. With the lever off every helper raises,
    and no driver may reach one."""
    def boom(*a, **k):
        raise AssertionError("risk-off machinery entered with the lever OFF")

    monkeypatch.setattr(riskoff, "compiled", boom)
    for name in ("_riskoff_volume", "_riskoff_heavy", "_riskoff_gate_on",
                 "_riskoff_drain_victims", "_riskoff_armed", "_riskoff_note"):
        monkeypatch.setattr(TickGridEngine, name, boom)
    dumps = _dumps(driver, _tape())
    assert dumps["buy"] and dumps["sell"]


@pytest.mark.parametrize("name", ["armed_empty_windows", "windows_without_threshold"])
def test_not_armed_modes_never_close_anything_by_riskoff(name):
    tape = _tape()
    eng, cyc = _run_single(True, TickGridEngine, tape, **_NOT_ARMED[name])
    assert not any(c.close_reason == "riskoff" for c in cyc)
    assert eng.riskoff_events == [] and eng.riskoff_fired_flatten == 0


# --- 3a. mode F: flatten ---------------------------------------------------------

def test_flatten_fires_once_at_the_window_start_and_realizes_the_floating():
    tape, over = _scenario("F")
    off_orders = _book_before(tape, K0)
    assert off_orders, "the scene is vacuous: no basket at the window start"
    book_lots = round(sum(o.lot for o in off_orders), 2)
    assert book_lots == BOOK, "the OFF ladder no longer holds %s lots at tick %d" % (BOOK, K0)

    eng, cyc = _run_single(True, TickGridEngine, tape, **over)

    # exactly one reaction, on the window's first tick
    assert eng.riskoff_fired_flatten == 1 and eng.riskoff_fired_drain == 0
    risk = [c for c in cyc if c.close_reason == "riskoff"]
    assert len(risk) == 1
    first = cyc[0]
    assert first is risk[0], "the flatten is not the first cycle"
    assert str(first.close_time) == _tstr(tape, K0), "not fired on the first tick of the window"
    assert first.closed and first.levels == len(off_orders)

    # the realized loss is the floating of THAT book at THAT tick's bid, to the cent
    bid = float(tape["bid"].iloc[K0])
    expected = sum((bid - o.open_price) * CONTRACT * o.lot for o in off_orders)
    assert expected < -100.0, "the scene is vacuous: the book is not losing"
    assert first.profit == pytest.approx(expected, abs=1e-6)

    # the event carries the same numbers
    assert len(eng.riskoff_events) == 1
    t, side, kind, before, after, pnl = eng.riskoff_events[0]
    assert (t, side, kind) == (_tstr(tape, K0), "buy", "flatten")
    assert before == pytest.approx(BOOK) and after == 0.0
    assert pnl == pytest.approx(expected, abs=1e-6)
    # a flatten is a cycle close: its time is the cycle's close_time, string for string
    assert t == str(first.close_time)

    # the grid restarts through the ordinary flat-side flow on the NEXT tick
    assert str(cyc[1].open_time) == _tstr(tape, K0 + 1)
    # and the lever fired ONCE only: the regrown ladder never got heavy again here
    assert len(cyc) > 3 and all(c.close_reason in ("tp", None) for c in cyc[1:])


def test_the_flatten_loses_a_same_tick_tie_with_the_take_in_every_driver():
    """A basket that can close on its take on the very tick the gate opens closes on
    the take. The tick is not fitted by hand: it is the tick the OFF run's first
    basket closes on, and the window opens exactly there with the book heavy."""
    tape = _tape()
    _off, off_cyc = _run_single(True, TickGridEngine, tape)
    take = off_cyc[0]
    assert take.closed and take.close_reason == "tp", "the scene is vacuous: no take close"
    tp_idx = int(np.flatnonzero(tape["time"].values == np.datetime64(take.close_time))[0])
    assert sum(o.lot for o in _book_before(tape, tp_idx)) >= BOOK, "the book is light at the take"
    over = dict(riskoff_windows=_window(tape, tp_idx, len(tape) - 1),
                riskoff_book_lots=BOOK, riskoff_keep_lots=0.0)
    for cls in (TickGridEngine, VEC):
        eng, cyc = _run_single(True, cls, tape, **over)
        assert cyc[0].close_reason == "tp", (cls.__name__, cyc[0].close_reason)
        assert str(cyc[0].close_time) == str(take.close_time)
        assert eng.riskoff_fired_flatten == 0, "the flatten pre-empted the take"
    for cls, runner in ((TickGridEngine, run_interleaved), (VEC, run_interleaved_fast)):
        _s, l, _sc, lc = _run_il(cls, runner, tape, **over)
        assert lc[0].close_reason == "tp" and l.riskoff_fired_flatten == 0, cls.__name__


def test_the_age_close_wins_a_same_tick_tie_with_the_flatten():
    """The second tie the flatten loses: a basket whose age deadline falls on the very
    tick the gate opens on a heavy book. The age close sits ahead of the flatten in
    the step, so the basket closes as "basket_age" and the flatten never sees a
    basket (the step returns). The tick is not fitted by hand: it is the tick the
    age-only run closes on, and the control proves the tie is real - without the age
    arm the flatten takes that very tick.

    Run on the drivers that EXECUTE the age close: the slow reference and the two
    interleaved drivers. The single-side fast walk does not (T-362 / T-477: run_one_trial
    refuses the lever there), so it is no witness for the order of the two."""
    tape = _tape(down_ticks=600, flat_ticks=20, up_ticks=0)
    age = dict(close_basket_at_age_hours=4.0)
    _a, age_cyc = _run_single(True, TickGridEngine, tape, **age)
    assert age_cyc[0].closed and age_cyc[0].close_reason == "basket_age", "the scene is vacuous"
    ka = _tick_index(tape, age_cyc[0].close_time)
    assert round(sum(o.lot for o in _book_before(tape, ka)), 2) >= BOOK, "the book is light at the deadline"
    over = dict(riskoff_windows=_window(tape, ka, len(tape) - 1), riskoff_book_lots=BOOK,
                riskoff_keep_lots=0.0)

    ctl, ctl_cyc = _run_single(True, TickGridEngine, tape, **over)
    assert ctl_cyc[0].close_reason == "riskoff" and str(ctl_cyc[0].close_time) == _tstr(tape, ka), (
        "without the age arm the flatten does not take this tick: the tie is not real")

    both = dict(over, **age)
    runs = {"slow-single": _run_single(True, TickGridEngine, tape, **both)}
    for name, cls, runner in (("slow-il", TickGridEngine, run_interleaved),
                              ("fast-il", VEC, run_interleaved_fast)):
        _s, l, _sc, lc = _run_il(cls, runner, tape, **both)
        runs[name] = (l, lc)
    for name, (eng, cyc) in runs.items():
        assert cyc[0].close_reason == "basket_age", (name, cyc[0].close_reason)
        assert str(cyc[0].close_time) == _tstr(tape, ka), name
        assert eng.riskoff_fired_flatten == 0 and eng.riskoff_events == [], (
            name, "the flatten fired on the tick the age close had already taken")
        assert eng.gate_denials.get("riskoff_market_closed", 0) == 0, name


def test_flatten_with_costs_realizes_the_floating_net_of_the_closing_costs():
    """With swap and commission on, the cycle's profit is the floating plus the
    order costs - and the event's pnl must be the same number, because it is the
    move of realized_total across the close, not a second computation."""
    tape, over = _scenario("F")
    eng, cyc = _run_single(True, TickGridEngine, tape, costs=True, **over)
    off = _engine(costs=True)
    off.run(tape.iloc[:K0].copy())
    bid = float(tape["bid"].iloc[K0])
    gross = sum((bid - o.open_price) * CONTRACT * o.lot for o in off.orders)
    assert cyc[0].close_reason == "riskoff"
    assert cyc[0].profit < gross, "the closing costs (commission + swap) were not charged"
    assert eng.riskoff_events[0][5] == pytest.approx(cyc[0].profit, abs=1e-9)


def test_flatten_on_the_sell_side_mirrors_the_buy_side():
    tape = _tape(sign=+1)
    off_orders = _book_before(tape, K0, is_buy=False)
    book = round(sum(o.lot for o in off_orders), 2)
    assert book >= 0.5, "the scene is vacuous: the SELL ladder is shallow at tick %d" % K0
    over = dict(riskoff_windows=_window(tape, K0, len(tape) - 1),
                riskoff_book_lots=book, riskoff_keep_lots=0.0)
    eng, cyc = _run_single(False, TickGridEngine, tape, **over)
    assert cyc[0].close_reason == "riskoff" and str(cyc[0].close_time) == _tstr(tape, K0)
    ask = float(tape["ask"].iloc[K0])
    expected = sum((o.open_price - ask) * CONTRACT * o.lot for o in off_orders)
    assert cyc[0].profit == pytest.approx(expected, abs=1e-6), "a SELL closes at the ask"
    assert eng.riskoff_events[0][1] == "sell"


# --- 3b. mode H: drain -----------------------------------------------------------

def _drain_expectation(orders, bid_or_ask, is_buy, keep):
    """The knees a drain must close - the outermost until the volume is <= keep -
    from the book alone, and the survivors."""
    ordered = sorted(orders, key=lambda o: o.lvl)
    units = sum(round(o.lot * 100) for o in ordered)
    k = len(ordered)
    while k > 1 and units / 100 > keep + 1e-9:
        units -= round(ordered[k - 1].lot * 100)
        k -= 1
    survivors, victims = ordered[:k], ordered[k:]
    if is_buy:
        pnl = sum((bid_or_ask - o.open_price) * CONTRACT * o.lot for o in victims)
    else:
        pnl = sum((o.open_price - bid_or_ask) * CONTRACT * o.lot for o in victims)
    return survivors, victims, pnl


def test_drain_closes_the_outermost_knees_down_to_keep():
    tape, over = _scenario("H")
    book_before = _book_before(tape, K0)
    bid = float(tape["bid"].iloc[K0])
    survivors, victims, pnl = _drain_expectation(book_before, bid, True, KEEP)
    assert victims and survivors, "the scene is vacuous"
    assert sum(o.lot for o in survivors) <= KEEP + 1e-9

    # the state right AFTER tick K0 (the step that fired): the survivors are exactly
    # the innermost knees, untouched
    eng = _engine(**over)
    eng.run(tape.iloc[:K0 + 1].copy())
    assert [(o.lvl, o.lot, o.open_price) for o in eng.orders] == \
        [(o.lvl, o.lot, o.open_price) for o in survivors]
    first = eng.riskoff_events[0]
    assert first[:3] == [_tstr(tape, K0), "buy", "drain"]
    assert first[3] == pytest.approx(BOOK) and first[4] == pytest.approx(
        round(sum(o.lot for o in survivors), 2))
    assert first[5] == pytest.approx(pnl, abs=1e-6)
    # the lever fired once and the deepest knee ever held is on the floor
    assert eng.riskoff_fired_drain == 1 and eng.riskoff_fired_flatten == 0
    assert eng._partial_exit_floor_lvl == max(o.lvl for o in victims)
    assert eng._partial_exit_floor_price == victims[-1].open_price
    # the T-351 counters are NOT touched: no age re-anchor, no post-exit take factor
    assert eng._partial_exit_count == 0 and eng._partial_exit_last_time is None


def test_drain_survivors_keep_their_take_and_adds_do_not_rebuy():
    tape, over = _scenario("H")
    eng = _engine(**over)
    seen = []
    orig = TickGridEngine._add_level

    def spy(self, time, price):
        floor = self._partial_exit_floor_price
        ok = orig(self, time, price)
        if ok:
            seen.append((time, price, floor))
        return ok

    TickGridEngine._add_level = spy
    try:
        cyc = eng.run(tape.copy())
    finally:
        TickGridEngine._add_level = orig
    assert eng.riskoff_fired_drain >= 1
    after_first = [s for s in seen if s[2] is not None]
    assert after_first, "no add after a drain: the scene does not test the floor"
    for time, price, floor in after_first:
        # a re-add may not sit at or above the rung the drain retired: the ladder
        # grows again only BEYOND the deepest knee ever held
        assert price < floor, "an add re-bought a retired knee: %r >= %r at %s" % (price, floor, time)
    # the take is the ordinary one: the T-351 post-exit factor never engaged
    assert eng._partial_exit_count == 0
    closed = [c for c in cyc if c.closed]
    assert closed and closed[0].close_reason == "tp", "the survivors did not close on their take"
    # the cycle books the drained knees: its levels count what the basket reached
    assert closed[0].levels >= 10


def test_drain_events_are_consistent_with_the_cycle_and_the_book():
    tape, over = _scenario("H")
    eng, cyc = _run_single(True, TickGridEngine, tape, **over)
    events = eng.riskoff_events
    assert len(events) == eng.riskoff_fired_drain >= 2
    for t, side, kind, before, after, pnl in events:
        assert (side, kind) == ("buy", "drain")
        assert before >= BOOK - 1e-9 and after <= KEEP + 1e-9 and after > 0.0
        assert pnl < 0.0          # the knees come off while the market is below them
    assert eng.riskoff_drained_lots == pytest.approx(
        sum(e[3] - e[4] for e in events), abs=1e-9)
    # the chunks plus the final live close make the basket's cycle profit
    basket = [c for c in cyc if c.closed][0]
    assert sum(e[5] for e in events) < basket.profit, "the survivors' close did not add profit"


def test_drain_never_empties_the_basket():
    """keep below the first knee's lot: the shallowest knee stays - an empty basket
    is mode F's job, selected by keep == 0, not a drain under another name."""
    tape = _tape()
    over = dict(riskoff_windows=_window(tape, K0, len(tape) - 1),
                riskoff_book_lots=BOOK, riskoff_keep_lots=0.005)
    eng = _engine(**over)
    eng.run(tape.iloc[:K0 + 1].copy())
    assert len(eng.orders) == 1 and eng.orders[0].lvl == 1
    assert eng.riskoff_fired_drain == 1 and eng.riskoff_fired_flatten == 0


# --- 4. slow / fast / interleaved parity -------------------------------------------

@pytest.mark.parametrize("mode", ["F", "H"])
def test_slow_and_fast_single_side_agree(mode):
    tape, over = _scenario(mode)
    slow, sc = _run_single(True, TickGridEngine, tape, **over)
    fast, fc = _run_single(True, VEC, tape, **over)
    assert slow.riskoff_fired_flatten + slow.riskoff_fired_drain >= 1, "the scene never fired"
    _assert_parity(slow, fast, sc, fc, "single-" + mode)


@pytest.mark.parametrize("mode", ["F", "H"])
@pytest.mark.slow
def test_slow_and_fast_interleaved_drivers_agree(mode):
    tape, over = _scenario(mode)
    s1, l1, sc1, lc1 = _run_il(TickGridEngine, run_interleaved, tape, **over)
    s2, l2, sc2, lc2 = _run_il(VEC, run_interleaved_fast, tape, **over)
    assert l1.riskoff_fired_flatten + l1.riskoff_fired_drain >= 1, "the scene never fired"
    _assert_parity(l1, l2, lc1, lc2, "il-buy-" + mode)
    _assert_parity(s1, s2, sc1, sc2, "il-sell-" + mode)


def _prices_tape(prices):
    return pd.DataFrame({"time": [T0 + pd.Timedelta(seconds=TICK_SEC * k) for k in range(len(prices))],
                         "bid": prices, "ask": [round(p + 2 * PIP, 5) for p in prices]})


@pytest.mark.parametrize("bounce_pips", [2.0, 3.0])
@pytest.mark.parametrize("lever", ["riskoff-drain", "t351-age-arm"])
def test_a_mid_interval_drain_makes_the_next_ct_deadline_a_genuine_evaluation(lever, bounce_pips):
    """THE ct_chain RESET - the cloud review's suspicion (rv-engine-2 section 5), made
    REAL by an adversarial tape, which is why this test exists.

    The single-side walk's ct shortcut says "the override decision is static between
    basket mutations", and a drain IS a basket mutation that does not end the interval.
    With tp_type "tp_avg" and a NEGATIVE tier correction the take pips of the ladder go
    negative past three knees, so the ct override is ON for a deep ladder and OFF for a
    shallow one: a drain from eight knees to three flips profit_on_tp from negative to
    positive. The reference loop re-decides at its next ct deadline and puts the take
    back on the tier average; the walk, with a stale chain, keeps the breakeven line
    (average plus the no-loss fixpips) - two pips further away. A bounce that ends
    BETWEEN the two lines closes the basket in the reference and not in the walk
    (bounce 2.0 pips), or closes it under another reason (3.0 pips: ct_noloss against
    tp). Measured on the whole 75-scenario grid: 60 diverged without the reset, 0 with
    it, for the risk-off drain AND for the T-351 age arm on the pre-change tree.

    The drain must fall in the MIDDLE of an interval (a time-driven trigger: a gate
    window start, or the T-351 age deadline) - the T-351 depth arm drains at the first
    tick after an add, where the chain is not yet established, and never met the case.
    The scene is built from the engine's own state, not fitted by hand: the tick of the
    eighth knee, the three survivors' average, and the bounce relative to it."""
    take = dict(take_proffit=5, take_proffit_level1=2, take_proffit_level1_corr=-2,
                tp_type="tp_avg", gap_control="no_gap")
    fall = [round(1.1 - 0.25 * PIP * k, 5) for k in range(1200)]
    off = _engine(**take)
    off.run(_prices_tape(fall))
    t, v = curve_arrays(off.lot_curve)
    steps = [(pd.Timestamp(a), round(float(b), 2)) for a, b in zip(t, v)]
    vol8, t8 = steps[7][1], steps[7][0]
    k = int((t8 - T0).total_seconds() // TICK_SEC) + 10          # ten ticks into the interval
    pre = _engine(**take)
    pre.run(_prices_tape(fall[:k]))
    survivors = list(pre.orders)[:3]
    assert len(pre.orders) >= 8, "the scene is vacuous: the ladder has no eight knees"
    avg3 = sum(o.open_price * o.lot for o in survivors) / sum(o.lot for o in survivors)
    prices = fall[:k + 5] + [round(avg3 + bounce_pips * PIP, 5)] * 3
    tape = _prices_tape(prices)
    if lever == "riskoff-drain":
        over = dict(riskoff_windows=[[_iso(tape, k), "2025-01-07T00:00:00"]],
                    riskoff_book_lots=vol8, riskoff_keep_lots=0.04)
    else:
        over = dict(partial_exit_close_deepest=5, partial_exit_after_hours=k * TICK_SEC / 3600.0)
    slow, sc = _run_single(True, TickGridEngine, tape, **take, **over)
    fast, fc = _run_single(True, VEC, tape, **take, **over)
    assert slow._fuse_closed_count >= 5 or sc[0].levels >= 8, "the lever never drained"
    assert sc[0].closed and sc[0].close_reason == "tp", (
        "the scene is vacuous: the reference does not close on the tier take", _key(sc)[:2])
    assert _key(sc) == _key(fc), ("the walk parts from the reference after a mid-interval "
                                  "drain - the ct_chain reset is missing", _key(sc)[:2], _key(fc)[:2])


@pytest.mark.parametrize("mode", ["F", "H"])
def test_the_interleaved_driver_visits_the_reaction_tick_itself(mode):
    """The fast interleaved driver steps only the ticks it VISITS. With the other
    side flat and openable it visits every tick, and a missing candidate on this
    side would hide behind that density - so the SELL side is switched off and the
    ct timer disabled (its 90 s deadlines are visits too), leaving the reaction
    tick to be reached only by the lever's own candidate. The event must land on the
    gate window's first tick, exactly as in the reference driver.

    The window opens at the SECOND tick of a minute (04:10:30): the driver also
    visits the first tick of every minute for the stop-out check, and a window that
    opened on such a tick would be reached by that visit and prove nothing about
    the lever's candidate."""
    tape, over = _scenario(mode, take_profit_control_timing=0)
    first = K0 + 1                                   # tick 501 = 04:10:30
    over["riskoff_windows"] = _window(tape, first, len(tape) - 1)
    assert _iso(tape, first) == "2025-01-06T04:10:30"
    s1, l1, sc1, lc1 = _run_il(TickGridEngine, run_interleaved, tape, quiet_sell=True, **over)
    s2, l2, sc2, lc2 = _run_il(VEC, run_interleaved_fast, tape, quiet_sell=True, **over)
    assert l1.riskoff_events, "the scene never fired"
    assert l1.riskoff_events[0][0] == _tstr(tape, first)
    assert l2.riskoff_events[0][0] == _tstr(tape, first), (
        "the fast interleaved driver did not visit the reaction tick: %r" % (l2.riskoff_events[:1],))
    _assert_parity(l1, l2, lc1, lc2, "il-quiet-" + mode)
    # the premise of the test: the SELL side really was silent
    assert s1.cycles == [] and s2.cycles == []


@pytest.mark.parametrize("mode", ["F", "H"])
def test_sell_side_parity_on_the_mirror_tape(mode):
    tape = _tape(sign=+1)
    book = round(sum(o.lot for o in _book_before(tape, K0, is_buy=False)), 2)
    over = dict(riskoff_windows=_window(tape, K0, len(tape) - 1), riskoff_book_lots=book,
                riskoff_keep_lots=(0.0 if mode == "F" else round(book * 0.3, 2)))
    slow, sc = _run_single(False, TickGridEngine, tape, **over)
    fast, fc = _run_single(False, VEC, tape, **over)
    assert slow.riskoff_fired_flatten + slow.riskoff_fired_drain >= 1
    _assert_parity(slow, fast, sc, fc, "sell-" + mode)


@pytest.mark.parametrize("mode", ["F", "H"])
def test_parity_with_costs_and_a_second_lever_in_the_same_slot(mode, monkeypatch):
    """The drain shares its slot (and the ladder floor) with T-351; both on at once
    must still agree between the engines, with swap and commission charged. The
    thresholds are chosen so BOTH levers act: T-351 drains one knee at eight live
    knees (before the gate window, and again inside it, in the same slot and ahead
    of the risk-off reaction), the risk-off book is 0.2 lots."""
    drains = []
    orig = TickGridEngine._force_close_order

    def spy(self, order, time, close_price, reason="stop_out"):
        drains.append(reason)
        return orig(self, order, time, close_price, reason=reason)

    monkeypatch.setattr(TickGridEngine, "_force_close_order", spy)
    tape, over = _scenario(mode, partial_exit_close_deepest=1, partial_exit_at_level=8)
    over["riskoff_book_lots"] = 0.2
    over["riskoff_keep_lots"] = 0.0 if mode == "F" else 0.05
    slow, sc = _run_single(True, TickGridEngine, tape, costs=True, **over)
    fast, fc = _run_single(True, VEC, tape, costs=True, **over)
    assert "partial_exit" in drains, "T-351 never drained: the scene tests one lever, not two"
    assert slow.riskoff_fired_flatten + slow.riskoff_fired_drain >= 1, "the risk-off lever never fired"
    _assert_parity(slow, fast, sc, fc, "both-levers-" + mode)


@pytest.mark.parametrize("mode", ["F", "H"])
def test_pending_ladder_mode_parity(mode, monkeypatch):
    """The lever acts while an op_stop gap ladder is live: the shared
    _pending_mode_step runs it, and the fast engines bound their skip through
    _pending_skip_candidate. The skip candidate must be CONSULTED (otherwise this is
    a parity test of a path that never ran) and the lever must fire inside it."""
    tape = _gap_tape()
    over = dict(riskoff_windows=_window(tape, 2, len(tape) - 1), riskoff_book_lots=0.15,
                riskoff_keep_lots=(0.0 if mode == "F" else 0.05),
                gap_control="op_stop", gap_max_order_stop=3)
    calls = []
    orig = VEC._pending_skip_candidate

    def spy(self, *a, **kw):
        out = orig(self, *a, **kw)
        calls.append(out)
        return out

    monkeypatch.setattr(VEC, "_pending_skip_candidate", spy)
    fired_live = []
    orig_f = TickGridEngine._maybe_riskoff_flatten
    orig_d = TickGridEngine._maybe_riskoff_drain

    def spy_f(self, time, price):
        live = self._pending_machinery_live()
        r = orig_f(self, time, price)
        if r:
            fired_live.append((type(self).__name__, live))
        return r

    def spy_d(self, time, price):
        live = self._pending_machinery_live()
        r = orig_d(self, time, price)
        if r:
            fired_live.append((type(self).__name__, live))
        return r

    monkeypatch.setattr(TickGridEngine, "_maybe_riskoff_flatten", spy_f)
    monkeypatch.setattr(TickGridEngine, "_maybe_riskoff_drain", spy_d)
    slow, sc = _run_single(True, TickGridEngine, tape, **over)
    fast, fc = _run_single(True, VEC, tape, **over)
    assert calls, "_pending_skip_candidate never ran: the gap did not raise the ladder"
    assert slow.riskoff_fired_flatten + slow.riskoff_fired_drain >= 1, "the lever never fired"
    # the lever fired THROUGH the shared pending-mode step, in BOTH engines - otherwise
    # this is a parity test of the plain path under another name
    assert any(live for name, live in fired_live if name == "TickGridEngine"), fired_live
    assert any(live for name, live in fired_live if name == "VectorizedTickGridEngine"), fired_live
    _assert_parity(slow, fast, sc, fc, "pending-" + mode)


# --- 4b. the flatten ends the basket - and its "Invalid stops" fallback with it --------------
#
# Independent review of T-514, concern 2. The fallback (_settle_after_mutation arms
# _tp_invalid_stage on an add whose fresh take already sits past the market, _tp_and_hit
# runs it down over the next two ticks) is a per-BASKET state machine, and only its own
# firing clears it: _close_all and basket birth do not. The flatten ends the basket by
# another road, on exactly the tick after an add - the add that made the book heavy - and
# a negative level-1 take correction puts the take past the market on deep adds, so the
# machine is armed (or half run down) right when F fires. Left so, the NEXT basket's first
# knee is force-closed a tick after its birth: a cycle with no EA analogue, and one the
# fast single-side walk (which never arms the fallback) does not have, so the engines part.
# _suppress_reopen_once is the same machine's second flag: stranded by a trade break that
# refused the fallback's forced take close, it would suppress the same-tick reopen of an
# unrelated later basket.

FALLBACK_TAKE = dict(take_proffit=20, take_proffit_level1=2, take_proffit_level1_corr=-14,
                     tp_type="tp_avg", multi_lots_level1=0, multi_lots_factor=1.0,
                     take_profit_control_timing=0)
FALLBACK_F = dict(riskoff_windows=[["2025-01-06T00:00:00", "2025-01-07T00:00:00"]],
                  riskoff_book_lots=0.04, riskoff_keep_lots=0.0)
FALLBACK_BREAK = [(2, 3)]            # the trade session is closed 00:02-00:03: ticks 4 and 5 of the scenes


def _fallback_prices(tail):
    """Ticks 0-3: BUY knees at the asks 1.1002 / 1.0990 / 1.0978 / 1.0966. The bid falls
    12 pips per knee, two past the 10-pip step, so no add sits on an exact touch. The
    fourth knee takes the book to 0.04 lots AND, with the level-1 correction at -14
    pips, puts the take (weighted average 1.0984 minus 22 pips = 1.0962) at or below the
    bid (1.0964): the add that makes the book heavy is the add that arms the fallback."""
    return [1.1000, 1.0988, 1.0976, 1.0964] + list(tail)


def _scene_a():
    """The bid dips to 1.0955 on tick 4 - under the take, so the single-side walk (which
    closes on a plain crossing and has no fallback) has no take to cross there - and
    then rests: whatever basket the flatten leaves behind just sits."""
    return _prices_tape(_fallback_prices([1.0955] * 15))


def test_the_scene_arms_the_fallback_on_the_add_that_makes_the_book_heavy():
    """The premise of the two tests below, on its own: four knees (0.04 lots), the add
    armed the machine, and WITHOUT the lever the fallback closes the basket by itself
    two ticks later - the machine is real and this scene runs it."""
    tape = _scene_a()
    pre = _engine(**FALLBACK_TAKE)
    pre.run(tape.iloc[:4].copy())
    assert len(pre.orders) == 4 and round(sum(o.lot for o in pre.orders), 2) == 0.04
    assert pre._tp_invalid_stage == 2, "the add did not arm the fallback: the scene is vacuous"
    _eng, cyc = _run_single(True, TickGridEngine, tape, **FALLBACK_TAKE)
    assert cyc[0].closed and cyc[0].close_reason == "tp" and str(cyc[0].close_time) == _tstr(tape, 5)


def test_the_flatten_leaves_no_armed_fallback_to_force_close_the_next_basket():
    """F fires on tick 4 (the tick after the heavy add) with the fallback armed. The
    next basket opens on tick 5 and must be STILL OPEN at the end: its first knee is
    not force-closed a tick after its birth. Red without the reset in
    _maybe_riskoff_flatten: the slow reference then closes that knee on tick 6 (reason
    "tp", levels 1) and reopens on tick 7, a cycle the fast single-side walk, which never
    arms the fallback, does not have - so the engines part. Every driver must agree."""
    tape = _scene_a()
    kw = dict(FALLBACK_TAKE, **FALLBACK_F)
    eng, cyc = _run_single(True, TickGridEngine, tape, **kw)
    assert [e[0] for e in eng.riskoff_events] == [_tstr(tape, 4)], eng.riskoff_events
    assert cyc[0].close_reason == "riskoff" and cyc[0].levels == 4
    # nothing of the old basket's machine survives it
    assert eng._tp_invalid_stage == 0 and eng._suppress_reopen_once is False
    # the next basket: born on tick 5, still open at the end of the tape - not force-closed
    assert len(cyc) == 2, _key(cyc)
    assert not cyc[1].closed and cyc[1].levels == 1 and str(cyc[1].open_time) == _tstr(tape, 5)
    # the fast single-side walk is the witness that NOTHING of the fallback should be left
    fast, fc = _run_single(True, VEC, tape, **kw)
    _assert_parity(eng, fast, cyc, fc, "fallback-single")
    s1, l1, sc1, lc1 = _run_il(TickGridEngine, run_interleaved, tape, quiet_sell=True, **kw)
    s2, l2, sc2, lc2 = _run_il(VEC, run_interleaved_fast, tape, quiet_sell=True, **kw)
    _assert_parity(l1, l2, lc1, lc2, "fallback-il")
    assert _key(lc1) == _key(cyc) == _key(lc2), "the interleaved drivers part from the single-side run"


def test_the_flatten_clears_a_reopen_suppression_the_trade_break_stranded():
    """The fallback fires on tick 5 and the trade break refuses that forced take close
    (and the flatten too): _tp_and_hit has already set _suppress_reopen_once, and nothing
    consumes it. The flatten lands on tick 6, the first session tick - with the flag
    still stranded. The next basket closes on ITS take on tick 9 and, a take close
    being a server close, the next knee must open on that same tick; the stranded flag
    would push it to tick 10. Red without the reset."""
    tape = _prices_tape(_fallback_prices([1.0955] * 5 + [1.0985] * 7))
    kw = dict(FALLBACK_TAKE, **FALLBACK_F)
    pre = _engine(trade_windows=FALLBACK_BREAK, **kw)
    pre.run(tape.iloc[:6].copy())                          # ticks 0..5: still inside the break
    assert len(pre.orders) == 4 and pre._suppress_reopen_once is True and pre._tp_invalid_stage == 0, (
        "the scene is vacuous: the break did not strand the flag")
    assert pre.gate_denials.get("tp_market_closed", 0) == 1
    assert pre.gate_denials.get("riskoff_market_closed", 0) == 2

    eng, cyc = _run_single(True, TickGridEngine, tape, trade_windows=FALLBACK_BREAK, **kw)
    assert [e[0] for e in eng.riskoff_events] == [_tstr(tape, 6)], eng.riskoff_events
    assert eng._suppress_reopen_once is False
    assert [c.close_reason for c in cyc[:2]] == ["riskoff", "tp"] and len(cyc) == 3, _key(cyc)
    assert str(cyc[1].close_time) == _tstr(tape, 9)
    assert str(cyc[2].open_time) == _tstr(tape, 9), "the next knee did not reopen on the take's own tick"
    fast, fc = _run_single(True, VEC, tape, trade_windows=FALLBACK_BREAK, **kw)
    assert _key(fc) == _key(cyc)
    s1, l1, _sc1, lc1 = _run_il(TickGridEngine, run_interleaved, tape, quiet_sell=True,
                                trade_windows=FALLBACK_BREAK, **kw)
    s2, l2, _sc2, lc2 = _run_il(VEC, run_interleaved_fast, tape, quiet_sell=True,
                                trade_windows=FALLBACK_BREAK, **kw)
    _assert_parity(l1, l2, lc1, lc2, "stranded-flag-il")
    assert _key(lc1) == _key(cyc) == _key(lc2)


# --- 5. the predicate is a STATE ----------------------------------------------------

def _first_tick_book_at_least(tape, book, is_buy=True):
    """The tick whose step first ADDED the knee that took the OFF book to >= book."""
    eng = _engine(is_buy=is_buy)
    eng.run(tape.copy())
    t, v = curve_arrays(eng.lot_curve)
    for tt, vv in zip(t, v):
        if vv >= book - 1e-9:
            return pd.Timestamp(tt)
    raise AssertionError("the OFF ladder never reached %s lots" % book)


@pytest.mark.parametrize("mode", ["F", "H"])
def test_a_window_that_opens_on_a_light_book_never_fires(mode):
    tape, over = _scenario(mode)
    over["riskoff_windows"] = _window(tape, 20, 100)       # 00:10..00:50: ~0.02 lots
    assert round(sum(o.lot for o in _book_before(tape, 20)), 2) < BOOK
    eng, cyc = _run_single(True, TickGridEngine, tape, **over)
    assert eng.riskoff_fired_flatten == 0 and eng.riskoff_fired_drain == 0
    off, off_cyc = _run_single(True, TickGridEngine, tape)
    assert _key(cyc) == _key(off_cyc), "an armed window on a light book changed the run"
    fast, fc = _run_single(True, VEC, tape, **over)
    assert _key(fc) == _key(cyc)


@pytest.mark.parametrize("mode", ["F", "H"])
@pytest.mark.slow
def test_a_book_that_turns_heavy_inside_the_window_fires_right_after_the_add(mode):
    """The window is open from before the book is heavy. The reaction must come on
    the tick AFTER the add that made the book heavy - the add block of tick j runs
    after the reaction slot of tick j, so the new state is first seen at tick j+1 -
    in all four drivers."""
    tape = _tape()
    add_time = _first_tick_book_at_least(tape, BOOK)
    add_idx = int(np.flatnonzero(tape["time"].values == np.datetime64(add_time))[0])
    over = dict(riskoff_windows=_window(tape, 20, len(tape) - 1), riskoff_book_lots=BOOK,
                riskoff_keep_lots=(0.0 if mode == "F" else KEEP))
    expect = _tstr(tape, add_idx + 1)
    for cls in (TickGridEngine, VEC):
        eng, _ = _run_single(True, cls, tape, **over)
        assert eng.riskoff_events, cls.__name__
        assert eng.riskoff_events[0][0] == expect, (cls.__name__, eng.riskoff_events[0][0], expect)
    for cls, runner in ((TickGridEngine, run_interleaved), (VEC, run_interleaved_fast)):
        _s, l, _sc, _lc = _run_il(cls, runner, tape, **over)
        assert l.riskoff_events[0][0] == expect, (cls.__name__, "interleaved")


def test_a_window_closing_before_the_book_is_heavy_never_fires():
    tape = _tape()
    over = dict(riskoff_windows=_window(tape, 100, 300), riskoff_book_lots=BOOK,
                riskoff_keep_lots=0.0)
    eng, cyc = _run_single(True, TickGridEngine, tape, **over)
    assert eng.riskoff_fired_flatten == 0


@pytest.mark.parametrize("mode", ["F", "H"])
def test_a_window_is_half_open_its_end_tick_is_outside(mode):
    """[start, end): the tick AT `end` is outside. The reaction lands on the tick after
    the add that made the book heavy; a window that ends exactly on that tick's time
    never fires - not then, not later, the window is over - while the same window one
    tick longer fires there. Engine level, on all four drivers."""
    tape = _tape(down_ticks=520, flat_ticks=30, up_ticks=0)
    add_idx = _tick_index(tape, _first_tick_book_at_least(tape, BOOK))
    first = add_idx + 1
    keep = 0.0 if mode == "F" else KEEP
    base = dict(riskoff_book_lots=BOOK, riskoff_keep_lots=keep)
    ends_on_it = dict(base, riskoff_windows=[[_iso(tape, 20), _iso(tape, first)]])
    ends_after_it = dict(base, riskoff_windows=[[_iso(tape, 20), _iso(tape, first + 1)]])
    for name, (eng, cyc) in _four_drivers(tape, **ends_on_it).items():
        assert eng.riskoff_events == [], (name, "fired on the window's end tick or after it",
                                          eng.riskoff_events[:1])
        assert not any(c.close_reason == "riskoff" for c in cyc), name
    for name, (eng, _cyc) in _four_drivers(tape, **ends_after_it).items():
        assert eng.riskoff_events, (name, "the window one tick longer did not fire")
        assert eng.riskoff_events[0][0] == _tstr(tape, first), (name, eng.riskoff_events[0][0])


@pytest.mark.parametrize("mode", ["F", "H"])
def test_a_window_that_contains_no_tick_never_fires_and_changes_nothing(mode):
    """The ticks are 30 s apart, so [04:10:05, 04:10:25) lies strictly between the ticks
    at 04:10:00 and 04:10:30 - while the book is heavy. No tick is ever inside it:
    nothing fires, and the run is the control's, on all four drivers. (The walks
    visit the tick after the window's start as a harmless false positive; the visited
    tick is outside every window and does nothing.)"""
    tape = _tape(down_ticks=520, flat_ticks=30, up_ticks=0)
    assert _iso(tape, K0) == "2025-01-06T04:10:00" and _iso(tape, K0 + 1) == "2025-01-06T04:10:30"
    assert round(sum(o.lot for o in _book_before(tape, K0)), 2) >= BOOK, "the book is light at the window"
    over = dict(riskoff_windows=[["2025-01-06T04:10:05", "2025-01-06T04:10:25"]],
                riskoff_book_lots=BOOK, riskoff_keep_lots=(0.0 if mode == "F" else KEEP))
    control = _four_drivers(tape)
    for name, (eng, cyc) in _four_drivers(tape, **over).items():
        assert eng.riskoff_events == [] and eng.riskoff_fired_flatten == 0, (name, eng.riskoff_events[:1])
        assert _key(cyc) == _key(control[name][1]), (name, "a window without a tick changed the run")


@pytest.mark.parametrize("mode", ["F", "H"])
def test_two_windows_in_sequence_fire_once_each(mode):
    """Windows are independent episodes, and the two ways the gate can act come one after
    the other: in the first window the book TURNS heavy (an add) and the reaction lands
    on the next tick; the book then grows heavy again between the windows and nothing
    fires there (the gate is off); the second window OPENS on a heavy book and the
    reaction lands on its first tick. Exactly one reaction per window, none outside, on
    all four drivers."""
    book, keep = 0.15, (0.0 if mode == "F" else 0.05)
    tape = _tape(down_ticks=850, flat_ticks=0, up_ticks=0)
    turns_heavy = _tick_index(tape, _first_tick_book_at_least(tape, book)) + 1
    w1 = (turns_heavy - 9, turns_heavy + 11)
    w2 = (780, 800) if mode == "F" else (440, 460)
    over = dict(riskoff_windows=_window(tape, *w1) + _window(tape, *w2),
                riskoff_book_lots=book, riskoff_keep_lots=keep)
    pre = _engine(**over)
    pre.run(tape.iloc[:w2[0]].copy())                     # up to the tick before the second window
    assert pre.riskoff_events and round(sum(o.lot for o in pre.orders), 2) >= book, (
        "the scene is vacuous: the book is light when the second window opens")
    for name, (eng, _cyc) in _four_drivers(tape, **over).items():
        ticks = [_tick_index(tape, e[0]) for e in eng.riskoff_events]
        assert ticks == [turns_heavy, w2[0]], (name, ticks)


# --- 6. trade break ----------------------------------------------------------------

# the symbol's trade session is closed 04:10-05:00 every day (minutes of the day)
BREAK = [(250, 300)]


@pytest.mark.parametrize("mode", ["F", "H"])
@pytest.mark.slow
def test_the_trade_break_refuses_the_reaction_and_it_lands_on_the_first_session_tick(mode):
    tape, over = _scenario(mode)
    # THE CONTROL FIRST. The slow and the fast single-side engine are known to part
    # with the lever OFF on some trade-break windows (ENGINE_PARITY, T-514 "found
    # along the way"): a parity assertion with the lever on is worth something only
    # on a break where the OFF control agrees, so that is asserted before anything
    # is compared - a divergence is then the lever's, not the engines'.
    c_slow, c_sc = _run_single(True, TickGridEngine, tape, trade_windows=BREAK)
    c_fast, c_fc = _run_single(True, VEC, tape, trade_windows=BREAK)
    assert _key(c_sc) == _key(c_fc), "the OFF control already parts on this break"
    cs1, cl1, _a, c_lc1 = _run_il(TickGridEngine, run_interleaved, tape, trade_windows=BREAK)
    cs2, cl2, _b, c_lc2 = _run_il(VEC, run_interleaved_fast, tape, trade_windows=BREAK)
    assert _key(c_lc1) == _key(c_lc2), "the OFF interleaved control already parts on this break"
    eng, cyc = _run_single(True, TickGridEngine, tape, trade_windows=BREAK, **over)
    assert eng.gate_denials.get("riskoff_market_closed", 0) > 0, dict(eng.gate_denials)
    first = eng.riskoff_events[0]
    assert first[0] == _tstr(tape, 600), (          # tick 600 = 05:00:00, the break's end
        "the reaction did not wait for the session: %r" % (first,))
    assert _iso(tape, 600) == "2025-01-06T05:00:00"
    if mode == "F":
        assert str(cyc[0].close_time) == first[0] and cyc[0].close_reason == "riskoff"
    # nothing was closed INSIDE the break
    for t, *_rest in eng.riskoff_events:
        minute = (pd.Timestamp(t).hour * 60 + pd.Timestamp(t).minute)
        assert not (250 <= minute < 300), "a reaction ran inside the trade break: %s" % t
    # and the fast engines agree, including the retry-per-tick shape
    fast, fc = _run_single(True, VEC, tape, trade_windows=BREAK, **over)
    _assert_parity(eng, fast, cyc, fc, "break-" + mode)
    assert fast.gate_denials.get("riskoff_market_closed", 0) > 0
    s2, l2, _sc, lc2 = _run_il(VEC, run_interleaved_fast, tape, trade_windows=BREAK, **over)
    s1, l1, _sc1, lc1 = _run_il(TickGridEngine, run_interleaved, tape, trade_windows=BREAK, **over)
    _assert_parity(l1, l2, lc1, lc2, "break-il-" + mode)


# --- 6b. carry-over -----------------------------------------------------------------

def _split(cut, over, tape, strip_partial_exit=False):
    head, tail = tape.iloc[:cut].copy(), tape.iloc[cut:].copy()
    first = _engine(**over)
    first.run(head)
    state = export_side_state(first)
    if strip_partial_exit:
        state.pop("partial_exit")
    second = _engine(**over)
    apply_side_state(second, state)
    cycles = second.run(tail, resume=True)
    return first, second, cycles


def test_carry_over_continues_the_drain_with_its_ladder_floor():
    tape, over = _scenario("H")
    whole = _engine(**over)
    whole_cycles = whole.run(tape.copy())
    cut = 700                                  # after drains 1 and 2, inside the window
    first, second, tail = _split(cut, over, tape)
    assert first.riskoff_fired_drain >= 2, "the cut is not after a drain"
    assert first._partial_exit_floor_lvl > 0
    joined = [c for c in _key(first.cycles) + _key(tail) if c[5]]
    expect = [c for c in _key(whole_cycles) if c[5]]
    assert expect, "the scene is vacuous: the whole run closed no cycle"
    assert joined == expect
    assert first.riskoff_events + second.riskoff_events == whole.riskoff_events
    assert [(o.lvl, o.lot, o.open_price) for o in second.orders] == \
        [(o.lvl, o.lot, o.open_price) for o in whole.orders]
    # CONTROL: a snapshot without the floor must diverge, or the test proves only that
    # the tape is dull
    _f, _s, tail2 = _split(cut, over, tape, strip_partial_exit=True)
    assert [c for c in _key(tail2) if c[5]] != [c for c in _key(tail) if c[5]], (
        "the state WITHOUT the ladder floor gave the same numbers - the check checks nothing")


@pytest.mark.parametrize("mode", ["F", "H"])
def test_carry_over_resumes_a_heavy_book_into_a_window_that_opens_later(mode):
    """The cut falls BEFORE the window: the second run starts with a heavy book and
    the gate opens at tick K0 - the first tick the lever can act in either run."""
    tape, over = _scenario(mode)
    whole = _engine(**over)
    whole_cycles = whole.run(tape.copy())
    first, second, tail = _split(450, over, tape)
    assert first.riskoff_events == [], "the cut is inside the window"
    assert round(sum(o.lot for o in first.orders), 2) >= BOOK, "the book is not heavy at the cut"
    assert [c for c in _key(first.cycles) + _key(tail) if c[5]] == [c for c in _key(whole_cycles) if c[5]]
    assert second.riskoff_events == whole.riskoff_events and second.riskoff_events


# --- 7a. engine_live refuses ---------------------------------------------------------

def test_live_engine_refuses_every_riskoff_field():
    from python_bridge.live.broker_port import BrokerPort
    from python_bridge.live.engine_live import LiveTickGridEngine

    class _Port(BrokerPort):
        pass

    win = [["2025-01-06T04:10:00", "2025-01-06T12:00:00"]]
    for field_kw in (dict(riskoff_windows=win), dict(riskoff_book_lots=0.5),
                     dict(riskoff_keep_lots=0.1),
                     dict(riskoff_windows=win, riskoff_book_lots=0.5, riskoff_keep_lots=0.1)):
        with pytest.raises(NotImplementedError) as err:
            LiveTickGridEngine(_Port(), _settings(**field_kw), pip_size=PIP,
                               contract_size=CONTRACT, is_buy=True)
        assert "T-514" in str(err.value), field_kw
        for name in field_kw:
            assert name in str(err.value), (name, str(err.value))
    # neutral values build
    LiveTickGridEngine(_Port(), _settings(), pip_size=PIP, contract_size=CONTRACT, is_buy=True)
    LiveTickGridEngine(_Port(), _settings(riskoff_windows=[], riskoff_book_lots=0.0,
                                          riskoff_keep_lots=0.0),
                       pip_size=PIP, contract_size=CONTRACT, is_buy=True)


def test_riskoff_fields_set_reads_the_neutral_values():
    assert riskoff_fields_set(_settings()) == []
    assert riskoff_fields_set(_settings(riskoff_book_lots=0.5)) == ["riskoff_book_lots"]
    assert riskoff_fields_set(_settings(
        riskoff_windows=[["2025-01-06T04:10:00", "2025-01-06T05:10:00"]])) == ["riskoff_windows"]
    # a settings object from before the lever existed (no attribute at all)
    class _Old:
        pass
    assert riskoff_fields_set(_Old()) == []


# --- 7b. config: validate(), static mode, the incompatibility report --------------------

WIN2 = [["2025-01-06T04:10:00", "2025-01-06T05:10:00"], ["2025-01-07T04:10:00", "2025-01-07T05:10:00"]]


def _cfg(**kw):
    from python_bridge.config import SupervisorConfig
    return SupervisorConfig(symbol="EURUSD", **kw)


def _problems(**kw):
    return "\n".join(_cfg(**kw).validate())


def test_validate_accepts_a_complete_config_and_the_default():
    assert _cfg().validate() == []
    assert _cfg(riskoff_windows=WIN2, riskoff_book_lots_base_buy=0.5,
                riskoff_keep_lots_base_buy=0.2).validate() == []
    # one side armed is enough; the other side stays off
    assert _cfg(riskoff_windows=WIN2, riskoff_book_lots_base_sell=0.3).validate() == []
    # touching windows are fine (merged by the engine)
    assert _cfg(riskoff_windows=[["2025-01-06T04:00:00", "2025-01-06T05:00:00"],
                                 ["2025-01-06T05:00:00", "2025-01-06T06:00:00"]],
                riskoff_book_lots_base_buy=0.5).validate() == []


def test_validate_refuses_each_half_of_a_half_set_config():
    p = _problems(riskoff_windows=WIN2)
    assert "riskoff_windows is set" in p and "trade exactly like its control" in p
    p = _problems(riskoff_book_lots_base_buy=0.5)
    assert "riskoff_windows is empty" in p and "trade exactly like its control" in p
    p = _problems(riskoff_keep_lots_base_sell=0.2)
    assert "riskoff_keep_lots_base_sell" in p and "side is off" in p


def test_validate_refuses_keep_at_or_above_book_and_negatives():
    base = dict(riskoff_windows=WIN2)
    for keep in (0.5, 0.7):
        p = _problems(riskoff_book_lots_base_buy=0.5, riskoff_keep_lots_base_buy=keep, **base)
        assert "riskoff_keep_lots_base_buy" in p and "below riskoff_book_lots_base_buy" in p, keep
    assert "must be >= 0" in _problems(riskoff_book_lots_base_buy=-0.1, **base)
    assert "must be >= 0" in _problems(riskoff_book_lots_base_buy=0.5,
                                       riskoff_keep_lots_base_buy=-0.1, **base)


def test_a_book_of_one_first_lot_flattens_every_other_tick_which_is_what_the_floor_prevents():
    """The churn behind validate()'s four-first-lots floor, measured on the engine: a
    basket is heavy the moment it is born when the book is ONE first lot, F closes it on
    the next tick and the grid restarts on the tick after that - a flatten every second
    tick for the whole window, each one paying the spread. At four first lots the same
    window flattens a handful of times in the same ticks."""
    tape = _tape(down_ticks=200, flat_ticks=0, up_ticks=0)
    window = _window(tape, 0, len(tape) - 1)
    churn, _c = _run_single(True, TickGridEngine, tape, riskoff_windows=window,
                            riskoff_book_lots=0.01, riskoff_keep_lots=0.0)
    calm, _c2 = _run_single(True, TickGridEngine, tape, riskoff_windows=window,
                            riskoff_book_lots=0.04, riskoff_keep_lots=0.0)
    assert churn.riskoff_fired_flatten >= 90, churn.riskoff_fired_flatten
    assert calm.riskoff_fired_flatten <= 12, calm.riskoff_fired_flatten
    ticks = [_tick_index(tape, e[0]) for e in churn.riskoff_events]
    assert {b - a for a, b in zip(ticks, ticks[1:])} == {2}, "the churn is not one flatten per two ticks"


def test_validate_refuses_a_book_below_four_first_lots_of_the_armed_side():
    """A book of a couple of first lots is reached by the second knee of EVERY basket, so
    the flatten closes the side and the grid reopens it every few ticks for the whole
    window (the drain re-fires at every deeper knee that lifts the volume over it). The
    first lot is lots_base_<side>, which the config can see - unless the lots are
    balance-scaled (currency_for_min_lot_base_<side> > 0: the first lot is then only
    known at run time and the check cannot judge)."""
    win = dict(riskoff_windows=WIN2)
    p = _problems(riskoff_book_lots_base_buy=0.03, **win)           # default first lot 0.01 -> floor 0.04
    assert "riskoff_book_lots_base_buy (0.03)" in p and "4 x lots_base_buy (0.01) = 0.04" in p, p
    assert _problems(riskoff_book_lots_base_buy=0.04, **win) == ""   # exactly four first lots is allowed
    assert _problems(riskoff_book_lots_base_buy=0.5, **win) == ""
    # every side is judged against ITS OWN first lot
    p = _problems(riskoff_book_lots_base_sell=0.15, lots_base_sell=0.05, **win)
    assert "riskoff_book_lots_base_sell (0.15)" in p and "4 x lots_base_sell (0.05) = 0.2" in p, p
    assert _problems(riskoff_book_lots_base_sell=0.15, lots_base_sell=0.03, **win) == ""
    # a side that is off (0) is not judged, whatever its first lot is
    assert _problems(riskoff_book_lots_base_buy=0.5, lots_base_sell=5.0, **win) == ""
    # the drain's trigger is the same book: the rule does not depend on the mode
    p = _problems(riskoff_book_lots_base_buy=0.03, riskoff_keep_lots_base_buy=0.01, **win)
    assert "4 x lots_base_buy" in p, p
    # balance-scaled lots: the first lot is not in the config, so the check stays silent
    assert _problems(riskoff_book_lots_base_buy=0.03, currency_for_min_lot_base_buy=1000, **win) == ""
    # and a refusal reaches the worker as the usual ValueError
    with pytest.raises(ValueError) as err:
        _worker_run(dict(riskoff_windows=WORKER_WINDOW, riskoff_book_lots_base_buy=0.3))   # first lot 0.1
    assert "4 x lots_base_buy" in str(err.value)


@pytest.mark.parametrize("bad, needle", [
    ("not a list", "list of [start, end) pairs"),
    ([["2025-01-06T04:10:00"]], "[start, end] pair"),
    ([["garbage", "2025-01-06T05:10:00"]], "riskoff_windows[0]"),
    ([["2025-01-06T05:10:00", "2025-01-06T04:10:00"]], "must be before end"),
    ([["2025-01-06T04:10:00", "2025-01-06T04:10:00"]], "must be before end"),
    ([["2025-01-06T04:10:00Z", "2025-01-06T05:10:00Z"]], "timezone"),
    ([["2025-01-06T04:10:00+03:00", "2025-01-06T05:10:00+03:00"]], "timezone"),
    ([["", "2025-01-06T05:10:00"]], "empty"),
    ([[1736136600, 1736140200]], "number"),
    # out of order / overlapping: almost always a hand edit that lost a window
    ([["2025-01-07T04:10:00", "2025-01-07T05:10:00"], ["2025-01-06T04:10:00", "2025-01-06T05:10:00"]],
     "sorted and non-overlapping"),
    ([["2025-01-06T04:10:00", "2025-01-06T06:10:00"], ["2025-01-06T05:10:00", "2025-01-06T07:10:00"]],
     "sorted and non-overlapping"),
])
def test_validate_refuses_malformed_windows(bad, needle):
    p = _problems(riskoff_windows=bad, riskoff_book_lots_base_buy=0.5)
    assert needle in p, p
    # and the worker refuses it too: run_one_trial turns validate() problems into a ValueError
    assert _cfg(riskoff_windows=bad, riskoff_book_lots_base_buy=0.5).validate()


def test_static_mode_neutralises_the_whole_lever_but_the_adaptive_path_carries_it():
    c = _cfg(riskoff_windows=WIN2, riskoff_book_lots_base_buy=0.5, riskoff_keep_lots_base_buy=0.2,
             riskoff_book_lots_base_sell=0.4)
    base = c.base_engine_settings("buy", None)
    assert base.riskoff_book_lots == 0.5 and base.riskoff_keep_lots == 0.2
    assert len(base.riskoff_windows) == 2
    assert c.base_engine_settings("sell", None).riskoff_book_lots == 0.4
    for side in ("buy", "sell"):
        st = c.static_engine_settings(side, None)
        assert st.riskoff_book_lots == 0.0 and st.riskoff_keep_lots == 0.0
        assert not st.riskoff_windows
        assert riskoff_fields_set(st) == []


def test_the_card_is_marked_incompatible_with_the_real_setka():
    from python_bridge.search_space import setka_incompatibility_reasons
    assert setka_incompatibility_reasons(_cfg(vol_ratio_min=1.0, vol_ratio_max=1.0,
                                              use_adx_gate=False)) == []
    kw = dict(vol_ratio_min=1.0, vol_ratio_max=1.0, use_adx_gate=False)
    for field, val in (("riskoff_book_lots_base_buy", 0.5), ("riskoff_keep_lots_base_sell", 0.1)):
        reasons = setka_incompatibility_reasons(_cfg(**{field: val}, **kw))
        assert any(field in r and "T-514" in r for r in reasons), (field, reasons)
    reasons = setka_incompatibility_reasons(_cfg(riskoff_windows=WIN2, **kw))
    assert any("riskoff_windows" in r and "T-514" in r for r in reasons), reasons


def test_the_lever_is_not_tunable_and_param_hash_is_blind_to_it():
    """Deliberate and WRITTEN DOWN (CORE_LOG T-514): the fields are not in
    TUNABLE_FIELDS, so catalog.hashing.param_hash cannot tell two configs apart
    that differ only in the lever. A caller that dedupes by param_hash alone would
    return the OFF card for a risk-off request."""
    from python_bridge.catalog.hashing import param_hash
    from python_bridge.config import TUNABLE_FIELDS
    for name in ("riskoff_windows", "riskoff_book_lots_base_buy", "riskoff_book_lots_base_sell",
                 "riskoff_keep_lots_base_buy", "riskoff_keep_lots_base_sell"):
        assert name not in TUNABLE_FIELDS
    off = dataclasses.asdict(_cfg())
    on = dataclasses.asdict(_cfg(riskoff_windows=WIN2, riskoff_book_lots_base_buy=0.5))
    assert param_hash(off) == param_hash(on)
    # the FULL-config fingerprint (T-504: every reuse and resume key) does see it -
    # nothing is dropped for equalling a default, and the windows ride inside the dict
    from python_bridge.catalog.fingerprint import config_fingerprint
    window = ("2025-01-06", "2025-01-12")
    assert config_fingerprint(off, window) != config_fingerprint(on, window)
    on2 = dict(on, riskoff_windows=[WIN2[0]])
    assert config_fingerprint(on, window) != config_fingerprint(on2, window)


# --- 7c. the windows themselves --------------------------------------------------------

def test_windows_are_normalised_sorted_merged_and_idempotent():
    s = _settings(riskoff_windows=[["2025-01-07T04:00:00", "2025-01-07T05:00:00"],
                                   ["2025-01-06T04:00:00", "2025-01-06T05:00:00"],
                                   ["2025-01-06T05:00:00", "2025-01-06T05:30:00"],
                                   ["2025-01-06T04:30:00", "2025-01-06T04:45:00"]])
    w = s.riskoff_windows
    assert isinstance(w, riskoff.WindowList) and len(w) == 2
    assert w[0] == (np.datetime64("2025-01-06T04:00:00", "ns"), np.datetime64("2025-01-06T05:30:00", "ns"))
    # replace() - what every schedule row change does - hands the SAME object on, so
    # its compiled lookup is built once
    r = dataclasses.replace(s, grid_step=11)
    assert r.riskoff_windows is w
    assert riskoff.compiled(w) is riskoff.compiled(r.riskoff_windows)


def test_the_gate_is_half_open_and_bisect_exact():
    w = riskoff.normalize_windows([["2025-01-06T04:10:00", "2025-01-06T05:00:00"],
                                   ["2025-01-06T08:00:00", "2025-01-06T08:00:01"]])
    c = riskoff.compiled(w)
    ns = lambda s: riskoff.time_ns(np.datetime64(s, "ns"))        # noqa: E731
    assert not c.on(ns("2025-01-06T04:09:59.999999999"))
    assert c.on(ns("2025-01-06T04:10:00"))                         # start is inside
    assert c.on(ns("2025-01-06T04:59:59.999999999"))
    assert not c.on(ns("2025-01-06T05:00:00"))                     # end is outside
    assert not c.on(ns("2025-01-06T07:59:59"))
    assert c.on(ns("2025-01-06T08:00:00"))
    assert not c.on(ns("2025-01-06T08:00:01"))
    assert c.next_start(ns("2025-01-06T04:10:00")) == ns("2025-01-06T08:00:00")   # strictly after
    assert c.next_start(ns("2025-01-06T08:00:00")) is None
    # a datetime64[us] tape is converted, not misread as nanoseconds
    assert riskoff.time_ns(np.datetime64("2025-01-06T04:10:00", "us")) == ns("2025-01-06T04:10:00")


def test_a_window_start_between_two_ticks_lands_on_the_next_tick():
    """A window that opens at 04:10:10 on a tape whose ticks are 30 s apart is on
    from the tick at 04:10:30 - the lever acts there, in all four drivers (slow and
    fast single-side, slow and fast interleaved)."""
    tape = _tape(down_ticks=520, flat_ticks=30, up_ticks=0)
    over = dict(riskoff_windows=[["2025-01-06T04:10:10", "2025-01-06T12:00:00"]],
                riskoff_book_lots=BOOK, riskoff_keep_lots=0.0)
    expect = _tstr(tape, K0 + 1)
    drivers = _four_drivers(tape, **over)
    assert sorted(drivers) == ["fast-il", "fast-single", "slow-il", "slow-single"]
    for name, (eng, _cyc) in drivers.items():
        assert eng.riskoff_events[0][0] == expect, name


# --- 7d. payload ------------------------------------------------------------------------

def test_stats_payload_merges_both_sides_and_says_whether_the_engine_was_armed():
    tape, over = _scenario("H")
    s1, l1, _sc, _lc = _run_il(TickGridEngine, run_interleaved, tape, **over)
    out = riskoff.stats_payload([l1, s1])
    assert set(out) == {"fired_flatten", "fired_drain", "drained_lots", "events", "armed"}
    assert out["fired_drain"]["buy"] == l1.riskoff_fired_drain >= 2
    assert out["fired_flatten"] == {"buy": 0, "sell": 0}
    assert out["armed"] == {"buy": True, "sell": True}
    assert out["drained_lots"] == pytest.approx(l1.riskoff_drained_lots + s1.riskoff_drained_lots, abs=1e-6)
    assert len(out["events"]) == len(l1.riskoff_events) + len(s1.riskoff_events)
    assert out["events"] == sorted(out["events"], key=lambda e: (e[0], e[1]))
    import json
    json.dumps(out)                                   # the payload must be JSON-safe
    # a static-mode engine carries the lever neutralised: the key says so (armed False),
    # which separates "a worker that knows the lever and was told to switch it off" from
    # a stale worker that does not emit the key at all
    c = _cfg(riskoff_windows=WIN2, riskoff_book_lots_base_buy=0.5)
    eng = _engine()
    eng.settings = c.static_engine_settings("buy", None)
    assert riskoff.stats_payload([eng])["armed"]["buy"] is False
    eng.settings = c.base_engine_settings("buy", None)
    assert riskoff.stats_payload([eng])["armed"]["buy"] is True


def test_config_fields_set_names_what_the_config_asks_for():
    assert riskoff.config_fields_set(_cfg()) == []
    assert riskoff.config_fields_set(_cfg(riskoff_windows=WIN2)) == ["riskoff_windows"]
    got = riskoff.config_fields_set(_cfg(riskoff_book_lots_base_sell=0.3, riskoff_keep_lots_base_buy=0.1))
    assert sorted(got) == ["riskoff_book_lots_base_sell", "riskoff_keep_lots_base_buy"]


def test_the_worker_adds_the_payload_key_only_when_the_config_asks_for_it():
    """Source-level: run_one_trial needs real ticks, which a worktree does not carry
    (and a test must not depend on). The key is the answer a stale farm worker cannot
    give - it drops unknown config keys silently - so its presence is the contract."""
    from python_bridge.loadtest import supervisor_worker
    src = inspect.getsource(supervisor_worker.run_one_trial)
    assert 'payload["riskoff_stats"]' in src
    assert "config_fields_set(cfg)" in src
    # and it sits behind the config test, not unconditionally (an ordinary card stays
    # byte-for-byte what it was)
    at = src.index('payload["riskoff_stats"]')
    assert src.rfind("if _riskoff.config_fields_set(cfg):", 0, at) > 0


# --- 7e. end to end through run_one_trial (a synthetic tape behind the cache calls) -------------
#
# The harness is the one tests/test_t477_guard_driver_refusal.py uses: the tick cache,
# the pip size, the bars and the schedule rows are patched, everything from the config
# dict to the payload is the REAL worker path. This is what a farm worker executes.

def _worker_tape():
    """1 tick/s: the bid falls 500 pips (the buy ladder deepens), then rises 700."""
    bids = [1.1000]
    for sgn, pips in ((-1, 500), (+1, 700)):
        for _ in range(pips * 10):
            bids.append(bids[-1] + sgn * PIP / 10)
    bids = np.round(np.array(bids), 6)
    times = pd.Timestamp("2025-01-06 01:00:00") + pd.to_timedelta(np.arange(len(bids)), unit="s")
    return pd.DataFrame({"time": times, "bid": bids, "ask": np.round(bids + 0.2 * PIP, 6)})


def _worker_run(cfg_extra, static_mode=False, interleaved=False):
    from contextlib import ExitStack
    from datetime import datetime
    from unittest.mock import patch
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge.tick_cache import TickArrays

    geom = {"open_positions": True, "open_first_order": True, "grid_step": 20, "take_proffit": 10,
            "multi_lots_factor": 1.0, "mult_stop": 0, "max_lot": 0.0}
    row = {"time": int(datetime(2024, 1, 1).timestamp()), "long": dict(geom), "short": dict(geom)}
    tape = _worker_tape()
    arrays = TickArrays(tape["time"].values, tape["bid"].to_numpy(), tape["ask"].to_numpy())
    cfg = {"use_adx_gate": False, "use_probe": False}
    for s in ("buy", "sell"):
        cfg.update({"grid_step_base_pips_%s" % s: 20, "take_proffit_base_pips_%s" % s: 10,
                    "multi_lots_factor_base_%s" % s: 1.0, "mult_stop_base_%s" % s: 0,
                    "max_lot_base_%s" % s: 0.0, "lots_base_%s" % s: 0.1})
    cfg.update(cfg_extra)
    with ExitStack() as stack:
        for target, kw in (("python_bridge.tick_cache.load_pip_size", dict(return_value=PIP)),
                           ("python_bridge.tick_cache.load_or_fetch_mmap", dict(return_value=arrays)),
                           ("python_bridge.tick_cache.load_or_fetch_rates", dict(return_value=pd.DataFrame())),
                           ("python_bridge.tick_cache.assert_data_verified", dict(return_value=None)),
                           ("python_bridge.tick_cache.window_checksum", dict(return_value=None)),
                           ("python_bridge.precompute_backtest_overrides.build_schedule_rows",
                            dict(return_value=[row]))):
            stack.enter_context(patch(target, **kw))
        return run_one_trial(cfg, "EURUSD", datetime(2025, 1, 6), datetime(2025, 1, 8),
                             reference_deposit=10_000.0, grace_period_days=0, direction="both",
                             require_cache=True, delay_min_ms=0, delay_max_ms=0,
                             static_mode=static_mode, use_interleaved=interleaved)


# the buy ladder holds 0.1 lot per knee: five knees (0.5 lots) are down by ~03:00:00
WORKER_WINDOW = [["2025-01-06T01:30:00", "2025-01-06T04:00:00"]]
WORKER_F = dict(riskoff_windows=WORKER_WINDOW, riskoff_book_lots_base_buy=0.5)
WORKER_H = dict(riskoff_windows=WORKER_WINDOW, riskoff_book_lots_base_buy=0.5,
                riskoff_keep_lots_base_buy=0.2)


@pytest.mark.parametrize("interleaved", [False, True])
def test_the_worker_carries_the_lever_end_to_end_and_the_payload_answers(interleaved):
    """Config dict -> validate -> engines -> run -> payload, on BOTH drivers: the
    flatten fires, the cycle says why, the payload says so, and the event joins its
    cycle on string equality."""
    out = _worker_run(WORKER_F, interleaved=interleaved)
    stats = out["riskoff_stats"]
    assert stats["armed"] == {"buy": True, "sell": False}
    assert stats["fired_flatten"]["buy"] >= 1 and stats["fired_flatten"]["sell"] == 0
    risk = [c for c in out["cycles"] if c["close_reason"] == "riskoff"]
    assert len(risk) == stats["fired_flatten"]["buy"]
    first = stats["events"][0]
    assert first[1:3] == ["buy", "flatten"] and first[0] == risk[0]["close_time"]
    assert first[3] >= 0.5 - 1e-9 and first[4] == 0.0 and first[5] < 0.0
    # the lever changes the run (not a copy of the control)
    control = _worker_run({}, interleaved=interleaved)
    assert [c["close_reason"] for c in control["cycles"]].count("riskoff") == 0
    assert out["metrics"]["net_profit"] != control["metrics"]["net_profit"]


@pytest.mark.parametrize("interleaved", [False, True])
def test_the_worker_drain_end_to_end(interleaved):
    out = _worker_run(WORKER_H, interleaved=interleaved)
    stats = out["riskoff_stats"]
    assert stats["fired_drain"]["buy"] >= 1 and stats["fired_flatten"] == {"buy": 0, "sell": 0}
    assert stats["drained_lots"] > 0.0
    assert all(e[2] == "drain" and e[4] <= 0.2 + 1e-9 for e in stats["events"])
    assert not any(c["close_reason"] == "riskoff" for c in out["cycles"])


def test_an_ordinary_card_carries_no_riskoff_key_and_a_static_run_says_armed_false():
    assert "riskoff_stats" not in _worker_run({})
    out = _worker_run(WORKER_F, static_mode=True)      # static mode neutralises the lever
    assert out["riskoff_stats"]["armed"] == {"buy": False, "sell": False}
    assert out["riskoff_stats"]["events"] == []
    assert not any(c["close_reason"] == "riskoff" for c in out["cycles"])


def test_the_worker_refuses_a_half_set_config_loudly():
    for half in (dict(riskoff_windows=WORKER_WINDOW), dict(riskoff_book_lots_base_buy=0.5),
                 dict(riskoff_windows=WORKER_WINDOW, riskoff_book_lots_base_buy=0.5,
                      riskoff_keep_lots_base_buy=0.5)):
        with pytest.raises(ValueError) as err:
            _worker_run(half)
        assert "invalid SupervisorConfig" in str(err.value) and "riskoff" in str(err.value), half


# --- 8. the walks are wired in every place that bounds a skip -----------------------------

def test_every_walk_asks_for_the_riskoff_candidate_and_both_loops_call_the_flatten():
    """T-362 skipped the vectorized walks and that became T-477. Behaviour is pinned
    by the parity tests above; this pins the SITES, so a refactor that drops one is
    named here instead of surfacing as a missing reaction on a farm card."""
    from python_bridge.engine import tick_core, tick_core_fast, tick_core_fast_interleaved
    core = inspect.getsource(tick_core)
    fast = inspect.getsource(tick_core_fast)
    il = inspect.getsource(tick_core_fast_interleaved)
    assert core.count("self._maybe_riskoff_flatten(") == 2, "both step loops must call the flatten"
    assert core.count("self._maybe_riskoff_drain(") == 1, "the drain is called from the T-351 slot"
    assert "_riskoff_candidate(times, i, hi, False)" in fast            # _pending_skip_candidate
    assert "_riskoff_candidate(times, i, boundary, False)" in fast      # the event walk
    assert "_maybe_riskoff_flatten(" in fast                            # ... and its action
    assert "eng._riskoff_candidate(times, i, n, False)" in il           # _SideWalk.candidate
    assert "_riskoff_candidate(times, start, c, True)" in core          # the drain, via _pe_candidate


def test_the_flatten_sits_after_the_take_and_the_age_close_in_both_loops():
    """A basket that can close on its take at a risk-off tick closes on it - the
    order of the calls is the contract, and a synthetic tape cannot pin it honestly
    (the reaction fires on the first tick of the gate, so the tick where the take
    lands exactly then would be a scene fitted to the answer)."""
    from python_bridge.engine import tick_core
    src = inspect.getsource(tick_core)
    flat = [i for i in range(len(src)) if src.startswith("self._maybe_riskoff_flatten(", i)]
    age = [i for i in range(len(src)) if src.startswith("self._maybe_close_by_age(", i)]
    tp = [i for i in range(len(src)) if src.startswith("if hit_tp:", i)]
    assert len(flat) == 2 and len(age) == 2 and len(tp) >= 2
    for f in flat:
        assert any(a < f for a in age), "the flatten stands before the age close"
        assert any(t < f for t in tp), "the flatten stands before the take"
    drain = src.index("self._maybe_riskoff_drain(")
    pe = src.index("def _maybe_partial_exit(")
    assert pe < drain < src.index("def _maybe_partial_exit_t351("), "the drain left the T-351 slot"
