# -*- coding: utf-8 -*-
"""Add-on grids on a real hanging set (user task 2026-07-11).

Pass 1 (fast interleaved): run the set over the window, list hang
episodes (cycles >= --min-hours with >= 5 knees).
Pass 2 (portfolio, slow reference): around the worst episode, compare
BASELINE vs add-on variants (Старик's мультиторги: a second chart of the
same bot on the account, deferred to the hang-detection moment).

Hang threshold (ROADMAP F2 / scenario #2): --min-hours is a hand-picked
constant (default 96h, kept as the default here for backward
compatibility with existing invocations). Pass --percentile-threshold to
instead derive it PER SET from the very same pass-1 run: this set's own
80th-percentile classic (normally-closed, non-hung) cycle duration + 24h
buffer (python_bridge.addon_grids.percentile_hang_threshold). This is the
methodology the ROADMAP entry actually asks for real add-on decisions;
--min-hours remains available as an explicit override / quick manual probe.

Usage:
    python -X utf8 scripts/addon_experiment.py "<path.set>" [--symbol EURUSD]
        [--from 2025-01-01 --to 2025-08-30] [--min-hours 96]
        [--percentile-threshold [--percentile 80] [--buffer-hours 24]]
        [--episode N] [--max-days 30] [--list-only]
Cards: run_catalog/ADDON_EXP/<setname>_<episodeN>.json
"""
import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from python_bridge import provenance, symbol_spec, tick_cache  # noqa: E402
from python_bridge.addon_grids import (  # noqa: E402
    AddonVariant, find_hangs, percentile_hang_threshold, run_addon_experiment)
from python_bridge.engine.fills import ExecutionDelayModel  # noqa: E402
from python_bridge.engine.tick_core import GateTimers  # noqa: E402
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine  # noqa: E402
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast  # noqa: E402
from python_bridge.set_converter import convert_file  # noqa: E402

OUT_DIR = os.path.join(ROOT, "run_catalog", "ADDON_EXP")


def pass1_fast(conv, symbol, ticks, deposit, so):
    from python_bridge.addon_grids import candle_bars_from_ticks
    spec = symbol_spec.load(symbol)
    pip_size = tick_cache.load_pip_size(symbol)
    gates = GateTimers()
    bars = (candle_bars_from_ticks(ticks, conv.candle_filter_tf_minutes)
            if conv.short_settings.candles_for_open_first_order else None)

    def make(is_buy):
        base = conv.long_settings if is_buy else conv.short_settings
        extra = {} if symbol == "EURUSD" else {"point_size": spec.point}
        return VectorizedTickGridEngine(
            base, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False,
            first_order_bars=bars, **extra)

    se, le = make(False), make(True)
    sc, lc = run_interleaved_fast(se, le, ticks, account_guards=conv.guards,
                                  deposit=deposit, stop_out_level_percent=so)
    return sc, lc, se


def default_variants(episode) -> list[AddonVariant]:
    """The add-on recipes under test. counter = trade INTO the безоткат
    (Старик: расшивка = заработок в направлении движения); along = boost
    the hung side (усреднение-бустер, риск)."""
    counter = "sell" if episode.side == "long" else "buy"
    along = "buy" if episode.side == "long" else "sell"
    return [
        AddonVariant("same_set", {}),
        AddonVariant("tight", {"grid_step_scale": 0.6}),
        AddonVariant("flat_lots", {"multi_lots_level1": 0}),
        AddonVariant("counter_only", {}, sides=counter),
        AddonVariant("counter_tight", {"grid_step_scale": 0.6}, sides=counter),
        AddonVariant("along_only", {}, sides=along),
    ]


def materialize_overrides(conv, variant: AddonVariant) -> AddonVariant:
    """grid_step_scale pseudo-override -> concrete pips off the base set."""
    o = dict(variant.overrides)
    scale = o.pop("grid_step_scale", None)
    if scale is not None:
        o["grid_step"] = max(1, int(round(conv.short_settings.grid_step * scale)))
        o["take_proffit"] = max(1, int(round(conv.short_settings.take_proffit * scale)))
    return AddonVariant(variant.name, o, variant.sides)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("set_path")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--from", dest="date_from", default="2025-01-01")
    ap.add_argument("--to", dest="date_to", default="2025-08-30")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--so", type=float, default=50.0)
    ap.add_argument("--min-hours", type=float, default=96.0,
                    help="fixed hang-detection threshold in hours (ignored if "
                         "--percentile-threshold is passed)")
    ap.add_argument("--percentile-threshold", action="store_true",
                    help="derive the threshold from this set's own pass-1 "
                         "cycles instead of --min-hours (ROADMAP F2): "
                         "--percentile'th classic close duration + --buffer-hours")
    ap.add_argument("--percentile", type=float, default=80.0,
                    help="percentile of classic close durations (with --percentile-threshold)")
    ap.add_argument("--buffer-hours", type=float, default=24.0,
                    help="hours added on top of the percentile (with --percentile-threshold)")
    ap.add_argument("--episode", type=int, default=0, help="index into the hang list")
    ap.add_argument("--max-days", type=float, default=30.0,
                    help="cap the pass-2 slice N days after detection")
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--non-strict", action="store_true")
    args = ap.parse_args()

    conv = convert_file(args.set_path, strict=not args.non_strict)
    if conv.final_grid_date is not None:
        # historical sets carry a FinalGridDate in the past - the engine
        # would (correctly) refuse to trade the 2025 window; the hang
        # experiment re-dates the strategy, not the archive
        print(f"[addon] lifting FinalGridDate {conv.final_grid_date} (archive artifact)",
              flush=True)
        conv.short_settings = dataclasses.replace(conv.short_settings, final_stop_trading=None)
        conv.long_settings = dataclasses.replace(conv.long_settings, final_stop_trading=None)
    ticks = tick_cache.load_or_fetch_mmap(
        args.symbol, datetime.fromisoformat(args.date_from),
        datetime.fromisoformat(args.date_to), require_cache=True)
    print(f"[addon] set={os.path.basename(args.set_path)} {args.symbol} "
          f"{args.date_from}..{args.date_to} ({len(ticks) / 1e6:.1f}M ticks)", flush=True)

    t0 = time.time()
    sc, lc, se = pass1_fast(conv, args.symbol, ticks, args.deposit, args.so)
    if args.percentile_threshold:
        try:
            min_hours = percentile_hang_threshold(
                sc + lc, percentile=args.percentile, buffer_hours=args.buffer_hours)
            print(f"[addon] percentile threshold: {args.percentile:.0f}th pct classic close "
                  f"+ {args.buffer_hours:.0f}h buffer = {min_hours:.1f}h "
                  f"(overrides --min-hours {args.min_hours})", flush=True)
        except ValueError as e:
            # no classic (normally-closed) cycles in this window - fall back
            # to the fixed threshold rather than aborting the run
            print(f"[addon] percentile threshold unavailable ({e}); "
                  f"falling back to --min-hours {args.min_hours}", flush=True)
            min_hours = args.min_hours
    else:
        min_hours = args.min_hours
    hangs = find_hangs(sc, lc, min_hours=min_hours)
    print(f"[addon] pass1 {time.time() - t0:.0f}s: {len(sc) + len(lc)} cycles, "
          f"{len(hangs)} hangs >= {min_hours:.1f}h"
          + (f", SO@{se.stopped_out_at}" if se.stopped_out_at is not None else ""), flush=True)
    for i, h in enumerate(hangs[:25]):
        print(f"  [{i}] {h.side:>5} open {str(h.open_time)[:16]} "
              f"{h.lifetime_hours / 24:.1f}d levels={h.levels} profit={h.profit:+.0f} "
              f"{h.close_reason or 'OPEN'}", flush=True)
    # deadly cycles regardless of thresholds - the episodes an add-on
    # would have to SURVIVE, not just monetize
    deadly = [(s, c) for s, cs in (("short", sc), ("long", lc)) for c in cs
              if c.close_reason in ("stop_out", "guard_close_all", "bite", "fuse")]
    for s, c in deadly:
        print(f"  [deadly] {s:>5} open {str(c.open_time)[:16]} "
              f"{c.lifetime_hours / 24:.1f}d levels={c.levels} profit={c.profit:+.0f} "
              f"{c.close_reason}", flush=True)
    if args.list_only or not hangs:
        return

    ep = hangs[args.episode]
    variants = [materialize_overrides(conv, v) for v in default_variants(ep)]
    print(f"[addon] pass2 on episode [{args.episode}]: {len(variants)} variants, "
          f"slice cap {args.max_days}d after detection", flush=True)
    t1 = time.time()
    card = run_addon_experiment(
        conv, args.symbol, ticks, ep, variants, deposit=args.deposit,
        stop_out_level_percent=args.so, max_days_after_detected=args.max_days)
    card["set"] = os.path.basename(args.set_path)
    card["generated_at"] = datetime.utcnow().isoformat() + "Z"
    card["provenance"] = provenance.engine_fingerprint(engine="portfolio_addon")
    card = provenance.seal(card)
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"{os.path.splitext(os.path.basename(args.set_path))[0][:40]}"
                                f"_ep{args.episode}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    print(f"[addon] pass2 {time.time() - t1:.0f}s -> {out}", flush=True)

    b = card["baseline"]
    print(f"\nBASELINE: pnl {b['closed_pnl']:+.0f} (float {b['open_floating_at_end']:+.0f}) "
          f"minML {b['min_margin_level_percent']}% "
          f"{'SO@' + b['stopped_out_at'] if b['stopped_out_at'] else ''}")
    hdr = f"{'variant':<16}{'pnl':>9}{'float':>9}{'dPnl':>9}{'minML%':>9}{'dML':>8}{'addon pnl':>10}{'SO':>4}"
    print(hdr)
    print("-" * len(hdr))
    for name, v in card["variants"].items():
        so_mark = "!" if v["stopped_out_at"] else ""
        print(f"{name:<16}{v['closed_pnl']:>+9.0f}{v['open_floating_at_end']:>+9.0f}"
              f"{v['vs_baseline']['pnl_delta']:>+9.0f}{v['min_margin_level_percent'] or 0:>9.0f}"
              f"{v['vs_baseline']['min_margin_delta'] or 0:>+8.0f}"
              f"{v['addon']['closed_pnl']:>+10.0f}{so_mark:>4}")


if __name__ == "__main__":
    main()
