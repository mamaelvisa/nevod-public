# -*- coding: utf-8 -*-
"""Standalone tickman backfill runner - the 2026-07-28 night fix for the
gui-server crash loop: two identical silent python310.dll crashes (Event
1000, 21:12 and 01:12) both landed mid-EURJPY-chunk while the terminal
queue's multi-GB fetch ran INSIDE the gui-server process, killing the GUI
and the fetch together, restart re-running the fetch from scratch forever.

This runs the SAME tick_manager.backfill_history() calls in a dedicated
process: GUI uptime and fetch survival decouple, manager_state.json progress
(and therefore the tickman GUI panel) keeps updating exactly as before, and
mt5_feed owns this process's IPC (the gui status probes piggyback since
41e1e25, so they can no longer kill it).

Usage (detached, see the night log):
    python -X utf8 scripts/standalone_backfill_runner.py SYM1 SYM2 ... [--from 2022-01-01]

The caller must make sure the gui-server's own queue journal does NOT also
hold these symbols (empty tick_cache/terminal_queue.json first) - two
processes fetching the same symbol would race the same cache files."""
import argparse
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import tick_manager  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--from", dest="new_from", default="2022-01-01")
    args = ap.parse_args()
    new_from = datetime.strptime(args.new_from, "%Y-%m-%d")

    def log(msg):
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

    log(f"standalone backfill: {len(args.symbols)} symbol(s) from {args.new_from}")
    failed = []
    for i, sym in enumerate(args.symbols, 1):
        log(f"--- {sym} ({i}/{len(args.symbols)}) ---")
        try:
            st = tick_manager.backfill_history(sym, new_from, log=log)
        except Exception as e:  # noqa: BLE001 - one symbol must not kill the night
            log(f"{sym}: FAILED {type(e).__name__}: {e}")
            failed.append(sym)
            continue
        # backfill_history CATCHES its own errors and reports them in the
        # returned status rather than raising - so "no exception" is not
        # success (2026-08-06: BTCUSD died on "Terminal: Out of memory",
        # wrote no file, and this runner printed "DONE: ok=1, failed=none").
        #
        # Check the DATA, not a status word. The first version of this guard
        # looked for a "red_cross" key that PairStatus does not have (the
        # field is `verdict`, whose VALUE can be "red_cross"), so it silently
        # passed everything - a fix that reported success is exactly the bug
        # it was meant to catch. covered_from is the fact that matters: did
        # the window actually reach the date we asked for?
        st = st or {}
        verdict = st.get("verdict")
        covered = st.get("covered_from")
        why = None
        if verdict in ("red_cross", "no_data"):
            why = f"вердикт '{verdict}': {st.get('reason') or '-'}"
        elif not covered:
            why = "нет покрытого окна вообще"
        else:
            got = datetime.fromisoformat(str(covered)[:19])
            # a day of slack: brokers legitimately start a few hours late
            if (got - new_from).days > 1:
                why = (f"окно начинается с {got.date()}, а просили "
                       f"{new_from.date()}")
        if why:
            log(f"{sym}: FAILED - {why}")
            failed.append(sym)
    log(f"DONE: ok={len(args.symbols) - len(failed)}, failed={failed or 'none'}")
    if failed:
        sys.exit(2)     # non-zero so a caller/monitor cannot mistake this
                        # for a completed download


if __name__ == "__main__":
    main()
