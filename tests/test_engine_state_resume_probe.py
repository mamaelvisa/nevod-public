"""ONE-OFF investigation (2026-07-13, user request): can the fast engine
be resumed mid-cycle from a transplanted internal state, instead of always
starting flat? This is the first open question behind a possible
"continuity checkpoint" mechanism for extending a catalog card's window
without breaking its trading history at the boundary - answered with a
real test before any format/design work, per the user's explicit
instruction ("выясни, желательно тестами").

Method: run ONE continuous tick series through a fresh engine (ground
truth). Separately, run the FIRST HALF through a fresh engine, copy its
ENTIRE __dict__ onto a second fresh engine (except the per-run output
containers cycles/curves, reset empty), then run the SECOND HALF on it.
If resumed-engine's total cycles match the ground truth's exactly, a
naive full-state transplant is a viable resume mechanism for THIS
(schedule-free, gate-free) scenario. This does NOT establish it works for
schedule/ADX-regime-driven runs (what real catalog cards actually use) -
see the test's own note.
"""
import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _random_walk_ticks(n=4000, seed=11, start=1.1000, vol=0.00004):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    bid = mid - spread / 2
    ask = mid + spread / 2
    times = pd.date_range("2025-01-01", periods=n, freq="500ms")
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def _settings():
    return EngineSettings(
        lots=0.01, grid_step=80, take_proffit=40, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0,
    )


def _new_engine(is_buy=True, delay_seed=1):
    return VectorizedTickGridEngine(
        _settings(), PIP_SIZE, CONTRACT_SIZE, is_buy,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=delay_seed),
    )


# Output/per-run containers that must NOT be copied verbatim from a
# finished first-half run onto a fresh engine about to process the second
# half - these are what run() itself appends to / materializes, not
# "state a resumed cycle needs to know about".
_RESET_ON_RESUME = {"cycles", "_curve_times", "_curve_prices", "_float_mat"}


def test_full_state_transplant_reproduces_a_single_continuous_run():
    ticks = _random_walk_ticks()
    half = len(ticks) // 2
    first_half, second_half = ticks.iloc[:half].reset_index(drop=True), ticks.iloc[half:].reset_index(drop=True)

    baseline = _new_engine()
    baseline_cycles = baseline.run(ticks)

    part1 = _new_engine()
    part1_cycles = part1.run(first_half)

    part2 = _new_engine()
    for k, v in vars(part1).items():
        if k in _RESET_ON_RESUME:
            continue
        setattr(part2, k, v)
    part2_cycles = part2.run(second_half)

    # run() appends a closed=False "still open at THIS boundary" snapshot
    # whenever ticks run out mid-cycle - real for the LAST segment (matches
    # what a continuous run would also report at the true end), but pure
    # bookkeeping noise for an INTERMEDIATE segment (there's more history
    # coming, this isn't really "the end"). A resume mechanism must drop
    # every non-final segment's open snapshot before persisting the merged
    # cycle list - simulated here by only keeping part1's CLOSED cycles.
    part1_closed = [c for c in part1_cycles if c.closed]
    combined = part1_closed + part2_cycles
    # ground-truth vs resumed-from-transplanted-state: same cycle COUNT first
    # (a coarse but immediate signal something structural broke)
    assert len(combined) == len(baseline_cycles), (
        f"cycle count mismatch: continuous={len(baseline_cycles)} vs "
        f"split+transplant={len(combined)} - naive __dict__ transplant does NOT "
        f"faithfully resume the fast engine"
    )
    for i, (b, c) in enumerate(zip(baseline_cycles, combined)):
        assert b.direction == c.direction, f"cycle {i}: direction mismatch"
        assert b.levels == c.levels, f"cycle {i}: levels mismatch"
        assert b.closed == c.closed, f"cycle {i}: closed mismatch"
        assert b.open_time == c.open_time, f"cycle {i}: open_time mismatch"
        assert b.close_time == c.close_time, f"cycle {i}: close_time mismatch"
        assert b.profit == pytest.approx(c.profit, abs=1e-6), f"cycle {i}: profit mismatch"


def test_full_state_transplant_survives_a_real_tp_close_after_the_split():
    """Stronger scenario than the perpetually-floating random walk above:
    a real multi-level cycle that ADDS a level, then CLOSES on TP, with the
    split point placed BEFORE the close - the close itself, and the new
    cycle that opens right after it, must both be computed entirely by the
    resumed (transplanted-state) engine and match a continuous run exactly.
    This is the realistic shape of the user's actual scenario (a grid mid-
    cycle at a card's grace boundary that goes on to close naturally)."""
    s = EngineSettings(
        lots=0.01, grid_step=30, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=0,
    )
    ticks = _random_walk_ticks(n=6000, seed=0, vol=0.00008)
    split = 2400  # well before the real TP close this (settings, seed) produces around tick ~4820

    def _engine(is_buy=True):
        return VectorizedTickGridEngine(
            s, PIP_SIZE, CONTRACT_SIZE, is_buy,
            delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
        )

    baseline_cycles = _engine().run(ticks)
    assert any(c.closed and c.close_reason == "tp" for c in baseline_cycles), (
        "test fixture assumption broke - this (seed, settings, split) no longer "
        "produces a real TP close; the scenario needs re-tuning, not the assertions below"
    )

    part1 = _engine()
    part1_cycles = part1.run(ticks.iloc[:split].reset_index(drop=True))
    assert not any(c.closed for c in part1_cycles), "fixture assumption: cycle must still be OPEN at the split"

    part2 = _engine()
    for k, v in vars(part1).items():
        if k not in _RESET_ON_RESUME:
            setattr(part2, k, v)
    part2_cycles = part2.run(ticks.iloc[split:].reset_index(drop=True))

    assert len(part2_cycles) == len(baseline_cycles)
    for i, (b, c) in enumerate(zip(baseline_cycles, part2_cycles)):
        assert b.closed == c.closed and b.close_reason == c.close_reason, f"cycle {i}: close mismatch"
        assert b.levels == c.levels, f"cycle {i}: levels mismatch"
        assert b.close_time == c.close_time, f"cycle {i}: close_time mismatch"
        assert b.profit == pytest.approx(c.profit, abs=1e-6), f"cycle {i}: profit mismatch"


def test_full_state_transplant_survives_a_schedule_driven_regime_change_across_the_split():
    """The realistic production shape (2026-07-13, user request - "нужен
    отдельный тест на реальном supervisor-конфиге с расписанием"):
    supervisor_worker.py always drives the engine through a SettingsSchedule
    (ADX-regime rows changing grid_step/take_proffit over time - see its own
    construction at loadtest/supervisor_worker.py's `schedule = SettingsSchedule(...)`
    call), never the schedule-free plain-settings case the two tests above
    used. Schedule position is tracked on the ENGINE itself
    (_sched_next_row/_sched_row_dirty - see tick_core_fast.py's
    _sync_schedule), not on the SettingsSchedule object, so this checks
    that watermark transplants correctly too: the split point sits
    deliberately BETWEEN two schedule row changes, so the resumed engine
    must pick up applying the LATER rows on its own, using only the
    transplanted _sched_next_row - it never re-processes the earlier ones."""
    base = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8, take_profit_control_timing=0,
    )
    t0 = 1735689600  # 2025-01-01T00:00:00Z
    rows = [
        {"time": t0, "long": {"grid_step": 100, "take_proffit": 50}, "short": {}},
        {"time": t0 + 600, "long": {"grid_step": 30, "take_proffit": 20}, "short": {}},   # +10min
        {"time": t0 + 1500, "long": {"grid_step": 60, "take_proffit": 35}, "short": {}},  # +25min
        {"time": t0 + 2400, "long": {"grid_step": 25, "take_proffit": 15}, "short": {}},  # +40min
    ]
    ticks = _random_walk_ticks(n=6000, seed=3, vol=0.00008)  # 6000*0.5s = 50min span
    split = 2400  # +20min: after row 1 (+10min), strictly before rows 2/3 (+25min/+40min)

    def _engine():
        schedule = SettingsSchedule(base, rows, side="long")
        return VectorizedTickGridEngine(
            base, pip_size=PIP_SIZE, contract_size=CONTRACT_SIZE, is_buy=True,
            delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
            schedule=schedule,
        )

    baseline_cycles = _engine().run(ticks)
    assert any(c.closed and c.close_reason == "tp" for c in baseline_cycles), (
        "test fixture assumption broke - this scenario no longer produces a "
        "real TP close; needs re-tuning, not the assertions below"
    )

    part1 = _engine()
    part1_cycles = part1.run(ticks.iloc[:split].reset_index(drop=True))
    # sanity: the split really does land strictly between two row applications
    assert part1._sched_next_row == 2, (
        f"fixture assumption broke: expected exactly rows 0-1 applied by the split, "
        f"got _sched_next_row={part1._sched_next_row}"
    )

    part2 = _engine()
    for k, v in vars(part1).items():
        if k not in _RESET_ON_RESUME:
            setattr(part2, k, v)
    part2_cycles = part2.run(ticks.iloc[split:].reset_index(drop=True))

    part1_closed = [c for c in part1_cycles if c.closed]
    combined = part1_closed + part2_cycles
    assert len(combined) == len(baseline_cycles)
    for i, (b, c) in enumerate(zip(baseline_cycles, combined)):
        assert b.closed == c.closed and b.close_reason == c.close_reason, f"cycle {i}: close mismatch"
        assert b.levels == c.levels, f"cycle {i}: levels mismatch"
        assert b.close_time == c.close_time, f"cycle {i}: close_time mismatch"
        assert b.profit == pytest.approx(c.profit, abs=1e-6), f"cycle {i}: profit mismatch"


def test_full_state_transplant_preserves_an_active_spread_gate_cooldown():
    """2026-07-13, user request - gates (GateTimers) also need checking:
    a MaxSpread cooldown armed BEFORE the split must still block the first
    order exactly until it expires, whether or not a resume happened in
    between. The cooldown deadline lives on self._gates (a GateTimers
    instance, shared by reference - see TickGridEngine.__init__), so a
    shallow __dict__ copy carries the SAME object across, not a copy of it;
    this test confirms that's actually sufficient, not just plausible."""
    n = 3000
    times = pd.date_range("2025-01-01", periods=n, freq="500ms")
    bid = np.full(n, 1.1000)
    ask = bid + 0.00002
    ask[0] = bid[0] + 0.001  # 100 points - trips max_spread(5)*bit_mult(10)=50 on the very first tick
    ticks = pd.DataFrame({"time": times, "bid": bid, "ask": ask})

    s = EngineSettings(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8, take_profit_control_timing=0,
        max_spread=5, max_spread_stop_trading_timing=400,  # 400s cooldown once tripped
    )

    def _engine():
        return VectorizedTickGridEngine(s, PIP_SIZE, CONTRACT_SIZE, True,
                                         delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    baseline = _engine()
    baseline.run(ticks)
    assert baseline.orders, "fixture assumption broke - the gate should release and let an order open eventually"
    baseline_open_time = baseline.orders[0].open_time

    split = 500  # 250s in - the 400s cooldown (armed at t=0) is still active here
    part1 = _engine()
    part1.run(ticks.iloc[:split].reset_index(drop=True))
    assert not part1.orders, "fixture assumption broke - cooldown should still be blocking the first order at the split"
    assert part1._gates.spread_until is not None

    part2 = _engine()
    for k, v in vars(part1).items():
        if k not in _RESET_ON_RESUME:
            setattr(part2, k, v)
    part2.run(ticks.iloc[split:].reset_index(drop=True))

    assert part2.orders, "resumed engine never opened - lost the gate's future-expiry information across the split"
    assert part2.orders[0].open_time == baseline_open_time, (
        "resumed engine opened at a DIFFERENT time than the continuous baseline - "
        "the transplanted cooldown deadline didn't behave identically"
    )
    assert part2.orders[0].open_price == baseline.orders[0].open_price


def test_full_state_transplant_preserves_swap_and_commission_across_a_multiday_close():
    """2026-07-13, user request: swap/commission are computed from
    open_time/close_time at the moment a cycle actually closes (see
    engine/costs.py's swap_usd/commission_usd), not accrued tick-by-tick -
    but self.swap_paid/commission_paid are running TOTALS on the engine,
    and a card resumed mid-cycle must still charge the FULL multi-night
    swap for nights that elapsed before the split, not just the nights in
    the resumed segment."""
    n = 500
    times = pd.date_range("2025-01-01", periods=n, freq="4h")  # ~83 days total span
    rng = np.random.default_rng(14)  # found by search: closes ~80 days in, with real accrued swap
    mid = 1.1000 + rng.normal(0, 0.00006, n).cumsum()
    ticks = pd.DataFrame({"time": times, "bid": mid - 0.00001, "ask": mid + 0.00001})

    s = EngineSettings(
        lots=0.01, grid_step=30, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8, take_profit_control_timing=0,
    )
    swap, comm = SwapSettings(), CommissionSettings()

    def _engine():
        return VectorizedTickGridEngine(s, PIP_SIZE, CONTRACT_SIZE, True,
                                         delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
                                         swap_settings=swap, commission_settings=comm)

    baseline = _engine()
    baseline_cycles = baseline.run(ticks)
    assert any(c.closed for c in baseline_cycles) and baseline.swap_paid != 0.0, (
        "test fixture assumption broke - this scenario no longer produces a real "
        "multi-night close with nonzero swap; needs re-tuning, not the assertions below"
    )

    split = 250  # well before the close (~day 80/tick ~486) - the open order is still live here
    part1 = _engine()
    part1_cycles = part1.run(ticks.iloc[:split].reset_index(drop=True))
    assert part1.orders and not any(c.closed for c in part1_cycles), (
        "fixture assumption broke - the cycle should still be OPEN (unclosed) at the split"
    )
    assert part1.swap_paid == 0.0 and part1.commission_paid == 0.0, (
        "swap/commission realize at CLOSE, not per-tick - nothing should be paid yet mid-cycle"
    )

    part2 = _engine()
    for k, v in vars(part1).items():
        if k not in _RESET_ON_RESUME:
            setattr(part2, k, v)
    part2_cycles = part2.run(ticks.iloc[split:].reset_index(drop=True))

    part1_closed = [c for c in part1_cycles if c.closed]
    combined = part1_closed + part2_cycles
    assert len(combined) == len(baseline_cycles)
    for i, (b, c) in enumerate(zip(baseline_cycles, combined)):
        assert b.closed == c.closed and b.close_reason == c.close_reason, f"cycle {i}: close mismatch"
        assert b.profit == pytest.approx(c.profit, abs=1e-6), f"cycle {i}: profit mismatch"

    assert part2.swap_paid == pytest.approx(baseline.swap_paid, abs=1e-9), (
        f"swap_paid mismatch: baseline={baseline.swap_paid} resumed={part2.swap_paid} - "
        f"lost/duplicated some of the pre-split rollover nights across the transplant"
    )
    assert part2.commission_paid == pytest.approx(baseline.commission_paid, abs=1e-9)
