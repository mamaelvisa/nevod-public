# -*- coding: utf-8 -*-
"""State growth probe: what the live bot PERSISTS, field by field, against the number of ticks it has seen.

Why (T-569, the operator 07.10: the live bot is not the lean VPS bot it was meant to be). The snapshot of a live bot is a power of two of
its tick count because the engine keeps a per-tick curve; the memory of the process follows it one to one. That was found by looking at the
FILE SIZE, one structure at a time. This probe asks the general question instead: run the real live engines over a synthetic tape of
growing length, save the snapshot with the driver's own save function, and measure every top-level field of what was saved at each length.
A field whose size depends on the tick count (or on the number of closed cycles) is unbounded state; a bounded service state has none.

It runs the REAL classes (LiveTickGridEngine, LiveAccount, LiveFeed, the driver's save_live_snapshot) with a perfect simulated broker, in
two modes: the curve collector on (what the live launcher does today) and off (what T-557 gives). It reads no live file and touches no bot.

    python -X utf8 scripts/state_growth_probe.py                       # both modes, 10k / 40k / 160k ticks
    python -X utf8 scripts/state_growth_probe.py --ticks 5000,20000    # shorter
    python -X utf8 scripts/state_growth_probe.py --self-test

The synthetic tape and the engine settings mirror docs/patches/T557/bundle_curve_off_restore.py (the helpers are copied, not imported: that
file moves into tests/ when the patch lands). The numbers are about the STATE of an engine on a random-walk tape with jumps: a field that is
quiet here (a list that grows per closed cycle, with few cycles on this tape) is judged by its law, not by its size - the law column says
which of ticks or cycles the growth followed."""
from __future__ import annotations

import argparse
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

PIP = 1e-4
DEFAULT_TICKS = (10_000, 40_000, 160_000)
CONST_SLACK = 512          # bytes of wobble a constant field may show between checkpoints (a counter, a timestamp, a string)
LONG_HORIZON_TICKS = 1_600_000   # 07.10: BOUNDED at 160 000 ticks became 33.6 MB at 1 600 000 (the margin and lot buffers doubled, then one call per tick in a margin-starved state)


# ------------------------------------------------------------------ pure measurement (no engine needed; the self-test covers it)
def field_bytes(state: dict) -> dict:
    """Pickled size of every top-level value of a state dict (the driver pickles the whole payload; a field's own pickle is its share)."""
    out = {}
    for k, v in state.items():
        try:
            out[k] = len(pickle.dumps(v))
        except Exception:                                  # noqa: BLE001 - a field the real save could not pickle is itself a finding
            out[k] = -1
    return out


def classify(sizes: list, ticks: list, cycles: list, hours: list | None = None) -> dict:
    """Law of one field from its sizes at the checkpoints.

    GROWS_WITH_TICKS  - the size rose and the rise per tick is the steadiest of the three rates (a per-tick buffer: a curve, a log of ticks);
    GROWS_WITH_CYCLES - it rose and the rise per closed cycle is the steadiest (a per-cycle list);
    GROWS_WITH_TIME   - it rose and the rise per elapsed hour is the steadiest (an hourly or daily table);
    GROWS_STEPWISE    - it rose, but no rate is steady (a power-of-two buffer capacity that jumped between two checkpoints);
    CONSTANT          - no rise beyond the slack.
    Ticks and hours are told apart only when the tape's tick spacing differs between the segments of the run (--spacing-s); with one
    spacing they are collinear and a tie goes to ticks."""
    hours = hours if hours is not None else ticks
    lo, hi = sizes[0], sizes[-1]
    rise = hi - lo
    if rise <= max(CONST_SLACK, 0.1 * max(lo, 1)):
        return {"law": "CONSTANT", "bytes_per_tick": 0.0, "bytes_per_cycle": 0.0, "bytes_per_hour": 0.0}
    seg = range(len(sizes) - 1)
    per_tick = [(sizes[i + 1] - sizes[i]) / max(1, ticks[i + 1] - ticks[i]) for i in seg]
    per_cycle = [(sizes[i + 1] - sizes[i]) / (cycles[i + 1] - cycles[i]) if cycles[i + 1] > cycles[i] else None for i in seg]
    per_hour = [(sizes[i + 1] - sizes[i]) / (hours[i + 1] - hours[i]) if hours[i + 1] > hours[i] else None for i in seg]

    def spread(rates):                     # max/min of the segment rates; infinite when a segment shows no growth or the rate is undefined
        if any(r is None or r <= 0 for r in rates):
            return float("inf")
        return max(rates) / min(rates)
    s = {"GROWS_WITH_TICKS": spread(per_tick), "GROWS_WITH_TIME": spread(per_hour), "GROWS_WITH_CYCLES": spread(per_cycle)}
    best = min(s, key=lambda k: (s[k], 0 if k == "GROWS_WITH_TICKS" else 1))      # a tie goes to ticks
    law = "GROWS_STEPWISE" if s[best] > 1.6 else best
    return {"law": law, "bytes_per_tick": rise / max(1, ticks[-1] - ticks[0]), "bytes_per_cycle": rise / (cycles[-1] - cycles[0]) if cycles[-1] > cycles[0] else 0.0,
            "bytes_per_hour": rise / (hours[-1] - hours[0]) if hours[-1] > hours[0] else 0.0}


# ------------------------------------------------------------------ the real engines (mirrors docs/patches/T557/bundle_curve_off_restore.py)
def _tape(n: int, seed: int = 3, segments: list | None = None):
    """segments: [(end_tick, spacing_s), ...] - the seconds between ticks up to each end tick (default 2 s throughout)."""
    rng = np.random.default_rng(seed)
    gap_s = np.full(n, 2.0)
    prev = 0
    for end, sp in (segments or []):
        gap_s[prev:min(int(end), n)] = float(sp)
        prev = int(end)
    gap_ns = np.round(gap_s * 1e9).astype(np.int64)
    times = np.datetime64("2025-01-01T12:00:00", "ns") + (np.cumsum(gap_ns) - gap_ns[0]).astype("timedelta64[ns]")
    steps = rng.normal(0, 0.6, n) * PIP
    jumps = np.where(rng.random(n) < 0.0004, rng.choice([-1.0, 1.0], n) * rng.uniform(35, 90, n) * PIP, 0.0)
    px, p = np.empty(n), 1.1000
    for k in range(n):
        p += steps[k] - 0.002 * (p - 1.1000) + jumps[k]
        px[k] = p
    bids = np.round(px, 5)
    return times, bids, np.round(bids + 2 * PIP, 5)


def _build(collect: bool):
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine.tick_core import AccountGuards, GateTimers
    from python_bridge.live.broker_port import SimBroker
    from python_bridge.live.engine_live import LiveTickGridEngine

    settings = EngineSettings(lots=0.05, grid_step=10, take_proffit=15, take_proffit_level1=0, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                              mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0, max_spread=30, max_spread_stop_trading_timing=30,
                              gap_control="op_stop")
    guards = AccountGuards(close_all_by_drawdown_percent=2.0, stop_trade_by_drawdown_percent=1.0, stop_trade_by_drawdown_percent_off=0.5)
    broker, gates = SimBroker(), GateTimers()

    def mk(is_buy):
        return LiveTickGridEngine(broker, settings, pip_size=PIP, contract_size=100000.0, is_buy=is_buy, point_size=PIP / 10, account_leverage=500,
                                  shared_gates=gates, margin_hedged=None, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), collect_float_curve=collect)
    short, long_ = mk(False), mk(True)
    return short, long_, broker, guards


def run_probe(ticks: tuple, collect: bool, say=print, spacings: tuple | None = None) -> dict:
    """One mode: step the real engines over a tape as long as the last checkpoint, save the snapshot at every checkpoint, measure it.
    spacings: seconds between ticks in each segment (one per checkpoint); different values decouple 'per tick' from 'per hour'."""
    from python_bridge.engine.tick_core import _PRELUDE_SKIP, _PRELUDE_STOP
    from python_bridge.live import driver as D
    from python_bridge.live.account import LiveAccount
    from python_bridge.live.feed import LiveFeed
    from python_bridge.live.sim_harness import apply_sim_events_two

    n = int(ticks[-1])
    spacings = tuple(spacings) if spacings else tuple(2.0 for _ in ticks)
    if len(spacings) != len(ticks):
        raise ValueError("one spacing per checkpoint")
    times, bids, asks = _tape(n, segments=list(zip(ticks, spacings)))
    hours_at = {int(cp): float((times[int(cp) - 1] - times[0]) / np.timedelta64(1, "h")) for cp in ticks}
    short, long_, broker, guards = _build(collect)
    feed = LiveFeed([short, long_])
    feed.append(times, bids, asks)
    acct = LiveAccount(short, long_, guards, 10000.0, None, False)
    points = []
    done = 0
    t0 = time.time()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "snapshot.pkl")
        for cp in ticks:
            for i in range(done, int(cp)):
                ev = broker.on_tick(bids[i], asks[i])
                if ev:
                    apply_sim_events_two(short, long_, ev, times[i])
                out = acct.tick_prelude(i)
                if out == _PRELUDE_SKIP:
                    continue
                if out == _PRELUDE_STOP:
                    raise SystemExit("the probe's account guard stopped trading: the tape is too violent for the settings")
                short._step_tick(i)
                long_._step_tick(i)
            done = int(cp)
            D.save_live_snapshot(path, short, long_, acct, meta={"saved_at": 0.0, "last_tick_msc": 0})
            size = os.path.getsize(path)
            payload = D.load_live_snapshot(path)
            fields = {}
            for side in ("short", "long"):
                for k, b in field_bytes(payload[side]).items():
                    fields["%s.%s" % (side, k)] = b
            fields["gates"] = len(pickle.dumps(payload["gates"]))
            fields["account"] = len(pickle.dumps(payload["account"]))
            fields["meta"] = len(pickle.dumps(payload["meta"]))
            cycles = len(short.cycles) + len(long_.cycles)
            points.append({"ticks": int(cp), "hours": hours_at[int(cp)], "file_bytes": size, "fields": fields, "cycles": cycles, "orders_open": len(short.orders) + len(long_.orders)})
            say("  [%s] %d ticks (%.0f h of tape): file %d bytes, %d closed cycles, %d open orders (%.0f s)" % ("curve on" if collect else "curve off", cp, hours_at[int(cp)], size, cycles, points[-1]["orders_open"], time.time() - t0))
    return summarize(points)


def summarize(points: list) -> dict:
    ticks = [p["ticks"] for p in points]
    cycles = [p["cycles"] for p in points]
    hours = [p.get("hours", p["ticks"]) for p in points]
    names = sorted(set().union(*[set(p["fields"]) for p in points]))
    rows = []
    for name in names:
        sizes = [p["fields"].get(name, 0) for p in points]
        row = {"field": name, "sizes": sizes}
        row.update(classify(sizes, ticks, cycles, hours))
        rows.append(row)
    rows.sort(key=lambda r: -r["sizes"][-1])
    total = [p["file_bytes"] for p in points]
    whole = classify(total, ticks, cycles, hours)
    return {"ticks": ticks, "cycles": cycles, "hours": hours, "file_bytes": total, "total_law": whole, "rows": rows}


def render(mode: str, res: dict, top: int = 10) -> str:
    out = ["", "=== %s: the saved snapshot against ticks, closed cycles and tape time" % mode,
           "    ticks         %s" % "  ".join("%12d" % t for t in res["ticks"]),
           "    tape hours    %s" % "  ".join("%12.0f" % h for h in res.get("hours", res["ticks"])),
           "    closed cycles %s" % "  ".join("%12d" % c for c in res["cycles"]),
           "    FILE bytes    %s   -> %s, %s" % ("  ".join("%12d" % b for b in res["file_bytes"]), res["total_law"]["law"], rate(res["total_law"]) or "no growth")]
    growing = [r for r in res["rows"] if r["law"] != "CONSTANT"]
    out.append("    the %d biggest fields at the last checkpoint:" % min(top, len(res["rows"])))
    for r in res["rows"][:top]:
        out.append("      %-34s %s   %-18s %s" % (r["field"], "  ".join("%12d" % s for s in r["sizes"]), r["law"], rate(r)))
    rest = res["rows"][top:]
    if rest:
        out.append("      (%d more fields, %d bytes at the last checkpoint)" % (len(rest), sum(max(0, r["sizes"][-1]) for r in rest)))
    horizon = "%d ticks, %d closed cycles, %.0f h of tape" % (res["ticks"][-1], res["cycles"][-1], res.get("hours", res["ticks"])[-1])
    if growing:
        out.append("    VERDICT: UNBOUNDED over this horizon (%s): %s" % (horizon, "; ".join("%s (%s, %s)" % (r["field"], r["law"], rate(r)) for r in growing[:8])))
    else:
        out.append("    VERDICT: BOUNDED over this horizon (%s): no persisted field depends on the tick count, the cycle count or the tape time" % horizon)
        if res["ticks"][-1] < LONG_HORIZON_TICKS:
            out.append("    SHORT HORIZON: a buffer that starts at 1024 calls and doubles (the margin and lot curves) may not have doubled yet, and the margin-starved state of a long tape is not reached;"
                       " a BOUNDED verdict counts from a run of at least %d ticks (--ticks 100000,400000,1600000, about 4 minutes)" % LONG_HORIZON_TICKS)
    return "\n".join(out)


def rate(row: dict) -> str:
    if row["law"] == "CONSTANT":
        return ""
    if row["law"] == "GROWS_WITH_CYCLES":
        return "%.0f B/cycle" % row.get("bytes_per_cycle", 0.0)
    if row["law"] == "GROWS_WITH_TIME":
        return "%.0f B/hour" % row.get("bytes_per_hour", 0.0)
    return "%.1f B/tick" % row["bytes_per_tick"]


# ------------------------------------------------------------------ self-test: the instrument, not the engine
def _self_test() -> int:
    bad = []

    def check(label, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (label, detail))

    ticks, cycles = [1000, 4000, 16000], [0, 3, 6]
    check("constant field", classify([800, 810, 790], ticks, cycles)["law"] == "CONSTANT")
    lin = classify([10_000, 40_000, 160_000], ticks, [0, 0, 0])
    check("a per-tick buffer is GROWS_WITH_TICKS at 10 bytes per tick", lin["law"] == "GROWS_WITH_TICKS" and abs(lin["bytes_per_tick"] - 10.0) < 0.01, repr(lin))
    per_cycle = classify([1000, 4000, 7000], ticks, cycles)                    # +3000 per 3 cycles in both segments, but 4x fewer bytes per tick in the second
    check("a per-cycle list is GROWS_WITH_CYCLES at 1000 bytes per cycle", per_cycle["law"] == "GROWS_WITH_CYCLES" and abs(per_cycle["bytes_per_cycle"] - 1000.0) < 0.01, repr(per_cycle))
    check("a power-of-two capacity jump is GROWS_STEPWISE", classify([4096, 4096, 65536], ticks, [0, 0, 0])["law"] == "GROWS_STEPWISE")
    hourly = classify([1000, 4000, 7000], ticks, [0, 0, 0], hours=[10.0, 100.0, 190.0])      # 33.3 bytes an hour in both segments; the per-tick rate fell 4x
    check("an hourly table is GROWS_WITH_TIME once the tape spacing differs between segments", hourly["law"] == "GROWS_WITH_TIME" and abs(hourly["bytes_per_hour"] - 6000 / 180.0) < 0.01, repr(hourly))
    tied = classify([1000, 4000, 16000], ticks, [0, 0, 0], hours=[1.0, 4.0, 16.0])           # collinear ticks and hours: a tie goes to ticks
    check("with one tape spacing a tie goes to ticks", tied["law"] == "GROWS_WITH_TICKS", repr(tied))
    fb = field_bytes({"a": np.zeros(1000), "b": [1, 2, 3], "c": (lambda: None)})
    check("field_bytes sizes an array and flags an unpicklable field", fb["a"] > 8000 and fb["b"] > 0 and fb["c"] == -1, repr(fb))
    pts = [{"ticks": 1000, "file_bytes": 50_000, "fields": {"x": 10, "y": 10_000}, "cycles": 0, "orders_open": 0},
           {"ticks": 2000, "file_bytes": 60_000, "fields": {"x": 10, "y": 20_000}, "cycles": 0, "orders_open": 0},
           {"ticks": 3000, "file_bytes": 70_000, "fields": {"x": 10, "y": 30_000}, "cycles": 0, "orders_open": 0}]
    s = summarize(pts)
    check("summarize puts the growing field first and the law on the file", s["rows"][0]["field"] == "y" and s["rows"][0]["law"] == "GROWS_WITH_TICKS" and s["total_law"]["law"] == "GROWS_WITH_TICKS", repr(s["rows"]))
    text = render("synthetic", s)
    check("render states UNBOUNDED for a growing field", "UNBOUNDED" in text and "y (GROWS_WITH_TICKS" in text, text[-200:])
    flat = summarize([{"ticks": 1000, "file_bytes": 5000, "fields": {"x": 10}, "cycles": 0, "orders_open": 0}, {"ticks": 2000, "file_bytes": 5005, "fields": {"x": 10}, "cycles": 0, "orders_open": 0}])
    check("render states BOUNDED for a flat state", "BOUNDED" in render("flat", flat) and "UNBOUNDED" not in render("flat", flat))
    check("a BOUNDED verdict on a short run states its horizon and carries the SHORT HORIZON warning", "SHORT HORIZON" in render("flat", flat) and "over this horizon (2000 ticks" in render("flat", flat), render("flat", flat)[-300:])
    long_flat = summarize([{"ticks": 800_000, "file_bytes": 5000, "fields": {"x": 10}, "cycles": 900, "orders_open": 0, "hours": 400.0},
                           {"ticks": 1_600_000, "file_bytes": 5005, "fields": {"x": 10}, "cycles": 1800, "orders_open": 0, "hours": 800.0}])
    check("a run that reaches the long horizon does not carry the warning", "SHORT HORIZON" not in render("long", long_flat) and "BOUNDED over this horizon (1600000 ticks, 1800 closed cycles, 800 h" in render("long", long_flat), render("long", long_flat)[-300:])
    try:                                                    # a smoke run of the REAL engines at a tiny length: the structure, not the growth
        res = run_probe((1200, 2400), collect=True, say=lambda *_a: None)
        # format-agnostic (independent review 07.10, finding 2): the probe measures whatever the driver's own writer writes - the whole vars() with the curve before T-569, the compact whitelist after it -
        # so the structure is what is checked (a total and the book of the sides), not a curve field that only the old format has
        check("a real run returns a table with the book fields and a total", res["file_bytes"][0] > 0 and any(r["field"].endswith(".orders") for r in res["rows"]), repr([r["field"] for r in res["rows"][:5]]))
    except Exception as e:                                  # noqa: BLE001
        check("a real run of the engines at 1200 ticks", False, "%s: %s" % (type(e).__name__, e))
    for b in bad:
        print("  [BAD] " + b)
    print("state_growth_probe self-test: %s" % ("FAILED (%d)" % len(bad) if bad else "OK"))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ticks", default=",".join(str(t) for t in DEFAULT_TICKS), help="comma-separated checkpoints, ascending")
    ap.add_argument("--spacing-s", default="", help="seconds between ticks per segment, one value per checkpoint (default 2,10,2,... so that ticks and tape time are decoupled)")
    ap.add_argument("--modes", default="on,off", help="curve collector: on = today's live launcher, off = after T-557")
    ap.add_argument("--json", default="", help="write the raw tables here")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return _self_test()
    ticks = tuple(int(x) for x in a.ticks.split(",") if x.strip())
    if len(ticks) < 2 or list(ticks) != sorted(ticks):
        print("--ticks wants at least two ascending checkpoints")
        return 2
    spacings = tuple(float(x) for x in a.spacing_s.split(",") if x.strip()) if a.spacing_s else tuple(10.0 if i == 1 else 2.0 for i in range(len(ticks)))
    if len(spacings) != len(ticks):
        print("--spacing-s wants one value per checkpoint (%d)" % len(ticks))
        return 2
    results = {}
    for mode in [m.strip() for m in a.modes.split(",") if m.strip()]:
        if mode not in ("on", "off"):
            print("unknown mode %r" % mode)
            return 2
        res = run_probe(ticks, collect=(mode == "on"), say=lambda s: print(s, flush=True), spacings=spacings)
        results[mode] = res
        print(render("collect_float_curve=%s (%s)" % (mode == "on", "today's live launcher" if mode == "on" else "after T-557"), res, a.top))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
