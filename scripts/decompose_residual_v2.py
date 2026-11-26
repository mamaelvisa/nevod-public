# -*- coding: utf-8 -*-
"""Residual decomposition v2 (task #39) - position-exact.

v1's flat-boundary deal segmentation mis-paired deals on dense seconds
(MT5 "costs" came out +4914 - impossible). v2 uses POSITION-EXACT sources:

MT5 price part - from the tester's own close events, each self-contained:
  'take profit triggered #T buy LOT SYM OPEN tp: CLOSE [#O sell ...]'
    -> per-position price P&L = (CLOSE-OPEN)*LOT*contract (sign by side),
       converted at the LINE's tester time via the dense conversion cache.
  Remaining closes (close-module/guard) are paired through the ticket
  ledger built from open deals ('deal #D side lot SYM at P done (based on
  order #T)') + '[Инфо] Пробую закрыть ордер №T' + the following deal.
  Coverage is REPORTED - no silent gaps.
MT5 costs = final profit - price total (the tester books swap+commission
  into the balance; no other component exists).

py - ONE cost-on run with NEVOD_COST_STATS=1: payload.cost_stats carries
  the exact charged swap/commission; price = final - costs. Same chain as
  the campaign run (env is diagnostic-only; final is cross-checked).

Usage: python scripts/decompose_residual_v2.py CHFJPY_s4 CHFJPY USDJPY --wall-from 17:45
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import symbol_spec, tick_cache  # noqa: E402
from python_bridge.engine.costs import _rollover_weights  # noqa: E402
from year_verify_campaign import _py_liquidation, load_state  # noqa: E402

CONTRACT = 100_000.0
CAPTURE = os.path.join(ROOT, "scratch", "decomp", "agent_full.raw")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("symbol")
    ap.add_argument("conv")
    ap.add_argument("--wall-from", default="17:45")
    ap.add_argument("--parse-only", action="store_true",
                    help="validate the MT5 close-ledger parse without the py payload")
    a = ap.parse_args()

    txt = open(CAPTURE, "rb").read().decode("utf-16", errors="replace")
    wall_ok = re.compile(rf"^CS\t0\t(\d\d:\d\d)")

    def wall(l):
        m = wall_ok.match(l)
        return m.group(1) if m else None

    sym = re.escape(a.symbol)
    # The TP/SL journal line echoes the ORDER price everywhere (both after
    # 'tp:' and inside the bracket) - the ACTUAL fill on a gap tick is only
    # in the 'deal ... done (based on order #O)' line that follows, paired
    # here via the bracket's order ticket. ~half the closes fill better than
    # tp on these passes (+10k/+7k JPY over the year) - using the echoed
    # price systematically understates the MT5 price part.
    tp_re = re.compile(
        rf"(\d{{4}}\.\d\d\.\d\d \d\d:\d\d:\d\d)\s+(?:take profit|stop loss) triggered #(\d+) (buy|sell) ([\d.]+) {sym} "
        rf"([\d.]+) (?:sl: [\d.]+ )?tp: [\d.]+ \[#(\d+) (?:buy|sell) [\d.]+ {sym} at [\d.]+\]")
    open_re = re.compile(
        rf"(\d{{4}}\.\d\d\.\d\d \d\d:\d\d:\d\d)\s+deal #\d+ (buy|sell) ([\d.]+) {sym} at ([\d.]+) done \(based on order #(\d+)\)")
    # 'market buy 0.01 CHFJPY, close #129 (177.488 / 177.503)' - the tester's
    # own position-close event: fill = ask for a buy-close, bid for a sell-close
    mkt_close_re = re.compile(
        rf"(\d{{4}}\.\d\d\.\d\d \d\d:\d\d:\d\d)\s+market (buy|sell) ([\d.]+) {sym}, close #(\d+) "
        rf"\(([\d.]+) / ([\d.]+)\)")

    conv_df = tick_cache.load_or_fetch(a.conv, datetime(2024, 7, 1), datetime(2025, 7, 6),
                                       require_cache=True)
    conv_t = conv_df["time"].values
    conv_mid = (conv_df["bid"].values + conv_df["ask"].values) / 2.0

    def usd(native_quote, t):
        j = int(np.clip(np.searchsorted(conv_t, t, side="right") - 1, 0, len(conv_mid) - 1))
        return native_quote / conv_mid[j]

    ledger = {}          # order ticket -> (side, lot, open_price, open_time)
    price_usd_total = 0.0
    tp_closes = mod_closes = 0
    unmatched = 0
    lot_nights = 0.0     # MT5-chain trading-night exposure (Wed x3), for the
    total_lots = 0.0     # swap-vs-commission split of the costs residual
    tp_no_ledger = 0
    swap_est = 0.0       # py's own swap formula applied to the exact MT5 chain
    model_comm = 0.0     # py's commission model applied to the exact MT5 chain
    spec = symbol_spec.load(a.symbol)
    comm_pct = spec.commission_settings().percent_of_notional / 100.0

    def _conv_at(t):
        j = int(np.clip(np.searchsorted(conv_t, t, side="right") - 1, 0, len(conv_mid) - 1))
        return conv_mid[j]

    def _close_position(oside, lot, oprice, otime, cprice, ctime):
        nonlocal lot_nights, total_lots, swap_est, model_comm
        pts = spec.swap_long if oside == "buy" else spec.swap_short
        pos_swap = 0.0
        for roll, wgt in _rollover_weights(str(otime), str(ctime)):
            r = np.datetime64(roll.to_datetime64())
            lot_nights += lot * wgt
            pos_swap += lot * pts * spec.point * (CONTRACT / _conv_at(r)) * wgt
        # the tester books cents: commission rounded per DEAL, swap per
        # position (probe-verified on CHFJPY/CADJPY 2024-12, cost_probe.mq5)
        swap_est += round(pos_swap, 2)
        total_lots += lot
        model_comm -= (round(comm_pct * lot * CONTRACT * oprice / _conv_at(otime), 2)
                       + round(comm_pct * lot * CONTRACT * cprice / _conv_at(ctime), 2))

    pending_tp = {}      # close-order ticket -> (pos ticket, side, lot, open_price)

    for l in txt.splitlines():
        w = wall(l)
        if w is None or w < a.wall_from:
            continue
        m = tp_re.search(l)
        if m:
            pending_tp[m.group(6)] = (m.group(2), m.group(3), float(m.group(4)), float(m.group(5)))
            continue
        m = mkt_close_re.search(l)
        if m:
            t, deal_side, lot, ticket, bid, ask = m.groups()
            if ticket in ledger:
                oside, olot, oprice, otime = ledger.pop(ticket)
                # closing deal direction is opposite to the position: buy-close
                # fills at ask, sell-close at bid
                cl = float(ask) if deal_side == "buy" else float(bid)
                ts = np.datetime64(t.replace(".", "-", 2).replace(" ", "T"))
                native = (cl - oprice) * olot * CONTRACT * (1 if oside == "buy" else -1)
                price_usd_total += usd(native, ts)
                mod_closes += 1
                _close_position(oside, olot, oprice, otime, cl, ts)
            else:
                unmatched += 1
            continue
        m = open_re.search(l)
        if m:
            t, dside, dlot, dprice, order_tk = m.groups()
            ts = np.datetime64(t.replace(".", "-", 2).replace(" ", "T"))
            tp = pending_tp.pop(order_tk, None)
            if tp is not None:
                # this deal IS a TP/SL close - dprice is the ACTUAL fill
                pos_tk, side, lot, op = tp
                cl = float(dprice)
                native = (cl - op) * lot * CONTRACT * (1 if side == "buy" else -1)
                price_usd_total += usd(native, ts)
                tp_closes += 1
                entry = ledger.pop(pos_tk, None)
                if entry is not None:
                    _close_position(side, lot, op, entry[3], cl, ts)
                else:
                    tp_no_ledger += 1
                continue
            ledger.setdefault(order_tk, (dside, float(dlot), float(dprice), ts))

    st = load_state()
    mt5_final = st["mt5_results"][a.key]["result"]["profit"]
    mt5_costs = mt5_final - price_usd_total

    if a.parse_only:
        print(f"=== {a.key} parse-only ===")
        print(f"MT5: final {mt5_final:+9.2f} = price {price_usd_total:+9.2f} + costs {mt5_costs:+8.2f}"
              f"   [{tp_closes} TP-closes, {mod_closes} module-closes, {unmatched} unmatched, "
              f"{tp_no_ledger} tp-no-ledger]")
        print(f"MT5 chain exposure: lot_nights {lot_nights:.2f}, total closed lots {total_lots:.2f}")
        print(f"MT5 costs split (py formulas on the EXACT MT5 chain): swap_est {swap_est:+.2f}, "
              f"model_comm {model_comm:+.2f}, model total {swap_est + model_comm:+.2f} "
              f"vs actual residual {mt5_costs:+.2f}")
        print(f"  -> implied MT5 commission {mt5_costs - swap_est:+.2f} "
              f"(model/actual factor {model_comm / (mt5_costs - swap_est):.3f})")
        return 0

    costs_payload = json.loads(open(os.path.join(ROOT, "scratch", "decomp",
                                                 f"{a.key}_costs.out"),
                                    encoding="utf-8").read().strip().splitlines()[-1])
    cs = costs_payload.get("cost_stats") or {}
    py_final = _py_liquidation(costs_payload)
    py_ref = _py_liquidation(st["python_results"][a.key])
    py_costs = cs.get("swap", 0.0) + cs.get("commission", 0.0)
    py_price = py_final - py_costs

    print(f"\n=== {a.key} decomposition v2 ===")
    print(f"MT5: final {mt5_final:+9.2f} = price {price_usd_total:+9.2f} + costs {mt5_costs:+8.2f}"
          f"   [{tp_closes} TP-closes, {mod_closes} module-closes, {unmatched} unmatched, "
          f"{len(ledger)} still-open]")
    print(f"py : final {py_final:+9.2f} = price {py_price:+9.2f} + costs {py_costs:+8.2f}"
          f"   [swap {cs.get('swap', 0):+.2f}, commission {cs.get('commission', 0):+.2f}; "
          f"state-run cross-check {py_ref:+.2f}]")
    print(f"GAP: final {mt5_final - py_final:+8.2f} = price {price_usd_total - py_price:+8.2f} "
          f"+ costs {mt5_costs - py_costs:+8.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
