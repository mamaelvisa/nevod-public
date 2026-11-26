"""T-620 independent review (docs/reports/T620_fix_review.txt): one test per fixed defect D1..D9."""

from __future__ import annotations

from python_bridge.live import mt5_broker as mb
from python_bridge.live.broker_port import Fill
from python_bridge.live.mt5_broker import MT5Broker
from python_bridge.live.wal import WriteAheadLog, read_records

from test_live_driver import T_EPOCH
from test_t620_hold_adopt import (_broker, _deals, _executed_then, _first_incident, _heard,
                                       _held_sell_pos, _plant, _rc, _rig, _sells, _wal_intent)


def test_d1_link_drop_during_runtime_adoption_does_not_kill_the_bot(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    orig = d._wal_proof_for_position

    def proof_then_link_drops(p):
        cid = orig(p)
        stub.positions_get = lambda symbol=None, ticket=None: None
        return cid
    d.reconciler.proof_lookup = proof_then_link_drops
    d.loop_once()
    d.loop_once()                                         # no LiveFatal; adopted from the objects already read
    assert 1001 in {o.ticket for e in (d.short, d.long) for o in e.orders}
    assert not d.reconciler.runtime_proven                # cleared only after success


def test_d1_failed_adoption_keeps_the_ticket_and_retries(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "K1")
    _plant(stub, d, is_buy=True, lot=0.01, comment="nv:K1")
    real = d._adopt_known_inflight

    def boom(**k):
        raise RuntimeError("x")
    d._adopt_known_inflight = boom
    d.loop_once()
    assert d.reconciler.runtime_proven and not d.broker.frozen
    d._adopt_known_inflight = real
    d.loop_once()
    assert not d.reconciler.runtime_proven and d.long.orders


def test_d2_stale_empty_book_does_not_release_early(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    b.market_open(False, 0.01, 1.1, None)
    stub.positions_get = lambda symbol=None, ticket=None: ()
    stub.orders_get = lambda symbol=None, ticket=None: ()
    stub.history_deals_get = lambda *a, **k: ()
    stub.history_orders_get = lambda *a, **k: ()
    out = []
    for _ in range(9):                                    # 54 s of "fresh" empty views
        ck.t += 6
        out += b.service_holds()
    assert out == [] and b.held("market_open", False)


def test_d2_tick_none_at_failure_needs_a_tick_after_the_outage(tmp_path):
    stub, b, ck = _broker(tmp_path)
    real = stub.symbol_info_tick
    seq = {"n": 0}

    def tick(sym):
        seq["n"] += 1
        return None if seq["n"] == 2 else real(sym)       # build() ok, _start_hold sees None
    stub.symbol_info_tick = tick
    stub.send_script = [_rc(10031)]
    b.market_open(False, 0.01, 1.1, None)
    h = b._holds[("market_open", False)]
    assert h.tick_floor_msc == 0
    ck.t += 6
    b.service_holds()                                     # the first tick seen only becomes the floor
    assert h.tick_floor_msc > 0 and h.fresh_since is None


def test_d2_late_landing_after_release_is_adopted_and_alarms(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    cid = next(iter(d.broker._holds.values())).cid
    pos = _held_sell_pos(stub)[0]
    del stub.book_positions[pos.ticket]                   # pretend it had NOT landed
    stub.hist_deals[:] = []
    d.reconciler.adoptable.pop(pos.ticket, None)
    for _ in range(60):
        ck.t += 8
        d.loop_once()
        if not d.broker._holds:
            break
    assert not d.broker._holds and d.broker.released_recently(cid)
    stub.book_positions[pos.ticket] = pos                 # and now it lands late
    d.loop_once()
    assert not d.broker.frozen, d.broker.frozen_reasons
    assert any("late landing after release" in m for _, lv, m in d.alerter.history)
    assert pos.ticket in {o.ticket for o in d.short.orders}


def test_d3_tick_read_raising_still_leaves_a_hold(tmp_path):
    stub, b, ck = _broker(tmp_path)
    real = stub.symbol_info_tick
    n = {"n": 0}

    def flaky(sym):
        n["n"] += 1
        if n["n"] == 2:
            raise OSError("ipc down")
        return real(sym)
    stub.symbol_info_tick = flaky
    stub.send_script = [_executed_then(10031)(stub)]
    b.market_open(False, 0.01, 1.1, None)
    assert b.held("market_open", False)


def test_d4_retried_then_landed_levels_do_not_eat_the_cap(tmp_path):
    stub, b, ck = _broker(tmp_path)
    for _ in range(7):
        stub.send_script = [_rc(10004), _rc(10004)]
        assert isinstance(b.market_open(False, 0.01, 1.1, None), Fill)
    assert len(b._open_sends) == 0


def test_d5_executed_place_stop_behind_10031_is_adopted_not_frozen(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    stub.send_script = [_executed_then(10031)(stub)]
    d.broker.place_stop(True, 1.12, 0.01, None, None, None)
    d.loop_once()
    assert not d.broker.frozen, d.broker.frozen_reasons
    assert len(d.long.pending_stops) == 1 and _heard(d, "adopted in-flight pending")


def test_d5_pending_duplicate_of_an_engine_rung_still_freezes(tmp_path):
    from python_bridge.engine.orders import PendingStop
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "P9", op="place_stop", is_buy=True, price=1.2)
    d.long.pending_stops.append(PendingStop(lvl=1, price=1.2, lot=0.01, tp=None, sl=None,
                                            beyond_tp_line=False, ticket=555))
    stub.add_pending(ticket=555, is_buy_stop=True, lot=0.01, price=1.2)
    stub.add_pending(is_buy_stop=True, lot=0.01, price=1.2, comment="nv:P9")
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


def test_d5_pending_with_a_different_price_than_the_intent_freezes(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "P8", op="place_stop", is_buy=True, price=1.2)
    stub.add_pending(is_buy_stop=True, lot=0.01, price=1.3, comment="nv:P8")
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


def test_d6_cid_prefix_collision_is_not_a_proof(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    _wal_intent(d, "abc-1")
    _plant(stub, d, is_buy=True, lot=0.01, comment="nv:abc-12")
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


def test_d7_exception_in_hold_servicing_does_not_escape(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    ck.t += 20
    d.loop_once()

    def boom(symbol=None, ticket=None):
        raise RuntimeError("ipc exploded")
    stub.orders_get = boom
    ck.t += 20
    d._service_holds()                                    # did not raise (reconciler.poll has its own, older exposure)
    assert d.broker._holds


def test_d9_open_hold_survives_a_restart(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    cid = next(iter(d.broker._holds.values())).cid
    wal2 = WriteAheadLog(str(tmp_path / "wal.jsonl"), clock=lambda: T_EPOCH)
    b2 = MT5Broker(stub, wal2, symbol="EURUSD", magic=7, sleep=lambda s: None, clock=lambda: T_EPOCH,
                   monotonic=ck)
    assert b2.restore_holds(read_records(str(tmp_path / "wal.jsonl"))) == 1
    assert b2.held("market_open", False) and next(iter(b2._holds.values())).cid == cid
    n = len(_sells(stub))
    assert b2.market_open(False, 0.01, 1.1, None).note.startswith(mb.HOLD_SUPPRESSED)
    assert len(_sells(stub)) == n
