# -*- coding: utf-8 -*-
"""One-shot helper: connect to MT5, validate the symbol, fetch its ticks for
the LAB_MANUAL standard window into tick_cache/ - exactly what
process_community_sets_batch.py's _ensure_ticks() used to do IN-PROCESS.

Pulled out into its own subprocess (user request 2026-07-15: "попробуй по
одному раз на каждый недостающий тикер, если не получится - отложи... не
теряй время попусту") so the ORCHESTRATOR can watch it from outside and
kill+move-on cleanly - a plain in-process call couldn't be cut off mid-way
without corrupting the caller's own MT5 connection state.

Give-up policy (2026-07-15, user follow-up: "лучше сделай монитор
увеличения тикового файла, если не растёт - едем дальше" - a FIXED
timeout was too blunt, killing a symbol that was genuinely still
downloading just slowly, exactly as likely as one that's truly stuck):
the parent watches the terminal's OWN on-disk tick cache files
({data_path}\\bases\\{server}\\ticks\\{symbol}\\*.tkc,
mt5_feed.terminal_tick_cache_dir()) GROW in real time instead of trusting
a blind clock - as long as real bytes keep arriving, no cap on how long
this may run; only genuine stalls (no growth for several consecutive
polls) end it early. This script prints the watched directory as its
FIRST stdout line, flushed immediately, specifically so the parent can
start polling before the (possibly very long) fetch call below returns.

Exit 0 on success, 1 on any failure (message on stderr).

Usage: python scripts/_fetch_symbol_ticks_once.py <SYMBOL> <date_from> <date_to>
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> int:
    symbol, date_from_s, date_to_s = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        from python_bridge import mt5_feed, symbol_spec, tick_cache
        mt5_feed.connect()
        symbol_spec.load(symbol, allow_fetch=True)  # validates the symbol is real on this broker

        watch_dir = mt5_feed.terminal_tick_cache_dir(symbol) or ""
        print(f"WATCH_DIR\t{watch_dir}", flush=True)

        dt_from = datetime.strptime(date_from_s, "%Y-%m-%d")
        dt_to = datetime.strptime(date_to_s, "%Y-%m-%d")
        tick_cache.load_or_fetch(symbol, dt_from, dt_to, require_cache=False)
    except Exception as e:  # noqa: BLE001
        print(f"{symbol}: {e!r}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
