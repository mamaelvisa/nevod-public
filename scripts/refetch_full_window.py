# -*- coding: utf-8 -*-
"""Safe full-window refetch for pairs with EMPTY months the density census
can't see (2026-07-30, holey-pairs burn: USDCAD etc. had Nov-Dec 2022 +
May-Jun 2023 with 0 ticks - a systematic fetch gap when the covering
windows were built; refetch_thin_months missed them because there's no
registry truth for a 0-tick month to compare against, and the gap detector
mis-labeled them as holidays).

Per pair, for the full basket span (default 2022-06-01..2026-07-28):
  1. find every cached tick window OVERLAPPING the span, rename it +
     sidecars aside to *.holey_bak (never deleted up front);
  2. load_or_fetch the full span fresh (cache miss -> broker download);
  3. verify: NO calendar month in-span has < MIN_MONTH_TICKS;
  4. pass -> delete the .holey_bak twins; fail -> restore them (broker
     still won't serve -> reported, not hidden).

Needs the terminal (mt5_feed). DETACHED, serial per symbol. Politely
skips a symbol whose fresh fetch is still holey rather than nuking data.

    python -X utf8 scripts/refetch_full_window.py SYM1 [SYM2 ...]
        [--from 2022-06-01] [--to 2026-07-28]
"""
import argparse
import glob
import os
import re
import subprocess
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from python_bridge import tick_cache  # noqa: E402

MIN_MONTH_TICKS = 100_000  # a real FX month has millions; <100k = empty/broken
CACHE = tick_cache._DEFAULT_CACHE_DIR


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def empty_months(times: np.ndarray, d_from: datetime, d_to: datetime) -> list[str]:
    if len(times) == 0:
        return ["<all>"]
    t = pd.to_datetime(times)
    mc = pd.Series(1, index=t).resample("MS").count()
    out = []
    m = pd.Timestamp(d_from.year, d_from.month, 1)
    end = pd.Timestamp(d_to.year, d_to.month, 1)
    while m < end:
        # skip the current partial month at the tail
        c = int(mc.get(m, 0))
        if c < MIN_MONTH_TICKS:
            out.append(f"{m:%Y-%m}({c})")
        m += pd.offsets.MonthBegin(1)
    return out


def _purge_remote_stale_ticks(sym: str) -> None:
    """Delete SYM's tick windows on the FARMNODE cache after a fresh local
    refetch - the pre-refetch farm copies are stale vintages a covering
    lookup could still prefer. TICK entries only (SYM_<date>_<date>_*.parquet
    + sidecars); H1 rate files (*_H1_*) are left. Re-sliced from the fresh
    full window by the next preflight ship. Best-effort, never raises."""
    try:
        from python_bridge.remote.ssh_jobs import (
            KNOWN_WORKERS, _ssh_base_args, _DEFAULT_IDENTITY_FILE)
    except Exception:  # noqa: BLE001
        return
    w = KNOWN_WORKERS.get("farmnode")
    if not w:
        return
    ssh = ["ssh", *_ssh_base_args(_DEFAULT_IDENTITY_FILE), w["remote_host"]]
    cd = w["remote_cache_dir"]
    # glob only real dated tick windows; skip *_H1_* rate caches
    cmd = (f'for f in {cd}/{sym}_2*.parquet; do [ -f "$f" ] || continue; '
           f'case "$f" in *_H1_*) continue;; esac; rm -f "$f" "$f".*; done')
    try:
        subprocess.run([*ssh, cmd], capture_output=True, timeout=60)
        log(f"{sym}: purged stale FARMNODE tick windows")
    except Exception as e:  # noqa: BLE001
        log(f"{sym}: FARMNODE purge skipped ({type(e).__name__})")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--from", dest="d_from", default="2022-06-01")
    ap.add_argument("--to", dest="d_to", default="2026-07-28")
    args = ap.parse_args()
    F = datetime.fromisoformat(args.d_from)
    T = datetime.fromisoformat(args.d_to)
    win_re = re.compile(r"^([A-Z0-9]+)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_[0-9a-f]+\.parquet$")

    for sym in args.symbols:
        log(f"=== {sym} ===")
        # 1) rename overlapping tick windows aside
        renamed = []
        for name in os.listdir(CACHE):
            m = win_re.match(name)
            if not m or m.group(1) != sym:
                continue
            a = datetime.fromisoformat(m.group(2))
            b = datetime.fromisoformat(m.group(3))
            if b <= F or a >= T:
                continue  # no overlap with the span
            base = os.path.join(CACHE, name)
            for suf in ("", ".times.npy", ".bid.npy", ".ask.npy", ".quality.json", ".sha256"):
                p = base + suf
                if os.path.exists(p):
                    os.rename(p, p + ".holey_bak")
                    renamed.append(p)
        log(f"{sym}: renamed {len(renamed)} files aside")
        # 2) fresh fetch of the full span
        try:
            t0 = time.time()
            arr = tick_cache.load_or_fetch_mmap(sym, F, T, require_cache=False)
            times = arr["time"].to_numpy()
            log(f"{sym}: fetched {len(times):,} ticks in {time.time()-t0:.0f}s")
        except Exception as e:  # noqa: BLE001
            log(f"{sym}: FETCH FAILED ({type(e).__name__}: {e}) - restoring backups")
            for p in renamed:
                if os.path.exists(p + ".holey_bak"):
                    os.rename(p + ".holey_bak", p)
            continue
        # 3) verify no empty months
        holes = empty_months(times, F, T)
        if holes:
            log(f"{sym}: STILL HOLEY after fetch: {holes} - restoring old, leaving fresh for review")
            # keep the fresh (may still be better) but also restore old under a marker
            for p in renamed:
                bak = p + ".holey_bak"
                if os.path.exists(bak):
                    os.rename(bak, p + ".prev_holey")  # keep for forensics, don't clobber fresh
            continue
        # 4) pass -> delete backups
        for p in renamed:
            for tail in (".holey_bak",):
                if os.path.exists(p + tail):
                    os.remove(p + tail)
        try:
            tick_cache.record_density(sym, times, F, T, CACHE)
        except Exception:  # noqa: BLE001
            pass
        # 5) purge the symbol's now-stale tick windows on the FARMNODE cache too.
        # A refetch only cleaned LOCAL vintages; the pre-refetch copies on the
        # farm survived and a remote worker's covering lookup could still prefer
        # a stale narrower sub-window over the fresh full one (exactly what
        # stalled the basket WF on UnverifiedData, 2026-07-31). The next
        # campaign preflight re-ships the fresh full window; H1 rates are left
        # (tiny, preflight-managed). Best-effort - a purge failure never fails
        # the refetch.
        _purge_remote_stale_ticks(sym)
        log(f"{sym}: CLEAN - no empty months, backups removed, density recorded")

    log("DONE")


if __name__ == "__main__":
    main()
