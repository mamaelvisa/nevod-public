# -*- coding: utf-8 -*-
"""T-465 (2026-09-27): the fast conversion prices every DEAL at its own rate.

The --interleaved --conversion-mode fast worker path runs a non-USD-profit leg
in STATIC USD units and used to re-scale each whole closed cycle by its
close-time rate. Against a broker that converts every deal at its own rate that
was wrong three ways on the EURCAD champion (4 years): swap converted TWICE (the
engine already prices it in USD per rollover), the cycle still open at the end
of data valued at its OPENING rate, entry commission at the close rate. And the
equity floor put a converted balance beside a floating marked at the spec-date
rate. The engine now carries GridCycleResult.profit_deal - each deal priced at
its own contract (tick_core._deal_rate_value) - which reconvert_cycles_fast
adopts, and the worker marks the floor's floating tick by tick.

The rules are pinned on synthetic cases a hand calculation can follow. The
first test is the one the fix was ordered for: swap is NOT rescaled."""

import dataclasses
import os

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.basket_state import apply_side_state, export_side_state
from python_bridge.engine.costs import (CommissionSettings, ContractRateFeed, SwapSettings,
                                        commission_usd, cross_currency_contract_rate_at,
                                        swap_usd_by_night)
from python_bridge.engine.equity import (equity_metrics_streaming,
                                         hourly_floating_extremes_converted)
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.orders import Order
from python_bridge.engine.portfolio import reconvert_cycles_fast
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

NATIVE = 100_000.0          # EURCAD-like: CAD per lot per unit of price
STATIC_RATE = 1.416         # the spec-date USDCAD the engine's static units are in
STATIC = NATIVE / STATIC_RATE
PIP = 0.0001
SPREAD = 0.0002


def _feed(rows):
    """A USDCAD-like conversion tape (inverse: CAD -> USD = 1 / rate)."""
    return pd.DataFrame({"time": np.array([np.datetime64(t, "ns") for t, _ in rows]),
                         "bid": [b for _, b in rows],
                         "ask": [b + SPREAD for _, b in rows]})


def _usd_contract(usdcad_bid, is_buy):
    """What the broker's deal is priced at: BUY + inverse feed reads the BID,
    SELL reads the ASK (use_ask = is_buy XOR inverse, ENGINE_PARITY 8.3)."""
    px = usdcad_bid if is_buy else usdcad_bid + SPREAD
    return (1.0 / px) * NATIVE


def _engine(feed, is_buy, swap=None, commission=None, deal=True):
    eng = TickGridEngine(EngineSettings(), PIP, STATIC, is_buy,
                         swap_settings=swap, commission_settings=commission)
    eng._swap_rate_at = cross_currency_contract_rate_at(feed, True, NATIVE, is_buy)
    if deal:
        eng._deal_rate_at = ContractRateFeed(feed, True, NATIVE, is_buy)
    return eng


def _order(eng, t, price, lot):
    o = Order(lvl=len(eng.orders) + 1, open_price=price, lot=lot,
              open_time=np.datetime64(t, "ns"), open_contract_size=eng.contract_size)
    eng.orders.append(o)
    return o


def _t(s):
    return np.datetime64(s, "ns")


# --- the rule the fix was ordered for ------------------------------------------

def test_swap_is_not_rescaled_by_the_close_rate():
    """A flat-price cycle is PURE swap. The engine already prices every rollover
    at that rollover's own rate (swap_usd_by_night through _swap_rate_at), so the
    per-deal value must carry it UNCHANGED - while the old whole-cycle rescale
    multiplied it by the close rate a second time (EURCAD: -112.82)."""
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-07 00:00", 1.35),
                  ("2025-01-08 00:00", 1.40)])
    eng = _engine(feed, is_buy=True, swap=SwapSettings(long_points_per_day=-10.0))
    _order(eng, "2025-01-06 10:00", 1.5000, 0.5)
    close_t = _t("2025-01-08 10:00")
    cyc = eng._close_all(close_t, 1.5000)

    swap = round(swap_usd_by_night(_t("2025-01-06 10:00"), close_t, 0.5, True, eng.point_size,
                                   eng._swap_rate_at, eng.swap_settings), 2)
    assert swap < 0.0
    assert cyc.profit == swap              # static profit: swap is already USD per rollover
    assert cyc.profit_deal == swap         # per deal: NOT rescaled

    legacy = dataclasses.replace(cyc, profit_deal=None)
    reconvert_cycles_fast([cyc, legacy], feed, True, STATIC, NATIVE)
    assert cyc.profit == swap
    # the old path: the same swap multiplied by the close rate over the static one
    assert legacy.profit == pytest.approx(swap * _usd_contract(1.40, True) / STATIC)
    assert abs(legacy.profit - swap) > 0.01


# --- the other two errors of the whole-cycle rescale ---------------------------

def test_entry_commission_at_the_entry_deal_rate_and_costs_rounded_after_conversion():
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-06 12:00", 1.40)])
    cs = CommissionSettings()
    eng = _engine(feed, is_buy=False, commission=cs)
    _order(eng, "2025-01-06 10:00", 1.5, 2.0)                 # entry deal at USDCAD 1.30
    cyc = eng._close_all(_t("2025-01-06 13:00"), 1.5)         # exit deal at 1.40, flat price
    c_in, c_out = _usd_contract(1.30, False), _usd_contract(1.40, False)
    want = round(commission_usd(2.0, 1.5, c_in, cs), 2) + round(commission_usd(2.0, 1.5, c_out, cs), 2)
    assert cyc.profit_deal == pytest.approx(want, abs=1e-12)
    # the entry leg really differs from the exit leg at these rates (2.31 vs 2.14)
    assert round(commission_usd(2.0, 1.5, c_in, cs), 2) != round(commission_usd(2.0, 1.5, c_out, cs), 2)
    # the static profit keeps charging both legs at the static contract
    static_leg = round(commission_usd(2.0, 1.5, STATIC, cs), 2)
    assert cyc.profit == pytest.approx(2 * static_leg, abs=1e-12)


def test_open_tail_is_valued_at_the_end_of_data_rate_not_the_opening_one():
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-07 12:00", 1.40)])
    eng = _engine(feed, is_buy=True)
    _order(eng, "2025-01-06 10:00", 1.5000, 1.0)
    end = _t("2025-01-07 13:00")
    snap = eng._open_cycle_snapshot(end, 1.4900)
    assert not snap.closed
    assert snap.profit_deal == pytest.approx((1.4900 - 1.5000) * _usd_contract(1.40, True))

    # legacy (no profit_deal, no end_time): valued at the OPENING rate - the old error
    old = dataclasses.replace(snap, profit_deal=None)
    reconvert_cycles_fast([old], feed, True, STATIC, NATIVE)
    assert old.profit == pytest.approx(snap.profit * _usd_contract(1.30, True) / STATIC)
    # legacy with the end of data named: the end-of-data rate
    named = dataclasses.replace(snap, profit_deal=None)
    reconvert_cycles_fast([named], feed, True, STATIC, NATIVE, end_time=end)
    assert named.profit == pytest.approx(snap.profit_deal)
    # the engine's own per-deal number is adopted as is, and adoption is idempotent
    reconvert_cycles_fast([snap], feed, True, STATIC, NATIVE)
    reconvert_cycles_fast([snap], feed, True, STATIC, NATIVE)
    assert snap.profit == snap.profit_deal


def test_a_mid_cycle_close_is_valued_at_its_own_deal_not_at_the_cycle_close():
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-06 12:00", 1.40)])
    eng = _engine(feed, is_buy=True)
    o1 = _order(eng, "2025-01-06 10:00", 1.5000, 1.0)
    _order(eng, "2025-01-06 10:30", 1.4900, 1.0)
    eng._force_close_order(o1, _t("2025-01-06 11:00"), 1.4950, reason="partial_exit")
    cyc = eng._close_all(_t("2025-01-06 13:00"), 1.5000)
    want = ((1.4950 - 1.5000) * _usd_contract(1.30, True)
            + (1.5000 - 1.4900) * _usd_contract(1.40, True))
    assert cyc.profit_deal == pytest.approx(want)
    assert eng._fuse_realized_deal == 0.0     # reset with the cycle, like _fuse_realized


def test_no_deal_rate_wired_means_no_profit_deal_and_the_same_static_money():
    """Every path except the fast worker: the hook is None and nothing moves."""
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-08 00:00", 1.40)])
    kw = dict(swap=SwapSettings(), commission=CommissionSettings())
    off, on = _engine(feed, True, deal=False, **kw), _engine(feed, True, deal=True, **kw)
    for e in (off, on):
        _order(e, "2025-01-06 10:00", 1.5000, 0.3)
        _order(e, "2025-01-06 16:00", 1.4800, 0.6)
    a = off._close_all(_t("2025-01-08 10:00"), 1.4950)
    b = on._close_all(_t("2025-01-08 10:00"), 1.4950)
    assert a.profit_deal is None
    assert b.profit_deal is not None and b.profit_deal != b.profit
    assert a.profit == b.profit and off.realized_total == on.realized_total
    assert off.swap_paid == on.swap_paid and off.commission_paid == on.commission_paid


# --- the rate object ----------------------------------------------------------------

@pytest.mark.parametrize("is_buy", [True, False])
@pytest.mark.parametrize("inverse", [True, False])
def test_contract_rate_feed_is_the_closure_and_its_vector_twin_agrees(is_buy, inverse):
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-06 06:00", 1.31),
                  ("2025-01-07 00:00", 1.35), ("2025-01-08 00:00", 1.40)])
    closure = cross_currency_contract_rate_at(feed, inverse, NATIVE, is_buy)
    obj = ContractRateFeed(feed, inverse, NATIVE, is_buy)
    ts = ["2025-01-05 23:00", "2025-01-06 00:00", "2025-01-06 05:59:59",
          "2025-01-06 06:00", "2025-01-07 12:00", "2025-01-09 00:00"]
    for t in ts:
        assert obj(t) == closure(t)          # bit-identical scalar arithmetic
    arr = np.array([_t(t) for t in ts])
    assert list(obj.at(arr)) == [closure(t) for t in ts]          # ascending: the slice search
    assert list(obj.at(arr.astype("datetime64[ms]"))) == [closure(t) for t in ts]
    order = [3, 0, 5, 1, 4, 2]
    shuffled = arr[order]                                          # not ascending: the full search
    assert list(obj.at(shuffled)) == [closure(ts[i]) for i in order]
    late = np.array([_t("2025-01-08 00:00"), _t("2025-01-09 00:00")])   # past the tape's last tick
    early = np.array([_t("2025-01-01 00:00"), _t("2025-01-02 00:00")])  # before its first
    assert list(obj.at(late)) == [closure(t) for t in late]
    assert list(obj.at(early)) == [closure(t) for t in early]


# --- the floor and the hourly curves ------------------------------------------------

class _Stub:
    """An engine as the streaming readers see one without segments: a legacy
    (time, value) floating curve (side_floating_chunk's fallback)."""

    def __init__(self, times, values):
        self.floating_pnl_curve = list(zip(times, values))


def test_equity_floor_factor_none_is_bit_identical_and_a_factor_scales_the_floating():
    times = pd.date_range("2025-01-06", periods=6, freq="1h").values
    long_ = _Stub(times, [0.0, -100.0, -300.0, -50.0, 0.0, 10.0])
    short = _Stub(times, [0.0, 0.0, -20.0, -20.0, 0.0, 0.0])
    base = equity_metrics_streaming(times, long_, short, [], 1000.0)
    same = equity_metrics_streaming(times, long_, short, [], 1000.0,
                                    long_factor=None, short_factor=None)
    assert base == same
    assert base["max_dd_abs"] == 320.0
    k = equity_metrics_streaming(times, long_, short, [], 1000.0,
                                 long_factor=lambda t: np.full(len(t), 2.0),
                                 short_factor=lambda t: np.full(len(t), 0.5))
    assert k["max_dd_abs"] == 610.0          # 2 x 300 + 0.5 x 20, each side its own factor


def test_hourly_extremes_converted_match_a_per_tick_brute_force():
    rng = np.random.default_rng(465)
    t1 = pd.date_range("2025-01-06 00:00:07", periods=400, freq="37s").values
    t2 = pd.date_range("2025-01-06 09:00:03", periods=300, freq="23s").values   # a gap: empty hours
    times = np.concatenate([t1, t2])
    vals = rng.normal(0.0, 40.0, len(times)).cumsum()
    stub = _Stub(times, vals)
    hour_edges = np.arange(times[0].astype("datetime64[h]"),
                           times[-1].astype("datetime64[h]") + np.timedelta64(2, "h"),
                           np.timedelta64(1, "h")).astype(times.dtype)
    edge_idx = np.searchsorted(times, hour_edges)

    def factor(t):
        return 1.0 + (t.view("i8") // 1_000_000_000 % 997) * 1e-5   # moves tick by tick

    vmin, vmax, vclose = hourly_floating_extremes_converted(stub, times, edge_idx, factor, chunk=97)
    scaled = vals * factor(times)
    empty = 0
    for b in range(len(edge_idx) - 1):
        lo, hi = int(edge_idx[b]), int(edge_idx[b + 1])
        if hi <= lo:
            empty += 1
            assert np.isnan(vmin[b]) and np.isnan(vmax[b]) and np.isnan(vclose[b])
            continue
        assert vmin[b] == scaled[lo:hi].min()
        assert vmax[b] == scaled[lo:hi].max()
        assert vclose[b] == scaled[hi - 1]
    assert empty >= 2, "the scenario must contain empty hours"


# --- slow == fast, and the carry-over ------------------------------------------------

def _pair(cls, feed):
    gates = GateTimers()
    kw = dict(swap_settings=SwapSettings(), commission_settings=CommissionSettings(),
              account_leverage=500, shared_gates=gates)
    st = dict(lots=0.05, grid_step=25, take_proffit=20, take_proffit_level1=0,
              multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
              max_lot=0.0, mult_stop=0, max_open_orders=8, max_spread=5,
              max_spread_stop_trading_timing=30, vol_candle_max_size=0,
              take_profit_control_timing=0)
    short = cls(EngineSettings(**st), PIP, STATIC, is_buy=False,
                delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), **kw)
    long_ = cls(EngineSettings(**st), PIP, STATIC, is_buy=True,
                delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), **kw)
    for eng in (short, long_):
        eng._swap_rate_at = cross_currency_contract_rate_at(feed, True, NATIVE, eng.is_buy)
        eng._deal_rate_at = ContractRateFeed(feed, True, NATIVE, eng.is_buy)
    return short, long_


def test_profit_deal_is_identical_on_the_slow_and_the_fast_interleaved_driver():
    rng = np.random.default_rng(7)
    n = 20000
    k = np.arange(n)
    # a swing both sides can take profit on, with noise; ~7 days of 30 s ticks,
    # so baskets also sit through rollovers (swap enters the per-deal value)
    mid = 1.5000 + 0.0040 * np.sin(2 * np.pi * k / 2300.0) + rng.normal(0, 0.00003, n).cumsum() * 0.3
    times = pd.date_range("2025-01-06", periods=n, freq="30s")
    ticks = pd.DataFrame({"time": times, "bid": mid - 0.00001, "ask": mid + 0.00001})
    hours = pd.date_range("2025-01-05 22:00", "2025-01-14", freq="1h")
    feed = _feed([(str(h), 1.30 + 0.0004 * k) for k, h in enumerate(hours)])

    s_short, s_long = _pair(TickGridEngine, feed)
    run_interleaved(s_short, s_long, ticks, account_guards=None, deposit=10000.0,
                    stop_out_level_percent=None)
    f_short, f_long = _pair(VectorizedTickGridEngine, feed)
    run_interleaved_fast(f_short, f_long, ticks, account_guards=None, deposit=10000.0,
                         stop_out_level_percent=None)
    moved = overnight = 0
    for s_eng, f_eng in ((s_short, f_short), (s_long, f_long)):
        assert len(s_eng.cycles) == len(f_eng.cycles) > 3
        for s, f in zip(s_eng.cycles, f_eng.cycles):
            assert (s.close_time, s.profit) == (f.close_time, f.profit)
            assert s.profit_deal is not None
            assert s.profit_deal == f.profit_deal
            moved += s.profit_deal != s.profit
            overnight += (s.closed and pd.Timestamp(s.open_time).normalize()
                          != pd.Timestamp(s.close_time).normalize())
    assert moved, "the rate never moved a cycle - retune the scenario"
    assert overnight, "no basket held through a rollover - swap never entered, retune"


def test_carry_over_keeps_a_priced_chunk_and_marks_an_unpriced_one_unknown():
    feed = _feed([("2025-01-06 00:00", 1.30), ("2025-01-06 12:00", 1.40)])

    def with_chunk(deal):
        eng = _engine(feed, True, deal=deal)
        o1 = _order(eng, "2025-01-06 10:00", 1.5000, 1.0)
        _order(eng, "2025-01-06 10:30", 1.4900, 1.0)
        eng._force_close_order(o1, _t("2025-01-06 11:00"), 1.4950, reason="partial_exit")
        return eng

    priced = with_chunk(True)
    st = export_side_state(priced, last_tick_time=_t("2025-01-06 11:30"))
    assert st["basket"]["fuse_realized_deal"] == priced._fuse_realized_deal != 0.0
    twin = _engine(feed, True)
    apply_side_state(twin, st)
    assert twin._fuse_realized_deal == priced._fuse_realized_deal
    a = twin._close_all(_t("2025-01-06 13:00"), 1.5000)
    b = priced._close_all(_t("2025-01-06 13:00"), 1.5000)
    assert a.profit_deal == pytest.approx(b.profit_deal)

    static = with_chunk(False)
    sst = export_side_state(static, last_tick_time=_t("2025-01-06 11:30"))
    assert "fuse_realized_deal" not in sst["basket"]      # static state files unchanged
    blind = _engine(feed, True)
    apply_side_state(blind, sst)
    assert blind._fuse_realized_deal is None              # no deal instants to price it at
    c = blind._close_all(_t("2025-01-06 13:00"), 1.5000)
    assert c.profit_deal is None                          # the legacy rescale applies to it
    assert blind._fuse_realized_deal == 0.0               # and the next cycle is known again


def test_the_live_layer_never_wires_the_deal_rate():
    """The mutators that gained the T-465 lines are mirrored in the live twin
    WITHOUT them (tests/test_live_engine.py drift guard): that is sound only
    while nothing in python_bridge/live assigns _deal_rate_at, so the lines are
    no-ops there by construction. The day the live layer wires it, this fails
    and the mirror has to be done first."""
    import python_bridge.live as live_pkg
    root = os.path.dirname(live_pkg.__file__)
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            if name.endswith(".py"):
                with open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                    assert "_deal_rate_at" not in fh.read(), name
