"""timer_t whole-second semantics for the spread/vol cooldown gates (task
#105, 2026-07-19): MQL datetimes truncate milliseconds, so a 120s pause
armed on a tick at 15:15:38.743 ends at 15:17:38.000 sharp - a tick at
15:17:38.050 already re-checks. The old code armed at the raw millisecond
timestamp, releasing up to 999ms late; across a re-arm chain the phase
drift decides WHICH tick (relative to an M1 bar open, where the forming
bar's range is ~0) the gate finally clears on - the exact mechanism behind
real MT5's bar-boundary first-order opens (SELL 01-08's 15:18:00)."""

import numpy as np

from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine


def _engine(**settings_kw):
    return TickGridEngine(
        EngineSettings(candles_for_open_first_order=0, **settings_kw),
        pip_size=0.01, contract_size=1000, is_buy=False, point_size=0.001,
    )


def test_vol_cooldown_deadline_is_truncated_to_the_whole_second():
    eng = _engine(vol_candle_max_size=2, vol_stop_trade_timing=120)
    t_arm = np.datetime64("2025-01-08T15:15:38.743", "ns")
    assert not eng._is_vol_valid(t_arm, bar_range_pips=19.8)  # fails, arms the timer
    assert eng._gates.vol_until == np.datetime64("2025-01-08T15:17:38.000000000", "ns")
    # still blocked one tick before the whole-second deadline...
    assert not eng._is_vol_valid(np.datetime64("2025-01-08T15:17:37.900", "ns"), bar_range_pips=0.0)
    # ...but a tick 50ms AFTER the whole second already re-checks (the old
    # ms-anchored deadline 15:17:38.743 would still have blocked here)
    assert eng._is_vol_valid(np.datetime64("2025-01-08T15:17:38.050", "ns"), bar_range_pips=0.0)


def test_spread_cooldown_deadline_is_truncated_to_the_whole_second():
    eng = _engine(max_spread=4, max_spread_stop_trading_timing=30)
    t_arm = np.datetime64("2025-01-08T15:15:04.610", "ns")
    assert not eng._is_spread_valid(t_arm, spread_points=97)  # 97 > 40, arms
    assert eng._gates.spread_until == np.datetime64("2025-01-08T15:15:34.000000000", "ns")
    assert eng._is_spread_valid(np.datetime64("2025-01-08T15:15:34.010", "ns"), spread_points=10)
