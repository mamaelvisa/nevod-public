# -*- coding: utf-8 -*-
"""T-481: the floor after a TRUNCATED stop-out counts the breach loss once.

Measured 28.09.2026 (scripts/t481_truncation_floor.py, T58_EURUSD fold0
4bb33e1c, deposit 10 000): engine floor 25 737 with --truncate-at-stop-out
against 16 270 without it, while the real drawdown at the breach was 9 866.
The equity stream took its BALANCE from the truncated cycles - which book the
basket open at the breach as a loss at that instant - and its FLOATING from
the raw engines on every tick, where the same basket kept hanging.

After the fix the truncated account is flat from the breach on. Pinned here
through run_one_trial on a synthetic tape that stops out and then keeps
falling (so the raw basket gets much deeper than it was at the breach - the
double count, if it came back, would be large and visible):

(a) the truncated floor IS the drawdown at the breach (deposit minus the
    detector's equity there) and is not larger than the untruncated floor;
(b) the same on the interleaved driver with both sides (the standard recipe
    --interleaved --truncate-at-stop-out --use-ledger-sweep), within the one
    knee of the healthy side's floating the confiscation ledger sweeps away;
(c) no breach -> truncation changes nothing;
(d) the hourly curves and the payload's cycles stay RAW: they are the pair the
    capital machine rebuilds the unconstrained run from.
"""
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from python_bridge.loadtest.supervisor_worker import run_one_trial
from python_bridge.tick_cache import TickArrays

# the floor of the standard recipe (--truncate-at-stop-out) had no test at all
# until this one - it goes on the commit path, like the T-362/T-351 engine guards
pytestmark = pytest.mark.guard

PIP = 0.0001
T0 = pd.Timestamp("2025-01-06 01:00:00")   # a Monday, clear of the 23:55-00:05 trade break
DEPOSIT = 2_000.0


def _tape():
    """1 tick/s: the bid falls 300 pips (the buy ladder of 0.1 lot per 20 pips
    breaches a 2 000 deposit on the way), falls 200 more AFTER the breach, then
    rises 700 so the raw basket finally takes. Spread 0.2 pip, no rollover."""
    bids = [1.1000]
    for sgn, pips in ((-1, 300), (-1, 200), (+1, 700)):
        for _ in range(pips * 10):
            bids.append(bids[-1] + sgn * PIP / 10)
    bids = np.round(np.array(bids), 6)
    times = T0 + pd.to_timedelta(np.arange(len(bids)), unit="s")
    return pd.DataFrame({"time": times, "bid": bids, "ask": np.round(bids + 0.2 * PIP, 6)})


@contextmanager
def _cache():
    tape = _tape()
    arrays = TickArrays(tape["time"].values, tape["bid"].to_numpy(), tape["ask"].to_numpy())
    with patch("python_bridge.tick_cache.load_pip_size", return_value=PIP), \
         patch("python_bridge.tick_cache.load_or_fetch_mmap", return_value=arrays), \
         patch("python_bridge.tick_cache.load_or_fetch_rates", return_value=pd.DataFrame()), \
         patch("python_bridge.tick_cache.assert_data_verified", return_value=None), \
         patch("python_bridge.tick_cache.window_checksum", return_value=None):
        yield


def _cfg():
    c = {"use_adx_gate": False, "use_probe": False}
    for s in ("buy", "sell"):
        c.update({f"grid_step_base_pips_{s}": 20, f"take_proffit_base_pips_{s}": 10,
                  f"multi_lots_factor_base_{s}": 1.0, f"mult_stop_base_{s}": 0,
                  f"max_lot_base_{s}": 0.0, f"lots_base_{s}": 0.1})
    return c


def _run(truncate, deposit=DEPOSIT, **kw):
    args = dict(reference_deposit=deposit, grace_period_days=0, direction="buy",
                static_mode=True, require_cache=True, delay_min_ms=0, delay_max_ms=0,
                check_stop_out=True, truncate_at_stop_out=truncate, use_ledger_sweep=True,
                account_leverage=500, stop_out_level_percent=50.0)
    args.update(kw)
    with _cache():
        return run_one_trial(_cfg(), "EURUSD", datetime(2025, 1, 6), datetime(2025, 1, 8), **args)


def _breach_drawdown(result, deposit=DEPOSIT):
    so = result["stop_out"]
    assert so["outcome"]["stopped_out"] is True, "тест бессмыслен: стоп-аута нет"
    return deposit - float(so["combined_equity_usd"])


def test_truncated_floor_is_the_drawdown_at_the_breach():
    trunc, full = _run(True), _run(False)
    real = _breach_drawdown(trunc)
    ft = trunc["metrics"]["equity_max_drawdown"]
    ff = full["metrics"]["equity_max_drawdown"]
    # not vacuous: the raw basket keeps sinking after the breach, so the old
    # double count (breach loss + that deeper floating) would be far above
    # both numbers - measured on this tape before the fix: 6 860.74
    assert ff > 2 * real, (ff, real)
    assert ft == pytest.approx(real, abs=0.01), (ft, real)
    assert ft <= ff
    # the dip below the fixed deposit is the same single episode
    assert trunc["metrics"]["initial_equity_drawdown_max"] == pytest.approx(real, abs=0.01)
    # and the truncated books agree with themselves: one cycle, the breach loss
    assert trunc["metrics"]["net_profit"] == pytest.approx(-real, abs=0.01)


def test_truncated_floor_on_the_interleaved_driver_with_both_sides():
    kw = dict(direction="both", use_interleaved=True)
    trunc, full = _run(True, **kw), _run(False, **kw)
    real = _breach_drawdown(trunc)
    ft = trunc["metrics"]["equity_max_drawdown"]
    assert ft <= full["metrics"]["equity_max_drawdown"]
    # the sell side is IN PROFIT while the buy side sinks: its floating lifts
    # the equity peak above the deposit and, booked positive at the breach, is
    # swept out by the confiscation ledger - each is at most one open knee of
    # it (10 pips on 0.1 lot = 10 USD), never the breach loss again
    assert real - 0.01 <= ft <= real + 20.0, (ft, real)


def test_no_breach_means_truncation_changes_nothing():
    big = 1_000_000.0
    trunc, full = _run(True, deposit=big), _run(False, deposit=big)
    assert trunc["stop_out"]["outcome"]["stopped_out"] is False
    assert trunc["metrics"] == full["metrics"]


def test_hourly_curves_and_payload_cycles_stay_raw():
    """They are built from the raw engines and paired in the payload with the
    RAW cycles - the capital machine (scripts/t268_mutual_aid.py) rebuilds the
    unconstrained run from exactly that pair and applies its own stop-out.
    Truncating one half of the pair would make the machine mix two worlds."""
    trunc, full = _run(True), _run(False)
    assert trunc["hourly_curves"] == full["hourly_curves"]
    assert trunc["cycles"] == full["cycles"]
