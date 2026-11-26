"""T-600 E2 (18.10.2026): the steps half of the depth-close re-entry gate waits for a RETRACEMENT, as designed - not for a further adverse move.

THE HOLE. `TickGridEngine._depth_gate_blocks` computed the distance from the close price with the sign of the ADD logic (price against us): a BUY basket closed at depth released its side only after the
price had FALLEN another `reopen_after_depth_close_steps` steps, and stayed blocked while the price came back. The design (docs/tasks/Т80_проектное_решение_2026-08-14.md, decisions 4-5: "откат
отсчитывается ОТ ЦЕНЫ ЗАКРЫТИЯ, в шагах сетки"), the settings docstring and the comment inside the method all say retracement. Only the hours half had a test (tests/test_live_depth_cutoff.py), and nobody
ran with the steps gate armed (no champion, no live bot, no lab script), so no verdict moved; the sign is fixed and the direction is pinned here.

THE SCENE: a four-knee BUY basket on a fall of 12 pips a tick is closed by the depth cutoff at knee 4 (00:01:30, close price 1.0964); the fall goes on to 1.0945, then the price comes back to 1.0975.
With one step (10 pips) the gate must hold through the fall and release on the bounce (ask 1.0977 is 13 pips above the close price): the first order of the next basket opens at 00:04:00. The unfixed code
released at 00:02:30, on the further fall (ask 1.0947 is 17 pips BELOW the close price). Without the gate the side reopens on the very next tick (00:02:00).
"""
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.live.broker_port import SimBroker
from python_bridge.live.engine_live import LiveTickGridEngine
from python_bridge.live.sim_harness import run_live_sim

from test_t523_core_review import CONTRACT, FB_BASE, FB_FALL, PIP, _build, _fb_tape, _four

pytestmark = pytest.mark.guard

BASE = dict(FB_BASE, take_proffit=200)                       # a take no tick of the scene reaches: only the depth cutoff closes the basket
TAPE = _fb_tape(FB_FALL + [1.0955, 1.0945, 1.0945, 1.0960, 1.0975, 1.0975, 1.0975, 1.0975])
DRIVERS = ["slow-single", "fast-single", "slow-il", "fast-il"]
T0 = pd.Timestamp("2025-01-06 00:00:00")


def _gate_engine(is_buy, **overrides):
    """A bare engine whose gate was armed by a depth close at the price 1.1000, one minute ago."""
    eng = _build(TickGridEngine, BASE, is_buy=is_buy, **overrides)
    eng._depth_gate_time = T0
    eng._depth_gate_price = 1.1000
    return eng


def test_1_a_buy_gate_waits_for_the_price_to_come_back_up():
    eng = _gate_engine(True, reopen_after_depth_close_steps=2.0)            # two steps of 10 pips = 20 pips above the close price
    t = T0 + pd.Timedelta(minutes=1)
    assert eng._depth_gate_blocks(t, 1.0980) is True                        # 20 pips FURTHER down: the unfixed code released here
    assert eng._depth_gate_blocks(t, 1.1010) is True                        # 10 pips back up: not enough
    assert eng._depth_gate_blocks(t, 1.1019) is True
    assert eng._depth_gate_time is not None                                 # still armed
    assert eng._depth_gate_blocks(t, 1.1021) is False                       # 21 pips back up: released ...
    assert eng._depth_gate_time is None and eng._depth_gate_price is None   # ... and disarmed for good


def test_2_a_sell_gate_waits_for_the_price_to_come_back_down():
    eng = _gate_engine(False, reopen_after_depth_close_steps=2.0)
    t = T0 + pd.Timedelta(minutes=1)
    assert eng._depth_gate_blocks(t, 1.1020) is True                        # 20 pips FURTHER up: the unfixed code released here
    assert eng._depth_gate_blocks(t, 1.0990) is True
    assert eng._depth_gate_blocks(t, 1.0981) is True
    assert eng._depth_gate_blocks(t, 1.0979) is False
    assert eng._depth_gate_time is None


def test_2b_the_release_distance_is_inclusive():
    """Exactly `steps` steps back releases the side (blocked only while moved < need). Binary-exact numbers (pip 0.25: step 2.5, need 5.0) keep the float noise out of the boundary."""
    t = T0 + pd.Timedelta(minutes=1)
    for is_buy, price_at_need, price_short in ((True, 105.0, 104.75), (False, 95.0, 95.25)):
        eng = TickGridEngine(EngineSettings(**dict(BASE, reopen_after_depth_close_steps=2.0)), pip_size=0.25, contract_size=CONTRACT, is_buy=is_buy,
                             delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
        eng._depth_gate_time, eng._depth_gate_price = T0, 100.0
        assert eng._depth_gate_blocks(t, price_short) is True, is_buy
        assert eng._depth_gate_blocks(t, price_at_need) is False, is_buy


def test_3_both_halves_must_hold_when_both_are_configured(monkeypatch):
    """AND, not OR (decision of T80): the delay may not expire the retracement requirement."""
    t = T0 + pd.Timedelta(minutes=1)
    for hours_elapsed, price, blocked in ((5.0, 1.0990, True),              # the delay is served, the price has not come back
                                          (1.0, 1.1030, True),              # the price is back, the delay is not served
                                          (5.0, 1.1030, False)):            # both
        eng = _gate_engine(True, reopen_after_depth_close_steps=2.0, reopen_after_depth_close_hours=4.0)
        monkeypatch.setattr(eng, "_session_hours_between", lambda a, b, cap, h=hours_elapsed: h)
        assert eng._depth_gate_blocks(t, price) is blocked, (hours_elapsed, price)


@pytest.mark.parametrize("steps", [1.0])
def test_4_the_gate_holds_through_the_fall_and_releases_on_the_bounce_on_every_driver(steps):
    out = _four(BASE, TAPE, close_basket_at_level=4, reopen_after_depth_close_steps=steps)
    for name in DRIVERS:
        _eng, cyc = out[name]
        assert (cyc[0].levels, str(cyc[0].close_time)[11:19], cyc[0].close_reason) == (4, "00:01:30", "basket_depth"), name
        assert str(cyc[1].open_time)[11:19] == "00:04:00", "%s: the next basket opened at %s, not on the bounce" % (name, cyc[1].open_time)


def test_5_without_the_steps_gate_the_side_reopens_on_the_next_tick():
    """Control: the scene is not vacuous - what holds the side in test 4 is the gate."""
    out = _four(BASE, TAPE, close_basket_at_level=4)
    for name in DRIVERS:
        assert str(out[name][1][1].open_time)[11:19] == "00:02:00", name


def test_6_the_live_twin_waits_for_the_bounce_too():
    """The live layer inherits `_depth_gate_blocks` and `_can_open_first_order` and arms the gate in its own `_close_all` (T-115)."""
    kw = dict(BASE, close_basket_at_level=4, reopen_after_depth_close_steps=1.0)
    broker = SimBroker()
    eng = LiveTickGridEngine(broker, EngineSettings(**kw), pip_size=PIP, contract_size=CONTRACT, is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    res = run_live_sim(eng, broker, TAPE)
    assert (res[0].levels, res[0].close_reason) == (4, "basket_depth")
    assert str(res[1].open_time)[11:19] == "00:04:00", res[1].open_time
    assert eng.port_failures == []
