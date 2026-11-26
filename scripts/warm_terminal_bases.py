# -*- coding: utf-8 -*-
"""Warm the TERMINAL's own tick bases (2026-07-25). The MT5Tester disk cleanup
wiped C:\\MT5Tester\\Bases\\<broker>\\ticks/history, leaving every symbol COLD -
so a Model=4 decoy/pass can ACK but then STALL ('ACK принят, но прогон не
начался') because the tester has no local ticks to run on and cannot download
them fast enough at Start. Our parquet tick_cache is a SEPARATE store and stays
intact; this only re-populates the terminal's .tkc bases that MT5 passes read.

Mechanism: mt5_feed.fetch_ticks_range() forces a genuine broker download
(deletes the stale .tkc first, then copy_ticks_range), which is exactly what
fills the terminal's tick base for the window. We fetch per symbol over the
standard test window and DISCARD the frame (the parquet already has it) - the
point is the terminal-side download side effect. copy_ticks_range warms the
history bars too.

Long + network-heavy (cold year per symbol ~minutes) - run detached/overnight.
Refills part of C:\\MT5Tester\\Bases by design (passes need it). Serial: MT5's
copy_ticks_range is one shared resource.

Usage:
    python scripts/warm_terminal_bases.py                       # all cached symbols, test year
    python scripts/warm_terminal_bases.py --symbols EURJPY,CHFJPY
    python scripts/warm_terminal_bases.py --from 2024-07-01 --to 2025-07-06
"""
import argparse
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.append(os.path.join(ROOT, "scripts"))      # stan_alert (T-483), appended LAST

from python_bridge import mt5_feed, tick_cache  # noqa: E402
import stan_alert  # noqa: E402


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", default=None, help="comma-separated; default = all cached symbols")
    ap.add_argument("--from", dest="dfrom", default="2024-07-01")
    ap.add_argument("--to", dest="dto", default="2025-07-06")
    ap.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR)
    args = ap.parse_args()

    d_from = datetime.strptime(args.dfrom, "%Y-%m-%d")
    d_to = datetime.strptime(args.dto, "%Y-%m-%d")
    symbols = (args.symbols.split(",") if args.symbols
               else tick_cache.cached_symbols(args.cache_dir))
    if not symbols:
        _log("no symbols to warm")
        return 0

    _log(f"warming terminal bases for {len(symbols)} symbol(s), {d_from.date()}..{d_to.date()}")
    try:
        mt5_feed.connect()
    except Exception as e:  # noqa: BLE001
        _log(f"MT5 connect failed: {e!r} - aborting")
        return 1

    ok, failed = [], []
    try:
        for i, sym in enumerate(symbols, 1):
            _log(f"[{i}/{len(symbols)}] {sym}: warming ...")
            t0 = time.time()
            try:
                df = mt5_feed.fetch_ticks_range(sym, d_from, d_to,
                                                progress_cb=lambda m, s=sym: _log(f"    {s}: {m}"))
                n = len(df) if df is not None else 0
                _log(f"[{i}/{len(symbols)}] {sym}: OK {n:,} ticks ({time.time()-t0:.0f}s)")
                ok.append(sym)
                del df
            except Exception as e:  # noqa: BLE001
                _log(f"[{i}/{len(symbols)}] {sym}: FAILED {type(e).__name__}: {e}")
                failed.append(sym)
    finally:
        mt5_feed.shutdown()

    _log(f"DONE. warmed={len(ok)} failed={len(failed)} at {datetime.now():%Y-%m-%d %H:%M}")
    if failed:
        _log(f"  FAILED: {', '.join(failed)}")
        # T-483: a text to assistant via scripts/stan_alert.py (the old voice is its fallback); never raises
        stan_alert.notify("warm_terminal_bases.py",
                          f"Прогрев баз терминала: {len(failed)} символов не докачались",
                          severity="warn")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
