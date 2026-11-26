"""T-515 (18.10.2026): a close that is not the "Invalid stops" fallback's own ends the fallback together with the basket.

THE HOLE. `_settle_after_mutation` arms `_tp_invalid_stage` (2) on an add whose fresh take already sits past the market, and `_tp_and_hit` runs it down over the next two ticks
(2 -> 1 -> fires). A close of the basket by anything else - the depth cutoff, the age close, the money close, the daily close, a guard's close-all, the portfolio's - used to leave the
countdown armed or half run, and the NEXT basket's knee 1 was force-closed two ticks after its birth and booked as "tp" (the scene below: a loss of 0.20 on a cycle with no EA analogue; the
fast single-side walk, which never arms the fallback, did not have it, so the drivers parted). `TickGridEngine._close_all` now resets the stage and so does its live twin; and because a basket can also end WITHOUT passing through `_close_all` (stop-out, a bite that took the last order, fuse closes,
a broker-side close in the live twin: `_close_remnant_cycle`) the reset is repeated at basket BIRTH in `_open_first_order` (parent and live copy), the node all endings lead back to (the independent critic's
finding C1, tests 7 and 8).

THE TRAP THE FIX MUST NOT FALL INTO. `_suppress_reopen_once` is set by `_tp_and_hit` BEFORE `_close_all` runs and read AFTER it by the take branch: clearing it in `_close_all` would reopen knee 1
on the very tick of the fallback's own close (GBPJPY #105). Test 4 pins the one-tick delay of the reopen after the fallback's own close, on the three drivers that arm the fallback.

THE SCENE is that of tests/test_t523_core_review.py (R2): four BUY knees on a fall, the fourth add arms the fallback (stage 2); each lever below closes the 4-knee basket on the arming tick or the
tick after it. Money and age are checked at the levers' thresholds that put the close AFTER the arming add (money -7.95 at four knees of -8.0; age 0.0333 h = 119.9 s: tick 4, 120 s).
"""
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
from python_bridge.live.broker_port import SimBroker
from python_bridge.live.engine_live import LiveTickGridEngine
from python_bridge.live.sim_harness import run_live_sim

from test_t523_core_review import CONTRACT, FB_BASE, FB_FALL, FB_TAKE, PIP, R2_TAPE, VEC, _fb_tape, _four, _run_il, _run_single, _short, _build

pytestmark = pytest.mark.guard

TAPE = _fb_tape(FB_FALL + [1.0964] * 14)
# lever -> (settings, close reason of the 4-knee basket, its close time of day); every driver must give the same two cycles
LEVERS = {
    "depth": (dict(close_basket_at_level=4), "basket_depth", "00:01:30"),
    "money": (dict(close_basket_at_floating_money=-7.95), "basket_money", "00:02:00"),
    "daily": (dict(close_all_orders_daily_time=(0, 2)), "daily", "00:02:00"),
}
DRIVERS = ["slow-single", "fast-single", "slow-il", "fast-il"]


def test_1_the_scene_arms_the_fallback_on_the_fourth_knee():
    """Control (the scene is not vacuous): without a lever the fourth add leaves the countdown armed and the basket open."""
    pre, _ = _run_single(TickGridEngine, FB_BASE, TAPE.iloc[:4], **FB_TAKE)
    assert len(pre.orders) == 4 and pre._tp_invalid_stage == 2, "the add did not arm the fallback"


@pytest.mark.parametrize("lever", sorted(LEVERS))
def test_2_the_next_basket_survives_a_non_take_close_on_every_driver(lever):
    """Red before the fix on three of the four drivers (a 1-level cycle closed "tp" two ticks after its birth, -0.20); green on all four after it."""
    extra, reason, tod = LEVERS[lever]
    out = _four(FB_BASE, TAPE, **dict(FB_TAKE, **extra))
    for name in DRIVERS:
        _eng, cyc = out[name]
        assert _short(cyc) == [(4, tod, reason, -8.0, True), (1, "", None, -0.2, False)], "%s %s: %s" % (lever, name, _short(cyc))


@pytest.mark.parametrize("lever", sorted(LEVERS))
def test_3_the_stage_is_zero_right_after_the_close(lever):
    """The state, not only the cycles: on the tick of the close (depth: the 4th tick, 00:01:30; money and daily: the 5th, 00:02:00) the countdown is gone."""
    extra, _reason, tod = LEVERS[lever]
    upto = 4 if lever == "depth" else 5
    eng, cyc = _run_single(TickGridEngine, FB_BASE, TAPE.iloc[:upto], **dict(FB_TAKE, **extra))
    assert cyc and cyc[0].closed and str(cyc[0].close_time)[11:19] == tod, "the scene did not close the basket on time: %s" % _short(cyc)
    assert eng._tp_invalid_stage == 0


def test_3b_the_age_close_ends_the_fallback_on_the_interleaved_drivers():
    """The age close runs in the interleaved drivers only. 0.0333 h = 119.9 s closes the 4-knee basket on tick 4, the tick after the arming add; no 1-level cycle may be closed by the stale countdown."""
    kw = dict(FB_TAKE, close_basket_at_age_hours=0.0333)
    for name, (cls, runner) in {"slow-il": (TickGridEngine, run_interleaved), "fast-il": (VEC, run_interleaved_fast)}.items():
        _eng, cyc = _run_il(cls, runner, FB_BASE, TAPE, **kw)
        assert _short(cyc)[0] == (4, "00:02:00", "basket_age", -8.0, True), "%s: %s" % (name, _short(cyc))
        assert [c for c in cyc if c.close_reason == "tp"] == [], "%s: the stale countdown closed a new basket: %s" % (name, _short(cyc))


@pytest.mark.parametrize("name", ["slow-single", "slow-il", "fast-il"])
def test_4_the_fallbacks_own_close_still_delays_the_reopen_by_one_tick(name):
    """THE TRAP: `_suppress_reopen_once` must survive `_close_all`. The fallback closes the basket on tick 5 (00:02:30) as "tp" and knee 1 reopens one tick later (00:03:00), not on the same tick.
    (The fast single-side walk never arms the fallback; its different scene is not part of this pin.)"""
    _eng, cyc = _four(FB_BASE, R2_TAPE, **FB_TAKE)[name]
    assert (cyc[0].levels, str(cyc[0].close_time)[11:19], cyc[0].close_reason) == (4, "00:02:30", "tp")
    assert str(cyc[1].open_time)[11:19] == "00:03:00", "the reopen after the fallback's own close is no longer delayed by one tick: %s" % cyc[1].open_time


def test_5_the_live_twin_ends_the_fallback_with_the_basket():
    """The live layer inherits `_settle_after_mutation` and `_tp_and_hit` and keeps its OWN copy of `_close_all`: the same scene through run_live_sim (the depth cutoff is wired live, T-115)."""
    kw = dict(FB_BASE, **FB_TAKE, close_basket_at_level=4)
    broker = SimBroker()
    eng = LiveTickGridEngine(broker, EngineSettings(**kw), pip_size=PIP, contract_size=CONTRACT, is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    res = run_live_sim(eng, broker, TAPE)
    assert _short(res) == [(4, "00:01:30", "basket_depth", -8.0, True), (1, "", None, -0.2, False)], _short(res)
    assert eng._tp_invalid_stage == 0 and eng.port_failures == []


def test_6_a_partial_live_close_keeps_the_countdown():
    """The live `_close_all` raises LivePartialClose when the port refuses some positions: the basket stays, so its countdown must stay too (the reset sits in the full-close tail only)."""
    import inspect
    src = inspect.getsource(LiveTickGridEngine._close_all)
    head, tail = src.split("raise LivePartialClose", 1)
    assert "_tp_invalid_stage" not in head and "_tp_invalid_stage = 0" in tail


FLAT = _fb_tape([1.1000] * 10)


def _stale_birth_run(driver):
    """A FLAT side that carries a stale countdown (stage 2) is handed a fresh tape: the first order is born on tick 1. Returns (cycles, engine)."""
    kw = dict(FB_BASE, **FB_TAKE)
    if driver in ("slow-single", "fast-single"):
        eng = _build(TickGridEngine if driver == "slow-single" else VEC, FB_BASE, **FB_TAKE)
        eng._tp_invalid_stage = 2
        return eng.run(FLAT.copy()), eng
    if driver in ("slow-il", "fast-il"):
        cls, runner = (TickGridEngine, run_interleaved) if driver == "slow-il" else (VEC, run_interleaved_fast)
        g = GateTimers()
        short = _build(cls, FB_BASE, is_buy=False, gates=g, quiet=True, **FB_TAKE)
        long_ = _build(cls, FB_BASE, is_buy=True, gates=g, **FB_TAKE)
        long_._tp_invalid_stage = 2
        _sc, lc = runner(short, long_, FLAT.copy(), deposit=10_000.0, stop_out_level_percent=50.0)
        return lc, long_
    broker = SimBroker()
    eng = LiveTickGridEngine(broker, EngineSettings(**kw), pip_size=PIP, contract_size=CONTRACT, is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    eng._tp_invalid_stage = 2
    return run_live_sim(eng, broker, FLAT), eng


@pytest.mark.parametrize("driver", ["slow-single", "fast-single", "slow-il", "fast-il", "live"])
def test_7_a_new_basket_never_inherits_a_countdown_it_did_not_arm(driver):
    """THE BIRTH NODE (the independent critic's finding C1, 18.10): `_close_all` resets the countdown only for the closes that pass through it. A basket that ends in `_close_remnant_cycle`
    (stop-out, a bite that took the last order, fuse closes, a broker-side close in the live twin) left it armed. Whatever is armed when a basket is BORN is stale; the unfixed engines closed
    the new knee 1 as "tp" at 00:01:00 (-0.20) on the slow, interleaved and live drivers."""
    cyc, eng = _stale_birth_run(driver)
    assert _short(cyc) == [(1, "", None, -0.2, False)], "%s: %s" % (driver, _short(cyc))
    assert eng._tp_invalid_stage == 0


def test_8_a_remnant_ending_leaves_nothing_for_the_next_basket():
    """The critic's scene on the real flow: four knees on a fall, the 4th add arms the countdown, the four orders are liquidated server-side (`_force_close_order` -> `_close_remnant_cycle`, not
    `_close_all`), the side reopens. Unfixed: a spurious (1, 00:03:00, "tp", -0.20) cycle between the liquidation and the open basket."""
    eng = _build(TickGridEngine, FB_BASE, **FB_TAKE)
    tape = _fb_tape(FB_FALL + [1.0964] * 14)
    eng._prepare_run(tape.copy())
    i = 0
    while i < 4:
        i = eng._step_tick(i)
    assert len(eng.orders) == 4 and eng._tp_invalid_stage == 2, "the scene did not arm the countdown on the 4th add"
    t3, b3 = eng._rt_times[3], float(eng._rt_bids[3])
    for o in list(eng.orders):
        eng._force_close_order(o, t3, b3, reason="stop_out")
    assert not eng.orders
    while i < eng._rt_n:
        i = eng._step_tick(i)
    cyc = eng._finish_run()
    assert _short(cyc) == [(4, "00:01:30", "stop_out", -8.0, True), (1, "", None, -0.2, False)], _short(cyc)
