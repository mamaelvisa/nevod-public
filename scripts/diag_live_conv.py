# -*- coding: utf-8 -*-
"""Live-tick conversion-mark diagnostic (core #108 UPDATE 49 NEXT (a)).

Question it answers DEFINITIVELY for a guard-cliff job (CHFJPY_s5): is
python's money-guard fire a MARK-GRANULARITY artifact (the day/hour factor
overstating the drawdown vs the true per-tick rate) or a REAL divergence in
the profit_clear composition?

Method: the NEVOD_GUARD_TRACE dump (tick_core.tick_prelude, U49 extension)
carries, at every running-max tick, the raw components: price parts BEFORE
the conversion factor, accrued, the factor used, and the full order
composition. This script:
  1. VALIDATES its own arithmetic: at trace ticks, recompute the native
     quote-currency P&L from the dumped composition and confirm
     price_static x factor == native / rate(day) x ... via the empirically
     calibrated proportionality (protects against sign/direction guesses);
  2. re-marks the SAME native quantity at the LIVE per-tick conversion rate
     (the conversion pair's dense tick cache, merge_asof) over EVERY tick of
     the peak window - not just visited ones;
  3. reports: live-marked max drawdown, its time, value at python's fire
     instant, and the verdict vs the threshold.
"""
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402

TRACE = os.path.join(ROOT, "scratch", "live_conv_diag", "guard_trace.jsonl")
SYMBOL = "CHFJPY"
CONV = "USDJPY"          # JPY-quote: USD value = native_JPY / USDJPY
CONTRACT = 100_000.0


def main() -> int:
    recs = [json.loads(l) for l in open(TRACE, encoding="utf-8") if l.strip()]
    print(f"trace records: {len(recs)}")
    last = recs[-1]
    thr = last["thr"]
    t_fire = np.datetime64(last["t"])
    print(f"fire-vicinity record: t={last['t']} dd_money={last['dd_money']:.2f} thr={thr}")
    print(f"  orders_long={len(last['orders_long'])} orders_short={len(last['orders_short'])} "
          f"acc_l={last['acc_long']:.2f} acc_s={last['acc_short']:.2f} "
          f"factor_l={last['factor_long']:.6g}")

    # window: from 6h before the first >0.9*thr record to 2h past the fire
    hot = [r for r in recs if r["dd_money"] > 0.9 * thr] or recs[-5:]
    t_lo = np.datetime64(hot[0]["t"]) - np.timedelta64(6, "h")
    t_hi = t_fire + np.timedelta64(2, "h")
    print(f"analysis window: {t_lo} .. {t_hi}")

    d_from = datetime(2024, 7, 1)
    d_to = datetime(2025, 7, 6)
    sym_df = tick_cache.load_or_fetch(SYMBOL, d_from, d_to, require_cache=True)
    conv_df = tick_cache.load_or_fetch(CONV, d_from, d_to, require_cache=True)
    sym = sym_df[(sym_df["time"].values >= t_lo) & (sym_df["time"].values <= t_hi)].reset_index(drop=True)
    conv = conv_df[(conv_df["time"].values >= t_lo - np.timedelta64(1, "D"))
                   & (conv_df["time"].values <= t_hi)].reset_index(drop=True)
    print(f"{SYMBOL} ticks in window: {len(sym):,}; {CONV}: {len(conv):,}")

    ol = np.array(last["orders_long"])   # (open_price, lot)
    os_ = np.array(last["orders_short"])
    bid = sym["bid"].values
    ask = sym["ask"].values
    # native quote-currency P&L (JPY): buy marks at bid, sell at ask
    nat_long = ((bid[:, None] - ol[None, :, 0]) * ol[None, :, 1]).sum(axis=1) * CONTRACT \
        if len(ol) else np.zeros(len(sym))
    nat_short = ((os_[None, :, 0] - ask[:, None]) * os_[None, :, 1]).sum(axis=1) * CONTRACT \
        if len(os_) else np.zeros(len(sym))

    # live conversion: USD = JPY / USDJPY(t) (merge_asof on the conv mid)
    conv_mid = (conv["bid"].values + conv["ask"].values) / 2.0
    idx = np.clip(np.searchsorted(conv["time"].values, sym["time"].values, side="right") - 1,
                  0, len(conv) - 1)
    rate_live = conv_mid[idx]
    usd_long_live = nat_long / rate_live
    usd_short_live = nat_short / rate_live
    acc = last["acc_long"] + last["acc_short"]
    dd_live = -(usd_long_live + usd_short_live + acc)

    # ---- validation at the fire tick: reproduce the ENGINE's day-marked
    # number from the same native quantities + the dumped factor
    j = int(np.clip(np.searchsorted(sym["time"].values, t_fire, side="right") - 1, 0, len(sym) - 1))
    fl = last["factor_long"]
    fs = last["factor_short"]
    # engine identity: fl_side = price_static*factor + acc; price_static*factor
    # must equal native/rate_day where rate_day = CONTRACT/factor (rate_at/contract
    # semantics) -> reconstruct rate_day both ways and compare
    ps_l, ps_s = last["price_long_static"], last["price_short_static"]
    marked_l = ps_l * fl
    native_at_fire_l = nat_long[j]
    implied_rate_l = native_at_fire_l / marked_l if marked_l else float("nan")
    print(f"\nVALIDATION at fire tick (t={sym['time'].values[j]}):")
    print(f"  engine marked long price part = {marked_l:.2f} USD; my native = {native_at_fire_l:,.0f} JPY")
    print(f"  implied day-rate = {implied_rate_l:.4f} (USDJPY day-open ~{rate_live[j]:.3f} live)")
    print(f"  engine dd_money = {last['dd_money']:.2f}; "
          f"my day-marked recompute = {-(marked_l + ps_s * fs + acc):.2f}")

    k = int(np.argmax(dd_live))
    print(f"\nRESULT (live per-tick mark, window {t_lo}..{t_hi}):")
    print(f"  dd_live at python's fire tick: {dd_live[j]:.2f}  (threshold {thr})")
    print(f"  MAX dd_live: {dd_live[k]:.2f} at {sym['time'].values[k]}")
    print(f"  ticks with dd_live >= thr: {(dd_live >= thr).sum():,} of {len(sym):,}")
    if dd_live.max() >= thr:
        print("\nVERDICT: live-marked drawdown ALSO crosses the threshold -> the fire is")
        print("REAL under live rates; the divergence vs MT5 is in the profit_clear")
        print("COMPOSITION (next: component-wise diff vs order.mqh:99).")
    else:
        print(f"\nVERDICT: live-marked drawdown NEVER reaches {thr} (max {dd_live.max():.2f}) ->")
        print("python's fire is a MARK-GRANULARITY artifact; a true live-tick conversion")
        print("mark closes the class. (MT5's non-fire is consistent with live marks.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
