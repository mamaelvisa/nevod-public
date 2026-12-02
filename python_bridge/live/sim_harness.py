"""Sim lockstep harness - drives a LiveTickGridEngine against SimBroker
with the production ordering (contract §2b): per tick, the terminal acts
first (SimBroker.on_tick -> server-side fills/closes), the reconciliation
injects those facts, THEN the engine steps the tick. This is both the
parity-test driver (tests/test_live_engine.py: live+sim must be
bit-identical to a plain TickGridEngine on the same tape) and the shape
the real driver (§9.6) will follow with MT5Broker + the real reconciler.

Single-side v1; the interleaved twin arrives with LiveAccount (§9.4)."""

from __future__ import annotations

from ..engine.tick_core import (
    _PRELUDE_SKIP, _PRELUDE_STOP, TickGridEngine, share_prepared_arrays)
from .account import LiveAccount
from .broker_port import SimBroker, SimEvent
from .engine_live import LiveTickGridEngine


def apply_sim_events(engine: LiveTickGridEngine, events: list[SimEvent], time) -> None:
    """Route one tick's server-side events into the engine, preserving the
    tester's ordering: all pending fills as ONE batch (the parent aligns
    once per tick, not once per rung), then position closes in order."""
    fills = [(ev.ticket, ev.price, ev.lot) for ev in events if ev.kind == "pending_filled"]
    if fills:
        engine.inject_pending_fills(fills, time)
    for ev in events:
        if ev.kind == "position_closed":
            engine.inject_position_closed(ev.ticket, ev.price, time, reason=ev.reason)


def run_live_sim(engine: LiveTickGridEngine, broker: SimBroker, ticks,
                 event_log: dict[int, list[SimEvent]] | None = None):
    """run()-equivalent for the live engine under sim: same tape, same
    result list. The engine's own terminal-side simulators are disabled
    (LiveTickGridEngine), so every server-side fact flows broker ->
    events -> inject_* - exercising the exact inbound path production
    will use. event_log (optional): filled with {tick_index: events} -
    together with a JournalingPort journal this is a complete golden-replay
    recording (§7)."""
    engine._prepare_run(ticks)
    times = engine._rt_times
    bids = engine._rt_bids
    asks = engine._rt_asks
    n = engine._rt_n
    i = 0
    while i < n:
        events = broker.on_tick(bids[i], asks[i])
        if events:
            if event_log is not None:
                event_log[i] = list(events)
            apply_sim_events(engine, events, times[i])
        i = engine._step_tick(i)
    return engine._finish_run()


def apply_sim_events_two(short_engine, long_engine, events: list[SimEvent], time) -> None:
    """Two-sided routing: buy-side events belong to the long engine,
    sell-side to the short one. Same batching as apply_sim_events."""
    for eng, side_is_buy in ((long_engine, True), (short_engine, False)):
        side = [ev for ev in events if ev.is_buy == side_is_buy]
        if not side:
            continue
        fills = [(ev.ticket, ev.price, ev.lot) for ev in side if ev.kind == "pending_filled"]
        if fills:
            eng.inject_pending_fills(fills, time)
        for ev in side:
            if ev.kind == "position_closed":
                eng.inject_position_closed(ev.ticket, ev.price, time, reason=ev.reason)


def run_lockstep(short_engine: TickGridEngine, long_engine: TickGridEngine, ticks,
                 account_guards=None, deposit: float = 10000.0,
                 stop_out_level_percent: float | None = None,
                 ledger_sweep: bool = False,
                 broker: SimBroker | None = None):
    """run_interleaved's exact loop, driven through a LiveAccount instead of
    the closure factory - the §9.4 parity target and the production driver
    shape: per tick, terminal acts first (broker events -> injections), then
    the account prelude (sweep/stop-out/guards), then short, then long.
    Works with plain engines (account parity A/B) or LiveTickGridEngines +
    SimBroker (full live stack). Returns (short_cycles, long_cycles, acct)."""
    short_engine._prepare_run(ticks)
    long_engine._prepare_run(ticks)
    share_prepared_arrays(short_engine, long_engine)
    acct = LiveAccount(short_engine, long_engine, account_guards, deposit,
                       stop_out_level_percent, ledger_sweep)

    times = short_engine._rt_times
    bids = short_engine._rt_bids
    asks = short_engine._rt_asks
    for i in range(len(ticks)):
        if broker is not None:
            events = broker.on_tick(bids[i], asks[i])
            if events:
                apply_sim_events_two(short_engine, long_engine, events, times[i])
        outcome = acct.tick_prelude(i)
        if outcome == _PRELUDE_SKIP:
            continue
        if outcome == _PRELUDE_STOP:
            break
        nxt = short_engine._step_tick(i)
        if nxt != i + 1:
            raise RuntimeError(f"short side stepped {i}->{nxt}: lockstep broken")
        nxt = long_engine._step_tick(i)
        if nxt != i + 1:
            raise RuntimeError(f"long side stepped {i}->{nxt}: lockstep broken")
    acct.finish()
    return short_engine._finish_run(), long_engine._finish_run(), acct


def run_live_stream(engine: LiveTickGridEngine, broker: SimBroker, feed, chunks,
                    compact_over: int | None = None, keep_last: int | None = None):
    """Streaming driver (§9.5): ticks arrive in poll-sized chunks through a
    LiveFeed; the engine steps whatever is available, then waits for the
    next append - the production loop shape (poll -> append -> drain).
    compact_over/keep_last exercise long-run buffer compaction: when the
    buffer exceeds compact_over ticks it shrinks to keep_last and the
    cursor rebases by the returned offset. Single-side; the two-sided twin
    follows the run_lockstep pattern with LiveAccount.cur_tick_idx rebased
    the same way."""
    cursor = 0
    for times, bids, asks in chunks:
        n = feed.append(times, bids, asks)
        while cursor < n:
            events = broker.on_tick(engine._rt_bids[cursor], engine._rt_asks[cursor])
            if events:
                apply_sim_events(engine, events, engine._rt_times[cursor])
            cursor = engine._step_tick(cursor)
        if compact_over is not None and feed.n > compact_over:
            if keep_last is None or keep_last < feed.n - cursor:
                raise ValueError("keep_last would drop unprocessed ticks")
            cursor -= feed.compact(keep_last)
    return engine._finish_run()


def run_live_replay(engine: LiveTickGridEngine, ticks,
                    event_log: dict[int, list[SimEvent]]):
    """Golden replay (§7): re-run the decision stream with recorded
    server-side events injected at their recorded tick indices. The
    engine's port should be a ReplayBroker built from the recorded
    journal - a decision divergence surfaces as ReplayError, an event
    mismatch as a state divergence in the compared results."""
    engine._prepare_run(ticks)
    times = engine._rt_times
    n = engine._rt_n
    i = 0
    while i < n:
        events = event_log.get(i)
        if events:
            apply_sim_events(engine, events, times[i])
        i = engine._step_tick(i)
    return engine._finish_run()
