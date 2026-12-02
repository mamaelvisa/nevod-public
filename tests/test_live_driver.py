# -*- coding: utf-8 -*-
"""§9.6/§9.7-prep: the combat LiveDriver over StubMT5 - full liftoff,
policy application, and the crash/recovery drills (kill mid-session,
WAL crash-window resolution, cold adoption) - all without a terminal."""

import numpy as np
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers
from python_bridge.live.alerts import Alerter
from python_bridge.live.driver import LiveDriver, load_live_snapshot
from python_bridge.live.engine_live import LiveTickGridEngine
from python_bridge.live.mt5_broker import MT5Broker
from python_bridge.live.preflight import LiveConfig
from python_bridge.live.wal import WriteAheadLog, read_records, unresolved_intents
from mt5_stub import DEAL_ENTRY_IN, DEAL_REASON_TP, StubMT5, tick_array

PIP = 0.0001
CONTRACT = 100_000.0
T_EPOCH = 1735732800.0            # 2025-01-01 12:00 UTC, Wednesday
MS0 = int(T_EPOCH * 1000)


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=15, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30,
                gap_control="no_gap")
    base.update(overrides)
    return EngineSettings(**base)


def _declining_batch(start_ms, n=60, px0=1.1000, step_pips=0.5):
    rows = []
    for k in range(n):
        px = px0 - k * step_pips * PIP
        rows.append((start_ms + k * 1000, px, px + 2 * PIP))
    return tick_array(rows)


def _rig(tmp_path, stub=None, **cfg_kw):
    stub = stub or StubMT5()
    cfg_kw.setdefault("symbol", "EURUSD")
    cfg_kw.setdefault("magic", 7)
    cfg_kw.setdefault("login", 111)
    cfg_kw.setdefault("wal_path", str(tmp_path / "wal.jsonl"))
    cfg_kw.setdefault("snapshot_path", str(tmp_path / "snap.pkl"))
    cfg_kw.setdefault("lock_path", str(tmp_path / "bot.lock"))
    cfg_kw.setdefault("snapshot_every_sec", 0.0)
    cfg_kw.setdefault("poll_interval_sec", 0.0)
    cfg = LiveConfig(**cfg_kw)

    wal = WriteAheadLog(cfg.wal_path, clock=lambda: T_EPOCH)
    broker = MT5Broker(stub, wal, symbol=cfg.symbol, magic=cfg.magic,
                       sleep=lambda s: None, clock=lambda: T_EPOCH)
    gates = GateTimers()

    def mk(is_buy):
        return LiveTickGridEngine(
            broker, _settings(), pip_size=PIP, contract_size=CONTRACT,
            is_buy=is_buy, shared_gates=gates,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    driver = LiveDriver(stub, cfg, mk(False), mk(True), broker,
                        alerter=Alerter(echo=None),
                        sleep=lambda s: None, clock=lambda: T_EPOCH)
    return stub, driver


# ---------------------------------------------------------------- liftoff ---

def test_liftoff_opens_grid_and_snapshots(tmp_path):
    stub, driver = _rig(tmp_path)
    stub.tick_batches.append(_declining_batch(MS0 + 1000))
    state = None
    driver.startup()
    driver.loop_once()

    # the long side opened its first order (and likely added) through the
    # REAL send path: requests hit the stub, tickets flowed back
    assert driver.long.orders, "long side never opened"
    assert all(o.ticket in stub.book_positions for o in driver.long.orders)
    assert any(r["action"] == 1 for r in stub.sent)
    # WAL discipline held: every intent has its result
    recs = read_records(driver.cfg.wal_path)
    assert recs and unresolved_intents(recs) == []
    # crash snapshot exists and carries the orders
    payload = load_live_snapshot(driver.cfg.snapshot_path)
    assert payload and len(payload["long"]["orders"]) == len(driver.long.orders)


def test_server_tp_close_is_discovered_and_injected(tmp_path):
    stub, driver = _rig(tmp_path)
    stub.tick_batches.append(_declining_batch(MS0 + 1000))
    driver.startup()
    driver.loop_once()
    assert driver.long.orders
    victim = driver.long.orders[-1].ticket

    stub.close_position_server_side(victim, 1.1015, DEAL_REASON_TP)
    stub.tick_batches.append(_declining_batch(MS0 + 100_000, n=5, px0=1.0970))
    driver.loop_once()
    assert victim not in {o.ticket for o in driver.long.orders}
    assert driver.long.realized_total != 0.0


def test_autotrading_off_freezes_and_autoclears(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    stub.term_trade_allowed = False
    driver.loop_once()
    assert "autotrading" in driver.broker.frozen_reasons
    # F1: new exposure refused locally, no sends reach the stub
    n_sent = len(stub.sent)
    res = driver.broker.market_open(True, 0.01, 1.1002, None)
    assert res.__class__.__name__ == "Refusal" and len(stub.sent) == n_sent

    stub.term_trade_allowed = True
    driver.loop_once()
    assert not driver.broker.frozen_reasons


def test_account_switch_is_fatal(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    stub.login = 999
    assert driver.run(max_loops=1) == "fatal"


def test_wrong_login_at_startup_refuses(tmp_path):
    stub, driver = _rig(tmp_path, stub=StubMT5(login=999))
    assert driver.run(max_loops=1) == "fatal"
    assert not driver.long.orders and not stub.sent   # nothing was ever sent


# ------------------------------------------------------- §9.7 drills (stub) ---

def test_recovery_restores_snapshot_and_resolves_crash_window(tmp_path):
    # session 1: open a grid, snapshot, then "kill -9" (no cleanup path)
    stub, d1 = _rig(tmp_path)
    stub.tick_batches.append(_declining_batch(MS0 + 1000))
    d1.startup()
    d1.loop_once()
    orders_before = [(o.lvl, o.open_price, o.lot, o.ticket) for o in d1.long.orders]
    assert orders_before

    # crash window: an intent hit the WAL, the send EXECUTED at the broker,
    # the result line never made it (kill between §G steps 2 and 3)
    cid = "crash-1"
    w = WriteAheadLog(d1.cfg.wal_path, clock=lambda: T_EPOCH)
    w.intent(cid, "market_open", symbol="EURUSD", magic=7,
             is_buy=True, lot=0.01, price=1.0970)
    w.close()
    orphan = stub.add_position(is_buy=True, lot=0.01, price=1.0970,
                               comment=f"nv:{cid}")
    stub.add_deal(position_id=orphan, entry=DEAL_ENTRY_IN, is_buy=True,
                  lot=0.01, price=1.0970, comment=f"nv:{cid}")

    # session 2: fresh engines, same paths, same account state
    stub2 = stub
    _, d2 = _rig(tmp_path, stub=stub2)
    d2.startup()

    restored = [(o.lvl, o.open_price, o.lot, o.ticket) for o in d2.long.orders
                if o.ticket != orphan]
    assert restored == orders_before                 # snapshot restore held
    assert orphan in {o.ticket for o in d2.long.orders}   # in-flight adopted
    assert unresolved_intents(read_records(d2.cfg.wal_path)) == []
    assert not d2.broker.frozen                      # clean recovery, no freeze
    assert d2.state == "running"


def test_recovery_not_executed_intent_marks_dirty_then_clears(tmp_path):
    stub, d1 = _rig(tmp_path)
    stub.tick_batches.append(_declining_batch(MS0 + 1000))
    d1.startup()
    d1.loop_once()

    # crash window where the send NEVER executed: no orphan anywhere
    w = WriteAheadLog(d1.cfg.wal_path, clock=lambda: T_EPOCH)
    w.intent("crash-2", "market_open", symbol="EURUSD", magic=7,
             is_buy=True, lot=0.01, price=1.0970)
    w.close()

    _, d2 = _rig(tmp_path, stub=stub)
    d2.startup()
    assert d2.state == "running" and not d2.broker.frozen
    assert d2.dirty_levels == []      # confirmed clean by the A14 reconcile
    recs = read_records(d2.cfg.wal_path)
    assert unresolved_intents(recs) == []


def test_cold_adoption_without_snapshot(tmp_path):
    # a live book exists, but no engine snapshot (first run / lost disk)
    stub = StubMT5()
    p1 = stub.add_position(is_buy=True, price=1.1000, lot=0.01, t=T_EPOCH - 600)
    p2 = stub.add_position(is_buy=True, price=1.0990, lot=0.015, t=T_EPOCH - 300)
    _, driver = _rig(tmp_path, stub=stub)
    driver.startup()
    assert [(o.ticket, o.lvl) for o in driver.long.orders] == [(p1, 1), (p2, 2)]
    assert driver.state == "running" and not driver.broker.frozen


def test_ambiguous_crash_window_freezes(tmp_path):
    # two identical candidate deals, no cid comment anywhere -> §G refuses
    # to guess and freezes instead of risking double exposure
    stub, d1 = _rig(tmp_path)
    w = WriteAheadLog(d1.cfg.wal_path, clock=lambda: T_EPOCH)
    w.intent("crash-3", "market_open", symbol="EURUSD", magic=7,
             is_buy=True, lot=0.01, price=1.1002)
    w.close()
    for _ in range(2):
        t = stub.add_position(is_buy=True, lot=0.01, price=1.1002, comment="")
        stub.add_deal(position_id=t, entry=DEAL_ENTRY_IN, is_buy=True,
                      lot=0.01, price=1.1002, comment="")
    d1.startup()
    assert "wal_ambiguous" in d1.broker.frozen_reasons
