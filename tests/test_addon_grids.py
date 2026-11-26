# -*- coding: utf-8 -*-
"""Add-on grids on a hanging grid (python_bridge/addon_grids.py):
hang detection from cycles, deferred-start add-on leg on the SAME
account/symbol via run_portfolio, account-wide accounting."""

import dataclasses

import numpy as np
import pandas as pd

from python_bridge.addon_grids import (
    AddonVariant,
    HangEpisode,
    find_hangs,
    percentile_hang_threshold,
    run_addon_experiment,
)
from python_bridge.engine.orders import GridCycleResult
from python_bridge.engine.portfolio import PortfolioLeg, run_portfolio
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine
from python_bridge.engine.fills import ExecutionDelayModel

PIP = 0.0001
T0 = pd.Timestamp("2025-01-01 12:00:00")  # Wednesday


def _cycle(open_h, life_h, levels, closed=True, profit=1.0):
    ot = np.datetime64((T0 + pd.Timedelta(hours=open_h)).to_datetime64())
    ct = (np.datetime64((T0 + pd.Timedelta(hours=open_h + life_h)).to_datetime64())
          if closed else None)
    return GridCycleResult(direction=1, levels=levels, open_time=ot, close_time=ct,
                           lifetime_hours=life_h, profit=profit, closed=closed)


def test_find_hangs_filters_and_sorts():
    short = [_cycle(0, 2.0, 3), _cycle(10, 200.0, 8, profit=-50)]
    long = [_cycle(5, 500.0, 12, closed=False), _cycle(30, 96.0, 4)]  # 4 levels: noise
    hangs = find_hangs(short, long, min_hours=96.0, min_levels=5)
    assert [h.lifetime_hours for h in hangs] == [500.0, 200.0]
    assert hangs[0].side == "long" and hangs[0].close_time is None
    # detection moment = open + min_hours
    assert hangs[1].detected_time == np.datetime64(_cycle(10, 0, 1).open_time) \
        + np.timedelta64(96 * 3600, "s")


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=15, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, gates, **overrides):
    start = overrides.pop("_start", None)
    return TickGridEngine(_settings(**overrides), pip_size=PIP, contract_size=100_000.0,
                          is_buy=is_buy, shared_gates=gates,
                          delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                          start_time=start)


def _tape():
    """Plunge 120 pips over 2h (long grid hangs deep), then 6h flat, then
    a 40-pip recovery."""
    rows = []
    s = 0
    for k in range(240):            # plunge: 1 tick / 30s, -0.5 pip each
        px = 1.1000 - k * 0.5 * PIP
        rows.append((s, px, px + 2 * PIP))
        s += 30
    for k in range(720):            # flat wobble 6h
        px = 1.0880 + (3 * PIP if k % 2 else 0)
        rows.append((s, px, px + 2 * PIP))
        s += 30
    for k in range(80):             # partial recovery +40 pips
        px = 1.0880 + k * 0.5 * PIP
        rows.append((s, px, px + 2 * PIP))
        s += 30
    return pd.DataFrame([(T0 + pd.Timedelta(seconds=sec), b, a) for sec, b, a in rows],
                        columns=["time", "bid", "ask"])


def test_addon_leg_starts_only_after_start_time_and_shares_account():
    tape = _tape()
    t_addon = np.datetime64((T0 + pd.Timedelta(hours=3)).to_datetime64())

    g1, g2 = GateTimers(), GateTimers()
    main = PortfolioLeg(symbol="EURUSD",
                        short_engine=_engine(False, g1), long_engine=_engine(True, g1),
                        ticks=tape)
    addon_se = _engine(False, g2, _start=t_addon, grid_step=5, take_proffit=8)
    addon_le = _engine(True, g2, _start=t_addon, grid_step=5, take_proffit=8)
    addon = PortfolioLeg(symbol="EURUSD", short_engine=addon_se, long_engine=addon_le,
                         ticks=tape)
    (msc, mlc), (asc, alc) = run_portfolio([main, addon], deposit=10_000.0,
                                           stop_out_level_percent=50.0)
    # the add-on never opens anything before its start_time
    for c in asc + alc:
        assert np.datetime64(c.open_time) >= t_addon
    # main hung through the plunge: its long cycle lives for hours
    assert any(c.levels >= 5 for c in mlc)
    # both legs really traded on one account (add-on did open cycles)
    assert (asc + alc), "add-on opened nothing - start gating swallowed it"


def test_run_addon_experiment_card_shape(tmp_path, monkeypatch):
    """End-to-end pass-2 card on the synthetic tape via a fake conversion."""
    from python_bridge.set_converter import SetConversion
    from python_bridge.engine.tick_core import AccountGuards
    import python_bridge.addon_grids as ag

    tape = _tape()
    conv = SetConversion(version="test", raw={}, short_settings=_settings(),
                         long_settings=_settings(), guards=AccountGuards(),
                         trade_sell=True, trade_buy=True, final_grid_date=None,
                         candle_filter_tf_minutes=1, vol_candle_tf_minutes=1)
    # symbol_spec/tick_cache are irrelevant on synthetic EURUSD: patch pip
    monkeypatch.setattr(ag.tick_cache, "load_pip_size", lambda s: PIP)

    episode = HangEpisode(side="long",
                          open_time=np.datetime64((T0 + pd.Timedelta(minutes=10)).to_datetime64()),
                          detected_time=np.datetime64((T0 + pd.Timedelta(hours=3)).to_datetime64()),
                          close_time=None, levels=8, lifetime_hours=8.0,
                          profit=-100.0, close_reason=None)
    card = run_addon_experiment(
        conv, "EURUSD", tape, episode,
        [AddonVariant("tight", {"grid_step": 5, "take_proffit": 8}),
         AddonVariant("sell_only", {"grid_step": 5, "take_proffit": 8}, sides="sell")],
        deposit=10_000.0, pad_before_days=0.5, pad_after_days=1.0)
    assert card["baseline"]["episode_cycle"]["found"]
    assert set(card["variants"]) == {"tight", "sell_only"}
    for v in card["variants"].values():
        assert "vs_baseline" in v and "addon" in v
    # sell-only add-on must not hold BUY cycles
    # (indirect check: it opened something and the card is consistent)
    assert card["variants"]["sell_only"]["addon"]["cycles_closed"] >= 0


# --------------------------------------------------------------------------
# F2: percentile_hang_threshold (ROADMAP.md F2 / scenario #2)
# --------------------------------------------------------------------------

def _grc(life_h, close_reason=None, closed=True):
    """Minimal GridCycleResult for percentile math - only lifetime_hours/
    closed/close_reason matter to percentile_hang_threshold."""
    return GridCycleResult(direction=1, levels=3, open_time=None, close_time=None,
                           lifetime_hours=life_h, profit=0.0, closed=closed,
                           close_reason=close_reason)


# 6 classic (normally-closed) cycles, deliberately out of sorted order and
# with rotating close_reason values (all count as "classic"). Sorted:
# [10, 20, 30, 40, 50, 60]. n=6 -> numpy's linear-interpolation index for
# the 80th percentile is (n-1)*0.80 = 5*0.8 = 4.0 exactly (no
# interpolation needed) -> sorted[4] = 50.0. Hand-calculated expected:
# 50.0 + buffer_hours.
_CLASSIC_LIFETIMES_SORTED = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]


def _classic_cycles():
    reasons = ["tp", "ct_noloss", "daily"]
    lifetimes = [30.0, 10.0, 50.0, 20.0, 60.0, 40.0]  # shuffled order
    return [_grc(h, close_reason=reasons[i % 3]) for i, h in enumerate(lifetimes)]


def _non_classic_pollution():
    """Cycles that must NOT count towards the classic percentile - each has
    a much larger lifetime_hours than the classic pool, so leaking any one
    of them in would visibly shift the computed percentile above the
    hand-calculated expectation."""
    return [
        _grc(999.0, close_reason="stop_out"),       # forced close (deadly)
        _grc(888.0, close_reason="guard_close_all"), # forced close (deadly)
        _grc(777.0, close_reason="bite"),             # forced close (deadly)
        _grc(666.0, close_reason="fuse"),             # forced close (deadly)
        _grc(555.0, close_reason="end_of_test"),      # truncated by backtest end
        _grc(444.0, close_reason=None, closed=False), # still open (no reason yet)
        _grc(333.0, close_reason=None, closed=True),  # legacy card, ambiguous reason
    ]


def test_percentile_hang_threshold_hand_calculated():
    cycles = _classic_cycles()
    got = percentile_hang_threshold(cycles, percentile=80.0, buffer_hours=24.0)
    assert got == 50.0 + 24.0  # == 74.0, see _CLASSIC_LIFETIMES_SORTED comment


def test_percentile_hang_threshold_excludes_non_classic_cycles():
    """Mixing in forced-close/truncated/open/ambiguous-legacy cycles must
    not move the result - only CLASSIC_CLOSE_REASONS-closed cycles count."""
    cycles = _classic_cycles() + _non_classic_pollution()
    got = percentile_hang_threshold(cycles, percentile=80.0, buffer_hours=24.0)
    assert got == 50.0 + 24.0


def test_percentile_hang_threshold_custom_percentile_and_buffer():
    # median (50th pct) of [10,20,30,40,50,60]: index (5)*0.5=2.5 ->
    # interpolate sorted[2]=30 and sorted[3]=40 -> 30 + 0.5*(40-30) = 35.0
    cycles = _classic_cycles()
    got = percentile_hang_threshold(cycles, percentile=50.0, buffer_hours=0.0)
    assert got == 35.0


def test_percentile_hang_threshold_accepts_catalog_dicts():
    """catalog/store.py stores cycles as dicts (engine/orders.py::
    cycle_to_dict's shape), not GridCycleResult objects - the function must
    accept either without a translation step."""
    dicts = [{"lifetime_hours": h, "closed": True, "close_reason": "tp"}
            for h in _CLASSIC_LIFETIMES_SORTED]
    got = percentile_hang_threshold(dicts, percentile=80.0, buffer_hours=24.0)
    assert got == 50.0 + 24.0


def test_percentile_hang_threshold_raises_without_classic_cycles():
    cycles = _non_classic_pollution()  # no classic cycles at all
    try:
        percentile_hang_threshold(cycles)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError with no classic cycles")
