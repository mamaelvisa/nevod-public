# -*- coding: utf-8 -*-
"""T-569 accept 3: RESTART EQUIVALENCE - does a bot restarted from a snapshot decide as the one restarted from the FULL snapshot of today?

WHY. The compact state of T-569 (state v2) restores only a whitelist of fields. A whitelist is a hypothesis until it is shown, on the real classes, that a bot restored from it sends the same orders as a bot
restored from the whole file; the static audit (docs/reports/T569_engine_state_audit.txt) found NO test that compares a restarted bot with anything. This instrument is that test: the real live engines
(LiveTickGridEngine), the real LiveAccount and LiveFeed, the driver's own save and restore, a perfect SimBroker wrapped by the JournalingPort (every order call the engine makes is recorded: that sequence IS the decision log).

    python -X utf8 scripts/restart_equivalence.py                 # the audit whitelist against the full restore on the default tapes and restart points
    python -X utf8 scripts/restart_equivalence.py --eliminate     # drop each whitelisted field in turn: which one is NOT demonstrably needed on these tapes
    python -X utf8 scripts/restart_equivalence.py --self-test

THE METHOD. A tape is stepped from 0 to the restart point r with a perfect broker; the snapshot of that moment is saved with the driver's own function; then, from the SAME broker state (the server-side book
survives a restart), fresh engines are built exactly as the launcher builds them and restored by (A) the driver's full restore - the REFERENCE - and (B) the candidate restore, and both continue to the end of the tape.
Equal = the same sequence of order calls with the same arguments and results, the same final book, the same account snapshot. A third run, never interrupted, is reported for information: the distance of
today's restart from no restart at all (what the audit says is missing from the snapshot: the previous tick time of the daily-close crossing, the bar-range carry of the candle filter).

WHAT IT DOES NOT PROVE. A synthetic tape does not reach every state (a gate timer, a stop-out, a margin-starved account); a field the static audit calls a decision or a restart need stays in the whitelist
whatever this says. EQUAL on a field's removal means 'not shown to matter here', never 'does not matter'."""
from __future__ import annotations

import argparse
import copy
import json
import os
import pickle
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PIP, POINT, CONTRACT = 1e-4, 1e-5, 100000.0

# The whitelist of the static audit (docs/reports/T569_engine_state_audit.txt, 'Restart whitelist'), per side, plus the shared parts. The take cache and realized_total are the audit's OPTIONAL fields.
AUDIT_SIDE = ("orders", "pending_stops", "_cycle_base_lot", "_cycle_open_time", "_fuse_realized", "_fuse_closed_count", "_fuse_realized_deal", "_fuse_alive",
              "_ct_last_reset_time", "_ct_last_reset_ns", "_ct_override_active", "_ct_first_tick_pending",
              "_last_close_time", "_last_order_stop_count", "_tp_invalid_stage", "_suppress_reopen_once", "_pending_ladder_retry", "_delete_retry",
              "_depth_close_due", "_depth_gate_price", "_depth_gate_time", "_is_block_work")
AUDIT_OPTIONAL = ("_basket_ver", "_costs_ver", "_tp_ver", "_tp_val", "_stp_ver", "_stp_val", "realized_total")


# ------------------------------------------------------------------ tapes
def make_tape(n: int, seed: int, weekend_every: int = 0, jump_prob: float = 0.0015, sigma_pips: float = 0.35, base: float = 1.5, spread_pips: float = 1.5):
    rng = np.random.default_rng(seed)
    gap_ns = np.full(n, 1_000_000_000, dtype=np.int64)
    weekend = np.zeros(n, dtype=bool)
    if weekend_every:
        weekend[weekend_every::weekend_every] = True
        gap_ns[weekend] = 49 * 3600 * 1_000_000_000
    times = np.datetime64("2025-01-06T00:00:00", "ns") + np.cumsum(gap_ns).astype("timedelta64[ns]")
    steps = rng.normal(0, sigma_pips, n) * PIP
    jumps = np.where(rng.random(n) < jump_prob, rng.choice([-1.0, 1.0], n) * rng.uniform(12, 45, n) * PIP, 0.0)
    jumps = np.where(weekend, rng.choice([-1.0, 1.0], n) * rng.uniform(15, 60, n) * PIP, jumps)
    px, p = np.empty(n), base
    for k in range(n):
        p += steps[k] - 0.003 * (p - base) + jumps[k]
        px[k] = p
    bids = np.round(px, 5)
    return times, bids, np.round(bids + spread_pips * PIP, 5)


# ------------------------------------------------------------------ worlds: how the engines are built (the launcher's mk())
def settings_of(world: str):
    from python_bridge.engine.settings import EngineSettings
    if world in ("generic", "generic_vol"):
        s = EngineSettings(lots=0.05, grid_step=10, take_proffit=15, take_proffit_level1=0, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0, mult_stop=0,
                           max_lot=0.0, max_open_orders=15, vol_candle_max_size=(15 if world == "generic_vol" else 0), vol_candle_timeframe_minutes=1, max_spread=30,
                           max_spread_stop_trading_timing=30, gap_control="op_stop")
        return s, s, {"leverage": 500, "margin_hedged": None}
    path = world[5:] if world.startswith("card:") else world
    card = json.load(open(path, encoding="utf-8"))
    base = card.get("settings") or {}
    return (EngineSettings(**{**base, **(card.get("settings_buy") or {})}), EngineSettings(**{**base, **(card.get("settings_sell") or {})}),
            {"leverage": int(card.get("leverage", 500)), "margin_hedged": card.get("margin_hedged")})


def guards_of(world: str):
    from python_bridge.engine.tick_core import AccountGuards
    if world in ("generic", "generic_vol"):
        return AccountGuards(close_all_by_drawdown_percent=2.0, stop_trade_by_drawdown_percent=1.0, stop_trade_by_drawdown_percent_off=0.5)
    return None                                                           # the live cards carry no guards block


def build(world: str, port):
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.live.engine_live import LiveTickGridEngine
    s_buy, s_sell, kw = settings_of(world)
    gates = GateTimers()

    def mk(is_buy):
        return LiveTickGridEngine(port, s_buy if is_buy else s_sell, pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy, point_size=POINT, account_leverage=kw["leverage"],
                                  shared_gates=gates, margin_hedged=kw["margin_hedged"], delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), collect_float_curve=False)
    return mk(False), mk(True)


class Run:
    """One bot on one tape: engines, feed, account, the recording port over a SimBroker."""

    def __init__(self, world: str, tape, inner=None, deposit: float = 10000.0, carry=None):
        from python_bridge.live.account import LiveAccount
        from python_bridge.live.broker_port import JournalingPort, SimBroker
        from python_bridge.live.feed import LiveFeed
        self.inner = inner if inner is not None else SimBroker()
        self.port = JournalingPort(self.inner)
        self.short, self.long_ = build(world, self.port)
        self.times, self.bids, self.asks = tape
        self.feed = LiveFeed([self.short, self.long_])
        if carry:                                                         # the bar-range carry of a snapshot (state v2 would persist these three numbers)
            self.feed._carry_bar, self.feed._carry_high, self.feed._carry_low = carry
        self.feed.append(*tape)                                           # the harness publishes the whole tape; the engines are stepped from the cursor
        self.acct = LiveAccount(self.short, self.long_, guards_of(world), deposit, None, False)
        self.stopped = False
        self.den0 = {"short": {}, "long": {}}                              # the denial counters at the start of the measured stretch (set after a restore)

    def step(self, lo: int, hi: int) -> None:
        from python_bridge.engine.tick_core import _PRELUDE_SKIP, _PRELUDE_STOP
        from python_bridge.live.sim_harness import apply_sim_events_two
        for i in range(lo, hi):
            ev = self.inner.on_tick(self.bids[i], self.asks[i])
            if ev:
                apply_sim_events_two(self.short, self.long_, ev, self.times[i])
            out = self.acct.tick_prelude(i)
            if out == _PRELUDE_SKIP:
                continue
            if out == _PRELUDE_STOP:
                self.stopped = True
                return
            self.short._step_tick(i)
            self.long_._step_tick(i)

    def decisions(self, j0: int, cycles0: tuple) -> dict:
        """The decision log after the restart: the order calls, the final book of each side, the cycles closed after it, the INCREMENTS of the gate denial counters since the restart (the counters themselves
        are diagnostics that a whitelist does not carry - what must be equal is what the gates DID after the restart), the broker's book, the account."""
        from python_bridge.engine.orders import cycle_to_dict

        def side(e, c0, d0):
            return {"orders": [(o.lvl, o.open_price, o.lot, o.ticket) for o in e.orders], "pend": [(p.lvl, p.price, p.lot, p.ticket) for p in e.pending_stops],
                    "cycles_after": [cycle_to_dict(c) for c in e.cycles[c0:]], "realized": e.realized_total,
                    "denial_increments": {k: v - d0.get(k, 0) for k, v in e.gate_denials.items() if v - d0.get(k, 0)}}
        return {"calls": self.port.journal[j0:], "short": side(self.short, cycles0[0], self.den0["short"]), "long": side(self.long_, cycles0[1], self.den0["long"]),
                "broker_pos": sorted((p.ticket, p.is_buy, p.lot, p.open_price, p.tp, p.sl) for p in self.inner.positions.values()),
                "broker_pend": sorted((p.ticket, p.is_buy, p.lot, p.price, p.tp, p.sl) for p in self.inner.pendings.values()), "acct": self.acct.snapshot()}


# ------------------------------------------------------------------ the OLD snapshot and the OLD restore: LOCAL REPLICAS
# The reference of this instrument is the snapshot and the restore the driver had BEFORE T-569: the whole vars() of each engine (minus the session objects and the feed's arrays) written, and a bare
# setattr of EVERY key of the file on restore. They are replicated here and NOT taken from the driver: after T-569 the driver's own writer and restore ARE the whitelist, and an instrument that asks the
# driver for 'the full restore' compares the whitelist with itself and stays green whatever it does (independent review 07.10, finding 7; before T-569 the two coincide, so nothing changes on today's tree).
_OLD_EXCLUDE = {"port", "port_failures", "_free_margin_fn", "_account_funds_fn", "_swap_rate_at", "_gates", "_precomputed_derived"}


def old_payload(short, long_, acct, meta=None) -> dict:
    from python_bridge.engine.checkpoint import checkpoint_state

    def state(e):
        return {k: v for k, v in checkpoint_state(e).items() if k not in _OLD_EXCLUDE and not k.startswith("_rt_")}
    g = short._gates
    return {"format": 1, "short": state(short), "long": state(long_), "gates": {k: getattr(g, k) for k in g.__slots__},
            "account": None if acct is None else acct.snapshot(), "meta": dict(meta or {})}


def restore_full(payload, short, long_):
    """What the restore did until T-569: a bare setattr of every key of the file."""
    for eng, key in ((short, "short"), (long_, "long")):
        for k, v in payload[key].items():
            setattr(eng, k, v)
    for k, v in payload["gates"].items():
        setattr(short._gates, k, v)
    return payload.get("account")


def restore_whitelist(side_keys, drop: str | None = None, extra_shared: bool = True):
    """The candidate restore of state v2: ONLY the named attributes of each side are set; the gates and the account come whole (they are small and shared)."""
    keys = [k for k in side_keys if k != drop]

    def restore(payload, short, long_):
        for eng, key in ((short, "short"), (long_, "long")):
            for k in keys:
                if k in payload[key]:
                    setattr(eng, k, payload[key][k])
        if extra_shared:
            for k, v in payload["gates"].items():
                setattr(short._gates, k, v)
        return payload.get("account")
    return restore


# ------------------------------------------------------------------ one comparison
def first_difference(a: dict, b: dict) -> str | None:
    if a == b:
        return None
    ca, cb = a["calls"], b["calls"]
    for i in range(max(len(ca), len(cb))):
        if i >= len(ca) or i >= len(cb) or ca[i] != cb[i]:
            return "order call #%d differs: %r vs %r (%d and %d calls in all)" % (i, ca[i] if i < len(ca) else None, cb[i] if i < len(cb) else None, len(ca), len(cb))
    for k in ("short", "long"):
        if a[k] != b[k]:
            for f in a[k]:
                if a[k][f] != b[k][f]:
                    return "%s.%s differs after the same calls" % (k, f)
    for k in ("broker_pos", "broker_pend", "acct"):
        if a[k] != b[k]:
            return "%s differs after the same calls" % k
    return "differs"


def compare_at(world: str, tape, r: int, candidates: dict, uninterrupted: Run | None = None, fresh_feed: bool = False) -> dict:
    """{label: first difference vs the full restore, or None when equal}, plus 'vs_uninterrupted' for the reference. `candidates`: {label: restore function}.
    fresh_feed: the restarted bot gets a feed that holds ONLY the ticks from the restart on (what the live driver does: the feed is rebuilt empty at every start), so the carry of the candle filter
    and the previous-tick time start afresh; the default publishes the whole tape (the engines are stepped from the cursor), which hides that part of a restart."""
    n = len(tape[0])
    pre = Run(world, tape)
    pre.step(0, r)
    out = {}
    payload = pickle.loads(pickle.dumps(old_payload(pre.short, pre.long_, pre.acct, meta={"saved_at": 0.0, "last_tick_msc": 0})))   # the OLD whole-state snapshot, written here and read back as the driver's file was
    cyc0 = (0, 0)                                                       # the restarted engine's own cycle list starts empty
    results = {}
    for label, fn in [("full", restore_full)] + list(candidates.items()):
        run = Run(world, (tape[0][r:], tape[1][r:], tape[2][r:]) if fresh_feed else tape, inner=copy.deepcopy(pre.inner))
        snap = fn(copy.deepcopy(payload), run.short, run.long_)
        if snap:
            run.acct.restore(snap)
        run.den0 = {"short": dict(run.short.gate_denials), "long": dict(run.long_.gate_denials)}
        if fresh_feed:
            run.step(0, n - r)
        else:
            run.step(r, n)
        results[label] = run.decisions(0, cyc0)
    for label in candidates:
        out[label] = first_difference(results["full"], results[label])
    if uninterrupted is not None:
        # the same ticks after r in a bot that never restarted: compare the call sequence after r (the cycle list of that bot is longer: compare the calls and the final book only)
        j_r = uninterrupted.at[r]
        ref_calls = results["full"]["calls"]
        un_calls = uninterrupted.port.journal[j_r:]
        out["vs_uninterrupted"] = None if ref_calls == un_calls else "the restarted bot's order calls differ from the bot that never restarted (%d vs %d calls after the restart)" % (len(ref_calls), len(un_calls))
        # the gates too: what they DENIED after the restart, counter by counter (a carry that changes a filter shows here even when no order call changes)
        d0 = uninterrupted.den_at[r]
        un_inc = {sd: {k: v - d0[sd].get(k, 0) for k, v in getattr(uninterrupted, sd_attr).gate_denials.items() if v - d0[sd].get(k, 0)} for sd, sd_attr in (('short', 'short'), ('long', 'long_'))}
        ref_inc = {sd: results['full'][sd]['denial_increments'] for sd in ('short', 'long')}
        out["gates_vs_uninterrupted"] = None if un_inc == ref_inc else "the gates denied differently after the restart: %r vs %r" % ({k: (ref_inc[k], un_inc[k]) for k in ref_inc if ref_inc[k] != un_inc[k]}, '')
    return out


def uninterrupted_run(world: str, tape, points) -> Run:
    run = Run(world, tape)
    run.at = {}
    run.den_at = {}
    prev = 0
    for r in sorted(points):
        run.step(prev, r)
        run.at[r] = len(run.port.journal)
        run.den_at[r] = {"short": dict(run.short.gate_denials), "long": dict(run.long_.gate_denials)}
        prev = r
    run.step(prev, len(tape[0]))
    return run


DEFAULT_CASES = (("generic", dict(n=40_000, seed=3)), ("generic", dict(n=40_000, seed=11, weekend_every=9_000)),
                 ("card:C:/MT5Live/live_family_alfa_eurcad.json", dict(n=40_000, seed=3, weekend_every=9_000)))


def after_jump_points(tape, k: int, lag: int = 10) -> list:
    """Restart points `lag` ticks after the k biggest price jumps of the tape: the minute of the candle filter is still open and a fresh feed has lost its bar range."""
    d = np.abs(np.diff(tape[1])) / PIP
    idx = np.argsort(-d)[:k]
    return sorted(int(i) + lag for i in idx if int(i) + lag < len(tape[1]) - 100)


def run_cases(cases, points_frac=(0.2, 0.45, 0.7), candidates=None, say=print, with_uninterrupted=True, fresh_feed=False, after_jumps: int = 0) -> list:
    rows = []
    for world, kw in cases:
        tape = make_tape(**kw)
        n = len(tape[0])
        points = after_jump_points(tape, after_jumps) if after_jumps else [int(n * f) for f in points_frac]
        un = uninterrupted_run(world, tape, points) if with_uninterrupted else None
        for r in points:
            t0 = time.time()
            res = compare_at(world, tape, r, candidates if candidates is not None else {"audit": restore_whitelist(AUDIT_SIDE + AUDIT_OPTIONAL)}, un, fresh_feed)
            rows.append({"world": world, "kw": kw, "r": r, **res})
            say("  %-44s n=%d seed=%d r=%d: %s  (%.0f s)" % (world[-44:], n, kw["seed"], r, "; ".join("%s=%s" % (k, "EQUAL" if v is None else "DIFF") for k, v in res.items()), time.time() - t0))
            for k, v in res.items():
                if v is not None:
                    say("      %s: %s" % (k, str(v)[:300]))
    return rows


def carry_demo(world: str, tape, r: int, span: int = 120) -> dict:
    """The bar range the candle filter reads for the `span` ticks after a restart at r: (A) the feed that has seen the whole tape, (B) a fresh feed from r with nothing carried (what the live driver builds),
    (C) a fresh feed from r with the three carry numbers of the old feed restored. Returns how many of those ticks B and C differ from A."""
    full = Run(world, tape)
    seen = Run(world, (tape[0][:r], tape[1][:r], tape[2][:r]))
    carry = (seen.feed._carry_bar, seen.feed._carry_high, seen.feed._carry_low)
    tail = (tape[0][r:], tape[1][r:], tape[2][r:])
    plain, carried = Run(world, tail), Run(world, tail, carry=carry)
    a = np.asarray(full.short._rt_bar_range_pips[r:r + span], dtype=float)
    return {"fresh_feed_differs": int(np.sum(np.abs(a - np.asarray(plain.short._rt_bar_range_pips[:span], dtype=float)) > 1e-9)),
            "carry_restored_differs": int(np.sum(np.abs(a - np.asarray(carried.short._rt_bar_range_pips[:span], dtype=float)) > 1e-9)), "span": span}


# ------------------------------------------------------------------ self-test: the controls of the instrument
def _self_test() -> int:
    bad = []

    def check(label, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (label, str(detail)[:300]))
    tape = make_tape(n=7000, seed=3)
    n = len(tape[0])
    r = 3000
    full_again = {"identity": restore_full}                                  # control 1: the full restore against the full restore must be EQUAL
    res = compare_at("generic", tape, r, full_again)
    check("control: the full restore equals itself", res["identity"] is None, res)
    # control 2: a candidate that forgets the open orders (the broker's book still holds the positions) MUST differ - the comparison can fail
    res2 = compare_at("generic", tape, r, {"no_orders": restore_whitelist(AUDIT_SIDE + AUDIT_OPTIONAL, drop="orders")})
    check("control: dropping the open orders is NOT equivalent (the test can fail)", res2["no_orders"] is not None, res2)
    # control 3: the audit whitelist on this short tape is a statement of the run, not asserted either way, but it must run to the end and answer
    res3 = compare_at("generic", tape, r, {"audit": restore_whitelist(AUDIT_SIDE + AUDIT_OPTIONAL)})
    check("the audit whitelist gives an answer", "audit" in res3, res3)
    # control 4 (review 07.10, finding 7): the REFERENCE is the old whole-state snapshot written HERE, not the driver's own writer - after T-569 the driver's snapshot is the whitelist, and a reference taken from it
    # would make every comparison 'the whitelist against itself'
    pre = Run("generic", tape)
    pre.step(0, 2000)
    pl = old_payload(pre.short, pre.long_, pre.acct)
    extra = set(pl["short"]) - set(AUDIT_SIDE + AUDIT_OPTIONAL)
    check("the reference snapshot carries state BEYOND the whitelist (it is not the whitelist)", len(extra) > 20 and "_collect_float_curve" in extra, sorted(extra)[:6])
    check("the reference restore sets every key of the file (a bare setattr)", all(hasattr(pre.short, k) for k in pl["short"]))
    # the candle-filter carry: a fresh feed loses the bar range of the minute in progress, three restored numbers give it back exactly (the ADD field of state v2)
    tape_v = make_tape(n=7000, seed=3)
    jump = int(np.argmax(np.abs(np.diff(tape_v[1]))))
    cd = carry_demo("generic_vol", tape_v, jump + 10)
    check("a fresh feed differs from the full feed for some ticks after a restart inside a minute", cd["fresh_feed_differs"] > 0, cd)
    check("restoring the three carry numbers makes the bar range equal again", cd["carry_restored_differs"] == 0, cd)
    # the difference finder names the first differing call
    a = {"calls": [{"m": 1}, {"m": 2}], "short": {"f": 1}, "long": {"f": 1}, "broker_pos": [], "broker_pend": [], "acct": {}}
    b = {"calls": [{"m": 1}, {"m": 3}], "short": {"f": 1}, "long": {"f": 1}, "broker_pos": [], "broker_pend": [], "acct": {}}
    check("first_difference names the call", "order call #1" in (first_difference(a, b) or ""), first_difference(a, b))
    check("first_difference of equal logs is None", first_difference(a, copy.deepcopy(a)) is None)
    for b_ in bad:
        print("  [BAD] " + b_)
    print("restart_equivalence self-test: %s" % ("FAILED (%d)" % len(bad) if bad else "OK"))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--eliminate", action="store_true", help="drop each whitelisted field in turn")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--no-uninterrupted", action="store_true")
    ap.add_argument("--after-jumps", type=int, default=0, help="restart this many ticks after the K biggest price jumps instead of at fixed fractions")
    ap.add_argument("--fresh-feed", action="store_true", help="the restarted bot's feed holds only the ticks from the restart on (the live driver's start)")
    ap.add_argument("--n", type=int, default=0, help="override the length of every default tape")
    a = ap.parse_args(argv)
    if a.self_test:
        return _self_test()
    cases = [(w, dict(kw, n=a.n) if a.n else kw) for w, kw in DEFAULT_CASES]
    if not a.eliminate:
        rows = run_cases(cases, with_uninterrupted=not a.no_uninterrupted, fresh_feed=a.fresh_feed, after_jumps=a.after_jumps)
        bad = [r for r in rows if r.get("audit") is not None]
        print("=== the audit whitelist vs the full restore: %d comparisons, %d different" % (len(rows), len(bad)))
        return 1 if bad else 0
    keys = list(AUDIT_SIDE + AUDIT_OPTIONAL)
    matter = {}
    for k in keys:
        rows = run_cases(cases, candidates={"without " + k: restore_whitelist(AUDIT_SIDE + AUDIT_OPTIONAL, drop=k)}, say=lambda *_a: None, with_uninterrupted=False, fresh_feed=a.fresh_feed)
        diff = [r for r in rows if r.get("without " + k) is not None]
        matter[k] = len(diff)
        print("%-28s differs in %d of %d comparisons%s" % (k, len(diff), len(rows), ("   e.g. " + str(diff[0]["without " + k])[:150]) if diff else ""), flush=True)
    print("=== fields whose removal changed a decision on these tapes: %s" % [k for k, v in matter.items() if v])
    print("=== fields NOT shown to matter here (kept anyway when the audit calls them a decision or a restart need): %s" % [k for k, v in matter.items() if not v])
    return 0


if __name__ == "__main__":
    sys.exit(main())
