# -*- coding: utf-8 -*-
"""Broker scouting: attach to a RUNNING, logged-in MT5 terminal (by path,
no credentials ever) and measure what the grid actually pays there.

Born 2026-08-11 from the Alfa-Forex one-off (docs/reports/
alfa_forex_2026-08-11/): the ad-hoc scratchpad scripts answered "can we
trade anything at this broker" once — this file makes the next broker a
one-command question (the manual-work-becomes-code rule).

Two passes:
  1. spec snapshot of every symbol (spread now, trade mode, swaps,
     stops/freeze levels, contract, leverage from the account);
  2. tick pass over a shortlist: median/p25/p75/p95 spread from N days of
     real ticks + the BARRIER metric = median spread / median daily range
     (same definition as scripts/barrier_screen.py) + an hourly median
     profile to see whether the book is a fixed markup or breathes.

Usage:
  python -X utf8 scripts/broker_scout.py "C:\\Path\\to\\terminal64.exe" \
      [--days 7] [--symbols EURUSDx,XAUUSDx | --suffix rfd] \
      [--out docs/reports/broker_<name>]

Read-only by construction: only initialize/account_info/symbols_get/
copy_ticks_range are called; nothing is traded, no credentials touched.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

# The Nevod-cache instruments we always want a verdict on, suffix applied.
DEFAULT_BASKET = [
    "EURUSD", "GBPUSD", "USDCAD", "EURCAD", "GBPJPY", "XAUUSD", "EURGBP",
    "EURCHF", "GBPCAD", "NZDCAD", "AUDCAD", "GBPCHF", "CADJPY", "EURJPY",
    "USDJPY", "AUDJPY", "USDCHF", "AUDUSD", "XAGUSD",
]


def spec_snapshot(mt5):
    rows = []
    for s in mt5.symbols_get() or ():
        rows.append({
            "name": s.name, "path": s.path, "trade_mode": s.trade_mode,
            "digits": s.digits, "point": s.point, "spread": s.spread,
            "bid": s.bid, "ask": s.ask,
            "contract_size": s.trade_contract_size,
            "volume_min": s.volume_min, "volume_step": s.volume_step,
            "swap_mode": s.swap_mode, "swap_long": s.swap_long,
            "swap_short": s.swap_short,
            "stops_level": s.trade_stops_level,
            "freeze_level": s.trade_freeze_level,
            "currency_base": s.currency_base,
            "currency_profit": s.currency_profit,
            "tick_value": s.trade_tick_value, "tick_size": s.trade_tick_size,
        })
    return rows


def tick_stats(mt5, sym: str, days: int):
    """Median spread / daily range / hourly profile from real ticks.
    Returns a dict or {"error": ...}; never raises (a broker that refuses
    one symbol must not kill the sweep)."""
    import numpy as np
    info = mt5.symbol_info(sym)
    if info is None:
        return {"error": "no such symbol"}
    if not info.visible:
        mt5.symbol_select(sym, True)
        time.sleep(2)           # give the terminal a beat to subscribe
    now = datetime.now(timezone.utc)
    ticks = mt5.copy_ticks_range(sym, now - timedelta(days=days), now,
                                 mt5.COPY_TICKS_INFO)
    if ticks is None or len(ticks) == 0:
        return {"error": f"no ticks: {mt5.last_error()}"}
    bid, ask = ticks["bid"], ticks["ask"]
    ok = (bid > 0) & (ask > 0) & (ask >= bid)
    bid, ask, tsec = bid[ok], ask[ok], ticks["time"][ok]
    if len(bid) == 0:
        return {"error": "all ticks invalid"}
    spread = ask - bid
    mid = (ask + bid) / 2.0
    pip = info.point * (10 if info.digits in (3, 5) else 1)
    day_ids = (tsec // 86400).astype("int64")
    ranges = [float(mid[day_ids == d].max() - mid[day_ids == d].min())
              for d in set(day_ids.tolist())
              if int((day_ids == d).sum()) > 100]
    med = float(np.median(spread))
    med_range = float(np.median(ranges)) if ranges else None
    hours = ((tsec % 86400) // 3600).astype(int)
    profile = [round(float(np.median(spread[hours == h])) / pip, 2)
               if bool((hours == h).any()) else None for h in range(24)]
    return {
        "n_ticks": int(len(bid)), "days_covered": len(ranges),
        "median_spread_pips": round(med / pip, 2),
        "p25_pips": round(float(np.percentile(spread, 25)) / pip, 2),
        "p75_pips": round(float(np.percentile(spread, 75)) / pip, 2),
        "p95_pips": round(float(np.percentile(spread, 95)) / pip, 2),
        "median_spread_pct_price": round(100 * med / float(np.median(mid)), 4),
        "median_daily_range_pips": round(med_range / pip, 1) if med_range else None,
        "barrier_pct": round(100 * med / med_range, 3) if med_range else None,
        "hourly_median_pips": profile,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("terminal", help="path to the RUNNING terminal64.exe")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--symbols", default=None,
                    help="comma list; default = Nevod basket + --suffix")
    ap.add_argument("--suffix", default="",
                    help="broker symbol suffix, e.g. rfd")
    ap.add_argument("--out", default=None,
                    help="output dir (default docs/reports/broker_scout_<date>)")
    a = ap.parse_args()

    import MetaTrader5 as mt5
    if not mt5.initialize(path=a.terminal):
        print(f"initialize FAILED: {mt5.last_error()} - is the terminal "
              f"running and logged in?")
        return 1
    acc, term = mt5.account_info(), mt5.terminal_info()
    print(f"attached: {term.company} | connected: {term.connected}")
    print(f"account {acc.login} @ {acc.server} | {acc.currency} | "
          f"leverage 1:{acc.leverage} | balance {acc.balance} | "
          f"trade_mode {acc.trade_mode} (0=demo 2=real)")

    out_dir = a.out or os.path.join(
        "docs", "reports",
        f"broker_scout_{time.strftime('%Y-%m-%d')}")
    os.makedirs(out_dir, exist_ok=True)

    specs = spec_snapshot(mt5)
    with open(os.path.join(out_dir, "symbols.json"), "w",
              encoding="utf-8") as f:
        json.dump({"ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "account": {"login": acc.login, "server": acc.server,
                               "currency": acc.currency,
                               "leverage": acc.leverage,
                               "trade_mode": acc.trade_mode},
                   "symbols": specs}, f, ensure_ascii=False, indent=1)
    print(f"{len(specs)} symbol specs -> {out_dir}/symbols.json")

    if a.symbols:
        shortlist = [s.strip() for s in a.symbols.split(",") if s.strip()]
    else:
        shortlist = [s + a.suffix for s in DEFAULT_BASKET]
    stats = {}
    print(f"\n{'symbol':12} {'med':>7} {'p95':>7} {'%price':>8} "
          f"{'day rng':>9} {'barrier':>8}")
    for sym in shortlist:
        r = tick_stats(mt5, sym, a.days)
        stats[sym] = r
        if "error" in r:
            print(f"{sym:12} {r['error']}")
        else:
            print(f"{sym:12} {r['median_spread_pips']:>7} "
                  f"{r['p95_pips']:>7} {r['median_spread_pct_price']:>7}% "
                  f"{r['median_daily_range_pips'] or 0:>9} "
                  f"{r['barrier_pct'] or 0:>7}%")
    with open(os.path.join(out_dir, "spread_stats.json"), "w",
              encoding="utf-8") as f:
        json.dump({"days": a.days, "results": stats}, f,
                  ensure_ascii=False, indent=1)
    print(f"\ntick stats -> {out_dir}/spread_stats.json")
    print("reference barriers at the data broker (06.08): "
          "XAUUSD 0.10%, EURUSD 0.18%, XAGUSD 0.71%")
    mt5.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
