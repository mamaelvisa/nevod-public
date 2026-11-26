# -*- coding: utf-8 -*-
"""Runs cost_probe.ex5 in the MT5 tester and decodes what the tester
ACTUALLY charges per deal (commission/swap) on a symbol - ground truth for
calibrating the py cost model on crosses (task #39: on the two JPY jobs the
model predicted ~1.7-2.3x the tester's booked costs; per-deal data settles
whether the discrepancy is rate, basis (per-deal vs round-trip), or
conversion).

The probe EA opens: a 7-night BUY 0.10 (covers a Wednesday triple), a
7-night SELL 0.10, then three instant 0.50 round-trips - and dumps every
deal's DEAL_COMMISSION / DEAL_SWAP / DEAL_PROFIT into the standard result
file. This script sends the pass via tester_control, then prints the deal
table and the implied rates next to the py model's prediction.

Usage: python scripts/probe_mt5_costs.py CHFJPY [--from 2024-11-25 --to 2024-12-20]
"""
import argparse
import os
import sys
import time
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import symbol_spec, tick_cache  # noqa: E402
from python_bridge.basket_builder import conversion_rule_for_currency  # noqa: E402
from python_bridge.optimize_supervisor_config import run_backtest_pass  # noqa: E402

CONTRACT = 100_000.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol")
    ap.add_argument("--date-from", default="2024-11-25")
    ap.add_argument("--date-to", default="2024-12-20")
    a = ap.parse_args()

    d1 = datetime.strptime(a.date_from, "%Y-%m-%d")
    d2 = datetime.strptime(a.date_to, "%Y-%m-%d")
    seq = int(time.time())
    result = run_backtest_pass(
        seq, "cost_probe", a.symbol, "H1", d1, d2,
        replay_file_name="", raw_tester_inputs="",
        deposit=10000.0, leverage=500, model=4, timeout_sec=900,
    )

    spec = symbol_spec.load(a.symbol)
    rule = conversion_rule_for_currency(spec.currency_profit)
    conv_symbol, inverse = rule if rule else (None, False)
    conv_df = tick_cache.load_or_fetch(conv_symbol, d1, d2, require_cache=True) \
        if conv_symbol else None
    if conv_df is not None:
        conv_t = conv_df["time"].values
        conv_mid = (conv_df["bid"].values + conv_df["ask"].values) / 2.0

    def conv_at(tstr):
        if conv_df is None:
            return 1.0
        t = np.datetime64(tstr.replace(".", "-", 2).replace(" ", "T"))
        j = int(np.clip(np.searchsorted(conv_t, t, side="right") - 1, 0, len(conv_mid) - 1))
        r = conv_mid[j]
        return (1.0 / r) if inverse else r

    print(f"\n=== {a.symbol} tester cost probe {a.date_from}..{a.date_to} ===")
    print(f"trades={result.get('trades')} profit={result.get('profit')} "
          f"tick_value_now={result.get('tick_value_now')} contract={result.get('contract')}")
    comm_pct = spec.commission_settings().percent_of_notional
    print(f"{'time':<20}{'ty':<3}{'en':<3}{'vol':>5}{'price':>10}{'comm':>10}{'swap':>10}"
          f"{'profit':>9}{'  model_comm':>12}{'  notionalUSD':>13}")
    for d in result.get("deals", []):
        if d.get("type") not in (0, 1):
            continue  # skip balance rows
        notional = float(d["vol"]) * CONTRACT * float(d["price"]) * conv_at(d["t"])
        model_comm = -notional * comm_pct / 100.0
        print(f"{d['t']:<20}{d['type']:<3}{d['entry']:<3}{d['vol']:>5}{d['price']:>10}"
              f"{d['comm']:>10}{d['swap']:>10}{d['profit']:>9}{model_comm:>12.4f}{notional:>13.0f}")
    print(f"\nspec: swap_long={spec.swap_long} swap_short={spec.swap_short} "
          f"point={spec.point} comm_pct_per_deal={comm_pct}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
