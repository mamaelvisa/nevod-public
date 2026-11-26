# -*- coding: utf-8 -*-
"""Per-cycle residual decomposition (task #39: CHFJPY_s4 / CADJPY_s5).

Splits an accumulated py-vs-MT5 gap into components using three sources:
  - the CAPTURED full-year agent deal stream (MT5 side): baskets segmented
    by flat boundaries per side; each basket's PRICE P&L computed exactly
    from its deals (volume nets to zero within a segment) in quote currency,
    converted to USD at the basket's last close-deal time via the dense
    conversion-pair cache -> MT5 price-part total (costs = final profit -
    price total, since the tester books commission+swap into the balance);
  - py COST-ON run (state.json): per-cycle all-in profits;
  - py COST-OFF run (same cfg, no swap/commission flags): per-cycle price
    parts, IF its chain aligns with the cost-on chain (checked).

Output: component table (price vs costs, both engines), per-cycle diff
distribution, top divergent cycles, monthly drift. Verdict material.

Usage: python scripts/decompose_residual.py CHFJPY_s4 CHFJPY USDJPY --wall-from 17:50
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
# T-119: общий извлекатель списка корзин, см. его шапку
import run_payload  # noqa: E402

from python_bridge import tick_cache  # noqa: E402
from year_verify_campaign import _py_liquidation, load_state  # noqa: E402

CONTRACT = 100_000.0
CAPTURE = os.path.join(ROOT, "scratch", "decomp", "agent_full.raw")


def parse_mt5_baskets(symbol: str, wall_from: str):
    txt = open(CAPTURE, "rb").read().decode("utf-16", errors="replace")
    deal_re = re.compile(
        rf"^CS\t0\t(\d\d:\d\d):[\d.]+\t[^\t]*\t(\d{{4}}\.\d\d\.\d\d \d\d:\d\d:\d\d)\s+"
        rf"deal #\d+ (buy|sell) ([\d.]+) {symbol} at ([\d.]+) done")
    deals = []
    for l in txt.splitlines():
        m = deal_re.match(l)
        if m and m.group(1) >= wall_from:
            deals.append((np.datetime64(m.group(2).replace(".", "-", 2).replace(" ", "T")),
                          m.group(3), float(m.group(4)), float(m.group(5))))
    print(f"[mt5] {len(deals)} {symbol} deals after wall {wall_from}")
    # hedging: a 'buy' deal either OPENS a long or CLOSES a short. Segment per
    # LOGICAL side using the running net volume of that side's baskets is
    # impossible from deals alone - instead use the EA structure: grid opens
    # print 'Пробуют колено' with side; simpler robust route: track BOTH
    # hypothetical sides via the EA [Инфо] side tags on the SAME timestamps.
    side_tag = {}
    tag_re = re.compile(
        rf"^CS\t0\t(\d\d:\d\d):[\d.]+\t[^\t]*\({re.escape(symbol)},H1\)\t(\d{{4}}\.\d\d\.\d\d \d\d:\d\d:\d\d)\s+"
        rf"\[Инфо\]\[(Покупка|Продажа)\] - (Пробуют открыть колено|Пробую закрыть ордер)")
    for l in txt.splitlines():
        m = tag_re.match(l)
        if m and m.group(1) >= wall_from:
            t = m.group(2)
            side_tag.setdefault(t, []).append("buy" if m.group(3) == "Покупка" else "sell")
    # classify each deal: an OPEN matches its own direction's attempt at the
    # same second; otherwise it is a CLOSE of the opposite side
    baskets = {"buy": [], "sell": []}
    cur = {"buy": [], "sell": []}
    vol = {"buy": 0.0, "sell": 0.0}
    for t, dirn, lot, price in deals:
        ts = str(t).replace("-", ".", 2).replace("T", " ")[:19]
        tags = side_tag.get(ts, [])
        if dirn in tags:
            side, is_open = dirn, True
        else:
            side, is_open = ("sell", False) if dirn == "buy" else ("buy", False)
        cur[side].append((t, is_open, lot, price))
        vol[side] += lot if is_open else -lot
        if not is_open and vol[side] <= 1e-9 and cur[side]:
            baskets[side].append(cur[side])
            cur[side] = []
            vol[side] = 0.0
    return baskets


def basket_price_usd(basket, side, conv_t, conv_mid):
    opens = sum(p * l for _, o, l, p in basket if o)
    closes = sum(p * l for _, o, l, p in basket if not o)
    native = (closes - opens) * CONTRACT if side == "buy" else (opens - closes) * CONTRACT
    t_close = max(t for t, o, _, _ in basket if not o)
    j = int(np.clip(np.searchsorted(conv_t, t_close, side="right") - 1, 0, len(conv_mid) - 1))
    return native / conv_mid[j], t_close


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("symbol")
    ap.add_argument("conv")
    ap.add_argument("--wall-from", default="17:50")
    a = ap.parse_args()

    st = load_state()
    mt5_final = st["mt5_results"][a.key]["result"]["profit"]
    py_on = st["python_results"][a.key]
    # T-119: один способ, по типу - scripts/run_payload.py.
    on_cycles = run_payload.cycle_list(py_on)

    off_payload = json.loads(open(os.path.join(ROOT, "scratch", "decomp",
                                               f"{a.key}_costoff.out"),
                                  encoding="utf-8").read().strip().splitlines()[-1])
    off_cycles = run_payload.cycle_list(off_payload)

    conv_df = tick_cache.load_or_fetch(a.conv, datetime(2024, 7, 1), datetime(2025, 7, 6),
                                       require_cache=True)
    conv_t = conv_df["time"].values
    conv_mid = ((conv_df["bid"].values + conv_df["ask"].values) / 2.0)

    baskets = parse_mt5_baskets(a.symbol, a.wall_from)
    mt5_price = []
    for side in ("buy", "sell"):
        for b in baskets[side]:
            usd, t_close = basket_price_usd(b, side, conv_t, conv_mid)
            mt5_price.append((t_close, side, usd))
    mt5_price_total = sum(v for _, _, v in mt5_price)
    mt5_costs = mt5_final - mt5_price_total

    py_on_total = _py_liquidation(py_on)
    py_off_total = _py_liquidation(off_payload)
    py_costs = py_on_total - py_off_total

    # chain alignment cost-on vs cost-off (per-cycle price extraction valid?)
    on_keys = [(str(c["open_time"])[:19], c.get("direction")) for c in on_cycles]
    off_keys = [(str(c["open_time"])[:19], c.get("direction")) for c in off_cycles]
    aligned = on_keys == off_keys

    print(f"\n=== {a.key}: component decomposition ===")
    print(f"MT5 : final {mt5_final:+10.2f} = price {mt5_price_total:+10.2f} + costs {mt5_costs:+9.2f} "
          f"({sum(len(b) for b in baskets.values())} baskets: "
          f"{len(baskets['buy'])} buy / {len(baskets['sell'])} sell)")
    print(f"py  : final {py_on_total:+10.2f} = price {py_off_total:+10.2f} + costs {py_costs:+9.2f} "
          f"({len(on_cycles)} cycles; cost-off chain aligned: {aligned})")
    print(f"GAP : final {mt5_final - py_on_total:+9.2f} = price {mt5_price_total - py_off_total:+9.2f} "
          f"+ costs {mt5_costs - py_costs:+9.2f}")

    out = {"key": a.key, "mt5_final": mt5_final, "mt5_price": mt5_price_total,
           "mt5_costs": mt5_costs, "py_final": py_on_total, "py_price": py_off_total,
           "py_costs": py_costs, "aligned": bool(aligned),
           "baskets_buy": len(baskets["buy"]), "baskets_sell": len(baskets["sell"])}
    json.dump(out, open(os.path.join(ROOT, "scratch", "decomp", f"{a.key}_decomp.json"), "w"),
              indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
