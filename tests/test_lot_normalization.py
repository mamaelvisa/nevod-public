"""Broker-valid lot volumes: the EA sends NormalizeDouble(lot, lot_exp=2)
for every order - the engine must produce the same rounded volumes, not raw
fractional lots a broker would reject (2026-07-07 parity audit finding)."""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine


def _engine(**setting_overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
        gap_control="op_stop", gap_max_order_stop=0,
    )
    base.update(setting_overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=0.0001, contract_size=100_000.0, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )


def test_lots_are_rounded_to_lot_exp_like_normalize_double():
    # factor 1.4 compounding from 0.01: raw lots 0.014, 0.0196, 0.02744 for
    # levels 2-4; NormalizeDouble(x, 2): 0.01, 0.02, 0.03. Since the op_stop
    # pending-ladder port (2026-07-08) a genuine gap places PENDING rungs
    # (generate_list_order_for_open NormalizeDouble's each rung's lot), so
    # the rounded tier lots are asserted on the ladder, not on instant fills.
    engine = _engine()
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame([
        (t0, 1.0999, 1.1001),
        (t0 + pd.Timedelta(seconds=1), 1.0598, 1.0600),  # a genuine 400-pip gap
    ], columns=["time", "bid", "ask"])

    engine.run(ticks)

    assert [o.lot for o in engine.orders] == pytest.approx([0.01])
    assert [p.lot for p in engine.pending_stops] == pytest.approx([0.01, 0.02, 0.03])
    # raw unrounded values would have been [0.014, 0.0196, 0.02744]


def test_rounding_happens_once_from_compounded_value_not_chained():
    # lvl 4 raw = 0.01 * 1.4^3 = 0.02744 -> 0.03; if the engine wrongly
    # compounded from the ROUNDED lvl-3 lot (0.02 * 1.4 = 0.028 -> 0.03) the
    # answer here happens to agree, so pin a case where they differ:
    # factor 1.9: raw lvl3 = 0.01*1.9^2 = 0.0361 -> 0.04
    # chained-wrong: round(0.01*1.9)=0.02, 0.02*1.9=0.038 -> 0.04 (same);
    # factor 2.6: raw lvl3 = 0.0676 -> 0.07; chained: round(0.026)=0.03,
    # 0.03*2.6 = 0.078 -> 0.08 (differs!)
    engine = _engine(multi_lots_factor=2.6)
    assert engine._lot_for_level(3) == pytest.approx(0.07)


def test_half_rounds_away_from_zero_like_mql():
    # 0.0025 lot at lot_exp=2: MQL NormalizeDouble -> 0.00? No: 0.0025 -> 0.00
    # is banker's; MQL gives 0.00... careful: NormalizeDouble(0.025, 2) = 0.03
    # (half away from zero), Python round(0.025, 2) = 0.02 (banker's).
    engine = _engine()
    assert engine._normalize_lot(0.025) == pytest.approx(0.03)
    assert engine._normalize_lot(0.014999) == pytest.approx(0.01)
    assert engine._normalize_lot(0.015) == pytest.approx(0.02)


def test_max_lot_cap_applied_before_rounding():
    # cap = 2.4 x base = 0.024 -> capped lot rounds to 0.02 (cap first, then
    # round - same order as calc_lot::get + NormalizeDouble in the EA)
    engine = _engine(multi_lots_factor=2.0, max_lot=2.4)
    assert engine._lot_for_level(3) == pytest.approx(0.02)  # raw 0.04 capped to 0.024 -> 0.02