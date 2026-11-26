# -*- coding: utf-8 -*-
"""task #107 (2026-07-18): logic_handler.mqh:139-168's _last_not_open_order_stop
- a gap-ladder rung whose order_operation_process (a real broker OrderSend of
a pending stop) is refused gets retried, UNCHANGED, on every following tick
until it either succeeds or price crosses past its own price - NOT rebuilt,
and the ladder's still-untried deeper rungs are never recovered (see
_build_gap_ladder's own comment). Before this fix the port did neither: a
margin refusal silently truncated the ladder there forever (module docstring
in tick_core.py used to say so explicitly: "не моделируем, хвост лестницы
просто короче") AND, worse, _resolve_add_trigger fell through to a REGULAR
MARKET add the EA would never attempt that tick (open_lvl_handler's op_stop
case returns false with no no_gap fallback on an order_operation_process
failure - only the two genuine "not a gap after all" checks fall back to
no_gap).

Confirmed firing for real in scripts/_diag_xau6_agentlog.log (a margin-stress
XAUUSD pass, pending #19 refused repeatedly right before a stop-out: "Не
удалось выставить отложенный ордер №19... Следующая попытка будет на новом
тике").

Reuses test_op_stop_gap.py's exact engine/tick geometry (grid_step=100,
lots=0.01, mult 1.4, gap_max_order_stop=0) so the ladder-price arithmetic
(rungs at 1.0809/1.0709/1.0609, lots 0.01/0.02/0.03) is already proven
correct there - this file only wires make_single_side_free_margin() to force
a refusal partway (or wholly) through the same ladder.
"""
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine, make_single_side_free_margin
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _engine(cls=TickGridEngine, deposit=None, **setting_overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
        gap_control="op_stop", max_spread=5, gap_max_order_stop=0,
    )
    base.update(setting_overrides)
    eng = cls(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )
    if deposit is not None:
        eng._free_margin_fn = make_single_side_free_margin(deposit=deposit)
    return eng


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), bid, ask) for i, (bid, ask) in enumerate(rows)],
        columns=["time", "bid", "ask"],
    )


# The 401-pip gap from test_op_stop_gap.py's own genuine-gap test: ladder
# would be lvl2@1.0809/0.01, lvl3@1.0709/0.02, lvl4@1.0609/0.03 if margin
# never refused anything (see that file's test_genuine_gap_places_anchored_
# tier_stepped_ladder_not_market_orders for the un-margined baseline).
_GAP_TICKS = [(1.0999, 1.1001), (1.0598, 1.0600)]


def test_baseline_ladder_geometry_unaffected_when_margin_gate_is_off():
    # sanity: the fixture matches test_op_stop_gap.py's own numbers before
    # any margin gate is wired in, so the numbers below are trustworthy
    engine = _engine()
    engine.run(_ticks(_GAP_TICKS))
    assert [p.lvl for p in engine.pending_stops] == [2, 3, 4]
    assert [p.price for p in engine.pending_stops] == pytest.approx([1.0809, 1.0709, 1.0609], abs=1e-9)
    assert engine._pending_ladder_retry is None


def test_total_margin_refusal_sets_retry_and_does_not_fall_back_to_a_market_order():
    # deposit=10: even the FIRST (farthest, cheapest) rung's free-margin
    # check comes back negative - the whole ladder is refused up front.
    engine = _engine(deposit=10)
    engine.run(_ticks(_GAP_TICKS))
    # THE regression this fix targets: before it, _resolve_add_trigger fell
    # through to _add_level() on this exact tick (a market order the real
    # EA never opens when order_operation_process fails) - open_lvl_handler
    # returns false with no no_gap fallback in this branch.
    assert len(engine.orders) == 1
    assert engine.pending_stops == []
    assert engine._pending_ladder_retry is not None
    assert engine._pending_ladder_retry.lvl == 2
    assert engine._pending_ladder_retry.price == pytest.approx(1.0809, abs=1e-9)


def test_partial_margin_refusal_keeps_the_earlier_rungs_and_retries_only_the_failed_one():
    # deposit=40: rungs 2 and 3 clear free_check (their own price/lot plus
    # the already-reserved earlier rungs), rung 4 (0.03 lots, the deepest/
    # most expensive) does not - matches order_operation_process failing
    # partway through list_order_open and abandoning only the remainder.
    engine = _engine(deposit=40)
    engine.run(_ticks(_GAP_TICKS))
    assert [p.lvl for p in engine.pending_stops] == [2, 3]
    assert engine._pending_ladder_retry is not None
    assert engine._pending_ladder_retry.lvl == 4
    assert engine._pending_ladder_retry.price == pytest.approx(1.0609, abs=1e-9)


def test_retry_persists_unchanged_across_ticks_while_still_relevant():
    # feed more ticks where ask stays BELOW the refused rung's price
    # (1.0809) - still "relevant" per is_price_better, no abandonment, and
    # nothing about margin changed (deposit/orders untouched) - the retry
    # must persist byte-identical, and still no market fallback.
    engine = _engine(deposit=10)
    tape = _GAP_TICKS + [(1.0605, 1.0607), (1.0700, 1.0702), (1.0805, 1.0807)]
    engine.run(_ticks(tape))
    assert len(engine.orders) == 1
    assert engine.pending_stops == []
    assert engine._pending_ladder_retry is not None
    assert engine._pending_ladder_retry.lvl == 2
    assert engine._pending_ladder_retry.price == pytest.approx(1.0809, abs=1e-9)


def test_price_crossing_the_refused_rung_abandons_the_retry_for_good():
    # ask rising back up TO (or past) the refused rung's own price means
    # is_price_better(r.price, ask) is no longer true for a buy - abandon.
    # Exercised directly on _service_pending_ladder_retry: threading it
    # through a realistic tick tape would ALSO immediately re-trigger a
    # brand new (and separately correct) gap-ladder attempt at the new
    # price on the very same tick - a different mechanism this test isn't
    # about, since the underlying 192-pip gap from knee 1 hasn't gone away.
    engine = _engine(deposit=10)
    engine.run(_ticks(_GAP_TICKS))
    r = engine._pending_ladder_retry
    assert r is not None
    consumed = engine._service_pending_ladder_retry(T0, r.price, r.price, 20.0)
    assert consumed is False  # abandon branch: caller must continue this tick
    assert engine._pending_ladder_retry is None
    assert engine.pending_stops == []
    assert len(engine.orders) == 1


def test_cycle_close_clears_a_still_pending_retry():
    # a full recovery all the way to the basket TP must not leave a stale
    # retry alive into the next cycle (reset_vars()'s GC_DISPOSE_IF).
    engine = _engine(deposit=10, tp_type="tp_avg")
    tape = _GAP_TICKS + [(1.1100, 1.1102)]  # comfortably above knee 1 + 50 pips
    engine.run(_ticks(tape))
    assert engine._pending_ladder_retry is None


@pytest.mark.parametrize("deposit", [10, 40])
def test_slow_and_fast_engines_agree_on_a_margin_refused_ladder(deposit):
    # _pending_mode_step/_build_gap_ladder/_service_pending_ladder_retry are
    # ALL shared (VectorizedTickGridEngine inherits them unmodified, per the
    # module's own "cannot diverge on ladder mechanics" design) - this is a
    # cheap end-to-end guard that the retry mechanism didn't accidentally
    # only get exercised on one engine class.
    slow = _engine(TickGridEngine, deposit=deposit)
    fast = _engine(VectorizedTickGridEngine, deposit=deposit)
    tape = _GAP_TICKS + [(1.0605, 1.0607), (1.0700, 1.0702), (1.0807, 1.0809)]
    slow_cycles = slow.run(_ticks(tape))
    fast_cycles = fast.run(_ticks(tape))
    assert [p.lvl for p in slow.pending_stops] == [p.lvl for p in fast.pending_stops]
    assert (slow._pending_ladder_retry is None) == (fast._pending_ladder_retry is None)
    assert len(slow.orders) == len(fast.orders)
    assert len(slow_cycles) == len(fast_cycles)
