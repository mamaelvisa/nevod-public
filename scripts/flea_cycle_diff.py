# -*- coding: utf-8 -*-
"""Cycle-level py-vs-real diff for the GBPJPY flea verification set (task #105).

Runs the CURRENT engine through the EA-faithful path (run_interleaved +
shared GateTimers + account_guards - vol_gate_noise_study.py's harness) and
diffs per-cycle against the saved real MT5 cycles
(scripts/_flea_gbpjpy_real.json - the 2026-07-18 dispatch, window
2025-01-01..2025-02-01 +5d grace).

  python scripts/flea_cycle_diff.py [--json OUT]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from python_bridge import symbol_spec, tick_cache  # noqa: E402
from python_bridge.basket_builder import conversion_rule_for_currency  # noqa: E402
from python_bridge.engine.fills import ExecutionDelayModel  # noqa: E402
from python_bridge.engine.portfolio import ConversionFeed, PortfolioLeg, run_portfolio  # noqa: E402
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved  # noqa: E402
from python_bridge.set_converter import convert_file  # noqa: E402

SET_PATH = os.path.join(
    ROOT, "sets_tlap_2738",
    "62929_unknown__EA-Setka_v1.43_19_gbpJPY_2017.01.09-2018.02.23_Grid12_Mult1.1_TP200_Down11940_Denya.set",
)
SYMBOL = "GBPJPY"
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 2, 1)
GRACE_DAYS = 5
REAL_CYCLES_PATH = os.path.join(SCRIPTS_DIR, "_flea_gbpjpy_real.json")


def _t(s):
    s = s.strip()
    if len(s) > 4 and s[4] == ".":
        s = s[:10].replace(".", "-") + s[10:]
    return datetime.fromisoformat(s.split("+")[0])


def run_python_side(use_conversion: bool = True):
    """use_conversion=True (default): the FULL-fidelity money path - a
    single-leg run_portfolio() with the profit-currency ConversionFeed
    (USDJPY for GBPJPY's JPY profits) and the margin-currency feed (GBPUSD)
    driving engines built in NATIVE contract units, exactly like the
    verified MultiCur basket path (ENGINE_PARITY §8.3). This is what closes
    §8.1's static-conversion residual (+3.52% on this set). False: the old
    static-usd_per_unit_per_lot run_interleaved path, kept for A/B."""
    conv = convert_file(SET_PATH, strict=True)
    final = np.datetime64(DATE_TO.isoformat())
    conv.short_settings.final_stop_trading = final
    conv.long_settings.final_stop_trading = final

    spec = symbol_spec.load(SYMBOL)
    pip_size = tick_cache.load_pip_size(SYMBOL)
    fetch_to = DATE_TO + timedelta(days=GRACE_DAYS)
    ticks = tick_cache.load_or_fetch(SYMBOL, DATE_FROM, fetch_to)

    rule = conversion_rule_for_currency(spec.currency_profit) if use_conversion else None
    native_units = rule is not None
    contract = spec.contract_size if native_units else spec.usd_per_unit_per_lot

    first_order_bars = None
    if conv.short_settings.candles_for_open_first_order:
        tf_min = conv.candle_filter_tf_minutes
        bar_time = ticks["time"].dt.floor(f"{tf_min}min")
        agg = ticks.groupby(bar_time)["bid"].agg(["first", "max", "min", "last"])
        first_order_bars = pd.DataFrame({
            "time": agg.index.values,
            "open": agg["first"].to_numpy(), "high": agg["max"].to_numpy(),
            "low": agg["min"].to_numpy(), "close": agg["last"].to_numpy(),
        })

    gates = GateTimers()

    def make(is_buy):
        settings = conv.long_settings if is_buy else conv.short_settings
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            settings.open_first_order = False
            settings.open_positions = False
        return TickGridEngine(
            settings, pip_size=pip_size, contract_size=contract, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            first_order_bars=first_order_bars, margin_hedged=spec.margin_hedged or None,
            point_size=spec.point,
            trade_closed_windows=symbol_spec.trade_closed_windows(spec),
        )

    short_eng, long_eng = make(False), make(True)
    t0 = time.time()
    if native_units:
        conv_symbol, inverse = rule
        feed = ConversionFeed(
            ticks=tick_cache.load_or_fetch(conv_symbol, DATE_FROM, fetch_to), inverse=inverse)
        margin_feed = None
        margin_rule = conversion_rule_for_currency(spec.currency_margin)
        if margin_rule is not None:
            m_symbol, m_inverse = margin_rule
            margin_feed = ConversionFeed(
                ticks=tick_cache.load_or_fetch(m_symbol, DATE_FROM, fetch_to), inverse=m_inverse)
        leg = PortfolioLeg(
            symbol=SYMBOL, short_engine=short_eng, long_engine=long_eng, ticks=ticks,
            account_guards=conv.guards, conversion=feed, margin_conversion=margin_feed)
        short_cycles, long_cycles = run_portfolio(
            [leg], deposit=10000.0, stop_out_level_percent=50.0)[0]
        print(f"[python] single-leg portfolio run (conversion feeds: {rule[0]}"
              f"{' + ' + margin_rule[0] if margin_rule else ''}): {time.time()-t0:.1f}s")
    else:
        short_cycles, long_cycles = run_interleaved(
            short_eng, long_eng, ticks, account_guards=conv.guards, deposit=10000.0,
            stop_out_level_percent=50.0)
        print(f"[python] interleaved run (static conversion): {time.time()-t0:.1f}s")

    out = []
    for is_buy, cycles in ((True, long_cycles), (False, short_cycles)):
        for c in cycles:
            out.append({
                "direction": 1 if is_buy else -1,
                "levels": c.levels,
                "closed": c.closed,
                "open_time": str(np.datetime64(c.open_time, "s")) if c.open_time is not None else None,
                "close_time": str(np.datetime64(c.close_time, "s")) if (c.closed and c.close_time is not None) else None,
                "profit": round(float(c.profit), 2),
            })
    out.sort(key=lambda r: r["open_time"] or "9999")
    return out


def match_and_report(py_cycles):
    real = json.load(open(REAL_CYCLES_PATH))["cycles"]
    tol = timedelta(minutes=5)
    total_gap = {"1": 0.0, "-1": 0.0}
    print(f"\n{'dir':>4} {'real open':>19} {'py open':>19} {'lvl r/p':>8} "
          f"{'real close':>19} {'py close':>19} {'profit r/p':>18} {'d$':>8}")
    for direction in (1, -1):
        r_list = [c for c in real if c["direction"] == direction]
        p_list = [c for c in py_cycles if c["direction"] == direction]
        used = set()
        for rc in r_list:
            r_open = _t(rc["open_time"])
            best = None
            for j, pc in enumerate(p_list):
                if j in used or pc["open_time"] is None:
                    continue
                d = abs(datetime.fromisoformat(pc["open_time"]) - r_open)
                if d <= tol and (best is None or d < best[1]):
                    best = (j, d)
            if best is None:
                print(f"{direction:>4} {rc['open_time']:>19} {'R-ONLY':>19} {rc['levels']:>4}/-  "
                      f"{rc.get('close_time') or '-':>19} {'':>19} {rc['profit']:>8}/-")
                total_gap[str(direction)] += rc["profit"]
                continue
            used.add(best[0])
            pc = p_list[best[0]]
            d_profit = rc["profit"] - pc["profit"]
            total_gap[str(direction)] += d_profit
            mark = "" if rc["levels"] == pc["levels"] else "  <-- levels"
            close_match = ""
            if rc.get("close_time") and pc.get("close_time"):
                dc = abs(_t(rc["close_time"]) - datetime.fromisoformat(pc["close_time"]))
                close_match = "" if dc <= tol else f"  <-- close {dc}"
            print(f"{direction:>4} {rc['open_time']:>19} {pc['open_time']:>19} "
                  f"{rc['levels']:>4}/{pc['levels']:<3} {rc.get('close_time') or '-':>19} "
                  f"{pc.get('close_time') or 'open':>19} {rc['profit']:>8}/{pc['profit']:<8} "
                  f"{d_profit:>+8.2f}{mark}{close_match}")
        for j, pc in enumerate(p_list):
            if j not in used:
                print(f"{direction:>4} {'P-ONLY':>19} {pc['open_time']:>19} -/{pc['levels']:<3} "
                      f"{'':>19} {pc.get('close_time') or 'open':>19} -/{pc['profit']:<8} "
                      f"{-pc['profit']:>+8.2f}")
                total_gap[str(direction)] -= pc["profit"]

    real_total = sum(c["profit"] for c in real)
    py_total = sum(c["profit"] for c in py_cycles)
    print(f"\nreal total: {real_total:.2f}  py total: {py_total:.2f}  "
          f"gap: {real_total - py_total:+.2f} ({100*(real_total-py_total)/abs(real_total):+.2f}%)")
    print(f"gap by side: BUY {total_gap['1']:+.2f}, SELL {total_gap['-1']:+.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--static", action="store_true",
                    help="old static-conversion run_interleaved path (A/B reference)")
    args = ap.parse_args()
    py_cycles = run_python_side(use_conversion=not args.static)
    if args.json:
        json.dump(py_cycles, open(args.json, "w"), indent=1)
    match_and_report(py_cycles)


if __name__ == "__main__":
    main()
