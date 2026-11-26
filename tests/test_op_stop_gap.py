"""op_stop gap handling - full pending-ladder port (task #19, 2026-07-08),
replacing the old instantly-filled theoretical-price chain. Geometry per
logic_handler.mqh case op_stop / generate_list_order_for_open: a genuine
is_gap() places PendingStop rungs tier-stepped from the last market order,
anchored (min_distance + GapMinDistanceFromMarket back from the market) via
a whole-ladder shift, capped by GapMaxStopOrders; rungs fill by touch at
their own price (or the tick's price when jumped past), alignment re-anchors
the remainder after a slipped fill, and the basket TP is the iterative
before-the-line fixed point of calc_take_profit::get()."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.take_profit import BasketEntry, basket_tp_price
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _engine(cls=TickGridEngine, **setting_overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
        # max_spread is the RAW EA input, pre-multiplied x10 inside the
        # engine like defines.mqh:844 does - 5 here means 50 points, the
        # same min-distance geometry these tests were built around
        gap_control="op_stop", max_spread=5,
    )
    base.update(setting_overrides)
    return cls(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), bid, ask) for i, (bid, ask) in enumerate(rows)],
        columns=["time", "bid", "ask"],
    )


def test_single_step_cross_opens_one_market_order_at_market_price():
    engine = _engine()
    # 108-pip drop: distance - step = 8 pips < GapMinPips=10 -> NOT a gap,
    # one market order at the tick's own ask (not the theoretical 1.0901)
    engine.run(_ticks([(1.0999, 1.1001), (1.0891, 1.0893)]))
    assert engine.pending_stops == []
    assert [o.open_price for o in engine.orders] == [1.1001, 1.0893]
    assert engine.orders[1].lvl == 2


def test_genuine_gap_places_anchored_tier_stepped_ladder_not_market_orders():
    engine = _engine(gap_max_order_stop=0)  # uncapped to isolate the geometry
    # 401-pip gap. min_distance = max(2x20, 50 points) = 50 points = 5 pips,
    # + GapMinDistanceFromMarket 4 pips -> anchor at ask + 9 pips = 1.0609.
    # Rungs walk 100-pip steps down from lvl1 @1.1001 while a full step
    # still fits above the anchor: 1.0901, 1.0801, 1.0701 -> whole ladder
    # shifted down by (1.0701 - 1.0609) so the LAST rung sits on the anchor.
    engine.run(_ticks([(1.0999, 1.1001), (1.0598, 1.0600)]))
    assert len(engine.orders) == 1  # no instant market fills on a gap
    assert [p.lvl for p in engine.pending_stops] == [2, 3, 4]
    assert [p.price for p in engine.pending_stops] == pytest.approx([1.0809, 1.0709, 1.0609], abs=1e-9)
    # lots are the designed tier lots, NormalizeDouble'd (factor 1.4 from 0.01)
    assert [p.lot for p in engine.pending_stops] == pytest.approx([0.01, 0.02, 0.03])


def test_gap_ladder_respects_native_gap_max_stop_orders_cap():
    engine = _engine()  # native default cap = 3
    engine.run(_ticks([(1.0999, 1.1001), (1.0198, 1.0200)]))  # ~800-pip gap
    assert len(engine.pending_stops) == 3
    assert [p.lvl for p in engine.pending_stops] == [2, 3, 4]


def test_rungs_fill_deepest_first_by_touch_at_their_own_price():
    engine = _engine(gap_max_order_stop=0)
    ticks = _ticks([
        (1.0999, 1.1001),
        (1.0598, 1.0600),   # ladder: 1.0809 / 1.0709 / 1.0609
        (1.0607, 1.0609),   # ask touches the BOTTOM rung exactly
    ])
    engine.run(ticks)
    assert len(engine.orders) == 2
    filled = engine.orders[-1]
    assert (filled.lvl, filled.open_price, filled.lot) == (4, 1.0609, 0.03)
    assert [p.lvl for p in engine.pending_stops] == [2, 3]


def test_jumped_past_fill_at_tick_price_realigns_remaining_rungs():
    """T-085 (18.08.2026) MOVED THE MOMENT, NOT THE ARITHMETIC. The remaining
    rung still ends up at 1.0820 - the spacing from the slipped fill must be
    the lvl-3 tier step (100 pips) again - but the alignment no longer happens
    ON the fill tick. A rung fills at the VENUE, between the EA's ticks; the
    EA notices later, in its final `else` branch, through the
    _last_order_stop_count latch. Both halves are asserted here, because
    asserting only the end state would let a return of the old
    align-on-fill behaviour pass unnoticed."""
    ladder = [
        (1.0999, 1.1001),
        (1.0598, 1.0600),   # ladder: 1.0809 / 1.0709 / 1.0609
        (1.0607, 1.0609),   # bottom rung fills at its price
        (1.0718, 1.0720),   # jumps 11 pips PAST the 1.0709 rung -> fills at 1.0720
    ]
    engine = _engine(gap_max_order_stop=0)
    engine.run(_ticks(ladder))
    # orders stay depth-ordered (lvl ascending), so the later lvl-3 fill is
    # inserted BEFORE the already-filled lvl-4 rung
    assert [o.lvl for o in engine.orders] == [1, 3, 4]
    lvl3 = next(o for o in engine.orders if o.lvl == 3)
    assert lvl3.open_price == pytest.approx(1.0720, abs=1e-9)
    # NOT yet aligned - the fill tick leaves the rung where it was
    assert [p.price for p in engine.pending_stops] == pytest.approx([1.0809], abs=1e-9)
    assert engine._last_order_stop_count == 0

    # ...and the idle ticks that follow bring it to the same 1.0820
    idle = _engine(gap_max_order_stop=0)
    idle.run(_ticks(ladder + [(1.0718, 1.0720)] * 3))
    assert [p.price for p in idle.pending_stops] == pytest.approx([1.0820], abs=1e-9)
    assert idle._last_order_stop_count == 1


def test_cycle_close_deletes_pending_rungs():
    # gradual recovery: the two deep rungs fill by touch, the deep fills drag
    # the basket average low enough that the TP line sits BELOW the shallow
    # 1.0809 rung - when bid then clears the TP, the basket closes at the
    # crossing tick's bid and the unfilled rung is deleted with it
    # (close_all deletes the side's pendings).
    engine = _engine(gap_max_order_stop=0, tp_type="tp_avg")
    ticks = _ticks([
        (1.0999, 1.1001),
        (1.0598, 1.0600),   # ladder: 1.0809 / 1.0709 / 1.0609
        (1.0607, 1.0609),   # bottom rung (lot 0.03) fills at its price
        (1.0707, 1.0709),   # lvl-3 rung (lot 0.02) fills at its price
        (1.0759, 1.0761),   # bid clears the basket TP; ask never touches 1.0809
    ])
    cycles = engine.run(ticks)
    closed = [c for c in cycles if c.closed]
    assert len(closed) == 1
    assert closed[0].levels == 3
    # close at bid 1.0759: (1.0759-1.1001)*0.01 + (1.0759-1.0709)*0.02
    # + (1.0759-1.0609)*0.03, x contract
    assert closed[0].profit == pytest.approx(30.80, abs=1e-6)
    assert engine.pending_stops == []
    # same-tick reopen (2026-07-09): the server TP executes before the EA's
    # OnTick, so a fresh knee 1 opens on the close tick itself - the old
    # basket's unfilled rung is still gone with the close
    assert [o.lvl for o in engine.orders] == [1]
    assert engine.orders[0].open_price == pytest.approx(1.0761)


def test_basket_tp_iterates_stops_before_the_line_into_the_average():
    # markets-only line = 1.1000 + 50 pips = 1.1050; the deep stop at 1.0900
    # sits BEFORE it (fills on the way up), so the fixed point includes it:
    # avg = (1.1000*0.01 + 1.0900*0.02)/0.03 + 50 pips
    entries = [BasketEntry(1.1000, 0.01, False), BasketEntry(1.0900, 0.02, True)]
    tp = basket_tp_price(entries, "tp_avg", 50, PIP, CONTRACT, current_price=1.0950, is_buy=True)
    expected = (1.1000 * 0.01 + 1.0900 * 0.02) / 0.03 + 0.0050
    assert tp == pytest.approx(expected, abs=1e-12)


def test_basket_tp_ignores_stops_beyond_the_line():
    # a stop at 1.1100 is past the markets-only line (1.1050) - the loop's
    # before-line count stays 0, so the markets-only TP stands
    entries = [BasketEntry(1.1000, 0.01, False), BasketEntry(1.1100, 0.02, True)]
    tp = basket_tp_price(entries, "tp_avg", 50, PIP, CONTRACT, current_price=1.0950, is_buy=True)
    assert tp == pytest.approx(1.1050, abs=1e-12)


def test_beyond_line_rung_carries_fuse_bracket():
    engine = _engine(gap_max_order_stop=0)
    engine.run(_ticks([(1.0999, 1.1001), (1.0598, 1.0600)]))
    tp_line = engine._tp_price(1.0598)
    assert engine.pending_stops
    for p in engine.pending_stops:
        if p.price < tp_line:  # buy: before the line
            assert not p.beyond_tp_line and p.tp == tp_line and p.sl is None
        else:
            assert p.beyond_tp_line and p.tp > p.price and p.sl < p.price
            # bracket half-width: min_distance (spread 20x2 vs MaxSpread 50
            # -> 50 points) + the unconditional 1-pip bit_multiplier addend
            assert p.tp - p.price == pytest.approx(0.0005 + PIP, abs=1e-9)
            assert p.price - p.sl == pytest.approx(0.0005 + PIP, abs=1e-9)


def test_second_gap_ladder_never_reuses_a_level_an_earlier_fill_already_holds():
    # task #105 (2026-07-18, real BUY GBPJPY 2025-01-02): a SECOND gap event
    # can fire while the FIRST ladder still has an unfilled rung sitting in
    # pending_stops (only its deepest rung has touched) - _build_gap_ladder
    # REPLACES pending_stops wholesale ("the EA re-generates and updates
    # existing tickets"), and used to compute its own starting lvl from
    # len(self.orders) ALONE - which doesn't count the deepest rung's own
    # fill correctly once shallower ones are still pending (that fill was
    # inserted at a lvl the plain count doesn't yet reflect), so the rebuild
    # reassigned an ALREADY-FILLED order's lvl to a brand new pending rung
    # (confirmed for real: two differently-priced orders both lvl=6 in
    # self.orders at once, and the wrongly-numbered one got the WRONG
    # lot-tier multiplier for its true depth). Every other "next level"
    # computation in this file uses _all_order_count() (orders + pending_
    # stops); this was the one outlier.
    engine = _engine(gap_max_order_stop=0)
    ticks = _ticks([
        (1.0999, 1.1001),   # knee 1
        (1.0598, 1.0600),   # 1st gap: ladder lvl 2/3/4 @ 1.0809/1.0709/1.0609
        (1.0607, 1.0609),   # deepest rung (lvl 4) fills - lvl 2, 3 stay pending
        (0.9709, 0.9711),   # 2nd gap from the lvl-4 fill price, ~900 pips away
    ])
    engine.run(ticks)

    order_lvls = [o.lvl for o in engine.orders]
    assert order_lvls == [1, 4]  # knee 1 + the one rung that actually filled
    pending_lvls = [p.lvl for p in engine.pending_stops]
    all_lvls = order_lvls + pending_lvls
    assert len(all_lvls) == len(set(all_lvls)), f"duplicate level number(s) in {all_lvls}"
    # THE INVARIANT #105 ACTUALLY BOUGHT is the line above: no lvl is ever
    # handed out twice. It still holds.
    #
    # What changed on 2026-08-16 (T-084) is the line that used to be here,
    # `assert min(pending_lvls) > 4`. It encoded a state the EA does not
    # have: permanent holes, and a number counter that can only ratchet up.
    # The EA splits live rungs by DEPTH against the deepest FILLED order
    # (logic_handler.mqh:395-431) - shallower ones keep their low numbers and
    # keep hanging, deeper ones are re-derived into the SAME tickets by
    # `LIST_JOIN ... left.lvl == right.lvl`. So the surviving lvl-2/lvl-3
    # rungs legitimately stay at 2 and 3, and the new ladder starts after the
    # COUNTED members, exactly as `orders_count.all() + 1` does.
    assert sorted(pending_lvls)[:2] == [2, 3]   # survivors, untouched
    assert min(l for l in pending_lvls if l > 4) == len(engine.orders) + 2 + 1


def test_third_gap_ladder_still_correct_after_two_prior_holes_accumulate():
    # task #105 follow-up (2026-07-18, real BUY GBPJPY 2025-01-02): the
    # single-hole fix above (_all_order_count() instead of len(self.
    # orders)) is itself insufficient once a SECOND hole accumulates -
    # confirmed for real, a ~15-second run of ~40 successive gap-ladder
    # rebuilds (price oscillating right at the is_gap threshold) produced
    # a duplicate lvl even with that fix applied. _all_order_count() is a
    # COUNT (orders + pending_stops); once TWO separate rebuilds have each
    # discarded an unfilled rung, the count undercounts the true maximum
    # lvl ever assigned by more than one, and a THIRD rebuild collides
    # with an order that filled in between. Only max(existing lvls) + 1
    # (_next_level()) is robust regardless of how many holes accumulated.
    engine = _engine(gap_max_order_stop=2)  # cap each ladder to 2 rungs
    ticks = _ticks([
        (1.0999, 1.1001),   # knee 1
        (1.0598, 1.0600),   # gap 1 -> ladder lvl 2/3 @ 1.0709/1.0609
        (1.0607, 1.0609),   # lvl 3 (deepest) fills - lvl 2 becomes a hole
        (0.9709, 0.9711),   # gap 2 -> ladder lvl 4/5 @ 0.982/0.972
        (0.9719, 0.9721),   # lvl 5 (deepest) fills - lvl 4 becomes a 2nd hole
        (0.8709, 0.8711),   # gap 3 - the buggy count-based formula reuses lvl 5
    ])
    engine.run(ticks)

    order_lvls = [o.lvl for o in engine.orders]
    assert order_lvls == [1, 3, 5]
    pending_lvls = [p.lvl for p in engine.pending_stops]
    all_lvls = order_lvls + pending_lvls
    assert len(all_lvls) == len(set(all_lvls)), f"duplicate level number(s) in {all_lvls}"
    # Same correction as the test above (T-084, 2026-08-16). After the fix
    # THERE ARE NO HOLES to accumulate: lvl 2 and lvl 4 are not gaps in the
    # numbering, they are the two surviving rungs, still hanging where they
    # were placed. Numbering and membership are one quantity again, which is
    # what the EA has by construction (lvl is a price rank, re-issued on
    # every re-sort of the layer - framework/layer/layer_order/
    # layer_order.mqh). The third ladder therefore starts at 3 filled + 2
    # survivors + 1 = 6.
    assert sorted(pending_lvls) == [2, 4, 6, 7]


@pytest.mark.parametrize("delay", [(0, 0), (50, 200)])
def test_gap_scenario_slow_and_fast_engines_agree(delay):
    rng = np.random.default_rng(17)
    mid = 1.1000 + rng.normal(0, 0.00004, 4000).cumsum()
    mid[1500:] -= 0.0180  # a 180-pip one-tick gap down mid-run
    mid[2500:] += 0.0120  # partial recovery to exercise rung fills
    bid = mid - 0.0001
    ask = mid + 0.0001
    ticks = pd.DataFrame({
        "time": pd.date_range("2025-01-01", periods=len(mid), freq="500ms"),
        "bid": bid, "ask": ask,
    })

    s = dict(
        lots=0.01, grid_step=60, take_proffit=30, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8, vol_candle_max_size=0,
        # max_spread is the RAW EA input, pre-multiplied x10 inside the
        # engine like defines.mqh:844 does - 5 here means 50 points, the
        # same min-distance geometry these tests were built around
        gap_control="op_stop", max_spread=5,
    )
    min_ms, max_ms = delay
    slow = TickGridEngine(EngineSettings(**s), PIP, CONTRACT, True,
                          delay_model=ExecutionDelayModel(min_ms=min_ms, max_ms=max_ms, seed=3))
    fast = VectorizedTickGridEngine(EngineSettings(**s), PIP, CONTRACT, True,
                                    delay_model=ExecutionDelayModel(min_ms=min_ms, max_ms=max_ms, seed=3))
    slow_cycles = slow.run(ticks)
    fast_cycles = fast.run(ticks)

    assert len(slow_cycles) == len(fast_cycles)
    for a, b in zip(slow_cycles, fast_cycles):
        assert a.levels == b.levels
        assert a.open_time == b.open_time
        assert a.close_time == b.close_time
        assert a.profit == pytest.approx(b.profit, abs=1e-9)
    # sanity: the scenario genuinely exercised multi-level grids
    assert any(c.levels > 1 for c in slow_cycles)


# ---------------------------------------------------------------------------
# FarPendingOrdersDelete (v1.52+, TLAP T12 2026-07-17) - PROSE-DERIVED port
# (no MQL source exists in this reference tree; semantics from the vendor's
# v1.54 parameter table). A "far" rung == beyond_tp_line == the fuse-bracket
# set - every expectation below is derived from a delete_none TWIN run, not
# hardcoded TP geometry.
# ---------------------------------------------------------------------------

_GAP_2TICKS = [(1.0999, 1.1001), (1.0598, 1.0600)]


def _twin_baseline(**overrides):
    baseline = _engine(gap_max_order_stop=0, **overrides)
    baseline.run(_ticks(_GAP_2TICKS))
    tp_line = baseline._tp_price(1.0598)
    beyond_lvls = [p.lvl for p in baseline.pending_stops if p.beyond_tp_line]
    before_lvls = [p.lvl for p in baseline.pending_stops if not p.beyond_tp_line]
    assert beyond_lvls, "scenario must produce beyond-TP rungs or these tests test nothing"
    return baseline, tp_line, beyond_lvls, before_lvls


def test_delete_all_always_removes_beyond_line_rungs_instead_of_bracketing():
    _, _, beyond_lvls, before_lvls = _twin_baseline()
    engine = _engine(gap_max_order_stop=0, far_pending_orders_delete="delete_all_always")
    engine.run(_ticks(_GAP_2TICKS))
    assert [p.lvl for p in engine.pending_stops] == before_lvls
    assert not any(p.beyond_tp_line for p in engine.pending_stops)


def test_delete_far_on_max_open_orders_removes_the_rung_nearest_knee1():
    # 1 market + 3 rungs == max_open_orders=4 -> the grid is fully wound,
    # the trigger holds; "far" deletes the beyond rung with the LOWEST lvl
    # (nearest the grid start / knee 1 per the vendor doc)
    baseline, _, beyond_lvls, _ = _twin_baseline(max_open_orders=4)
    engine = _engine(gap_max_order_stop=0, max_open_orders=4,
                     far_pending_orders_delete="delete_far_on_max_open_orders")
    engine.run(_ticks(_GAP_2TICKS))
    baseline_lvls = [p.lvl for p in baseline.pending_stops]
    got_lvls = [p.lvl for p in engine.pending_stops]
    assert len(got_lvls) == len(baseline_lvls) - 1
    assert set(baseline_lvls) - set(got_lvls) == {min(beyond_lvls)}


def test_delete_near_on_max_open_orders_removes_the_rung_nearest_the_tp_line():
    baseline, _, beyond_lvls, _ = _twin_baseline(max_open_orders=4)
    engine = _engine(gap_max_order_stop=0, max_open_orders=4,
                     far_pending_orders_delete="delete_near_on_max_open_orders")
    engine.run(_ticks(_GAP_2TICKS))
    baseline_lvls = [p.lvl for p in baseline.pending_stops]
    got_lvls = [p.lvl for p in engine.pending_stops]
    assert len(got_lvls) == len(baseline_lvls) - 1
    assert set(baseline_lvls) - set(got_lvls) == {max(beyond_lvls)}


def test_far_and_near_modes_do_nothing_while_the_grid_is_not_full():
    # max_open_orders=10, only 4 orders total -> trigger never holds
    baseline, _, _, _ = _twin_baseline()
    for mode in ("delete_far_on_max_open_orders", "delete_near_on_max_open_orders"):
        engine = _engine(gap_max_order_stop=0, far_pending_orders_delete=mode)
        engine.run(_ticks(_GAP_2TICKS))
        assert [p.lvl for p in engine.pending_stops] == [p.lvl for p in baseline.pending_stops]


def test_delete_none_is_bit_identical_to_the_pre_t12_default():
    # the default mode must not perturb anything - same rungs, same
    # brackets as the twin (which IS the pre-T12 code path)
    baseline, _, _, _ = _twin_baseline()
    engine = _engine(gap_max_order_stop=0, far_pending_orders_delete="delete_none")
    engine.run(_ticks(_GAP_2TICKS))
    assert [(p.lvl, p.price, p.tp, p.sl, p.beyond_tp_line) for p in engine.pending_stops] \
        == [(p.lvl, p.price, p.tp, p.sl, p.beyond_tp_line) for p in baseline.pending_stops]


def test_delete_all_always_slow_and_fast_engines_agree():
    rng = np.random.default_rng(17)
    mid = 1.1000 + rng.normal(0, 0.00004, 4000).cumsum()
    mid[1500:] -= 0.0180
    mid[2500:] += 0.0120
    ticks = pd.DataFrame({
        "time": pd.date_range("2025-01-01", periods=len(mid), freq="500ms"),
        "bid": mid - 0.0001, "ask": mid + 0.0001,
    })
    s = dict(
        lots=0.01, grid_step=60, take_proffit=30, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8, vol_candle_max_size=0,
        gap_control="op_stop", max_spread=5,
        far_pending_orders_delete="delete_all_always",
    )
    slow = TickGridEngine(EngineSettings(**s), pip_size=PIP, contract_size=CONTRACT,
                           is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    fast = VectorizedTickGridEngine(EngineSettings(**s), pip_size=PIP, contract_size=CONTRACT,
                                     is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    slow.run(ticks)
    fast.run(ticks)
    assert [(c.open_time, c.close_time, round(c.profit, 6)) for c in slow.cycles] \
        == [(c.open_time, c.close_time, round(c.profit, 6)) for c in fast.cycles]


def test_delete_all_always_actually_changes_a_real_scenario_vs_delete_none():
    # the dual-run harness's whole premise: the two modes genuinely diverge
    # (the forum's own "one mode lived, the other blew up" report) - guard
    # that the wiring isn't a silent no-op end to end. Deterministic tape:
    # gap ladder placed, then price recovers up THROUGH every rung - in
    # delete_none the beyond-TP rungs fill (as fuse-bracketed orders); in
    # delete_all_always those rungs were deleted at placement, so the
    # recovery has nothing to fill there and the order book differs.
    tape = _GAP_2TICKS + [
        (1.0607, 1.0609),   # bottom rung
        (1.0707, 1.0709),   # middle rung
        (1.0807, 1.0809),   # top rung (the beyond-TP one in the baseline)
    ]
    cycles = {}
    for mode in ("delete_none", "delete_all_always"):
        eng = _engine(gap_max_order_stop=0, far_pending_orders_delete=mode)
        eng.run(_ticks(tape))
        cycles[mode] = [(c.levels, round(c.profit, 6)) for c in eng.cycles]
    # observed on this exact tape: delete_none's cycle carries 4 levels
    # (the beyond-TP rung filled as a fuse order), delete_all_always's
    # only 3 (that rung was deleted at placement) - different realized
    # profit too, the forum's own reported effect in miniature
    assert cycles["delete_none"] != cycles["delete_all_always"]
    assert cycles["delete_none"][0][0] == cycles["delete_all_always"][0][0] + 1
