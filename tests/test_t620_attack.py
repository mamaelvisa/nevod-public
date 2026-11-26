"""Reviewer counter-tests for T-620. Each test pins ONE attack; the docstring says what a clean implementation would do."""
import sys

import pytest
from types import SimpleNamespace

from python_bridge.live import mt5_broker as mb
from python_bridge.live.broker_port import Fill, Reaction
from python_bridge.live.mt5_broker import LiveFatal
from python_bridge.live.wal import read_records, resolve_intent
from test_t620_hold_adopt import (_broker, _rc, _executed_then, _deals, _first_incident, _rig,
                                       _heard, _held_sell_pos, _sells, Clk)
from test_live_driver import T_EPOCH


# A1: an IPC blip between the reconciler's read and the adoption snapshot must not kill the bot
def test_A1_ipc_blip_during_runtime_adoption(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    orig = d._wal_proof_for_position

    def proof_then_link_drops(p):
        cid = orig(p)
        stub.positions_get = lambda symbol=None, ticket=None: None   # link drops right after the proof
        return cid
    d.reconciler.proof_lookup = proof_then_link_drops
    try:
        d.loop_once()
        d.loop_once()
        outcome = "survived"
    except LiveFatal as e:
        outcome = f"LiveFatal {e}"
    print("A1 outcome:", outcome)
    assert outcome == "survived", outcome


# A2: _tick() raising inside _start_hold leaves NO hold -> next tick resends
def test_A2_tick_raises_in_start_hold(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    calls = {"n": 0}
    real = stub.symbol_info_tick

    def flaky(sym):
        calls["n"] += 1
        # call 1 = build() tick; call 2 = _start_hold tick
        if calls["n"] == 2:
            raise OSError("ipc down")
        return real(sym)
    stub.symbol_info_tick = flaky
    try:
        b.market_open(False, 0.01, 1.1, None)
    except Exception as e:
        print("A2 raised", type(e).__name__)
    print("A2 held:", b.held("market_open", False), "deals:", len(_deals(stub)))
    assert b.held("market_open", False)


# A3: requote retries leak into the cap even though every level LANDED
def test_A3_requotes_eat_the_cap(tmp_path):
    stub, b, ck = _broker(tmp_path)
    landed = 0
    for lvl in range(7):
        stub.send_script = [_rc(10004), _rc(10004)]       # 2 requotes then the default executes
        r = b.market_open(False, 0.01, 1.1, None)
        if isinstance(r, Fill):
            landed += 1
        else:
            print("A3 level", lvl, "refused:", r.note[:60])
    print("A3 landed", landed, "of 7; open_sends len", len(b._open_sends))
    assert landed == 7


# A4: a place_stop that executed behind a 10031 -> reconciler FREEZE (same incident class)
def test_A4_pending_executed_after_10031_freezes(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    stub.send_script = [_executed_then(10031)(stub)]
    r = d.broker.place_stop(True, 1.12, 0.01, None, None, None)
    assert d.broker.held("place_stop", True)
    d.loop_once()
    print("A4 frozen:", dict(d.broker.frozen_reasons))
    assert not d.broker.frozen


# A5: substring cid match: cid 'tag-1' matches a comment 'nv:tag-12'
def test_A5_substring_cid_collision():
    intent = {"cid": "abc-1", "op": "market_open", "is_buy": False, "lot": 0.01, "price": 1.1, "ts": T_EPOCH,
              "symbol": "EURUSD", "magic": 7}
    deal = SimpleNamespace(magic=7, symbol="EURUSD", entry=0, type=1, comment="nv:abc-12", position_id=77,
                           price=1.1, volume=0.01, time=T_EPOCH, time_msc=T_EPOCH * 1000)
    r = resolve_intent(intent, history_orders=[], history_deals=[deal], live_positions=[], live_orders=[],
                       magic=7, symbol="EURUSD")
    print("A5 outcome:", r.outcome, r.ticket)
    assert r.outcome != "executed"


# A6: runtime proof must not adopt when the WAL intent for that cid is a CLOSE (op filter) / foreign symbol
def test_A6_close_intent_is_no_proof(tmp_path):
    stub, d, ck = _rig(tmp_path)
    d.startup()
    d.broker.wal.intent("CL1", "close_position", symbol="EURUSD", magic=7, is_buy=True, lot=0.01, ticket=5, price=1.1)
    stub.add_position(is_buy=True, lot=0.01, comment="nv:CL1", magic=7)
    d.loop_once()
    assert "reconcile" in d.broker.frozen_reasons


# A7: the hold of the first level + a later hold on the same side: only one hold per key; second failure while held impossible.
# But: hold resolved 'executed' must not be lost if adoption already happened; and a hold on market_open sell must not block buy / pendings
def test_A7_other_keys_not_blocked(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_rc(10031)]
    b.market_open(False, 0.01, 1.1, None)
    assert isinstance(b.market_open(True, 0.01, 1.1, None), Fill)
    r = b.place_stop(False, 1.09, 0.01, None, None, None)
    assert not r.__class__.__name__ == "Refusal" or not r.note.startswith(mb.HOLD_SUPPRESSED)


# A8: a clock jump of the wall clock does not matter (monotonic); but the intent ts for history uses _clock
def test_A8_hold_survives_wall_clock_jump(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    b.market_open(False, 0.01, 1.1, None)
    ck.t += 6
    b.service_holds()
    ck.t += 4
    out = b.service_holds()
    assert out and out[0]["outcome"] == "executed"


# A9: service_holds raising (positions_get raises) kills the loop
def test_A9_service_holds_exception_kills_loop(tmp_path):
    stub, d, ck = _first_incident(tmp_path)

    def boom(symbol=None, ticket=None):
        raise RuntimeError("ipc exploded")
    ck.t += 20
    d.loop_once()   # settle
    stub.orders_get = boom
    ck.t += 20
    try:
        d.loop_once()
        out = "survived"
    except Exception as e:
        out = f"{type(e).__name__}: {e}"
    print("A9:", out)


# A10: hold + executed + reconciler adopts first, hold later resolves executed with the SAME ticket: no double
def test_A10_no_double_booking_orders(tmp_path):
    stub, d, ck = _first_incident(tmp_path)
    for _ in range(8):
        ck.t += 10
        d.loop_once()
    n = [o.ticket for e in (d.short, d.long) for o in e.orders]
    assert len(n) == len(set(n)), n
    assert not d.broker._holds


# B1: stale-but-'connected' trade cache (positions/orders/history empty, ticks fresh) for ~12 s -> released -> duplicate
def test_B1_stale_book_releases_hold_duplicate(tmp_path):
    stub, b, ck = _broker(tmp_path)
    stub.send_script = [_executed_then(10031)(stub)]
    b.market_open(False, 0.01, 1.1, None)
    real = (stub.positions_get, stub.orders_get, stub.history_deals_get, stub.history_orders_get)
    stub.positions_get = lambda symbol=None, ticket=None: ()
    stub.orders_get = lambda symbol=None, ticket=None: ()
    stub.history_deals_get = lambda *a, **k: ()
    stub.history_orders_get = lambda *a, **k: ()
    out = []
    for _ in range(6):
        ck.t += 6
        out += b.service_holds()
    print("B1 outcomes:", [o["outcome"] for o in out], "held:", b.held("market_open", False))
    r = b.market_open(False, 0.01, 1.1, None)
    print("B1 resend ->", type(r).__name__, "positions at broker:", len(stub.book_positions))
    assert len(stub.book_positions) == 1


# B2: hold on the NOT-yet-adopted path: cap storm with 10018 does not delay CLOSES
def test_B2_cap_does_not_touch_closes(tmp_path):
    stub, b, ck = _broker(tmp_path)
    t = stub.add_position(is_buy=True, lot=0.01)
    stub.send_script = [_rc(10018)] * 20
    for _ in range(10):
        b.market_open(False, 0.01, 1.1, None)
    stub.send_script = []
    assert isinstance(b.close_position(t, 0.01, 1.1, None), Fill)
