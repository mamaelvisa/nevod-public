# -*- coding: utf-8 -*-
"""T-221 п.1: CARRY-OVER - a run may start from the previous run's OPEN
baskets instead of from a flat account, and the result must be the run that
was never split.

Three things are asserted here, in the order they can fail:

(a) ROUND TRIP. export_side_state -> apply_side_state rebuilds the basket
    object for object (orders WITH their level numbers, holes included,
    pending rungs, the cycle/fuse/ct/gate bookkeeping). If this fails the
    parity tests below are meaningless.

(b) SPLIT == CONTINUOUS on all three engine paths - slow reference,
    fast single side, fast interleaved - on a tape whose basket is DEMONSTRABLY
    still open at the split (asserted, not assumed: a split over a flat account
    proves nothing, which is exactly the T-076 failure the mini-run rule was
    written for). Closed cycles concatenate to the continuous run's, and the
    open snapshot at the end matches order for order.
    The schedule variant additionally exercises ScheduleCursor.seed: the
    boundary lands after a trending kill-switch row, the one case where
    re-deriving settings from a fresh cursor would silently drop the geometry.

(c) INERTNESS. A run with no initial state, on the same tape, is identical to
    the same run before this feature existed - the default resume=False path
    touches nothing. The real gate for this is
    scripts/verify_engine_determinism.py (14 984 349 ticks, 8 anchored
    numbers); here it is the cheap in-process twin.
"""
import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.basket_state import (
    apply_side_state, export_side_state, export_run_state, open_lots,
    read_state, write_state)
from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.orders import Order, PendingStop
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

PIP = 0.0001
CONTRACT = 100_000.0
T0 = "2025-01-06 00:00:00"   # Monday - no induced weekend inside the window
DEPOSIT = 10_000.0


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, gates=None, schedule=None, **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates, schedule=schedule,
               swap_settings=SwapSettings(), commission_settings=CommissionSettings(),
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _hang_tape():
    """Down 90 pips over 3h (the long basket deepens and cannot take), ~100h
    dead flat (several midnights pass with the basket open, so swap accrues
    across the split), then a 60-pip recovery that finally takes it. Split in
    the flat stretch and the boundary is guaranteed to sit mid-basket."""
    rows, s = [], 0
    px = 1.1000
    for _ in range(360):                 # plunge, 1 tick / 30 s
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(12000):               # ~100 h flat
        rows.append((s, px)); s += 30
    for _ in range(240):                 # partial recovery
        px += 0.25 * PIP
        rows.append((s, px)); s += 30
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


SPLIT = 6000   # inside the flat stretch: both baskets open across it


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(c.profit, 6), c.closed, c.close_reason) for c in cycles]


def _closed(cycles):
    return _key([c for c in cycles if c.closed])


def _open_snap(cycles):
    return _key([c for c in cycles if not c.closed])


def _basket_fingerprint(eng):
    """What the next fold actually inherits - compared engine to engine."""
    return (
        [(o.lvl, o.open_price, o.lot, str(o.open_time), o.fuse_tp, o.fuse_sl,
          o.open_contract_size) for o in eng.orders],
        [(p.lvl, p.price, p.lot, p.tp, p.sl, p.beyond_tp_line) for p in eng.pending_stops],
        str(eng._cycle_open_time), eng._cycle_base_lot,
        eng._fuse_realized, eng._fuse_closed_count, eng._fuse_alive,
        round(eng.realized_total, 9), round(eng.swap_paid, 9),
        round(eng.commission_paid, 9),
    )


# --- (a) round trip --------------------------------------------------------

def test_round_trip_rebuilds_the_basket_object_for_object(tmp_path):
    eng = _engine(True)
    eng.run(_hang_tape().iloc[:SPLIT])
    assert eng.orders, "тест бессмыслен: корзина на границе пуста"

    # a HOLE in the level numbering and a fuse-bracketed order - the two
    # things the live cold-adoption path cannot reconstruct from a broker
    # book and apply_side_state has to restore explicitly
    eng.orders[-1].lvl += 3
    eng.orders[-1].fuse_tp = 1.2345
    eng.orders[-1].fuse_sl = 1.2000
    eng.orders[0].open_contract_size = 616.26      # a cross pair's entry rate
    eng.pending_stops.append(PendingStop(lvl=99, price=1.0, lot=0.07,
                                         tp=1.1, sl=0.9, beyond_tp_line=True))
    eng._gates.spread_until = np.datetime64("2025-01-07T03:00:00", "ns")
    eng._depth_gate_price = 1.0912
    eng._suppress_reopen_once = True

    state = export_side_state(eng)
    path = tmp_path / "state.json"
    write_state(str(path), export_run_state({"long": eng}, meta={"symbol": "EURUSD"}))
    back = read_state(str(path))
    assert back["sides"]["long"] == state
    assert open_lots(back)["long"]["orders"] == len(eng.orders)

    twin = _engine(True)
    apply_side_state(twin, state)

    assert [(o.lvl, o.open_price, o.lot, str(o.open_time), o.fuse_tp, o.fuse_sl,
             o.open_contract_size) for o in twin.orders] == \
           [(o.lvl, o.open_price, o.lot, str(o.open_time), o.fuse_tp, o.fuse_sl,
             o.open_contract_size) for o in eng.orders]
    assert [(p.lvl, p.price, p.lot, p.tp, p.sl, p.beyond_tp_line)
            for p in twin.pending_stops] == \
           [(p.lvl, p.price, p.lot, p.tp, p.sl, p.beyond_tp_line)
            for p in eng.pending_stops]
    assert twin._cycle_open_time == eng._cycle_open_time
    assert twin._cycle_base_lot == eng._cycle_base_lot
    assert twin._gates.spread_until == eng._gates.spread_until
    assert twin._depth_gate_price == eng._depth_gate_price
    assert twin._suppress_reopen_once is True
    assert twin.realized_total == eng.realized_total
    assert twin._next_level() == eng._next_level()      # the hole survived


def test_apply_refuses_the_wrong_side_and_a_used_engine():
    eng = _engine(True)
    eng.run(_hang_tape().iloc[:SPLIT])
    state = export_side_state(eng)
    with pytest.raises(ValueError):
        apply_side_state(_engine(False), state)
    used = _engine(True)
    used.orders.append(Order(lvl=1, open_price=1.1, lot=0.01, open_time=None))
    with pytest.raises(ValueError):
        apply_side_state(used, state)


# --- (b) split == continuous, three engine paths ---------------------------

def _split_vs_continuous_single_side(cls, is_buy=True, **overrides):
    tape = _hang_tape()
    cont = _engine(is_buy, cls=cls, **overrides)
    cont_cycles = cont.run(tape)

    first = _engine(is_buy, cls=cls, **overrides)
    first_cycles = first.run(tape.iloc[:SPLIT])
    assert first.orders, "граница разреза попала на плоский счёт - тест ничего не проверяет"
    state = export_side_state(first)

    second = _engine(is_buy, cls=cls, **overrides)
    apply_side_state(second, state)
    second_cycles = second.run(tape.iloc[SPLIT:], resume=True)

    assert _closed(first_cycles) + _closed(second_cycles) == _closed(cont_cycles)
    assert _open_snap(second_cycles) == _open_snap(cont_cycles)
    assert _basket_fingerprint(second) == _basket_fingerprint(cont)
    return cont_cycles, first_cycles, second_cycles


def test_split_equals_continuous_slow_engine():
    _split_vs_continuous_single_side(TickGridEngine)


def test_split_equals_continuous_fast_engine():
    _split_vs_continuous_single_side(VectorizedTickGridEngine)


def test_split_equals_continuous_fast_engine_sell_side():
    _split_vs_continuous_single_side(VectorizedTickGridEngine, is_buy=False)


def _interleaved(short, long_, tape, resume=False):
    return run_interleaved_fast(short, long_, tape, deposit=DEPOSIT,
                                stop_out_level_percent=None, resume=resume)


def test_split_equals_continuous_interleaved():
    tape = _hang_tape()
    g = GateTimers()
    cs, cl = _engine(False, cls=VectorizedTickGridEngine, gates=g), \
        _engine(True, cls=VectorizedTickGridEngine, gates=g)
    cont_short, cont_long = _interleaved(cs, cl, tape)

    g1 = GateTimers()
    s1, l1 = _engine(False, cls=VectorizedTickGridEngine, gates=g1), \
        _engine(True, cls=VectorizedTickGridEngine, gates=g1)
    first_short, first_long = _interleaved(s1, l1, tape.iloc[:SPLIT])
    assert l1.orders or s1.orders, "на границе обе стороны плоские - тест бессмыслен"
    state = export_run_state({"short": s1, "long": l1})

    g2 = GateTimers()
    s2, l2 = _engine(False, cls=VectorizedTickGridEngine, gates=g2), \
        _engine(True, cls=VectorizedTickGridEngine, gates=g2)
    apply_side_state(s2, state["sides"]["short"])
    apply_side_state(l2, state["sides"]["long"])
    second_short, second_long = _interleaved(s2, l2, tape.iloc[SPLIT:], resume=True)

    assert _closed(first_long) + _closed(second_long) == _closed(cont_long)
    assert _closed(first_short) + _closed(second_short) == _closed(cont_short)
    assert _open_snap(second_long) == _open_snap(cont_long)
    assert _open_snap(second_short) == _open_snap(cont_short)
    assert _basket_fingerprint(l2) == _basket_fingerprint(cl)
    assert _basket_fingerprint(s2) == _basket_fingerprint(cs)


# --- (b') the schedule cursor, the subtle half ------------------------------

def _schedule_tape():
    """A tape whose SECOND segment actually spends the geometry: the basket
    opens and deepens, hangs across the split, then deepens FURTHER (so
    grid_step decides the new levels' prices) and finally recovers far enough
    to take (so take_proffit decides the close). _hang_tape does none of that
    after the split - measured, and it is why the negative control below
    exists: on _hang_tape the whole schedule question is invisible."""
    rows, s = [], 0
    px = 1.1000
    for _ in range(360):                 # -90 pips
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(2000):                # flat - the split sits in here
        rows.append((s, px)); s += 30
    for _ in range(400):                 # -100 pips more: new levels after the split
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(1200):                # +300 pips: the basket takes
        px += 0.25 * PIP
        rows.append((s, px)); s += 30
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


SPLIT_S = 1600      # inside the flat stretch of _schedule_tape


def _schedule_rows(tape):
    """Two bridge_replay rows over the tape: a full-geometry one early, then
    a TRENDING KILL-SWITCH (open_first_order off, NO geometry at all) landing
    before the split and still in force at it. That second row is the whole
    point: ScheduleCursor applies ONLY the row it lands on, so a continuation
    that re-derives settings from a fresh cursor there falls back to the
    .set's own grid_step/take_proffit while the continuous run keeps trading
    the accumulated 14/22 - and the hanging basket then takes at a different
    price on the recovery."""
    t = tape["time"]
    def sec(ts):
        return int(pd.Timestamp(ts).value // 1_000_000_000)
    full = {"open_positions": True, "open_first_order": True,
            "grid_step": 14, "take_proffit": 22, "multi_lots_factor": 1.4,
            "mult_stop": 2, "max_lot": 5.0}
    kill = {"open_positions": True, "open_first_order": False}
    return [
        {"time": sec(t.iloc[10]), "long": dict(full), "short": dict(full)},
        {"time": sec(t.iloc[SPLIT_S // 2]), "long": dict(kill), "short": dict(kill)},
    ]


@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_split_equals_continuous_with_a_schedule_kill_switch_row(cls):
    tape = _schedule_tape()
    rows = _schedule_rows(tape)
    base = _settings()

    cont = _engine(True, cls=cls,
                   schedule=SettingsSchedule(base, rows, side="long"))
    cont_cycles = cont.run(tape)

    first = _engine(True, cls=cls,
                    schedule=SettingsSchedule(base, rows, side="long"))
    first_cycles = first.run(tape.iloc[:SPLIT_S])
    assert first.orders, "корзина на границе пуста - расписание убило вход, тест переписать"
    # the boundary really does sit on the kill-switch row, i.e. the carried
    # geometry is NOT what a fresh cursor would produce there
    assert first.settings.open_first_order is False
    assert first.settings.grid_step == 14
    state = export_side_state(first)
    assert state["schedule"]["next_row"] == 2
    assert state["schedule"]["overrides"]["grid_step"] == 14
    assert state["schedule"]["overrides"]["open_first_order"] is False

    second = _engine(True, cls=cls,
                     schedule=SettingsSchedule(base, rows, side="long"))
    apply_side_state(second, state)
    second_cycles = second.run(tape.iloc[SPLIT_S:], resume=True)

    assert _closed(first_cycles) + _closed(second_cycles) == _closed(cont_cycles)
    assert _open_snap(second_cycles) == _open_snap(cont_cycles)
    assert _basket_fingerprint(second) == _basket_fingerprint(cont)


@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_seeding_is_what_makes_the_schedule_case_pass(cls):
    """Negative control: with the carried cursor position REMOVED the same
    boundary diverges. Without this the test above could be passing on a tape
    where the schedule never mattered - which is exactly the T-076 shape (16
    runs, every arm silently identical to base)."""
    tape = _schedule_tape()
    rows = _schedule_rows(tape)
    base = _settings()

    cont = _engine(True, cls=cls, schedule=SettingsSchedule(base, rows, side="long"))
    cont_cycles = cont.run(tape)

    first = _engine(True, cls=cls, schedule=SettingsSchedule(base, rows, side="long"))
    first_cycles = first.run(tape.iloc[:SPLIT_S])
    state = export_side_state(first)

    second = _engine(True, cls=cls, schedule=SettingsSchedule(base, rows, side="long"))
    apply_side_state(second, state)
    second._resume_sched_carry = None          # the thing under test, removed
    second_cycles = second.run(tape.iloc[SPLIT_S:], resume=True)

    # a fresh cursor landing on the kill-switch row keeps the .set's own
    # geometry (grid_step 10, take_proffit 20) instead of the accumulated
    # 14/22 the continuous run was still trading - and the result moves
    assert second.settings.grid_step == 10 and second.settings.take_proffit == 20
    assert cont.settings.grid_step == 14 and cont.settings.take_proffit == 22
    assert (_closed(first_cycles) + _closed(second_cycles) != _closed(cont_cycles)
            or _basket_fingerprint(second) != _basket_fingerprint(cont)), (
        "снятие переноса курсора ничего не изменило - значит расписание на "
        "этой ленте не работает и положительный тест проходит вхолостую")


# --- (c) inertness ---------------------------------------------------------

def test_a_plain_run_is_untouched_by_the_feature():
    tape = _hang_tape()
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        a = _engine(True, cls=cls).run(tape)
        b = _engine(True, cls=cls).run(tape, resume=False)
        assert _key(a) == _key(b)
        assert not hasattr(_engine(True, cls=cls), "_resume_sched_carry")


def test_the_carried_and_the_deliberately_dropped_fields_all_still_exist():
    """Schema lock. Every attribute this module names - the ones it carries
    and the ones _DERIVED_RESET says a continuation rebuilds - must exist on
    a real engine. A rename in the engine otherwise turns carry-over into a
    silent partial transplant: apply_side_state would set a NEW attribute
    nobody reads, and the run would quietly start from a default."""
    from python_bridge.engine import basket_state as bs
    eng = _engine(True)
    eng.run(_hang_tape().iloc[:200])
    missing = [f for f in bs._DERIVED_RESET if not hasattr(eng, f)]
    assert not missing, f"_DERIVED_RESET называет несуществующие поля: {missing}"

    carried = ["orders", "pending_stops", "_pending_ladder_retry",
               "_cycle_open_time", "_cycle_base_lot", "_fuse_realized",
               "_fuse_closed_count", "_fuse_alive", "_tp_invalid_stage",
               "_suppress_reopen_once", "_last_order_stop_count",
               "_depth_close_due", "_depth_gate_price", "_depth_gate_time",
               "_ct_last_reset_time", "_ct_last_reset_ns", "_ct_override_active",
               "_ct_first_tick_pending", "_decay_active", "_last_close_time",
               "_strong_sleep_until", "realized_total", "swap_paid",
               "commission_paid", "_account_dd_percent", "_is_block_work",
               "_block_work_by_stop_trade", "stopped_out_at", "_gates",
               "_last_tick_time"]
    absent = [f for f in carried if not hasattr(eng, f)]
    assert not absent, f"перенос называет несуществующие поля движка: {absent}"
    for f in bs._SCHEDULE_CARRY_FIELDS:
        assert hasattr(eng.settings, f), f


def test_export_is_json_only():
    """The state must survive json.dumps with no custom encoder - that is the
    whole difference from engine/checkpoint.py's pickle (a fold chain has to
    read, print and diff it, and outlive the engine classes that wrote it)."""
    import json
    eng = _engine(True)
    eng.run(_hang_tape().iloc[:SPLIT])
    blob = json.dumps(export_run_state({"long": eng}, meta={"symbol": "EURUSD"}))
    assert json.loads(blob)["sides"]["long"]["orders"]
