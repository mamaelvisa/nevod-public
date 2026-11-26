# -*- coding: utf-8 -*-
"""T-569 state v2: the live bot's service state is a WHITELIST, bounded, restored by the whitelist, with a size guard, no margin/lot recording, and bounded in-process lists.

Copy this file to tests/test_t569_state_v2.py when the patch (live_state_v2.patch) is applied (it is named so that a full-suite run does not collect it BEFORE then; scripts/patch_bundle_check.py installs it
under that name).  BEFORE the patch these tests fail (no LIVE_STATE_FIELDS, no SnapshotTooLarge, the margin buffers grow, an unbounded history), AFTER it they pass.

Real classes (LiveTickGridEngine, LiveAccount, LiveFeed, the driver's own save and restore, the Alerter), a synthetic tape, SimBroker under the JournalingPort (every order call the engine makes is recorded: that
sequence is the decision log).  The restart-equivalence test is the one that matters: a bot restored from the compact snapshot sends the same order calls and ends in the same book as a bot restored from the
WHOLE old-format snapshot (what the restore did until now), at several restart points of two tapes."""
import copy
import os
import re
import sys
import tempfile
import types

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tests" else os.path.dirname(os.path.dirname(os.path.dirname(HERE)))      # tests/ or docs/patches/T569/
sys.path.insert(0, ROOT)

from python_bridge.engine.checkpoint import checkpoint_state                                  # noqa: E402
from python_bridge.engine.fills import ExecutionDelayModel                                   # noqa: E402
from python_bridge.engine.settings import EngineSettings                                     # noqa: E402
from python_bridge.engine.tick_core import AccountGuards, GateTimers, _PRELUDE_SKIP, _PRELUDE_STOP   # noqa: E402
from python_bridge.live import driver as D                                                   # noqa: E402
from python_bridge.live.account import LiveAccount                                           # noqa: E402
from python_bridge.live.alerts import Alerter                                                # noqa: E402
from python_bridge.live.broker_port import JournalingPort, SimBroker                         # noqa: E402
from python_bridge.live.engine_live import LiveTickGridEngine                                # noqa: E402
from python_bridge.live.feed import LiveFeed                                                 # noqa: E402
from python_bridge.live.sim_harness import apply_sim_events_two                              # noqa: E402

PIP = 1e-4


def _tape(n, seed=3, jump_prob=0.0004, weekend_every=0):
    rng = np.random.default_rng(seed)
    gap_ns = np.full(n, 2_000_000_000, dtype=np.int64)
    weekend = np.zeros(n, dtype=bool)
    if weekend_every:
        weekend[weekend_every::weekend_every] = True
        gap_ns[weekend] = 49 * 3600 * 1_000_000_000
    times = np.datetime64("2025-01-06T00:00:00", "ns") + np.cumsum(gap_ns).astype("timedelta64[ns]")
    steps = rng.normal(0, 0.6, n) * PIP
    jumps = np.where(rng.random(n) < jump_prob, rng.choice([-1.0, 1.0], n) * rng.uniform(35, 90, n) * PIP, 0.0)
    jumps = np.where(weekend, rng.choice([-1.0, 1.0], n) * rng.uniform(15, 60, n) * PIP, jumps)
    px, p = np.empty(n), 1.1000
    for k in range(n):
        p += steps[k] - 0.002 * (p - 1.1000) + jumps[k]
        px[k] = p
    bids = np.round(px, 5)
    return times, bids, np.round(bids + 2 * PIP, 5)


def _settings(vol=0):
    return EngineSettings(lots=0.05, grid_step=10, take_proffit=15, take_proffit_level1=0, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0, mult_stop=0,
                          max_lot=0.0, max_open_orders=15, vol_candle_max_size=vol, vol_candle_timeframe_minutes=1, max_spread=30, max_spread_stop_trading_timing=30, gap_control="op_stop")


def _guards():
    return AccountGuards(close_all_by_drawdown_percent=2.0, stop_trade_by_drawdown_percent=1.0, stop_trade_by_drawdown_percent_off=0.5)


class Bot:
    """One bot on one tape: engines (built as the launcher builds them: the float curve OFF), the whole tape published to the feed, a recording port over a SimBroker."""

    def __init__(self, tape, inner=None, vol=0, leverage=500, collect=False):
        self.inner = inner if inner is not None else SimBroker()
        self.port = JournalingPort(self.inner)
        gates, s = GateTimers(), _settings(vol)

        def mk(is_buy):
            return LiveTickGridEngine(self.port, s, pip_size=PIP, contract_size=100000.0, is_buy=is_buy, point_size=PIP / 10, account_leverage=leverage, shared_gates=gates,
                                      margin_hedged=None, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), collect_float_curve=collect)
        self.short, self.long_ = mk(False), mk(True)
        self.times, self.bids, self.asks = tape
        self.feed = LiveFeed([self.short, self.long_])
        self.feed.append(*tape)
        self.acct = LiveAccount(self.short, self.long_, _guards(), 10000.0, None, False)

    def step(self, lo, hi):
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

    def log(self):
        def side(e):
            return {"orders": [(o.lvl, o.open_price, o.lot, o.ticket) for o in e.orders], "pend": [(p.lvl, p.price, p.lot, p.ticket) for p in e.pending_stops], "realized": e.realized_total}
        return {"calls": list(self.port.journal), "short": side(self.short), "long": side(self.long_),
                "broker_pos": sorted((p.ticket, p.lot, p.open_price) for p in self.inner.positions.values()), "acct": self.acct.snapshot()}


# the snapshot of the OLD format, written exactly as the driver wrote it before T-569: the whole vars() of each engine minus the session objects and the feed's arrays
_OLD_EXCLUDE = {"port", "port_failures", "_free_margin_fn", "_account_funds_fn", "_swap_rate_at", "_gates", "_precomputed_derived"}


def _old_payload(bot):
    def state(e):
        return {k: v for k, v in checkpoint_state(e).items() if k not in _OLD_EXCLUDE and not k.startswith("_rt_")}
    g = bot.short._gates
    return {"format": 1, "short": state(bot.short), "long": state(bot.long_), "gates": {k: getattr(g, k) for k in g.__slots__}, "account": bot.acct.snapshot(), "meta": {"saved_at": 0.0}}


def _old_restore(payload, short, long_):
    """What the restore did until T-569: a bare setattr of EVERY key of the file."""
    for eng, key in ((short, "short"), (long_, "long")):
        for k, v in payload[key].items():
            setattr(eng, k, v)
    for k, v in payload["gates"].items():
        setattr(short._gates, k, v)
    return payload.get("account")


def _restart(tape, r, make_payload, restore, vol=0, leverage=500):
    """Run to r, take the snapshot with `make_payload`, restart (fresh engines on a COPY of the broker's book) with `restore`, run to the end. Returns the decision log after the restart."""
    pre = Bot(tape, vol=vol, leverage=leverage)
    pre.step(0, r)
    payload = copy.deepcopy(make_payload(pre))
    bot = Bot(tape, inner=copy.deepcopy(pre.inner), vol=vol, leverage=leverage)
    snap = restore(payload, bot.short, bot.long_)
    if snap:
        bot.acct.restore(snap)
    bot.step(r, len(tape[0]))
    return bot.log()


def _new_payload(bot, tmpdir):
    path = os.path.join(tmpdir, "snapshot.pkl")
    D.save_live_snapshot(path, bot.short, bot.long_, bot.acct, meta={"saved_at": 0.0})
    return D.load_live_snapshot(path)


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ the state

def test_the_snapshot_is_compact_and_does_not_grow_with_the_tape():
    with tempfile.TemporaryDirectory() as td:
        sizes = []
        bot = Bot(_tape(30000))
        done = 0
        for cp in (3000, 12000, 30000):
            bot.step(done, cp)
            done = cp
            path = os.path.join(td, "s%d.pkl" % cp)
            D.save_live_snapshot(path, bot.short, bot.long_, bot.acct, meta={"saved_at": 0.0})
            sizes.append(os.path.getsize(path))
        assert max(sizes) < 6_000, sizes                             # 2-3 KB measured on this tape (6.6 KB at the worst case of the review); a re-added delay model alone is 7.7 KB, the old format was 111 KB with the curve off
        assert max(sizes) - min(sizes) < 1_500, sizes                # and flat: no field depends on the tick count


def test_the_snapshot_carries_only_the_whitelist():
    bot = Bot(_tape(8000))
    bot.step(0, 8000)
    with tempfile.TemporaryDirectory() as td:
        payload = _new_payload(bot, td)
    assert payload["format"] == D.SNAPSHOT_FORMAT == 2
    for side in ("short", "long"):
        extra = set(payload[side]) - set(D.LIVE_STATE_FIELDS)
        assert not extra, extra
        for gone in ("floating_pnl_curve", "margin_curve", "lot_curve", "delay_model", "settings", "pip_size", "account_leverage", "cycles", "gate_denials"):
            assert gone not in payload[side], gone       # deliberately NOT persisted: the curves, the backtest device and the constants of the config (the old file never carried settings and cycles either: they stay out)
    assert "orders" in payload["short"] and "_cycle_base_lot" in payload["long"]


# Every attribute a live engine holds after a long run belongs to exactly ONE of these classes (docs/reports/T569_engine_state_audit.txt, Tables A and B, and the independent review of 07.10: 74 attributes
# outside the 29 persisted ones, classified one by one).  A NEW attribute - a core change, the R6/T-515 window - is not silently left out of the snapshot: this test goes red until somebody decides.
CLASSES = {
    "session objects (rebuilt at every start; the shared gates travel in the payload on their own)":
        {"port", "port_failures", "_free_margin_fn", "_account_funds_fn", "_swap_rate_at", "_gates", "delay_model"},
    "constants of the config or the constructor (the new launcher builds them; restoring the old ones is the stale-leverage hazard)":
        {"pip_size", "contract_size", "is_buy", "point_size", "account_leverage", "margin_hedged", "settings", "schedule", "start_time", "_bit_mult", "_price_digits", "_collect_float_curve",
         "_trade_closed_windows", "swap_settings", "commission_settings", "_deal_rate_at", "first_order_bars", "_fo_bar_open_times", "_fo_bar_close_times", "_fo_bar_duration"},
    "derived: recomputed every tick or at construction (caches and flags), no restart need":
        {"_account_dd_percent", "_no1order_by_drawdown_percent", "_block_work_by_stop_trade", "_decay_active", "_tp_swap_term", "_tg_first_cache", "_tg_fo_stop_cache", "_tg_add_cache",
         "_accrued_costs_cache", "_money_close_cache", "_conv_factor_cache", "_tp_swap_cache", "_fo_filter_cache"},
    "diagnostics and counters nothing reads while the bot trades (the three per-tick curves included)":
        {"cycles", "gate_denials", "floating_pnl_curve", "margin_curve", "lot_curve", "minlot_fallback_count", "zero_volume_orders_refused", "swap_paid", "commission_paid", "stopped_out_at",
         "min_margin_level_percent", "_gate_trips", "_gate_arm_times", "_last_deny"},
    "inert by construction (the live constructor refuses the lever, so the state never leaves its default)":
        {"riskoff_drained_lots", "riskoff_events", "riskoff_fired_drain", "riskoff_fired_flatten", "_partial_exit_count", "_partial_exit_floor_lvl", "_partial_exit_floor_price",
         "_partial_exit_last_time", "_strong_sleep_until"},
}


def test_every_attribute_of_a_live_engine_is_persisted_or_classified_exactly_once():
    """RED on a new attribute nobody has decided about (it would be silently dropped from the snapshot), and on an attribute that is both persisted and classified away."""
    tape = _tape(30000, seed=3, jump_prob=0.002)
    bot = Bot(tape, vol=15)
    bot.step(0, 30000)
    persisted = set(D.LIVE_STATE_FIELDS)
    assert not any(persisted & names for names in CLASSES.values()), sorted(persisted & set().union(*CLASSES.values()))
    unclassified = []
    for e in (bot.short, bot.long_):
        for k in vars(e):
            if k in persisted or k.startswith("_rt_"):                    # the feed's arrays and scalars (_rt_*) are published by the feed and rebuilt at every start
                continue
            hits = [c for c, names in CLASSES.items() if k in names]
            if len(hits) != 1:
                unclassified.append((k, len(hits)))
    assert not unclassified, ("an engine attribute is neither persisted (LIVE_STATE_FIELDS) nor classified in CLASSES - decide: does a restarted bot need it to decide? %s" % sorted(set(unclassified)))
    for k in D.LIVE_STATE_FIELDS:                                         # and a persisted name that no live engine has would be skipped silently by the save
        assert hasattr(bot.short, k) and hasattr(bot.long_, k), k


def test_an_old_format_file_restores_through_the_whitelist_and_the_config_wins():
    bot = Bot(_tape(8000), leverage=500, collect=True)                                            # a bot of the OLD launcher: the float curve ON, so its file carries the flag True and a full curve
    bot.step(0, 6000)
    old = _old_payload(bot)
    assert len(old["short"]) > 60 and old["short"]["account_leverage"] == 500 and old["short"]["_collect_float_curve"] is True and old["short"]["floating_pnl_curve"]._n > 1000
    fresh = Bot(_tape(8000), inner=copy.deepcopy(bot.inner), leverage=40)                      # a changed config card: leverage 40
    snap = D.restore_live_snapshot(copy.deepcopy(old), fresh.short, fresh.long_)
    assert fresh.short.account_leverage == 40 and fresh.long_.account_leverage == 40            # the old file's constants are NOT brought back
    assert [(o.ticket, o.lot) for o in fresh.short.orders] == [(o.ticket, o.lot) for o in bot.short.orders]      # the book is
    assert fresh.short._collect_float_curve is False and fresh.short.floating_pnl_curve._n == 0   # and the curve switch of the launcher stands, the curve stays empty (the trap of T-557)
    assert snap == old["account"]


def test_a_malformed_payload_still_raises_the_shape_error_the_driver_turns_into_fatal():
    bot = Bot(_tape(3000))
    with pytest.raises(KeyError):
        D.restore_live_snapshot({"format": 1}, bot.short, bot.long_)


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ equivalence

@pytest.mark.parametrize("seed,weekend,world", [(3, 0, {}), (11, 9000, {}), (5, 0, {"vol": 15}), (7, 9000, {"leverage": 12})])
def test_restart_from_the_compact_snapshot_decides_as_restart_from_the_whole_old_one(seed, weekend, world):
    """Four worlds: two plain tapes, the candle filter ON (vol 15: the gate timers arm), and a margin-starved account (leverage 12: the margin gate denies adds and first orders).  The independent review
    of 07.10 found the first version's six restart points all in plain baskets; its own fuzz of 1 119 restart points (refusing, partial and stop-out-injecting brokers, depth, decay, pause, spread-storm,
    guard-block and margin-starved worlds) found 0 decision differences, and 3 of 209 restart points with a FRESH feed differing from a bot that never restarted - the lost bar-range carry, a gap the
    old restore has too (T-569 accept 8)."""
    tape = _tape(30000, seed=seed, jump_prob=0.002, weekend_every=weekend)
    for r in (7000, 15000, 23000):
        with tempfile.TemporaryDirectory() as td:
            reference = _restart(tape, r, _old_payload, _old_restore, **world)
            compact = _restart(tape, r, lambda b: _new_payload(b, td), D.restore_live_snapshot, **world)
        assert compact["calls"] == reference["calls"], (r, len(compact["calls"]), len(reference["calls"]))
        assert compact["short"] == reference["short"] and compact["long"] == reference["long"], r
        assert compact["broker_pos"] == reference["broker_pos"] and compact["acct"] == reference["acct"], r


def test_a_compact_file_read_by_the_restore_of_before_still_restores_the_book():
    """The rollback direction: after `git apply -R` a v2 file is read by the old code (a bare setattr of every key present): the keys it lacks keep their constructor values."""
    tape = _tape(8000, jump_prob=0.002)
    pre = Bot(tape)
    pre.step(0, 5000)
    with tempfile.TemporaryDirectory() as td:
        payload = _new_payload(pre, td)
    fresh = Bot(tape, inner=copy.deepcopy(pre.inner))
    snap = _old_restore(copy.deepcopy(payload), fresh.short, fresh.long_)
    assert [(o.ticket, o.lot, o.open_price) for o in fresh.short.orders] == [(o.ticket, o.lot, o.open_price) for o in pre.short.orders]
    fresh.acct.restore(snap)
    fresh.step(5000, 8000)                                                                       # and it goes on without an error


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ the guard

def test_the_size_guard_refuses_and_keeps_the_previous_file(monkeypatch):
    bot = Bot(_tape(4000))
    bot.step(0, 4000)
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "snapshot.pkl")
        D.save_live_snapshot(path, bot.short, bot.long_, bot.acct, meta={"saved_at": 1.0})
        before = open(path, "rb").read()
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        with pytest.raises(D.SnapshotTooLarge):
            D.save_live_snapshot(path, bot.short, bot.long_, bot.acct, meta={"saved_at": 2.0})
        assert open(path, "rb").read() == before and not os.path.exists(path + ".tmp")


def test_a_refused_snapshot_is_one_alarm_and_no_freeze(monkeypatch):
    bot = Bot(_tape(3000))
    bot.step(0, 3000)
    with tempfile.TemporaryDirectory() as td:
        d = object.__new__(D.LiveDriver)
        d.cfg = type("C", (), {"snapshot_path": os.path.join(td, "snapshot.pkl"), "snapshot_every_sec": 0.0})()
        d.short, d.long, d.acct, d.feed = bot.short, bot.long_, bot.acct, bot.feed
        d._last_snapshot, d._monotonic, d._clock = -1e9, (lambda: 1e9), (lambda: 5.0)
        d._last_tick_msc, d._snapshot_refused = 123, False
        alerts, freezes = [], []
        d._alert = lambda level, msg: alerts.append((level, msg))
        d._freeze = lambda *a, **k: freezes.append(a)
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        d._maybe_snapshot()
        d._last_snapshot = -1e9
        d._maybe_snapshot()
        assert len(alerts) == 1 and alerts[0][0] == "alarm" and "snapshot refused" in alerts[0][1], alerts
        assert not freezes
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 1_000_000)
        d._last_snapshot = -1e9
        d._maybe_snapshot()                                                                      # a state that fits again is written
        meta = D.load_live_snapshot(d.cfg.snapshot_path)["meta"]
        assert meta["saved_at"] == 5.0 and not freezes


def _snap_driver(bot, td):
    """A driver built without __init__ (as the other bundles do), wired to a bot's engines, a snapshot path in `td` and a clock the test moves (d.mono[0])."""
    d = object.__new__(D.LiveDriver)
    d.cfg = type("C", (), {"snapshot_path": os.path.join(td, "snapshot.pkl"), "snapshot_every_sec": 0.0, "heartbeat_every_sec": 0.0})()
    d.short, d.long, d.acct, d.feed = bot.short, bot.long_, bot.acct, bot.feed
    d.mono = [1e9]
    d._last_snapshot, d._monotonic, d._clock = -1e9, (lambda: d.mono[0]), (lambda: 5.0)
    d._last_tick_msc, d._snapshot_refused = 123, False
    d.alerts, d.freezes = [], []
    d._alert = lambda level, msg: d.alerts.append((level, msg))
    d._freeze = lambda *a, **k: d.freezes.append(a)
    return d


def test_the_refusal_alarm_repeats_every_ten_minutes_and_a_new_outage_alarms_again(monkeypatch):
    """Independent review 07.10, finding 3: the first version alarmed ONCE per process and never again, even after the state fitted and grew back."""
    bot = Bot(_tape(3000))
    bot.step(0, 3000)
    with tempfile.TemporaryDirectory() as td:
        d = _snap_driver(bot, td)
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        d._maybe_snapshot()                                                  # the first refusal: an alarm
        d.mono[0] += 300
        d._maybe_snapshot()                                                  # five minutes later: silent
        assert len(d.alerts) == 1 and d.alerts[0][0] == "alarm"
        d.mono[0] += 301
        d._maybe_snapshot()                                                  # ten minutes after the alarm: it is said again, with the age of the outage
        assert len(d.alerts) == 2 and d.alerts[1][0] == "alarm" and "STILL refused after 10 min" in d.alerts[1][1], d.alerts
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 1_000_000)
        d.mono[0] += 30
        d._maybe_snapshot()                                                  # the state fits again: written, and one info line says so
        assert d.alerts[-1][0] == "info" and re.search(r"snapshot written again after \d+ min", d.alerts[-1][1]) and d._snapshot_refused is False
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        n = len(d.alerts)
        d.mono[0] += 30
        d._maybe_snapshot()                                                  # a NEW outage alarms again
        assert len(d.alerts) == n + 1 and d.alerts[-1][0] == "alarm" and "snapshot refused" in d.alerts[-1][1] and "STILL" not in d.alerts[-1][1]
        assert not d.freezes


def test_the_heartbeat_carries_the_refusal_and_a_healthy_bot_does_not(monkeypatch):
    bot = Bot(_tape(3000))
    bot.step(0, 3000)
    with tempfile.TemporaryDirectory() as td:
        d = _snap_driver(bot, td)
        d._last_heartbeat, d._cursor = -1e9, 3000
        d._book_signature = lambda: (0, 0, 0, 0, 0, 0, 0.0)
        d.broker = types.SimpleNamespace(account=lambda: None, frozen_reasons={}, stats={})
        d._dump_history = lambda: None
        d._maybe_heartbeat()
        assert "SNAPSHOT_REFUSED" not in d.alerts[-1][1]
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        d._maybe_snapshot()
        d.mono[0] += 120
        d._last_heartbeat = -1e9
        d._maybe_heartbeat()
        assert d.alerts[-1][1].startswith("heartbeat") and "SNAPSHOT_REFUSED_FOR=2min" in d.alerts[-1][1], d.alerts[-1]


def test_a_refused_save_at_shutdown_is_an_alarm_not_silence(monkeypatch):
    bot = Bot(_tape(3000))
    bot.step(0, 3000)
    with tempfile.TemporaryDirectory() as td:
        d = _snap_driver(bot, td)
        d.state, d._book_ready, d._stop_requested = "running", True, True
        d.broker = types.SimpleNamespace(wal=types.SimpleNamespace(close=lambda: None))
        d.lock = types.SimpleNamespace(release=lambda: None)
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        assert d.run() == "stopped"
        assert any(lv == "alarm" and "NOT written at shutdown" in m for lv, m in d.alerts), d.alerts


def test_after_refusals_the_kept_file_is_whole_and_a_restart_from_it_restores_the_older_book(monkeypatch):
    """The bot trades on while every save is refused; a restart hours later restores the OLDER book from the kept file - whole and loadable, nothing half-written, no .tmp left. That reconcile then
    repairs the difference with the broker's real book is NOT tested here (UNVERIFIED, T-243): the alarm and the heartbeat exist so that nobody has to rely on it."""
    tape = _tape(14000, seed=3, jump_prob=0.003)
    bot = Bot(tape)
    bot.step(0, 6000)
    with tempfile.TemporaryDirectory() as td:
        d = _snap_driver(bot, td)
        d._maybe_snapshot()
        kept = open(d.cfg.snapshot_path, "rb").read()
        older = sorted((o.ticket, o.lot, o.open_price) for e in (bot.short, bot.long_) for o in e.orders)
        monkeypatch.setattr(D, "SNAPSHOT_MAX_BYTES", 500)
        bot.step(6000, 14000)
        newer = sorted((o.ticket, o.lot, o.open_price) for e in (bot.short, bot.long_) for o in e.orders)
        assert newer != older, "the scenario needs the book to move while the saves are refused"
        for _ in range(6):
            d.mono[0] += 30
            d._maybe_snapshot()
        assert open(d.cfg.snapshot_path, "rb").read() == kept and not os.path.exists(d.cfg.snapshot_path + ".tmp")
        payload = D.load_live_snapshot(d.cfg.snapshot_path)
        assert payload is not None and payload["format"] == D.SNAPSHOT_FORMAT
        fresh = Bot(tape, inner=copy.deepcopy(bot.inner))
        D.restore_live_snapshot(payload, fresh.short, fresh.long_)
        assert sorted((o.ticket, o.lot, o.open_price) for e in (fresh.short, fresh.long_) for o in e.orders) == older


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ margin and lot curves

def _constant_tape(n):
    return _tape(n)[0], np.full(n, 1.1000), np.full(n, 1.1002)


def test_a_margin_starved_bot_does_not_grow_the_margin_and_lot_buffers_and_without_the_override_it_does(monkeypatch):
    """The per-tick state of the audit's finding A2: a flat side whose first order the margin gate denies on every tick.  The live override records nothing; the parent's method (the premise)
    records one sample a tick - the 33.6 MB snapshot of the long probe and the 196 608 slots of the retired gold bot."""
    from python_bridge.engine.tick_core import TickGridEngine
    n = 1500

    def starved():
        bot = Bot(_constant_tape(n))
        bot.short._free_margin_fn = lambda e, t, price, lot: -1.0
        bot.step(0, n)
        return bot
    bot = starved()
    assert bot.short.gate_denials.get("fo_margin_gate", 0) >= n - 5                               # the state is real: the gate denied (almost) every tick
    assert bot.short.margin_curve._n == 0 and bot.short.lot_curve._n == 0
    monkeypatch.setattr(LiveTickGridEngine, "_record_margin", TickGridEngine._record_margin)
    bot2 = starved()
    assert bot2.short.margin_curve._n >= n - 5 and bot2.short.lot_curve._n >= n - 5


@pytest.mark.parametrize("seed,weekend", [(3, 0), (11, 9000)])
def test_recording_nothing_changes_no_decision(seed, weekend, monkeypatch):
    from python_bridge.engine.tick_core import TickGridEngine
    tape = _tape(25000, seed=seed, jump_prob=0.002, weekend_every=weekend)
    quiet = Bot(tape)
    quiet.step(0, len(tape[0]))
    monkeypatch.setattr(LiveTickGridEngine, "_record_margin", TickGridEngine._record_margin)
    loud = Bot(tape)
    loud.step(0, len(tape[0]))
    assert loud.short.margin_curve._n > 0 and quiet.short.margin_curve._n == 0                    # the parent's method did record on this tape, the override did not
    assert quiet.log() == loud.log()                                                              # and every order call, the final book and the account are the same


def test_nothing_in_the_live_layer_reads_the_margin_or_lot_curves():
    """The audit found no reader (the live layer, the GUI and the live ops scripts - the review of 07.10 read them all); this keeps it so: a new reader must come with a decision about the override.
    The backtest modules and the lab scripts DO read the curves (they run the plain engine); they are not scanned."""
    live = os.path.join(ROOT, "python_bridge", "live")
    scanned = [(live, lambda n: n != "engine_live.py"), (os.path.join(ROOT, "gui"), lambda n: True), (os.path.join(ROOT, "scripts"), lambda n: n.startswith("live_"))]
    offenders = []
    for folder, wanted in scanned:
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py") and wanted(name):
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                if "margin_curve" in text or "lot_curve" in text:
                    offenders.append(os.path.join(os.path.basename(folder), name))
    assert not offenders, offenders
    assert "def _record_margin" in open(os.path.join(live, "engine_live.py"), encoding="utf-8").read()


# ------------------------------------------------------------------------------------------------------------------------------------------------------------------ bounded lists, launchers

def test_the_alert_history_is_bounded_and_stays_a_list():
    a = Alerter(log_path=None, runner=None, echo=None, clock=iter(range(10 ** 6)).__next__)
    for i in range(Alerter.HISTORY_MAX * 3):
        a.alert("info", "heartbeat %d" % i)
    assert isinstance(a.history, list) and len(a.history) <= Alerter.HISTORY_MAX + Alerter.HISTORY_TRIM
    assert a.history[-1][2] == "heartbeat %d" % (Alerter.HISTORY_MAX * 3 - 1)                     # the newest is kept
    assert a.history[len(a.history) - 5:][0][2].startswith("heartbeat")                           # and the tail slices like a list (the tests slice it)


def test_the_launcher_bounds_the_port_journal_and_live_swap_has_the_spec_fallback():
    launcher = open(os.path.join(ROOT, "scripts", "live_bot_demo.py"), encoding="utf-8").read()
    assert re.search(r"JournalingPort\(\s*MT5Broker\([^)]*\),\s*journal=collections\.deque\(maxlen=\d+\),\s*sink=journal\)", launcher, re.S), "the port journal is not bounded in the launcher"
    assert "collect_float_curve=False" in launcher
    swap = open(os.path.join(ROOT, "scripts", "live_swap.py"), encoding="utf-8").read()
    assert "def spec_defaults" in swap and "spec = spec_defaults(old, spec)" in swap
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import live_swap as LS
    cfg = {"expected_spec": {"digits": 5, "point": 1e-05, "trade_contract_size": 100000.0}}
    assert LS.spec_defaults(cfg, {}) == {"point_size": 1e-05, "contract_size": 100000.0, "pip_size": 1e-04}
    assert LS.spec_defaults(cfg, {"pip_size": 0.5})["pip_size"] == 0.5                             # a constant the snapshot did carry stays


def test_live_swap_refuses_clearly_when_a_v2_snapshot_and_the_config_leave_the_symbol_constants_unresolved():
    """Review 07.10, finding 9: with a v2 snapshot and a config without expected_spec the tool died with KeyError 'pip_size'; without 'digits' the pip would silently have equalled the point."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import live_swap as LS
    with pytest.raises(SystemExit) as e:
        LS.spec_defaults({}, {})
    assert "ОТКАЗ" in str(e.value) and "point_size" in str(e.value) and "pip_size" in str(e.value)
    with pytest.raises(SystemExit) as e:
        LS.spec_defaults({"expected_spec": {"point": 1e-05, "trade_contract_size": 100000.0}}, {})          # no digits: the pip cannot be derived
    assert "pip_size" in str(e.value) and "point_size" not in str(e.value).split("(")[1].split(")")[0]
    full = LS.spec_defaults({"expected_spec": {"digits": 3, "point": 0.001, "trade_contract_size": 100000.0}}, {})
    assert abs(full["pip_size"] - 0.01) < 1e-12
