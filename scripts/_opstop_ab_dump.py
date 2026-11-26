# -*- coding: utf-8 -*-
"""A/B dump for the op_stop sparse-skip fix (2026-08-02): run a battery of
ladder-heavy real-data windows and dump EVERY cycle field + engine end
state to JSON, to be diffed bit-exact between the pre-fix and post-fix
engine (git stash A/B). Temporary validation tool."""
from __future__ import annotations

import dataclasses
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from python_bridge import symbol_spec, tick_cache  # noqa: E402
from python_bridge.set_converter import convert_file  # noqa: E402
from python_bridge.engine.fills import ExecutionDelayModel  # noqa: E402
from python_bridge.engine.tick_core import GateTimers  # noqa: E402
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine  # noqa: E402
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast  # noqa: E402

SYMBOL = "XAUUSD"
CACHE_FROM = datetime(2022, 6, 1)
CACHE_TO = datetime(2026, 7, 28)

# (set, mode, side, start, months, deposit) - windows chosen to exercise
# ladders: 2022-06 buy churn, 2024 rally, 2025 window, interleaved+kopilka
BATTERY = [
    ("xau6", "single", "buy", "2022-06-01", 3.0, None),
    ("xau6", "single", "sell", "2022-06-01", 3.0, None),
    ("xau2", "single", "buy", "2024-02-01", 3.0, None),
    ("xau8_50000", "single", "buy", "2025-01-01", 3.0, None),
    ("xau6", "inter", None, "2024-02-01", 2.0, 1_000_000.0),
    ("xau6", "inter", None, "2022-06-01", 2.0, 50_000.0),
    ("xau3", "inter", None, "2025-03-01", 2.0, 100_000.0),
]


def cyc_row(c):
    return {k: (str(v) if isinstance(v, (np.datetime64,)) else v)
            for k, v in dataclasses.asdict(c).items()}


def main() -> None:
    out_path = sys.argv[1]
    spec = symbol_spec.load(SYMBOL)
    pip = tick_cache.load_pip_size(SYMBOL)
    full = tick_cache.load_or_fetch_mmap(SYMBOL, CACHE_FROM, CACHE_TO, require_cache=True)
    t_all = full["time"].values

    out = {}
    for name, mode, side, start_s, months, dep in BATTERY:
        conv = convert_file(os.path.join(ROOT, "sets", "xau_study", name + ".set"),
                            strict=False)
        start = np.datetime64(start_s)
        end = start + np.timedelta64(int(months * 30.44 * 86400), "s")
        lo = int(np.searchsorted(t_all, start))
        hi = int(np.searchsorted(t_all, end))
        ticks = tick_cache.TickArrays(t_all[lo:hi], full["bid"].values[lo:hi],
                                      full["ask"].values[lo:hi])
        final = t_all[hi - 1]
        gates = GateTimers()

        def make(is_buy, want_curve):
            base = conv.long_settings if is_buy else conv.short_settings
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
                first_order_bars=None, collect_float_curve=want_curve,
                point_size=spec.point,
            )

        key = f"{name}_{mode}_{side}_{start_s}_{months}"
        if mode == "single":
            eng = make(side == "buy", True)
            cycles = eng.run(ticks)
            # the floating curve itself, sampled at fixed strides - catches
            # any skip-induced divergence in the segments representation
            fs = eng.floating_segments
            samp = []
            if fs is not None and hi > lo:
                idxs = list(range(0, hi - lo, max(1, (hi - lo) // 997)))
                vals = [float(eng.ffill_floating(k, k + 1)[0]) for k in idxs]
                samp = [round(v, 6) for v in vals]
            out[key] = {"cycles": [cyc_row(c) for c in cycles],
                        "float_samples": samp}
        else:
            se, le = make(False, False), make(True, False)
            sc, lc = run_interleaved_fast(
                se, le, ticks, account_guards=conv.guards, deposit=dep,
                stop_out_level_percent=50.0, ledger_sweep=True)
            out[key] = {
                "cycles_s": [cyc_row(c) for c in sc],
                "cycles_l": [cyc_row(c) for c in lc],
                "withdrawn": repr(float(se.ledger_withdrawn)),
                "active": repr(float(se.ledger_active_balance)),
                "so": str(se.stopped_out_at),
            }
        ncyc = len(out[key].get("cycles", [])) or (
            len(out[key].get("cycles_s", [])) + len(out[key].get("cycles_l", [])))
        print(f"[ab] {key}: {ncyc} cycles", flush=True)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, sort_keys=True, indent=0)
    print(f"[ab] wrote {out_path}", flush=True)


if __name__ == "__main__":
    main()
