# -*- coding: utf-8 -*-
"""Does the volatility filter #1 (VolCandleMaxSize) rescue gold from the
stop-outs Phase-0 showed? User hypothesis: the "stable 10%/mo" config (not fully
saved) had the vol filter ON, and it is the load-bearing element - it BANS
opening/adding orders while the current M1 candle exceeds VolCandleMaxSize pips
(a price impulse), for VolStopTradeTiming seconds, in BOTH grids
(VolBlockBothDirection=true, modelled by the shared vol_until gate). That stops
the martingale from piling up during exactly the violent gold moves that blow the
account.

Sweeps VolCandleMaxSize on two aggressive sets that stop out at $1M in Phase-0
(xau6, xau7_40000). vol=0 = the Phase-0 baseline (filter off). Watch whether a
smaller threshold (more filtering) delays or prevents the stop-out and lifts the
honest net. Runs through the study dispatcher (local+FARMNODE self-sized).

  python -X utf8 scripts/xau_vol_sweep.py            # dispatch
  python -X utf8 scripts/xau_vol_sweep.py --report
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_bridge import config_dict_from_set
from python_bridge.study import dispatch_configs

SYMBOL = "XAUUSD"
# 18-month window that is ALREADY cached (with mmap sidecars) on both boxes -
# 2024-25 was intractable two ways: full-4y grinds forever when the filter fires,
# and a fresh 1-year sub-window CacheMisses on the require_cache remote path. This
# window bounds the op_stop ladder to 18mo (computable) AND is on disk, so the
# remote workers actually run. Gives the TRADING answer: does the filter change
# net / stop-outs. (Calmer than the 2024-25 bull -> the filter fires less, a
# conservative read of its effect.)
DATE_FROM, DATE_TO = "2022-06-01", "2023-12-22"
MONTHS = 18.0
DEPOSIT = 1_000_000
SET_DIR = os.path.join(ROOT, "sets", "xau_study")
SETS = ["xau6", "xau7_40000"]
VOLS = [0, 50, 100, 150, 200, 300]     # VolCandleMaxSize, pips; 0 = filter off
VOL_TIMING = 60                        # VolStopTradeTiming, seconds (0 in the sets => no pause)
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_VOL_SWEEP")


def _flags() -> list:
    return ["--static-mode", "--conversion-mode", "static", "--interleaved",
            "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def _cfg(setname: str, vol: int) -> dict:
    cfg = config_dict_from_set(os.path.join(SET_DIR, setname + ".set"), SYMBOL)
    cfg["candles_for_open_first_order"] = 0        # match Phase-0 baseline
    cfg["vol_candle_max_size"] = vol               # the swept knob
    cfg["vol_stop_trade_timing"] = VOL_TIMING if vol else 0
    return cfg


def run() -> None:
    jobs = {f"{s}_vol{v}": _cfg(s, v) for s in SETS for v in VOLS}
    dispatch_configs("xau_vol_sweep", jobs, SYMBOL, DATE_FROM, DATE_TO, _flags(),
                     CATALOG, mem_per_worker_mb=10000.0, local_per_worker_gb=10.5,
                     remote_max_workers=8, job_timeout=5400)
    print("[xau_vol_sweep] dispatched")


def report() -> None:
    print(f"XAU VOL SWEEP @ ${DEPOSIT:,} (KOPILKA)  - does the vol filter rescue the SO?\n")
    print(f"{'set':12s} {'VolMaxSize':>10} {'net_liq':>11} {'withdrawn':>11} {'%/mo':>6} {'stop_out':>12} {'trades':>7}")
    for s in SETS:
        for v in VOLS:
            p = os.path.join(CATALOG, f"{s}_vol{v}.json")
            if not os.path.exists(p):
                print(f"{s:12s} {v:>10} {'(pending)':>11}")
                continue
            c = json.load(open(p, encoding="utf-8"))
            m = c["payload"].get("metrics", c["payload"])
            so = m.get("stop_out")
            so_s = str(so)[:10] if so else "SURVIVED"
            w = m.get("withdrawn_profit") or 0
            print(f"{s:12s} {v:>10} {(m.get('net_profit_liquidation') or 0):>+11.0f} "
                  f"{w:>+11.0f} {w/MONTHS/DEPOSIT*100:>6.2f} {so_s:>12} {str(m.get('trades')):>7}")
        print()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
