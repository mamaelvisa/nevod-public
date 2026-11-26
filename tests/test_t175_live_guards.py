# -*- coding: utf-8 -*-
"""T-175: the three guards that stayed silent on 2026-08-27.

The incident cost 245 of 10 010 on a demo in ten minutes, and none of the
three things that should have stopped it did. Each test below reproduces
one of them, using the incident's own numbers so a regression reads as the
same failure rather than as an abstract assertion:

  1. a symbol only just added to Market Watch answers symbol_info_tick with
     a STALE tick; seeding the cursor there replays history as live;
  2. the engine asked to open at 1.4034 while the market stood at 1.616 and
     nothing compared the two - 250 fills went through;
  3. stop.flag was ignored for minutes because it is checked once per outer
     loop and the batch was a replayed tape.
"""
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

from python_bridge.live.mt5_broker import MT5Broker            # noqa: E402
from python_bridge.live.retcode_policy import Reaction         # noqa: E402


def _broker(**kw):
    """The guard is pure arithmetic on two floats, so the broker is built
    with the thinnest mt5 double that its constructor accepts."""
    fake = types.SimpleNamespace(
        symbol_info=lambda s: types.SimpleNamespace(
            digits=5, point=1e-05, trade_contract_size=100000.0,
            volume_min=0.01, volume_step=0.01, volume_max=500.0,
            filling_mode=1, trade_tick_size=1e-05),
        symbol_info_tick=lambda s: types.SimpleNamespace(bid=1.6, ask=1.6))
    return MT5Broker(mt5=fake, wal=None, symbol="EURCAD", magic=771010, **kw)


def test_hint_gap_refuses_the_incident_and_freezes():
    b = _broker()
    r = b._hint_gap(1.616, 1.4034)          # the real numbers of 27.08
    assert r is not None, "разрыв 15 процентов обязан быть отказом"
    assert r.reaction is Reaction.FREEZE, r
    assert "T-175" in r.note and "%" in r.note


def test_hint_gap_lets_ordinary_slippage_through():
    b = _broker()
    # two pips on a 1.61 cross is 0.012 percent - far under the ceiling
    assert b._hint_gap(1.61620, 1.61600) is None
    # exactly at the ceiling passes; a hair over does not
    assert b._hint_gap(1.0 * (1 + 0.005), 1.0) is None
    assert b._hint_gap(1.0 * (1 + 0.0051), 1.0) is not None


def test_hint_gap_is_relative_so_jpy_is_not_punished():
    """An ABSOLUTE tolerance would fire on every JPY quote and never on a
    3-digit one; the guard must behave the same on both."""
    b = _broker()
    assert b._hint_gap(157.204, 157.200) is None      # 0.0025 percent
    assert b._hint_gap(157.200, 136.000) is not None  # the same 15 percent


def test_hint_gap_off_when_disabled_or_hint_missing():
    assert _broker(hint_max_frac=0.0)._hint_gap(1.616, 1.4034) is None
    b = _broker()
    assert b._hint_gap(1.616, None) is None
    assert b._hint_gap(1.616, 0.0) is None


def test_stale_BATCH_is_fatal_not_traded():
    """The root cause: a batch of ancient ticks consumed as if it were live.
    Guarded at consumption, not at seeding - see the weekend test below for
    why seeding must stay permissive."""
    import numpy as np
    from python_bridge.live.driver import LiveDriver, LiveFatal
    from python_bridge.live.preflight import LiveConfig
    assert LiveConfig(symbol="EURCAD", magic=1, login=1).first_tick_max_age_sec == 60.0

    now = 1_787_000_000.0            # 2026, not 1970: fromtimestamp is real
    old_msc = int((now - 2 * 365 * 86400) * 1000)
    drv = LiveDriver.__new__(LiveDriver)
    drv.cfg = LiveConfig(symbol="EURCAD", magic=1, login=1)
    drv._last_tick_msc = old_msc - 10
    drv._clock = lambda: now
    drv.tick_batch = 1000
    batch = {"time_msc": np.array([old_msc], dtype=np.int64),
             "bid": np.array([1.4034]), "ask": np.array([1.4036])}
    drv.mt5 = types.SimpleNamespace(copy_ticks_from=lambda *a, **k: batch)
    with pytest.raises(LiveFatal) as e:
        LiveDriver._fetch_new_ticks(drv)
    assert "T-175" in str(e.value) and "HISTORY" in str(e.value)


def test_closed_market_does_not_block_the_start():
    """30.08, caught by the guard's own first cut: on a weekend the last tick
    is legitimately 31 hours old. Refusing to START then left both live bots
    down. No ticks come back, so nothing is replayed and nothing is fatal."""
    from python_bridge.live.driver import LiveDriver
    from python_bridge.live.preflight import LiveConfig
    now = 1_787_000_000.0            # 2026, not 1970: fromtimestamp is real
    drv = LiveDriver.__new__(LiveDriver)
    drv.cfg = LiveConfig(symbol="EURUSD", magic=1, login=1)
    drv._last_tick_msc = None
    drv._clock = lambda: now
    drv.tick_batch = 1000
    drv.mt5 = types.SimpleNamespace(
        symbol_info_tick=lambda s: types.SimpleNamespace(
            time_msc=int((now - 112507) * 1000)),      # the real weekend gap
        copy_ticks_from=lambda *a, **k: None)
    assert LiveDriver._fetch_new_ticks(drv) == 0        # started, waiting


def test_fresh_first_tick_is_accepted():
    from python_bridge.live.driver import LiveDriver
    from python_bridge.live.preflight import LiveConfig
    drv = LiveDriver.__new__(LiveDriver)
    drv.cfg = LiveConfig(symbol="EURCAD", magic=1, login=1)
    drv._last_tick_msc = None
    drv._clock = lambda: 1_787_000_000.0
    drv.tick_batch = 1000
    drv.mt5 = types.SimpleNamespace(
        symbol_info_tick=lambda s: types.SimpleNamespace(
            time_msc=int((1_787_000_000.0 - 5) * 1000)),
        copy_ticks_from=lambda *a, **k: None)
    assert LiveDriver._fetch_new_ticks(drv) == 0        # accepted, nothing new
    assert drv._last_tick_msc == int((1_787_000_000.0 - 5) * 1000)


def test_stop_flag_period_is_configured_and_small():
    """Not a behavioural test of the loop (that needs a whole driver), but
    the knob must exist and be small enough that a 100k-tick batch cannot
    outrun it: 100 000 / 2 000 = 50 checks inside one batch."""
    from python_bridge.live.preflight import LiveConfig
    cfg = LiveConfig(symbol="EURCAD", magic=1, login=1)
    assert 0 < cfg.stop_flag_every_ticks <= 5000, cfg.stop_flag_every_ticks
    assert 100_000 // cfg.stop_flag_every_ticks >= 20
