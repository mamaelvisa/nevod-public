"""[Market closed] trade-session rejection model (task #107, 2026-07-19).

Real evidence: 432x `failed market buy ... [Market closed]` at XAUUSD
01:01:00-01:04:58 (scripts/_diag_xau6_agentlog.log) and `failed modify ...
[Market closed]` clusters at EURUSD 00:01:31-00:04:55 in every saved
verification log - the tester rejects order sends inside the symbol's
daily trade break even while quote ticks flow. The EA retries every tick,
so the net effect on OPENS/ADDS is a denial until the session opens -
modeled as TickGridEngine's trade_closed_windows (checked LAST, after
every EA-side gate, because the real rejection happens at OrderSend)."""

import numpy as np

from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge import symbol_spec


def _engine(**kw):
    return TickGridEngine(
        EngineSettings(candles_for_open_first_order=0),
        pip_size=0.0001, contract_size=100000, is_buy=False, point_size=0.00001,
        **kw,
    )


def test_no_windows_keeps_old_behavior():
    eng = _engine()
    t = np.datetime64("2025-01-08T00:02:00", "ns")  # Wednesday, inside FX break
    assert eng._trade_session_closed(t) is False
    assert eng._can_open_first_order(t, spread_points=1, bar_range_pips=0.0)


def test_fx_break_denies_opens_and_adds_with_market_closed_keys():
    eng = _engine(trade_closed_windows=[(0, 5)])
    inside = np.datetime64("2025-01-08T00:02:31", "ns")
    boundary_open = np.datetime64("2025-01-08T00:05:00", "ns")  # [start, end)
    assert eng._trade_session_closed(inside) is True
    assert eng._trade_session_closed(boundary_open) is False
    assert not eng._can_open_first_order(inside, spread_points=1, bar_range_pips=0.0)
    assert eng.gate_denials.get("fo_market_closed") == 1
    assert eng._can_open_first_order(boundary_open, spread_points=1, bar_range_pips=0.0)


def test_metal_window_matches_the_xau_evidence():
    eng = _engine(trade_closed_windows=[(60, 65)])
    # the exact real failure boundaries from _diag_xau6_agentlog.log
    assert eng._trade_session_closed(np.datetime64("2025-01-06T01:01:00", "ns"))
    assert eng._trade_session_closed(np.datetime64("2025-01-06T01:04:58", "ns"))
    assert not eng._trade_session_closed(np.datetime64("2025-01-06T01:05:00", "ns"))
    assert not eng._trade_session_closed(np.datetime64("2025-01-06T00:59:59", "ns"))


def test_spec_helper_windows():
    """Widened 2026-07-24 (core #108 UPDATE 42) from a Market-closed
    rejection census: FX also closes the evening edge [23:55, 24:00)
    (CHFJPY_s4: four `failed market ... [Market closed]` at exactly
    23:55:00, one unrejected python order held 8 months), and the metals
    break is the full [00:00, 01:05) (XAUUSD_s1: 7457 rejections between
    00:20 and 01:04 while quote ticks flow).

    T82 (2026-08-13): these windows are no longer hardcoded - they are
    derived from the symbol's PROBED trade sessions (SymbolInfoSessionTrade
    via tools/session_probe). The probe CONFIRMED both classes to the
    minute: EURUSD trades 00:05-23:55, XAUUSD 01:05-23:55. The values below
    are therefore unchanged evidence, now with a source; only the ORDER
    differs (derived windows come out ascending), and the gate iterates all
    of them, so order carries no meaning - compared as sets."""
    fx = symbol_spec.load("EURUSD")
    assert set(symbol_spec.trade_closed_windows(fx)) == {(1435, 1440), (0, 5)}
    xau = symbol_spec.load("XAUUSD")
    assert set(symbol_spec.trade_closed_windows(xau)) == {(1435, 1440), (0, 65)}


def test_missing_sessions_refuses_instead_of_guessing():
    """T82, the operator's order: no session spec -> no run. The old code
    silently handed every non-metal symbol the FX guess; on gold the guess
    was right for opens and the engine still FILLED closes in the break."""
    import dataclasses
    import pytest
    stale = dataclasses.replace(symbol_spec.load("EURUSD"), sessions=None)
    with pytest.raises(RuntimeError, match="no trade sessions"):
        symbol_spec.trade_closed_windows(stale)


def test_weekday_varying_sessions_refuse_rather_than_flatten():
    """The engine's window model is minute-of-day with no weekday axis. A
    symbol whose trading days differ cannot be represented, and guessing one
    day's schedule for all of them is the exact failure this task is about."""
    import dataclasses
    import pytest
    odd = dict(symbol_spec.SESSIONS_ROBOFOREX_FX)
    odd["trade"] = dict(odd["trade"])
    odd["trade"]["3"] = [[300, 1200]]          # Wednesday differs
    spec = dataclasses.replace(symbol_spec.load("EURUSD"), sessions=odd)
    with pytest.raises(RuntimeError, match="differ between weekdays"):
        symbol_spec.trade_closed_windows(spec)
