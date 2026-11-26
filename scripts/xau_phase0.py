# -*- coding: utf-8 -*-
"""XAU study, PHASE 0 (user 2026-08-01): reproduce the hand-search honestly and
test the CAPITAL-SCALE-INVARIANCE hypothesis.

The user spent a long time hand-tuning gold sets (Downloads/XAU_sets -> copied to
sets/xau_study/): they found stable ~10%/mo but only at a $1M deposit. The
hypothesis (H): gold's profit engine is a buy-side martingale whose expected
return AND worst floating drawdown both scale ~linearly with lot (MaxLotCoef),
so return% and DD% are ~capital-scale-invariant - "$1M for 10%/mo" is not magic,
it is that the worst historical episode needs ~$X of cushion per unit lot and
10%/mo requires the lot at which $X ~= $1M.

This runs each of the 8 hand-sets over the FULL distance in KOPILKA mode
(ledger_sweep=True - the working capital is held ~constant, profit swept to the
piggy, so drawdown is measured against the working deposit and NOT diluted by a
grown balance - the only honest per-capital picture, user's standing point),
across a grid of working deposits. For each set the smallest deposit that
survives with NO stop-out is its CAPITAL FLOOR; the banked (withdrawn) amount per
month gives the honest yield. If the withdrawn $ is ~constant across deposits
(until SO) then H holds: it is pure leverage and the floor is the real minimum
capital.

FIDELITY NOTE: these are v1.44 sets. The converter maps all grid geometry
faithfully and reports VolFromLevel as inert ("на торговлю не влияет"); the
release5 engine does NOT model VolBlockBothDirection, so the run is the sets'
GEOMETRY without that one overlay. Flagged, not silent - Phase 1 optimizes
geometry natively where the engine is trusted.

Recipe: fast interleaving, KOPILKA (ledger_sweep), SO=50%, swap+commission from
the XAUUSD spec, delay 0/0, leverage 1:500, real spread, window
2022-06-01..2026-07-27 (FinalGridDate), ticks to 2026-07-28.

CANDLE FILTER OFF in Phase 0 (flagged): the sets gate first orders on 2 M1
candles, but over a 4-year survival study that only nudges a few first-order
entries by a couple minutes (verify_set.py's own note: negligible for a
months-long comparison) - and building M1 bars from 186M ticks is a heavy
non-mmap read that fights the other streams for RAM. Dropped here, re-enable in a
targeted fidelity check if a set sits exactly on a survive/SO knife-edge.

Resumable: one card per (set, deposit) in run_catalog/XAU_PHASE0/<set>_<dep>.json
(atomic write; existence checked in the emit loop).

Launch (detached, from PowerShell - NOT a harness bg task):
  python -X utf8 scripts/xau_phase0.py --workers 6
Report:
  python -X utf8 scripts/xau_phase0.py --report
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SYMBOL = "XAUUSD"
DATE_FROM = datetime(2022, 6, 1)
DATE_TO = datetime(2026, 7, 27)     # judged window (FinalGridDate)
FETCH_TO = datetime(2026, 7, 28)    # newest cached tick edge
MONTHS = (DATE_TO - DATE_FROM).days / 30.44
SET_DIR = os.path.join(ROOT, "sets", "xau_study")
SETS = ["xau2", "xau3", "xau4", "xau5", "xau6",
        "xau7_40000", "xau8_45000", "xau8_50000"]
# working-capital grid: from a realistic retail size up to the user's $1M regime
DEPOSITS = [10_000, 25_000, 50_000, 100_000, 250_000, 1_000_000]
OUT_DIR = os.path.join(ROOT, "run_catalog", "XAU_PHASE0")


def _set_path(name: str) -> str:
    return os.path.join(SET_DIR, name + ".set")


def _card_path(name: str, dep: int) -> str:
    return os.path.join(OUT_DIR, f"{name}_{dep}.json")


def combos():
    return [(s, d) for s in SETS for d in DEPOSITS]


# --- worker side ---
_CTX = {}


def _init_worker():
    import numpy as np
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.set_converter import convert_file

    _CTX["convs"] = {s: convert_file(_set_path(s), strict=False) for s in SETS}
    _CTX["spec"] = symbol_spec.load(SYMBOL)
    _CTX["pip"] = tick_cache.load_pip_size(SYMBOL)
    # FULL-window request -> load_or_fetch_mmap's all-sidecars-exist fast path
    # (mmap, no parquet materialization); a sub-window would fall back to a full
    # parquet read and OOM under load.
    _CTX["ticks"] = tick_cache.load_or_fetch_mmap(
        SYMBOL, DATE_FROM, FETCH_TO, require_cache=True)
    _CTX["final"] = np.datetime64(DATE_TO.isoformat())


def _run_combo(args):
    name, dep = args
    from python_bridge import provenance
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

    conv = _CTX["convs"][name]
    spec, pip = _CTX["spec"], _CTX["pip"]
    ticks, final = _CTX["ticks"], _CTX["final"]
    gates = GateTimers()

    def make(is_buy):
        base = conv.long_settings if is_buy else conv.short_settings
        # candle filter OFF in Phase 0 (see module docstring): drop first-order
        # candle gating so no M1 bars are needed
        s = dataclasses.replace(base, final_stop_trading=final,
                                candles_for_open_first_order=0)
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            s.open_first_order = False
            s.open_positions = False
        return VectorizedTickGridEngine(
            s, pip_size=pip, contract_size=spec.usd_per_unit_per_lot, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None,
            first_order_bars=None, collect_float_curve=False, point_size=spec.point,
        )

    t0 = time.time()
    se, le = make(False), make(True)
    sc, lc = run_interleaved_fast(
        se, le, ticks, account_guards=conv.guards, deposit=float(dep),
        stop_out_level_percent=50.0, ledger_sweep=True)
    cyc = sc + lc
    closed = [c for c in cyc if c.closed]
    open_snap = [c for c in cyc if not c.closed]
    open_float = sum(c.profit for c in open_snap)
    withdrawn = float(se.ledger_withdrawn)
    active = float(se.ledger_active_balance)
    piggy_total = withdrawn + active + open_float - dep     # total honest P&L
    so = str(se.stopped_out_at) if se.stopped_out_at is not None else None

    card = {
        "study": "XAU_PHASE0", "set": name, "symbol": SYMBOL, "deposit": dep,
        "window": [DATE_FROM.isoformat(), DATE_TO.isoformat()],
        "fetch_to": FETCH_TO.isoformat(),
        "recipe": {"mode": "fast_interleaved+kopilka", "stop_out": 50.0,
                   "swap": True, "commission": True, "delay_ms": [0, 0],
                   "leverage": 500, "real_spread": True, "candle_filter": False,
                   "vol_overlay_dropped": "VolBlockBothDirection (release5 lacks it)"},
        "survived": so is None,
        "stopped_out_at": so,
        "withdrawn": round(withdrawn, 2),
        "active_balance": round(active, 2),
        "open_floating": round(open_float, 2),
        "piggy_total": round(piggy_total, 2),
        "closed_cycles": len(closed),
        # honest monthly yield = what you actually pocket (swept) per month / deposit
        "withdrawn_per_month": round(withdrawn / MONTHS, 2),
        "yield_pct_per_month": round(withdrawn / MONTHS / dep * 100.0, 3),
        "total_pnl_pct_per_month": round(piggy_total / MONTHS / dep * 100.0, 3),
        "elapsed_sec": round(time.time() - t0, 1),
        "provenance": provenance.engine_fingerprint(engine="fast_interleaved"),
    }
    card = provenance.seal(card)
    path = _card_path(name, dep)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return name, dep, piggy_total, so, card["yield_pct_per_month"], card["elapsed_sec"]


def _wait_for_ram(min_avail_gb: float) -> None:
    """Politeness gate: a single gold worker needs ~6GB, and this study shares
    the box with the WF / kopilka / leverage streams. Block until the OS has at
    least min_avail_gb free so Phase 0 never OOMs the primary work; it simply
    accelerates once those streams free RAM. Resumable cards mean the pacing is
    invisible across restarts."""
    import psutil
    waited = 0
    while psutil.virtual_memory().available / 2**30 < min_avail_gb:
        if waited % 300 == 0:
            print(f"[phase0] RAM avail "
                  f"{psutil.virtual_memory().available/2**30:.1f}G < {min_avail_gb}G "
                  f"- waiting for the other streams...", flush=True)
        time.sleep(30)
        waited += 30


def run(workers: int, min_avail_gb: float) -> None:
    import multiprocessing as mp
    os.makedirs(OUT_DIR, exist_ok=True)
    pending = [(s, d) for s, d in combos() if not os.path.exists(_card_path(s, d))]
    if not pending:
        print("[phase0] nothing to do (all cards present)", flush=True)
        return
    # LPT: smallest deposits die earliest (fast); biggest survive (slow) -> run
    # the slow survivors first so they don't tail on an empty machine.
    pending.sort(key=lambda c: -c[1])

    if workers <= 1:
        # RAM-gated SERIAL mode: the safe default while the box is loaded. One
        # gold process at a time, started only when RAM is free.
        print(f"[phase0] {len(pending)} combos SERIAL, RAM-gated at {min_avail_gb}G",
              flush=True)
        _init_worker()
        for i, combo in enumerate(pending, 1):
            _wait_for_ram(min_avail_gb)
            name, dep, piggy, so, ypm, sec = _run_combo(combo)
            mark = f" SO@{so[:10]}" if so else " SURVIVED"
            print(f"[phase0] {name:14s} dep={dep:>9,} piggy={piggy:>+12.0f} "
                  f"yld/mo={ypm:>6.2f}%{mark} ({sec:.0f}s) [{i}/{len(pending)}]",
                  flush=True)
        print("[phase0] done", flush=True)
        return

    print(f"[phase0] {len(pending)} combos on {workers} workers", flush=True)
    with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
        done = 0
        for name, dep, piggy, so, ypm, sec in pool.imap_unordered(_run_combo, pending):
            done += 1
            mark = f" SO@{so[:10]}" if so else " SURVIVED"
            print(f"[phase0] {name:14s} dep={dep:>9,} piggy={piggy:>+12.0f} "
                  f"yld/mo={ypm:>6.2f}%{mark} ({sec:.0f}s) [{done}/{len(pending)}]",
                  flush=True)
    print("[phase0] done", flush=True)


def report() -> None:
    from python_bridge import provenance
    cards = {}
    for s, d in combos():
        p = _card_path(s, d)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            c = json.load(f)
        if provenance.CHECKSUM_FIELD in c and not provenance.verify_card(c):
            print(f"!! corrupt card {p}")
            continue
        cards[(s, d)] = c
    print(f"XAU PHASE 0 - {len(cards)}/{len(combos())} cards  "
          f"(window {DATE_FROM.date()}..{DATE_TO.date()}, {MONTHS:.0f} mo, KOPILKA)\n")
    hdr = "set".ljust(14) + "".join(f"{d//1000:>7}k" for d in DEPOSITS)
    print("=== SURVIVAL (piggy_total $; * = SURVIVED, x = stop-out) ===")
    print(hdr)
    for s in SETS:
        row = s.ljust(14)
        for d in DEPOSITS:
            c = cards.get((s, d))
            if not c:
                row += f"{'-':>8}"
                continue
            mark = "*" if c["survived"] else "x"
            row += f"{c['piggy_total']/1000:>7.0f}{mark}"
        print(row)
    print("\n=== HONEST YIELD (withdrawn %/mo of working deposit) ===")
    print(hdr)
    for s in SETS:
        row = s.ljust(14)
        for d in DEPOSITS:
            c = cards.get((s, d))
            row += (f"{c['yield_pct_per_month']:>8.2f}" if c else f"{'-':>8}")
        print(row)
    print("\n=== CAPITAL FLOOR (smallest surviving deposit) ===")
    for s in SETS:
        floor = None
        for d in DEPOSITS:
            c = cards.get((s, d))
            if c and c["survived"]:
                floor = d
                break
        if floor is None:
            print(f"  {s:14s}: NONE survived at tested deposits")
        else:
            c = cards[(s, floor)]
            print(f"  {s:14s}: floor ${floor:>9,}  ->  {c['yield_pct_per_month']:.2f}%/mo "
                  f"(${c['withdrawn_per_month']:,.0f}/mo banked)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=1,
                    help="1 (default) = RAM-gated serial (safe while the box is "
                         "loaded); >1 = pool (use once WF/kopilka/leverage free RAM)")
    ap.add_argument("--min-avail-gb", type=float, default=10.0,
                    help="serial gate: wait until at least this much RAM is free")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        report()
    else:
        run(args.workers, args.min_avail_gb)


if __name__ == "__main__":
    main()
