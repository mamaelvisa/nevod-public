"""take_profit_control_timing ("ct") mechanism tests - values verified by
execution trace (see debug script used during development), not hand-
derived. Mirrors logic_handler.mqh's is_ct_elapsed()/the ct-override branch:
periodically, if no level has been added recently, shrink the TP target to
a near-breakeven price if the currently-tiered TP would still be a loss.

Note: for the EA's real (positive-correction) default configs, the tiered
TP offset is always >= the base take_proffit and profit_on_tp is a
mathematical identity (= offset * total_lot, always positive for tp_avg) -
so this override is currently dormant for anything the supervisor tunes
today. It only activates when the tiered pip offset itself goes negative
(a legal but unusual EA configuration, or something op_stop/commission
modeling might exercise later) - these tests deliberately construct that
case rather than relying on default-config behavior.
"""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _settings(**overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50,
        take_proffit_level1=2, take_proffit_level1_corr=-55,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=5,
        take_profit_control_timing=60, take_profit_control_noloss_fixpips=5,
        vol_candle_max_size=0,  # these tests exercise the ct-timer via large
                                # synthetic jumps, not the (default-on) vol filter
        # the ct-override only ever rescues a tp_avg basket (see
        # _maybe_apply_ct_timer's tp_type_for()=="tp_level_without_loss"
        # early-return: it's moot once the base algorithm is already
        # no-loss-based) - explicit here since EngineSettings' own default
        # changed to tp_level_without_loss (2026-07-06), which would
        # otherwise silently make this whole module's scenario a no-op.
        tp_type="tp_avg",
    )
    base.update(overrides)
    return EngineSettings(**base)


def _no_delay():
    return ExecutionDelayModel(min_ms=0, max_ms=0, seed=1)


def _stagnant_ticks():
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    rows = [
        (t0, 1.0999, 1.1001),
        # quiet tick while only lvl1 (profitable TP) is open: consumes the
        # EA's once-per-run FIRST-TICK ct check (is_ct_elapsed's
        # _is_first_tick fires immediately, ported 2026-07-08) while
        # profit_on_tp > 0, so the tests below exercise the TIMER path -
        # without this tick the first-tick check would fire on the first
        # quiet tick after the loss-making lvl2 and activate the override
        # regardless of take_profit_control_timing.
        (t0 + pd.Timedelta(milliseconds=500), 1.0999, 1.1001),
        (t0 + pd.Timedelta(seconds=1), 1.0899, 1.0901),
    ]
    for sec in range(2, 90, 2):
        rows.append((t0 + pd.Timedelta(seconds=sec), 1.0900, 1.0902))
    return pd.DataFrame(rows, columns=["time", "bid", "ask"])


def test_ct_override_activates_after_timing_elapses_with_no_progress():
    s = _settings()
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())

    engine.run(_stagnant_ticks())

    assert engine._ct_override_active == True
    # shrunk TP should be much closer to the stagnant price than the
    # original (loss-making) tiered TP would have been.
    # Basket lots are broker-normalized (2026-07-07 parity fix): lvl2's raw
    # 0.01*1.4=0.014 rounds to 0.01, so the no-loss base is the plain
    # midpoint (1.1001+1.0901)/2=1.0951, +5 fix pips = 1.0956 (the old
    # expected 1.09477 encoded the unrounded 0.014 lot no broker accepts).
    shrunk_tp = engine._tp_price(1.0901)
    assert shrunk_tp == pytest.approx(1.0956, abs=1e-9)


def test_ct_override_does_not_fire_before_timing_elapses():
    s = _settings(take_profit_control_timing=1000)  # never elapses within the test window
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())

    engine.run(_stagnant_ticks())

    assert engine._ct_override_active == False


def test_ct_override_never_needed_when_profit_on_tp_is_positive():
    # default (positive) tier correction - profit_on_tp is always positive
    # for tp_avg by construction (== offset * total_lot > 0), so ct never
    # needs to shrink anything, regardless of how long it's stagnant.
    s = _settings(take_proffit_level1_corr=1)
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())

    engine.run(_stagnant_ticks())

    assert engine._ct_override_active == False


def test_ct_override_disabled_when_timing_is_zero():
    s = _settings(take_profit_control_timing=0)
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())

    engine.run(_stagnant_ticks())

    assert engine._ct_override_active == False


def test_ct_state_resets_on_new_level_add():
    s = _settings()
    engine = TickGridEngine(s, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True, delay_model=_no_delay())

    engine.run(_stagnant_ticks())
    assert engine._ct_override_active == True

    # adding a new level should reset the override and the timer
    engine._add_level(pd.Timestamp("2025-01-01 00:02:00"), 1.0801)
    assert engine._ct_override_active == False
