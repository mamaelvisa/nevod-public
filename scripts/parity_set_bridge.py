# -*- coding: utf-8 -*-
"""Parity gate for python_bridge/set_bridge.py: prove that a .set run through the
BRIDGE (config_dict_from_conversion -> run_one_trial static_mode) is byte-for-byte
the same as the DIRECT run (run_interleaved_fast on the converter's EngineSettings)
- the trust gate before any study dispatches bridged sets. Symbol-independent
mapping, so a fast FX set on EURUSD proves it for XAUUSD too.

  python -X utf8 scripts/parity_set_bridge.py [SET] [SYMBOL] [FROM] [TO]
"""
from __future__ import annotations

import dataclasses
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from datetime import datetime

import numpy as np

from python_bridge import symbol_spec, tick_cache
from python_bridge.set_converter import convert_file
from python_bridge.set_bridge import config_dict_from_conversion
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.tick_core import GateTimers
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
from python_bridge.loadtest.supervisor_worker import run_one_trial

SET = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    "sets", "Сеты с рабочего стола", "eurusd_test.set")
SYMBOL = sys.argv[2] if len(sys.argv) > 2 else "EURUSD"
FROM = datetime.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else datetime(2025, 1, 1)
TO = datetime.fromisoformat(sys.argv[4]) if len(sys.argv) > 4 else datetime(2025, 4, 1)
DEPOSIT = 10000.0


def direct() -> dict:
    conv = convert_file(SET, strict=False)
    spec = symbol_spec.load(SYMBOL)
    pip = tick_cache.load_pip_size(SYMBOL)
    ticks = tick_cache.load_or_fetch(SYMBOL, FROM, TO)
    final = np.datetime64(TO.isoformat())
    gates = GateTimers()

    def make(is_buy):
        s = dataclasses.replace(conv.long_settings if is_buy else conv.short_settings,
                                candles_for_open_first_order=0, final_stop_trading=final)
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            s.open_first_order = False
            s.open_positions = False
        extra = {} if SYMBOL == "EURUSD" else {"point_size": spec.point}
        return VectorizedTickGridEngine(
            s, pip_size=pip, contract_size=spec.usd_per_unit_per_lot, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False, **extra)

    se, le = make(False), make(True)
    sc, lc = run_interleaved_fast(se, le, ticks, account_guards=conv.guards,
                                  deposit=DEPOSIT, stop_out_level_percent=50.0, ledger_sweep=True)
    closed = [c for c in sc + lc if c.closed]
    op = [c for c in sc + lc if not c.closed]
    return {
        "closed_profit": round(sum(c.profit for c in closed), 2),
        "open_floating": round(sum(c.profit for c in op), 2),
        "cycles": len(closed),
        "withdrawn": round(float(se.ledger_withdrawn), 2),
        "active_balance": round(float(se.ledger_active_balance), 2),
        "stopped_out_at": str(se.stopped_out_at) if se.stopped_out_at is not None else None,
    }


def bridged() -> dict:
    conv = convert_file(SET, strict=False)
    cfg = config_dict_from_conversion(conv, SYMBOL)
    cfg["candles_for_open_first_order"] = 0
    cfg.pop("symbol", None)   # run_one_trial injects symbol itself (positional)
    r = run_one_trial(
        cfg, SYMBOL, FROM, TO, reference_deposit=DEPOSIT, grace_period_days=0,
        check_stop_out=True, truncate_at_stop_out=False, account_leverage=500,
        stop_out_level_percent=50.0, use_ledger_sweep=True, enable_swap=True,
        enable_commission=True, delay_min_ms=0, delay_max_ms=0,
        static_mode=True, use_interleaved=True, conversion_mode="static")
    m = r.get("metrics", r) if isinstance(r, dict) else {}
    return m, r


def main() -> None:
    print(f"parity: set={os.path.basename(SET)} symbol={SYMBOL} {FROM.date()}..{TO.date()}\n")
    d = direct()
    print("DIRECT (run_interleaved_fast on converter Settings):")
    for k, v in d.items():
        print(f"  {k:16s} {v}")
    m, full = bridged()
    print("\nBRIDGE (run_one_trial static_mode, metrics keys):")
    for k in sorted(m):
        print(f"  {k:28s} {m[k]}")
    # the invariants that must match to the cent
    print("\n=== PARITY CHECK ===")
    checks = [
        ("closed_profit", d["closed_profit"], m.get("net_profit")),
        ("net_liq", round(d["closed_profit"] + d["open_floating"], 2), m.get("net_profit_liquidation")),
        ("cycles/trades", d["cycles"], m.get("trades") or m.get("cycles")),
        ("stopped_out_at", d["stopped_out_at"], m.get("stop_out")),
        ("withdrawn", d["withdrawn"], m.get("withdrawn_profit")),
    ]
    ok = True
    for name, a, b in checks:
        match = (a == b) or (isinstance(a, float) and isinstance(b, (int, float)) and abs(a - b) < 0.01)
        ok = ok and match
        print(f"  {'OK ' if match else 'XX '} {name:16s} direct={a}  bridge={b}")
    print("\nPARITY", "PASSED" if ok else "FAILED (diff above -> mapping gap)")


if __name__ == "__main__":
    main()
