# -*- coding: utf-8 -*-
"""T-477: a lever the chosen driver does not execute is REFUSED, not ignored.

Found 28.09.2026 by the T-366 mini-run: a config with guard_close_all_by_
drawdown_money = 7000 came back from the per-side driver as a COPY of its
control (142 cycles, the same curves, floating minimum -11311, not one fire).
run_one_trial built AccountGuards only on the --interleaved path, and each
side's own VectorizedTickGridEngine has no account to evaluate them on. The
same class held for close_basket_at_age_hours: the single-side fast engine's
event walk never calls _maybe_close_by_age.

What is pinned here, through run_one_trial itself on a synthetic tape:

(a) an armed guard on the per-side driver -> ValueError, like an invalid
    config; the SAME guard on --interleaved fires (guard_close_all cycles),
    and does not fire with the guard at zero - so the tape reaches it and the
    refusal is not about a guard that could never act;
(b) --interleaved that silently FELL BACK to the per-side driver (direction
    not both, a delay, a pickled checkpoint) is refused too, and the message
    names the reason of the fallback;
(c) close_basket_at_age_hours: refused per-side, fires interleaved, and NOT
    refused where the mode itself neutralises the lever (static mode zeroes it);
(d) a guard MODIFIER alone (an _off level, the bite interval, the stop-trade
    flag) is inert on every driver and is not refused - neither is a default
    config, which is the prediction of the task: no campaign is hit.
"""
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from python_bridge.config import SupervisorConfig
from python_bridge.engine.tick_core import AccountGuards
from python_bridge.loadtest.supervisor_worker import (
    GUARD_THRESHOLDS, armed_account_guards, interleaved_contract_breaks, run_one_trial)
from python_bridge.tick_cache import TickArrays

# a refusal is an instrument's honesty - on the commit path, like T-180's
pytestmark = pytest.mark.guard

PIP = 0.0001
T0 = pd.Timestamp("2025-01-06 01:00:00")   # a Monday, clear of the 23:55-00:05 trade break

_GEOM = {"open_positions": True, "open_first_order": True, "grid_step": 20,
         "take_proffit": 10, "multi_lots_factor": 1.0, "mult_stop": 0, "max_lot": 0.0}
_ROW = {"time": int(datetime(2024, 1, 1).timestamp()), "long": dict(_GEOM), "short": dict(_GEOM)}


def _tape():
    """1 tick/s: the bid falls 500 pips (the buy ladder deepens past every
    threshold below), then rises 700 (everything takes). Spread 0.2 pip."""
    bids = [1.1000]
    for sgn, pips in ((-1, 500), (+1, 700)):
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
         patch("python_bridge.tick_cache.window_checksum", return_value=None), \
         patch("python_bridge.precompute_backtest_overrides.build_schedule_rows",
               return_value=[_ROW]):
        yield


def _cfg(**over):
    c = {"use_adx_gate": False, "use_probe": False}
    for s in ("buy", "sell"):
        c.update({f"grid_step_base_pips_{s}": 20, f"take_proffit_base_pips_{s}": 10,
                  f"multi_lots_factor_base_{s}": 1.0, f"mult_stop_base_{s}": 0,
                  f"max_lot_base_{s}": 0.0, f"lots_base_{s}": 0.1})
    c.update(over)
    return c


def _run(cfg, **kw):
    args = dict(reference_deposit=10_000.0, grace_period_days=0, direction="both",
                require_cache=True, delay_min_ms=0, delay_max_ms=0, static_mode=True)
    args.update(kw)
    with _cache():
        return run_one_trial(cfg, "EURUSD", datetime(2025, 1, 6), datetime(2025, 1, 8), **args)


def _reasons(result):
    return [c["close_reason"] for c in result["cycles"]]


GUARD = {"guard_close_all_by_drawdown_money": 500.0}


# --- (a) the guard: refused per-side, fires interleaved ---------------------

def test_an_armed_guard_on_the_per_side_driver_is_refused():
    with pytest.raises(ValueError) as e:
        _run(_cfg(**GUARD), use_interleaved=False)
    msg = str(e.value)
    assert "guard_close_all_by_drawdown_money=500.0" in msg
    assert "T-477" in msg and "--interleaved" in msg


def test_the_same_guard_fires_on_the_interleaved_driver():
    fired = _run(_cfg(**GUARD), use_interleaved=True)
    assert "guard_close_all" in _reasons(fired), _reasons(fired)
    # not vacuous: at zero the tape runs the ladder with no guard close at all
    control = _run(_cfg(), use_interleaved=True)
    assert "guard_close_all" not in _reasons(control)
    assert _reasons(fired) != _reasons(control)


# --- (b) the silent fallback from --interleaved -----------------------------

@pytest.mark.parametrize("kw, named", [
    ({"delay_min_ms": 50, "delay_max_ms": 200}, "delay 50/200 ms"),
    ({"direction": "buy"}, "direction 'buy'"),
    ({"save_checkpoint_paths": {"long": "unused.ckpt", "short": "unused.ckpt"}},
     "save a pickled checkpoint"),
])
def test_a_silent_fallback_from_interleaved_is_refused_and_named(kw, named):
    with pytest.raises(ValueError) as e:
        _run(_cfg(**GUARD), use_interleaved=True, **kw)
    msg = str(e.value)
    assert "--interleaved was requested" in msg and named in msg, msg


def test_the_contract_helper_is_the_old_use_il_condition():
    """use_il used to be one inline expression; it now reads
    interleaved_contract_breaks, which also writes the refusal text. The two
    must be the same rule on every combination the old expression saw."""
    for direction in ("both", "buy", "sell"):
        for dmin, dmax in ((0, 0), (0, 1), (50, 0), (50, 200)):
            for resume in (None, {}, {"long": "x"}):
                for save in (None, {}, {"short": "y"}):
                    old = (direction == "both" and dmin == 0 and dmax == 0
                           and not resume and not save)
                    new = not interleaved_contract_breaks(direction, dmin, dmax, resume, save)
                    assert new == old, (direction, dmin, dmax, resume, save)


# --- (c) the age close -------------------------------------------------------

AGE = {"close_basket_at_age_hours_base_buy": 0.5}


def test_age_close_is_refused_per_side_and_fires_interleaved():
    # adaptive mode: static mode neutralises the lever (next test)
    with pytest.raises(ValueError) as e:
        _run(_cfg(**AGE), use_interleaved=False, static_mode=False)
    assert "close_basket_at_age_hours_base_buy=0.5" in str(e.value)
    fired = _run(_cfg(**AGE), use_interleaved=True, static_mode=False)
    assert "basket_age" in _reasons(fired), _reasons(fired)


def test_static_mode_neutralises_the_age_lever_and_is_not_refused():
    """static_engine_settings zeroes close_basket_at_age_hours (a run claiming
    identity with a .set cannot carry it), so the per-side engine gets 0 and
    there is nothing it would fail to execute."""
    result = _run(_cfg(**AGE), use_interleaved=False, static_mode=True)
    assert "basket_age" not in _reasons(result)


# --- (d) what is NOT refused -------------------------------------------------

def test_inert_guard_modifiers_are_not_refused():
    # the two modifiers validate() lets through alone (an _off level without
    # its trip is already refused there as a guard that could never release)
    inert = {"guard_bite_interval_sec": 60, "guard_close_all_by_drawdown_stop_trade": True}
    result = _run(_cfg(**inert), use_interleaved=False)
    assert result["metrics"]["trades"] > 0
    assert armed_account_guards(SupervisorConfig(symbol="EURUSD", **inert).account_guards()) == []
    assert armed_account_guards(AccountGuards(stop_trade_by_drawdown_percent_off=5.0,
                                              stop_trade_by_drawdown_money_off=100.0)) == []


def test_a_default_config_carries_no_armed_guard():
    """The task's prediction: the refusal hits no campaign, because every
    champion and pool config keeps the guards at their defaults (T427 census)."""
    assert armed_account_guards(SupervisorConfig(symbol="EURUSD").account_guards()) == []
    assert armed_account_guards(None) == []


def test_armed_means_what_the_prelude_fires_on():
    for name in GUARD_THRESHOLDS:
        assert armed_account_guards(AccountGuards(**{name: 1.0})) == [name]
        assert armed_account_guards(AccountGuards(**{name: -1.0})) == []
    # the bite needs its interval too (tick_prelude: both > 0)
    assert armed_account_guards(AccountGuards(bite_by_drawdown_percent=10.0,
                                              bite_interval_sec=0)) == []
    two = AccountGuards(close_all_by_profit_money=5.0, no1order_by_drawdown_percent=3.0)
    assert armed_account_guards(two) == ["close_all_by_profit_money",
                                         "no1order_by_drawdown_percent"]
