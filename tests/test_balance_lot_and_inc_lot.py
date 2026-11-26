"""Balance-scaled base lot (CurrencyForMinLot / CurrencyFor001Lot + the
v1.54 MM block) and GapControl=inc_lot (task #8, 2026-07-09)."""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 12:00:00")


def _engine(is_buy=True, gates=None, **overrides):
    base = dict(
        lots=0.01, grid_step=10, grid_level=0, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.5, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0, max_spread=5,
    )
    base.update(overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=gates,
    )


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


# the EA's own unit-test table, verbatim (test_lot_calc.mqh:16-37):
# balance, lot_exp, currency_for_min_lot, min_lot -> expected base lot
EA_VECTORS = [
    (1000, 3, 1000, 0.01, 0.010), (1050, 3, 1000, 0.01, 0.010),
    (1100, 3, 1000, 0.01, 0.011), (1150, 3, 1000, 0.01, 0.011),
    (1200, 3, 1000, 0.01, 0.012), (1250, 3, 1000, 0.01, 0.012),
    (1300, 3, 1000, 0.01, 0.013), (1350, 3, 1000, 0.01, 0.013),
    (1400, 3, 1000, 0.01, 0.014), (1450, 3, 1000, 0.01, 0.014),
    (1500, 3, 1000, 0.01, 0.015), (1550, 3, 1000, 0.01, 0.015),
    (1600, 3, 1000, 0.01, 0.016), (1650, 3, 1000, 0.01, 0.016),
    (1700, 3, 1000, 0.01, 0.017), (1750, 3, 1000, 0.01, 0.017),
    (1850, 3, 1000, 0.01, 0.018), (1900, 3, 1000, 0.01, 0.019),
    (1950, 3, 1000, 0.01, 0.019), (2000, 3, 1000, 0.01, 0.020),
]


@pytest.mark.parametrize("balance,lot_exp,threshold,min_lot,expected", EA_VECTORS)
def test_base_lot_matches_the_ea_unit_test_table(balance, lot_exp, threshold, min_lot, expected):
    eng = _engine(lots=min_lot, lot_exp=lot_exp, currency_for_min_lot=threshold,
                  market_lot_min=0.001)
    eng._account_funds_fn = lambda use_balance: balance
    assert eng._base_lot() == pytest.approx(expected, abs=1e-12)


def test_v154_mm_block_funds_shaping():
    # funds = (equity - NotUsedCurrency) * UsedCurrencyPercent/100
    eng = _engine(lots=0.01, currency_for_min_lot=1000, not_used_currency=500.0,
                  used_currency_percent=40.0, use_balance_for_mm=False,
                  market_lot_min=0.001, lot_exp=3)
    eng._account_funds_fn = lambda use_balance: 3000.0 if use_balance else 2500.0
    # equity path: (2500-500)*0.4 = 800 -> 0.01*0.8 = 0.008
    assert eng._base_lot() == pytest.approx(0.008, abs=1e-12)


def test_sequential_run_with_balance_lot_fails_loudly():
    eng = _engine(currency_for_min_lot=1000)
    with pytest.raises(RuntimeError, match="interleaved account context"):
        eng.run(_ticks([(0, 1.0999, 1.1000)]))


def test_interleaved_knee1_rescales_with_realized_balance():
    gates = GateTimers()
    short_eng = _engine(is_buy=False, gates=gates, open_first_order=False)
    long_eng = _engine(is_buy=True, gates=gates, lots=0.1, currency_for_min_lot=1000,
                       take_proffit=50, tp_type="tp_avg")
    rows = [
        (0, 1.09995, 1.1000),    # knee1: 0.1 * (10000/1000) = 1.0 lot
        (10, 1.10051, 1.10056),  # +5.1 pips clears tp_avg 5? no - tp 50 pips
        (20, 1.10510, 1.10515),  # bid +51.5p >= tp -> close: +51.5p x 1.0 lot = ~$515
        (30, 1.10520, 1.10525),  # reopened knee1 sizes off ~10515: 0.1*10.515 -> 1.05
    ]
    run_interleaved(short_eng, long_eng, _ticks(rows))
    closed = [c for c in long_eng.cycles if c.closed]
    assert closed and closed[0].profit > 500
    # the same-tick reopen after the TP close already sized off the NEW balance
    assert long_eng.orders and long_eng.orders[0].lot == pytest.approx(1.05, abs=1e-12)


def test_inc_lot_chain_normal_and_gap_boosted():
    eng = _engine(lots=0.1, gap_control="inc_lot")
    rows = [
        (0, 1.0999, 1.1000),      # knee1 @1.1000 lot 0.1
        (10, 1.0988, 1.09890),    # 11.1p fall: ordinary pair -> x1.5 = 0.15
        (20, 1.09638, 1.09640),   # 25p from last: overshoot 15p >= GapMinPips ->
                                  # boosted min(0.15*2.0, 0.15*(1.5+1.5*1.5*0.5)) = 0.30
    ]
    eng.run(_ticks(rows))
    assert [o.lot for o in eng.orders] == pytest.approx([0.1, 0.15, 0.30], abs=1e-12)
    # inc_lot never builds pending ladders - all market fills
    assert eng.pending_stops == []


def test_inc_lot_with_min_order_mult_stays_flat():
    # get_by_min_order's inc_lot branch is commented out in the EA - lots
    # stay at the cycle base
    eng = _engine(lots=0.1, gap_control="inc_lot", mult_type="min_order")
    rows = [
        (0, 1.0999, 1.1000),
        (10, 1.0988, 1.09890),
        (20, 1.09638, 1.09640),
    ]
    eng.run(_ticks(rows))
    assert [o.lot for o in eng.orders] == pytest.approx([0.1, 0.1, 0.1], abs=1e-12)


def test_minlot_fallback_count_tracks_when_the_floor_actually_triggers():
    """TLAP T08 (docs/TLAP_BACKLOG.md): _base_lot()'s own floor behavior is
    unchanged (still max(scaled, market_lot_min)) - this only checks the
    NEW diagnostic counter added alongside it."""
    eng = _engine(lots=0.01, currency_for_min_lot=1000, market_lot_min=0.01)
    eng._account_funds_fn = lambda use_balance: 10.0  # far too low: scaled truncates to 0
    assert eng.minlot_fallback_count == 0
    lot = eng._base_lot()
    assert lot == pytest.approx(0.01)  # floored, not refused
    assert eng.minlot_fallback_count == 1


def test_minlot_fallback_count_stays_zero_when_the_scaled_lot_never_needs_flooring():
    eng = _engine(lots=0.01, currency_for_min_lot=1000, market_lot_min=0.001)
    eng._account_funds_fn = lambda use_balance: 2000.0  # scales up, well above the floor
    eng._base_lot()
    assert eng.minlot_fallback_count == 0
