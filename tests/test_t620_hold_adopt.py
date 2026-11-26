"""T-620 / T-571 (31.10.2026): a 10031 on an opening send is an UNKNOWN outcome.

The defect: retcode 10031 (and bridge -10000) on market_open / place_stop was journaled 'refused' and
the engine re-sent the same level on every tick, while the order may have EXECUTED at the broker; the
reconciler then saw a position of our magic with no WAL trace and FROZE the bot.

Pinned here (StubMT5 + the real MT5Broker / LiveDriver / LiveReconciler / WAL):
* broker: the level goes on HOLD (no resend), a service check resolves it only on a fresh link,
  executed -> resolved_executed, confirmed not executed -> released, stale/None view -> stays held;
  closes are never delayed; the failed-open-send cap.
* driver: a position proven by its comment cid is adopted at runtime without a freeze; a foreign cid,
  a comment without the prefix, a wrong side or volume still FREEZE (S1 second-instance protection);
  adoption is idempotent.
"""

from __future__ import annotations

from types import SimpleNamespace

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.tick_core import GateTimers
from python_bridge.live import mt5_broker as mb
from python_bridge.live.alerts import Alerter
from python_bridge.live.broker_port import Fill, Reaction
from python_bridge.live.driver import LiveDriver
from python_bridge.live.engine_live import LiveTickGridEngine
from python_bridge.live.mt5_broker import MT5Broker
from python_bridge.live.preflight import LiveConfig
from python_bridge.live.wal import WriteAheadLog, read_records

from mt5_stub import StubMT5
from test_live_driver import CONTRACT, MS0, PIP, T_EPOCH, _declining_batch, _settings


class Clk:
    """One mutable clock for the stub (tick time) and the broker's monotonic."""

    def __init__(self, t=T_EPOCH):
        self.t = t

    def __call__(self):
        return self.t


def _rc(code):
    return SimpleNamespace(retcode=code, order=0, deal=0, price=0.0, volume=0.0, comment="")


def _executed_then(code):
    """send_script item: the order EXECUTES at the stub broker, the reply says `code` (the 10031 incident)."""
    def item(stub):
        def run(req):
            stub._default_execute(req)
            return _rc(code)
        return run
    return item


def _broker(tmp_path, stub=None, ck=None):
    ck = ck or Clk()
    stub = stub or StubMT5(clock=ck)
    wal = WriteAheadLog(str(tmp_path / "wal.jsonl"), clock=lambda: T_EPOCH)
    b = MT5Broker(stub, wal, symbol="EURUSD", magic=7, sleep=lambda s: None,
                  clock=lambda: T_EPOCH, monotonic=ck)
    return stub, b, ck


def _wal_status(tmp_path, cid):
    return [r.get("status") for r in read_records(str(tmp_path / "wal.jsonl"))
            if r.get("t") == "result" and r.get("cid") == cid]


def _deals(stub):
    return [s for s in stub.sent if s["action"] == 1]


# ------------------------------------------------------------------ broker ---

def test_10031_executed_holds_the_level_and_never_resends(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    r = b.market_open(False, 0.01, 1.1, None)
    assert not isinstance(r, Fill) and r.reaction is Reaction.WAIT and r.retcode == 10031
    assert b.held("market_open", False) and b.unknown_outcomes == 1
    for _ in range(100):                                  # the 100-sells-in-a-second burst
        r = b.market_open(False, 0.01, 1.1, None)
        assert r.note.startswith(mb.HOLD_SUPPRESSED)
    assert len(_deals(stub)) == 1                         # ONE real order_send, not 101
    assert not b.held("market_open", True)                # the other side is not held
    cid = [x for x in read_records(str(tmp_path / "wal.jsonl")) if x["t"] == "intent"][0]["cid"]
    assert _wal_status(tmp_path, cid) == ["refused"]


def test_hold_resolved_executed_on_a_fresh_link(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    b.market_open(False, 0.01, 1.1, None)
    assert b.service_holds() == []                        # not due yet (backoff 5 s)
    ck.t += mb.HOLD_BACKOFF_START_SEC + 1
    assert b.service_holds() == []                        # due, link fresh seen first time -> settle
    ck.t += mb.HOLD_SETTLE_SEC + 1
    out = b.service_holds()
    assert len(out) == 1 and out[0]["outcome"] == "executed" and out[0]["ticket"] in stub.book_positions
    assert not b.held("market_open", False)
    assert _wal_status(tmp_path, out[0]["cid"]) == ["refused", "resolved_executed"]


def test_hold_released_only_after_confirmed_not_executed(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_rc(10031)]                       # really not executed
    b.market_open(True, 0.01, 1.1, None)
    out = []
    t0 = ck.t
    while not out and ck.t - t0 < 300:
        ck.t += 4
        out = b.service_holds()
        if not out:
            assert b.held("market_open", True)
    # D2: never before the minimum total hold, and only after the spaced confirmations
    assert out and out[0]["outcome"] == "not_executed" and not b.held("market_open", True)
    assert ck.t - t0 >= mb.HOLD_MIN_TOTAL_SEC
    assert b.released_recently(out[0]["cid"])
    assert isinstance(b.market_open(True, 0.01, 1.1, None), Fill)     # the engine may re-send now
    assert len(_deals(stub)) == 2


def test_stale_or_unreadable_view_keeps_the_hold_no_resend_no_freeze(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    b.market_open(False, 0.01, 1.1, None)
    # (a) terminal not connected
    stub.connected = False
    ck.t += 6
    assert b.service_holds() == [] and b.held("market_open", False)
    stub.connected = True
    # (b) connected, but the tick is not newer than the one at the failure (frozen clock)
    frozen = stub.clock
    stub.clock = lambda: T_EPOCH
    ck.t = T_EPOCH                                        # same instant for tick and monotonic
    b._holds[("market_open", False)].next_check = 0.0
    assert b.service_holds() == [] and b.held("market_open", False)
    stub.clock = frozen
    # (c) fresh link but the book is unreadable (None): ambiguous -> stays held, backoff doubles
    ck.t += 100
    stub.positions_get = lambda symbol=None, ticket=None: None
    h = b._holds[("market_open", False)]
    h.next_check = 0.0
    for _ in range(3):
        b.service_holds()
        ck.t += 100
        h.next_check = 0.0
    assert b.held("market_open", False) and not b.frozen
    assert h.backoff > mb.HOLD_BACKOFF_START_SEC
    assert len(_deals(stub)) == 1


def test_backoff_doubles_to_the_ceiling_and_one_long_alert(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_rc(10031)]
    b.market_open(False, 0.01, 1.1, None)
    b.drain_events()
    stub.connected = False
    steps = []
    for _ in range(12):
        ck.t += 61
        b.service_holds()
        steps.append(b._holds[("market_open", False)].backoff)
    assert steps[0] == 2 * mb.HOLD_BACKOFF_START_SEC and max(steps) == mb.HOLD_BACKOFF_MAX_SEC
    alarms = [m for lv, m in b.drain_events() if lv == "alarm"]
    assert len(alarms) == 1                               # once, after HOLD_ALERT_AFTER_SEC


def test_closes_are_never_delayed_by_a_hold(tmp_path):
    stub, b, ck = _broker(tmp_path)
    t = stub.add_position(is_buy=True, lot=0.01)
    stub.send_script = [_rc(10031)]
    b.market_open(False, 0.01, 1.1, None)
    assert b.held("market_open", False)
    r = b.close_position(t, 0.01, 1.1, None)
    assert isinstance(r, Fill) and t not in stub.book_positions


def test_bridge_minus_10000_is_the_same_class(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [None]
    stub.last_error_code = (-10000, "internal fail")
    r = b.market_open(False, 0.01, 1.1, None)
    assert r.reaction is Reaction.WAIT and b.held("market_open", False)
    assert b.market_open(False, 0.01, 1.1, None).note.startswith(mb.HOLD_SUPPRESSED)
    assert len(_deals(stub)) == 1


def test_cap_counts_failed_opening_sends_not_landed_fills(tmp_path):
    stub, b, ck = _broker(tmp_path)
    for _ in range(12):                                   # landed fills never eat the cap
        assert isinstance(b.market_open(False, 0.01, 1.1, None), Fill)
    stub.send_script = [_rc(10018)] * 50                  # MARKET_CLOSED, a WAIT code: fails every time
    notes = [b.market_open(False, 0.01, 1.1, None).note for _ in range(30)]
    assert len(_deals(stub)) == 12 + mb.OPEN_SEND_CAP
    assert sum(n.startswith(mb.RATE_CAP_SUPPRESSED) for n in notes) == 30 - mb.OPEN_SEND_CAP
    ck.t += mb.OPEN_SEND_WINDOW_SEC + 1                   # the window slides
    stub.send_script = []
    assert isinstance(b.market_open(False, 0.01, 1.1, None), Fill)


# ------------------------------------------------------------------ driver ---

def _rig(tmp_path):
    ck = Clk()
    stub = StubMT5(clock=ck)
    cfg = LiveConfig(symbol="EURUSD", magic=7, login=111,
                     wal_path=str(tmp_path / "wal.jsonl"), snapshot_path=str(tmp_path / "snap.pkl"),
                     lock_path=str(tmp_path / "bot.lock"), snapshot_every_sec=0.0, poll_interval_sec=0.0)
    broker = MT5Broker(stub, WriteAheadLog(cfg.wal_path, clock=lambda: T_EPOCH), symbol=cfg.symbol,
                       magic=cfg.magic, sleep=lambda s: None, clock=lambda: T_EPOCH, monotonic=ck)
    gates = GateTimers()
    mk = lambda is_buy: LiveTickGridEngine(
        broker, _settings(), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy, shared_gates=gates,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    d = LiveDriver(stub, cfg, mk(False), mk(True), broker, alerter=Alerter(echo=None),
                   sleep=lambda s: None, clock=lambda: T_EPOCH)
    return stub, d, ck


def _heard(d, needle):
    return [m for _, lv, m in d.alerter.history if needle in m]


def _first_incident(tmp_path):
    """A batch of 60 ticks; the very first opening send executes but answers 10031."""
    stub, d, ck = _rig(tmp_path)
    d.startup()
    stub.send_script = [_executed_then(10031)(stub)]
    stub.tick_batches.append(_declining_batch(MS0 + 1000, n=100, step_pips=0.0))
    d.loop_once()
    return stub, d, ck


def _sells(stub):
    return [s for s in _deals(stub) if s["type"] == 1]


def _held_sell_pos(stub):
    return [p for p in stub.book_positions.values() if p.magic == 7 and p.type == 1]


def test_burst_of_100_ticks_sends_once_then_adopts_by_proof_without_freeze(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    assert len(_sells(stub)) == 1                         # was: one send per tick of the batch
    assert d.broker.held("market_open", False)
    for _ in range(3):
        d.loop_once()                                     # the rest of the batch + reconcile passes
    assert not d.broker.frozen, d.broker.frozen_reasons
    assert len(_sells(stub)) == 1                         # the held side never re-sent
    pos = _held_sell_pos(stub)
    assert len(pos) == 1
    assert pos[0].ticket in {o.ticket for o in d.short.orders}      # adopted at runtime, short engine
    assert _heard(d, "runtime, proven by comment")
    # the hold resolves later as executed and must NOT book the ticket twice
    for _ in range(3):
        ck.t += 20
        d.loop_once()
    assert not d.broker.frozen
    assert sum(1 for e in (d.short, d.long) for o in e.orders if o.ticket == pos[0].ticket) == 1
    assert not d.broker._holds


def test_adoption_is_idempotent(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    for _ in range(3):
        d.loop_once()
    n = sum(len(e.orders) for e in (d.short, d.long))
    pos = _held_sell_pos(stub)[0]
    d.reconciler.adoptable[pos.ticket] = "x"
    d._adopt_known_inflight(how="again")
    d._adopt_known_inflight(how="again")
    assert sum(len(e.orders) for e in (d.short, d.long)) == n


def _plant(stub, d, **kw):
    kw.setdefault("magic", 7)
    return stub.add_position(**kw)


def _wal_intent(d, cid, **kw):
    fields = dict(symbol="EURUSD", magic=7, is_buy=True, lot=0.01, price=1.1)
    fields.update(kw)
    d.broker.wal.intent(cid, kw.pop("op", "market_open"), **{k: v for k, v in fields.items() if k != "op"})


def test_proven_by_wal_comment_is_adopted_at_runtime(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "C1")
    d.broker.wal.result("C1", "refused", retcode=10031, note="x")
    t = _plant(stub, d, is_buy=True, lot=0.01, comment="nv:C1")
    d.loop_once()
    assert not d.broker.frozen
    assert t in {o.ticket for o in d.long.orders}


def test_foreign_cid_still_freezes(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _plant(stub, d, is_buy=True, lot=0.01, comment="nv:NOT_IN_WAL")
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


def test_comment_without_prefix_still_freezes(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "C2")
    _plant(stub, d, is_buy=True, lot=0.01, comment="C2")
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


def test_wrong_side_or_volume_or_symbol_still_freezes(tmp_path):
    for kw_intent, kw_pos in (({"is_buy": False}, {}), ({"lot": 0.05}, {}), ({"symbol": "GBPUSD"}, {}),
                              ({"magic": 99}, {})):
        sub = tmp_path / ("c" + str(abs(hash(str(kw_intent)))))
        sub.mkdir()
        stub, d, ck = _rig(sub)
        d.startup()
        _wal_intent(d, "C3", **kw_intent)
        _plant(stub, d, is_buy=True, lot=0.01, comment="nv:C3", **kw_pos)
        d.loop_once()
        assert "reconcile" in d.broker.frozen_reasons, kw_intent


def test_unexpected_pending_with_our_comment_still_freezes(tmp_path):
    # pendings are NOT adopted by the comment path (a rung placed after the snapshot may duplicate one the engine re-places)
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "C4", op="place_stop")
    stub.add_pending(is_buy_stop=True, lot=0.01, price=1.2, comment="nv:C4")
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


def test_startup_proof_path_is_unchanged(tmp_path):
    # a crash between a fill and the next snapshot: the WAL proves the position, startup adopts it (row 20 / P9)
    stub, d, ck = _rig(tmp_path)
    _wal_intent(d, "S1")
    t = _plant(stub, d, is_buy=False, lot=0.01, comment="nv:S1")
    d.startup()
    assert not d.broker.frozen
    assert t in {o.ticket for o in d.short.orders}
    assert _heard(d, "proven by comment") == []                 # the runtime tag is NOT used at startup
    # (no snapshot -> cold adoption takes it; the WAL-proof path of _register_wal_proven is pinned by
    # tests/test_live_reconciler.py::adoptable and is untouched: only a `how` suffix was added to its alert)
    assert _heard(d, f"cold adoption")
