# -*- coding: utf-8 -*-
"""T-557: the live bot stops collecting the per-tick floating curve AND does not get it back from an old snapshot.

Copy this file to tests/test_t557_curve_off_restore.py when the patch (live_snapshot_curve_off.patch) is applied (it is named so that a full-suite run does not collect it BEFORE then).  BEFORE the patch the restore tests fail (an old snapshot brings the flag
and the curve back), AFTER it they pass; the decision test passes both ways (it is the safety net: a restart does not change what the bot decides); the launcher
test checks that both launchers pass the flag.

Real classes (LiveTickGridEngine, LiveAccount, LiveFeed, the driver's own save and restore), a synthetic tape, SimBroker (a perfect broker).
"""
import copy
import os
import re
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tests" else os.path.dirname(os.path.dirname(os.path.dirname(HERE)))      # tests/ or docs/patches/T557/
sys.path.insert(0, ROOT)

from python_bridge.engine.fills import ExecutionDelayModel                                   # noqa: E402
from python_bridge.engine.orders import cycle_to_dict                                        # noqa: E402
from python_bridge.engine.settings import EngineSettings                                     # noqa: E402
from python_bridge.engine.tick_core import AccountGuards, GateTimers, _PRELUDE_SKIP, _PRELUDE_STOP   # noqa: E402
from python_bridge.live import driver as D                                                   # noqa: E402
from python_bridge.live.account import LiveAccount                                           # noqa: E402
from python_bridge.live.broker_port import SimBroker                                         # noqa: E402
from python_bridge.live.engine_live import LiveTickGridEngine                                # noqa: E402
from python_bridge.live.feed import LiveFeed                                                 # noqa: E402
from python_bridge.live.sim_harness import apply_sim_events_two                              # noqa: E402

PIP = 1e-4
N = 40000


def _tape(n, seed=3):
    rng = np.random.default_rng(seed)
    times = np.datetime64("2025-01-01T12:00:00", "ns") + (np.arange(n) * 2_000_000_000).astype("timedelta64[ns]")
    px, p = np.empty(n), 1.1000
    for k in range(n):
        p += rng.normal(0, 0.6) * PIP - 0.002 * (p - 1.1000)
        if rng.random() < 0.0004:
            p += rng.choice([-1.0, 1.0]) * rng.uniform(35, 90) * PIP
        px[k] = p
    bids = np.round(px, 5)
    return times, bids, np.round(bids + 2 * PIP, 5)


def _settings():
    return EngineSettings(lots=0.05, grid_step=10, take_proffit=15, take_proffit_level1=0, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0, mult_stop=0,
                          max_lot=0.0, max_open_orders=15, vol_candle_max_size=0, max_spread=30, max_spread_stop_trading_timing=30, gap_control="op_stop")


def _guards():
    return AccountGuards(close_all_by_drawdown_percent=2.0, stop_trade_by_drawdown_percent=1.0, stop_trade_by_drawdown_percent_off=0.5)


def _engines(collect, broker=None):
    broker, gates = broker or SimBroker(), GateTimers()

    def mk(is_buy):
        return LiveTickGridEngine(broker, _settings(), pip_size=PIP, contract_size=100000.0, is_buy=is_buy, point_size=PIP / 10, account_leverage=500, shared_gates=gates,
                                  margin_hedged=None, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), collect_float_curve=collect)
    return mk(False), mk(True), broker


def _attach(short, long_, times, bids, asks, snap_account=None):
    feed = LiveFeed([short, long_])
    feed.append(times, bids, asks)
    acct = LiveAccount(short, long_, _guards(), 10000.0, None, False)
    if snap_account:
        acct.restore(snap_account)
    return acct


def _step(short, long_, broker, acct, times, bids, asks, lo, hi):
    for i in range(lo, hi):
        ev = broker.on_tick(bids[i], asks[i])
        if ev:
            apply_sim_events_two(short, long_, ev, times[i])
        out = acct.tick_prelude(i)
        if out == _PRELUDE_SKIP:
            continue
        if out == _PRELUDE_STOP:
            raise SystemExit("stop")
        short._step_tick(i)
        long_._step_tick(i)


def _decisions(short, long_, broker, acct):
    def side(e):
        return {"cycles": [cycle_to_dict(c) for c in e.cycles], "realized": e.realized_total, "orders": [(o.lvl, o.open_price, o.lot, o.ticket) for o in e.orders],
                "pend": [(p.lvl, p.price, p.lot, p.ticket) for p in e.pending_stops], "denials": dict(e.gate_denials)}
    return {"short": side(short), "long": side(long_), "broker_pos": sorted(broker.positions), "broker_pend": sorted(broker.pendings), "acct": acct.snapshot()}


# The snapshot of the OLD format, written exactly as the driver wrote it before T-557 AND before T-569 (the whole vars() of each engine minus the session objects and the feed's arrays). A LOCAL REPLICA
# of the old writer, not D.save_live_snapshot: after T-569 the driver's writer is the compact whitelist, and the two tests that measure the OLD file (the curve makes it big) would go red in a window
# that applies both patches, rolling the whole window back (independent review 07.10, finding 1; docs/reports/T569_T571_independent_review_0710.txt).
_OLD_EXCLUDE = {"port", "port_failures", "_free_margin_fn", "_account_funds_fn", "_swap_rate_at", "_gates", "_precomputed_derived"}


def _save_old_format(path, short, long_, acct, meta):
    import pickle
    from python_bridge.engine.checkpoint import checkpoint_state

    def state(e):
        return {k: v for k, v in checkpoint_state(e).items() if k not in _OLD_EXCLUDE and not k.startswith("_rt_")}
    g = short._gates
    payload = {"format": 1, "short": state(short), "long": state(long_), "gates": {k: getattr(g, k) for k in g.__slots__},
               "account": None if acct is None else acct.snapshot(), "meta": dict(meta or {})}
    with open(path, "wb") as f:
        pickle.dump(payload, f)
        f.flush()
        os.fsync(f.fileno())


def _first_half(td, n_first):
    """A bot on the OLD launcher: the flag True, the curve full; its snapshot and its broker (the server-side book that survives a restart)."""
    times, bids, asks = _tape(N)
    s, l, b = _engines(True)
    acct = _attach(s, l, times, bids, asks)
    _step(s, l, b, acct, times, bids, asks, 0, n_first)
    path = os.path.join(td, "old_snapshot.pkl")
    _save_old_format(path, s, l, acct, meta={"saved_at": 0.0})
    return path, b, (times, bids, asks), (s, l)


def test_old_snapshot_carries_the_curve():
    """The premise: an old snapshot is big because of the curve (2 sides x 16 bytes x the capacity of the curve buffer)."""
    with tempfile.TemporaryDirectory() as td:
        path, _, _, (s, l) = _first_half(td, N)
        cap = len(s.floating_pnl_curve._times)
        assert os.path.getsize(path) > 2 * 16 * cap, (os.path.getsize(path), cap)


def test_restore_does_not_bring_the_curve_back():
    """An engine built with the flag False and restored from an OLD snapshot keeps the flag False and an empty curve (THE TRAP of T-557)."""
    with tempfile.TemporaryDirectory() as td:
        path, _, _, _ = _first_half(td, N // 2)
        s2, l2, _ = _engines(False)
        assert D.restore_live_snapshot(D.load_live_snapshot(path), s2, l2) is not None
        for e in (s2, l2):
            assert e._collect_float_curve is False, "the old snapshot switched the flag back on"
            assert len(e.floating_pnl_curve) == 0, "the old snapshot brought the curve back: %d points" % len(e.floating_pnl_curve)
            assert len(e.floating_pnl_curve._times) <= 2048, "the curve buffer kept the old capacity"


def test_first_save_after_restore_is_small():
    """The first save after a restart from an old snapshot shrinks the file (about 0.1 MB a bot instead of the doubling curve)."""
    with tempfile.TemporaryDirectory() as td:
        k = N - 100                                                    # the restart happens 100 ticks before the end: the rest of the tape is what the feed holds
        path, _, (times, bids, asks), _ = _first_half(td, k)
        old_size = os.path.getsize(path)
        s2, l2, _ = _engines(False)
        snap_acct = D.restore_live_snapshot(D.load_live_snapshot(path), s2, l2)
        acct2 = _attach(s2, l2, times[k:], bids[k:], asks[k:], snap_account=snap_acct)
        new = os.path.join(td, "new_snapshot.pkl")
        D.save_live_snapshot(new, s2, l2, acct2, meta={"saved_at": 1.0})
        assert os.path.getsize(new) < old_size / 4, (old_size, os.path.getsize(new))
        assert os.path.getsize(new) < 400_000, os.path.getsize(new)


def test_decisions_after_the_restart_do_not_change():
    """The second half of the tape decides the same from a restored snapshot whether the engine carries the curve (flag True, today's launcher) or not (flag False)."""
    half = N // 2
    with tempfile.TemporaryDirectory() as td:
        path, b, (times, bids, asks), _ = _first_half(td, half)
        out = {}
        for collect in (True, False):
            broker2 = copy.deepcopy(b)
            s2, l2, _ = _engines(collect, broker2)
            payload = D.load_live_snapshot(path)
            snap_acct = D.restore_live_snapshot(payload, s2, l2)
            acct2 = _attach(s2, l2, times[half:], bids[half:], asks[half:], snap_account=snap_acct)
            _step(s2, l2, broker2, acct2, times[half:], bids[half:], asks[half:], 0, N - half)
            out[collect] = _decisions(s2, l2, broker2, acct2)
        assert out[True] == out[False]
        assert len(out[True]["long"]["cycles"]) + len(out[True]["short"]["cycles"]) >= 3, "the second half must trade for this to mean anything"


def test_both_launchers_pass_the_flag():
    """scripts/live_bot_demo.py and scripts/live_swap.py build the live engine with collect_float_curve=False (read from the syntax tree, not from the text)."""
    import ast
    for rel in ("scripts/live_bot_demo.py", "scripts/live_swap.py"):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "LiveTickGridEngine"]
        assert calls, rel
        for c in calls:
            flags = [k for k in c.keywords if k.arg == "collect_float_curve"]
            assert len(flags) == 1 and isinstance(flags[0].value, ast.Constant) and flags[0].value.value is False, (rel, c.lineno)
