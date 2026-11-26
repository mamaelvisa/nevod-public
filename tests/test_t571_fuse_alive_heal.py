# -*- coding: utf-8 -*-
"""T-571: the live twin keeps the flag that routes the step to the pending machinery (`_fuse_alive`) in step with the book when a side is shut down.

Copy this file to tests/test_t571_fuse_alive_heal.py when the patch (live_fuse_alive_heal.patch) is applied (it is named so that a full-suite run does not collect it BEFORE then; scripts/patch_bundle_check.py
installs it under that name).  BEFORE the patch four tests fail (the side idles for ever and adds a phantom cycle and a margin sample on every tick; the flag does not follow the book; a DIRECT call of the changed method
leaves the flag stale on an empty book; the heal line is absent), AFTER it all pass; the others are the safety net: the flag stays True while a fuse position is open, a wrong heal is caught in both directions,
and every decision of ordinary operation is the same with and without the heal.

Real classes (LiveTickGridEngine, LiveAccount, LiveFeed), a synthetic tape, SimBroker under the JournalingPort (every order call is recorded: that sequence is the decision log).  The F1 state is built from the events
the reconciler injects: a rung beyond the take line fills (its position carries a fuse bracket), then the server closes every position of the side (a stop-out or a manual close)."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tests" else os.path.dirname(os.path.dirname(os.path.dirname(HERE)))      # tests/ or docs/patches/T571/
sys.path.insert(0, ROOT)

from python_bridge.engine.fills import ExecutionDelayModel                                   # noqa: E402
from python_bridge.engine.orders import PendingStop                                          # noqa: E402
from python_bridge.engine.settings import EngineSettings                                     # noqa: E402
from python_bridge.engine.tick_core import AccountGuards, GateTimers, TickGridEngine, _PRELUDE_SKIP, _PRELUDE_STOP   # noqa: E402
from python_bridge.live import engine_live as EL                                             # noqa: E402
from python_bridge.live.account import LiveAccount                                           # noqa: E402
from python_bridge.live.broker_port import JournalingPort, SimBroker                         # noqa: E402
from python_bridge.live.engine_live import LiveTickGridEngine                                # noqa: E402
from python_bridge.live.feed import LiveFeed                                                 # noqa: E402
from python_bridge.live.sim_harness import apply_sim_events_two                              # noqa: E402

PIP = 1e-4


def _tape(n, seed=3, jump_prob=0.0004):
    rng = np.random.default_rng(seed)
    times = np.datetime64("2025-01-06T00:00:00", "ns") + (np.arange(n) * 2_000_000_000).astype("timedelta64[ns]")
    steps = rng.normal(0, 0.6, n) * PIP
    jumps = np.where(rng.random(n) < jump_prob, rng.choice([-1.0, 1.0], n) * rng.uniform(35, 90, n) * PIP, 0.0)
    px, p = np.empty(n), 1.1000
    for k in range(n):
        p += steps[k] - 0.002 * (p - 1.1000) + jumps[k]
        px[k] = p
    bids = np.round(px, 5)
    return times, bids, np.round(bids + 2 * PIP, 5)


def _flat_tape(n):
    return _tape(n)[0], np.full(n, 1.1000), np.full(n, 1.1002)


def _settings():
    return EngineSettings(lots=0.05, grid_step=10, take_proffit=15, take_proffit_level1=0, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0, mult_stop=0,
                          max_lot=0.0, max_open_orders=15, vol_candle_max_size=0, max_spread=30, max_spread_stop_trading_timing=30, gap_control="op_stop")


class Bot:
    def __init__(self, tape):
        self.inner = SimBroker()
        self.port = JournalingPort(self.inner)
        gates, s = GateTimers(), _settings()

        def mk(is_buy):
            return LiveTickGridEngine(self.port, s, pip_size=PIP, contract_size=100000.0, is_buy=is_buy, point_size=PIP / 10, account_leverage=500, shared_gates=gates,
                                      margin_hedged=None, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), collect_float_curve=False)
        self.short, self.long_ = mk(False), mk(True)
        self.times, self.bids, self.asks = tape
        self.feed = LiveFeed([self.short, self.long_])
        self.feed.append(*tape)
        self.acct = LiveAccount(self.short, self.long_, AccountGuards(close_all_by_drawdown_percent=2.0, stop_trade_by_drawdown_percent=1.0, stop_trade_by_drawdown_percent_off=0.5),
                                10000.0, None, False)

    def step(self, lo, hi, each=None):
        for i in range(lo, hi):
            ev = self.inner.on_tick(self.bids[i], self.asks[i])
            if ev:
                apply_sim_events_two(self.short, self.long_, ev, self.times[i])
            out = self.acct.tick_prelude(i)
            if out == _PRELUDE_SKIP:
                continue
            if out == _PRELUDE_STOP:
                raise SystemExit("stop")
            self.short._step_tick(i)
            self.long_._step_tick(i)
            if each:
                each(i)

    def log(self):
        def side(e):
            return {"orders": [(o.lvl, o.open_price, o.lot, o.ticket) for o in e.orders], "pend": [(p.lvl, p.price, p.lot, p.ticket) for p in e.pending_stops], "realized": e.realized_total}
        return {"calls": list(self.port.journal), "short": side(self.short), "long": side(self.long_),
                "broker_pos": sorted((p.ticket, p.lot, p.open_price) for p in self.inner.positions.values()), "acct": self.acct.snapshot()}


def _pre_patch_close_remnant_cycle(self, time, reason="fuse"):
    """The body of LiveTickGridEngine._close_remnant_cycle BEFORE T-571: the pending stops are deleted at the broker, then the parent shuts the side down; the flag is not touched."""
    for p in self.pending_stops:
        if p.ticket is None:
            continue
        res = self.port.delete_pending(p.ticket)
        if isinstance(res, EL.Refusal) and res.retcode not in EL._GONE_CODES:
            self._note_refusal(f"remnant_delete_pending#{p.ticket}", res)
    TickGridEngine._close_remnant_cycle(self, time, reason)


def _reach_the_f1_state(bot):
    """Tick 0 opens level 1 of the buy side; a rung beyond the take line fills (a fuse bracket on the position); the server then closes EVERY position of the side."""
    eng = bot.long_
    bot.step(0, 1)
    assert [o.lvl for o in eng.orders] == [1], [o.lvl for o in eng.orders]
    t = bot.times[1]
    eng.pending_stops.append(PendingStop(lvl=2, price=1.0990, lot=0.05, tp=1.1041, sl=1.0939, beyond_tp_line=True, ticket=77))
    eng.inject_pending_fills([(77, 1.0990, 0.05)], t)
    assert eng._fuse_alive and any(o.fuse_tp is not None for o in eng.orders)
    for o in list(eng.orders):                                                     # the stop-out: every position goes, no _close_all
        bot.inner.positions.pop(o.ticket, None)
        eng.inject_position_closed(o.ticket, 1.0900, t, reason="stop_out")
    assert not eng.orders and not eng.pending_stops


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ the defect

def test_a_side_whose_last_fuse_position_is_closed_by_the_server_reopens_instead_of_idling():
    bot = Bot(_flat_tape(500))
    _reach_the_f1_state(bot)
    eng = bot.long_
    cycles0, margin0 = len(eng.cycles), eng.margin_curve._n
    bot.step(1, 6)
    assert eng.orders, "the side did not reopen within five ticks: the F1 state"                 # a new first order of the grid
    assert eng._fuse_alive is False
    assert len(eng.cycles) <= cycles0 + 2, (cycles0, len(eng.cycles))                             # at most the one remnant cycle of the heal tick, not one a tick
    bot.step(6, 400)
    assert len(eng.cycles) <= cycles0 + 2 and eng.orders


def test_the_flag_follows_the_book_on_every_tick():
    bot = Bot(_flat_tape(300))
    _reach_the_f1_state(bot)
    seen = []

    def each(i):
        e = bot.long_
        seen.append((e._fuse_alive, any(o.fuse_tp is not None for o in e.orders), bool(e.pending_stops), e._pending_ladder_retry is not None, bool(e.orders)))
    bot.step(1, 300, each)
    # whenever nothing is left that could keep the pending machinery alive the flag is False (the first tick after the close may still carry the stale flag: it is the tick that heals it)
    bad = [k for k, (flag, fuse, pend, retry, orders) in enumerate(seen) if k >= 1 and flag and not (fuse or pend or retry)]
    assert not bad, bad[:5]


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ the changed line itself
# Independent review 07.10, finding 5: the safety-net tests below never reach the changed line (on 25 000-tick tapes the live override is called ZERO times), so a WRONG heal such as
# `self._fuse_alive = True` left them green.  These call the changed method DIRECTLY on a side whose book is as the callers' contract says (orders empty), and on one with a fuse position left, and a
# third test runs them against two wrong implementations to show that they can fail.

def _side_with(bot, fuse_position):
    """The buy side after tick 0 (one market order, no fuse bracket); with fuse_position=True a rung beyond the take line has filled too (a position with a fuse bracket)."""
    eng = bot.long_
    bot.step(0, 1)
    if fuse_position:
        eng.pending_stops.append(PendingStop(lvl=2, price=1.0990, lot=0.05, tp=1.1041, sl=1.0939, beyond_tp_line=True, ticket=77))
        eng.inject_pending_fills([(77, 1.0990, 0.05)], bot.times[1])
        assert eng._fuse_alive and any(o.fuse_tp is not None for o in eng.orders)
    return eng


def _flag_after_the_call_on_an_empty_book():
    """The callers' contract: every call site has an empty book. The flag is stale (True); the method must leave it False - and it must really have run (a cycle was appended)."""
    bot = Bot(_flat_tape(200))
    eng = _side_with(bot, False)
    eng.orders.clear()
    eng.pending_stops = []
    eng._fuse_alive = True
    n0 = len(eng.cycles)
    eng._close_remnant_cycle(bot.times[2], "fuse")
    assert len(eng.cycles) == n0 + 1, "the method did not run"
    return eng._fuse_alive


def _flag_after_the_call_with_a_fuse_position_left():
    """Not the callers' contract, but the line is the parent's own refresher expression, so with a fuse position left the flag must stay True."""
    bot = Bot(_flat_tape(200))
    eng = _side_with(bot, True)
    n0 = len(eng.cycles)
    eng._close_remnant_cycle(bot.times[2], "fuse")
    assert len(eng.cycles) == n0 + 1, "the method did not run"
    assert any(o.fuse_tp is not None for o in eng.orders)
    return eng._fuse_alive


def test_the_changed_method_clears_the_flag_of_an_empty_book():
    assert _flag_after_the_call_on_an_empty_book() is False


def test_the_changed_method_keeps_the_flag_while_a_fuse_position_is_left():
    assert _flag_after_the_call_with_a_fuse_position_left() is True


def _heal_variant(value):
    def f(self, time, reason="fuse"):
        _pre_patch_close_remnant_cycle(self, time, reason)
        self._fuse_alive = value(self)
    return f


def test_the_direct_tests_can_fail_a_wrong_heal_is_caught_in_both_directions(monkeypatch):
    """The two direct tests against three implementations: the right one passes both, 'always True' fails the empty-book test, 'always False' fails the fuse-position test."""
    for label, impl, ok_empty, ok_fuse in (("right", lambda s: s._has_fuse_orders(), True, True), ("always True", lambda s: True, False, True), ("always False", lambda s: False, True, False)):
        monkeypatch.setattr(LiveTickGridEngine, "_close_remnant_cycle", _heal_variant(impl))
        assert (_flag_after_the_call_on_an_empty_book() is False) is ok_empty, label
        assert (_flag_after_the_call_with_a_fuse_position_left() is True) is ok_fuse, label
        monkeypatch.undo()


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ the safety net
# NOTE: the two tests that compare whole runs with and without the heal are a safety net for ORDINARY operation - they pass because the live override is not called at all on these tapes (the review
# counted zero calls); the direct tests above are what exercises the changed line.

def test_the_flag_stays_true_while_a_fuse_position_is_open_and_nothing_changes(monkeypatch):
    def run():
        bot = Bot(_flat_tape(400))
        eng = bot.long_
        bot.step(0, 1)
        t = bot.times[1]
        eng.pending_stops.append(PendingStop(lvl=2, price=1.0990, lot=0.05, tp=1.1041, sl=1.0939, beyond_tp_line=True, ticket=77))
        eng.inject_pending_fills([(77, 1.0990, 0.05)], t)
        assert eng._fuse_alive
        flags = []
        bot.step(1, 400, lambda i: flags.append(eng._fuse_alive))
        return bot, flags
    healed, flags_a = run()
    monkeypatch.setattr(LiveTickGridEngine, "_close_remnant_cycle", _pre_patch_close_remnant_cycle)
    old, flags_b = run()
    assert all(flags_a) and flags_a == flags_b                                                    # a fuse position stays open, the flag stays True, in both
    assert healed.log() == old.log()


@pytest.mark.parametrize("seed", [3, 11])
def test_ordinary_operation_decides_the_same_with_and_without_the_heal(seed, monkeypatch):
    tape = _tape(25000, seed=seed, jump_prob=0.002)
    a = Bot(tape)
    a.step(0, len(tape[0]))
    monkeypatch.setattr(LiveTickGridEngine, "_close_remnant_cycle", _pre_patch_close_remnant_cycle)
    b = Bot(tape)
    b.step(0, len(tape[0]))
    assert a.log() == b.log()
    assert a.log()["calls"]                                                                       # the run is not empty


def test_the_override_is_the_only_change_and_it_is_the_parents_own_expression():
    text = open(os.path.join(ROOT, "python_bridge", "live", "engine_live.py"), encoding="utf-8").read()
    assert "self._fuse_alive = self._has_fuse_orders()" in text
    assert callable(getattr(TickGridEngine, "_has_fuse_orders", None))                          # the parent's own refresher expression still exists to be mirrored
