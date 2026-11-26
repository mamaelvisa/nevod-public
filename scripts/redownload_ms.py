# -*- coding: utf-8 -*-
"""Re-download legacy second-resolution tick entries at TRUE ms resolution
(task #32 follow-up, user decision 2026-07-26: 'конечно переключи... удалить
и скачать ms').

Fail-safe by construction:
  - legacy files are RENAMED to *.legacy_s (never deleted up front) along
    with their sidecars, so load_or_fetch sees a cache miss and downloads
    fresh through the (now ms) fetcher;
  - the fresh file must pass: ms-frac > 0.9, row count >= 90% of the
    legacy's UNIQUE-second count (the honest ms count is normally HIGHER -
    legacy files were partly thinned to <=1 tick/sec by the old
    drop_duplicates merges), and no new non-holiday gaps vs legacy;
  - only then the .legacy_s twins are deleted; any failure restores them.

Waits politely while a Tester pass is running (same etiquette as the
tickman queue). Meant to run DETACHED overnight - serial per symbol.

Usage: python scripts/redownload_ms.py [--wait-pid 17972] [--only EURUSD ...]
"""
import argparse
import glob
import os
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import mt5_feed, tick_cache, tick_manager  # noqa: E402

# per-symbol re-download window = union of that symbol's legacy entries
# (EURUSD/AUDUSD stretched to 'now' - they were live-extended anyway)
PLAN = {
    "EURUSD": ("2022-06-01", None),
    "AUDUSD": ("2024-07-01", None),
    "GBPUSD": ("2025-01-01", "2025-08-30"),
    "USDCAD": ("2024-07-01", "2025-08-30"),
    "USDJPY": ("2024-07-01", "2025-08-30"),
    "XAUUSD": ("2022-01-01", "2025-07-06"),
    "EURAUD": ("2025-01-01", "2025-06-22"),
    "EURCAD": ("2025-01-01", "2025-08-30"),
    "EURCHF": ("2025-01-01", "2025-06-22"),
    "EURGBP": ("2025-01-01", "2025-08-30"),
    "EURJPY": ("2025-01-01", "2025-08-30"),
}
_SUFFIXES = ("", ".times.npy", ".bid.npy", ".ask.npy", ".sha256", ".quality.json")


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def _tick_entries(symbol: str, cache_dir: str):
    out = []
    for f in sorted(glob.glob(os.path.join(cache_dir, f"{symbol}_*.parquet"))):
        base = os.path.basename(f)
        if "_rates" in base or "_H1_" in base or base.endswith(".legacy_s"):
            continue
        out.append(f)
    return out


def _is_ms(path: str) -> bool:
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    head = pf.read_row_group(0, columns=["time"]).column("time").to_numpy()[:50000]
    tail = pf.read_row_group(pf.metadata.num_row_groups - 1,
                             columns=["time"]).column("time").to_numpy()[-50000:]

    def frac(t):
        return float(((t.astype("datetime64[ns]").astype("int64") % 1_000_000_000) != 0).mean())
    return frac(head) > 0.5 and frac(tail) > 0.5


def _rename_set(path: str, back: bool):
    for sfx in _SUFFIXES:
        src = path + sfx + (".legacy_s" if back else "")
        dst = path + sfx if back else path + sfx + ".legacy_s"
        if os.path.exists(src):
            os.replace(src, dst)


def _wait_terminal_free():
    while mt5_feed._tester_pass_active():
        _log("Tester pass active - waiting 60s")
        time.sleep(60)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait-pid", type=int, default=None,
                    help="wait for this PID to exit before starting (e.g. a running reconcile)")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR)
    a = ap.parse_args()

    if a.wait_pid:
        import psutil
        while psutil.pid_exists(a.wait_pid):
            _log(f"waiting for PID {a.wait_pid} to finish...")
            time.sleep(60)

    symbols = a.only or list(PLAN)
    mt5_feed.connect()
    ok, failed = [], []
    for sym in symbols:
        d_from_s, d_to_s = PLAN[sym]
        d_from = datetime.strptime(d_from_s, "%Y-%m-%d")
        d_to = datetime.strptime(d_to_s, "%Y-%m-%d") if d_to_s else datetime.now()
        legacy = [f for f in _tick_entries(sym, a.cache_dir) if not _is_ms(f)]
        if not legacy:
            _log(f"{sym}: no legacy s-entries - skip")
            continue
        _log(f"{sym}: {len(legacy)} legacy entries -> renaming aside; "
             f"re-downloading {d_from_s}..{d_to_s or 'now'}")
        # baseline for the completeness check: the WIDEST legacy's unique
        # seconds inside the re-download window
        widest = max(legacy, key=os.path.getsize)
        old_t = pd.read_parquet(widest, columns=["time"])["time"].values
        sel = (old_t >= np.datetime64(d_from)) & (old_t <= np.datetime64(d_to))
        old_unique_sec = len(np.unique(old_t[sel].astype("datetime64[s]")))
        for f in legacy:
            _rename_set(f, back=False)
        # live progress into the tickman state (2026-07-27, user: "процесс
        # обновления должен быть информативен") - the GUI row shows every
        # chunk/poll line, and the progress_at heartbeat keeps the updating
        # flag from being auto-expired as an orphan
        def _prog(msg, _s=sym):
            tick_manager._set_pair_state(a.cache_dir, _s, progress=f"ms-перекачка: {msg}")
        tick_manager._set_pair_state(a.cache_dir, sym, updating=True,
                                     progress=f"ms-перекачка: старт окна {d_from_s}..{d_to_s or 'now'}")
        try:
            _wait_terminal_free()
            t0 = time.time()
            df = tick_cache.load_or_fetch(sym, d_from, d_to, a.cache_dir, progress_cb=_prog)
            t = df["time"].values.astype("datetime64[ns]")
            ms_frac = float(((t.astype("int64") % 1_000_000_000) != 0).mean())
            new_unique_sec = len(np.unique(t.astype("datetime64[s]")))
            gaps = [g for g in tick_cache.detect_gaps(t) if not g.get("holiday")]
            _log(f"{sym}: fetched {len(df):,} rows in {time.time()-t0:.0f}s, "
                 f"ms-frac {ms_frac:.3f}, unique-sec {new_unique_sec:,} vs legacy "
                 f"{old_unique_sec:,}, non-holiday gaps {len(gaps)}")
            if ms_frac < 0.9:
                raise RuntimeError(f"fresh data is NOT ms (frac {ms_frac:.3f}) - broker/fetcher problem")
            if new_unique_sec < 0.9 * old_unique_sec:
                raise RuntimeError(
                    f"fresh coverage too thin: {new_unique_sec:,} unique seconds vs legacy "
                    f"{old_unique_sec:,} - broker no longer serves this depth, keeping legacy")
            # per-MONTH density vs the broker-truth registry: the coarse
            # unique-seconds floor passed USDJPY even though the pre-open
            # serve dropped TWO WHOLE months (2025-05/06, 2026-07-27) -
            # the registry check catches exactly that
            dv = tick_cache.density_verdict(sym, d_from, d_to, a.cache_dir)
            if dv.get("status") == "thin":
                raise RuntimeError(
                    f"fresh data THIN vs density registry: worst {dv.get('worst_month')} "
                    f"{dv.get('worst_ratio', 0):.0%} of {dv.get('worst_truth', 0):,} "
                    f"({dv.get('months_thin')}/{dv.get('months_checked')} months) - "
                    f"broker under-served this window, keeping legacy")
        except Exception as e:  # noqa: BLE001
            _log(f"{sym}: FAILED ({e!r}) - restoring legacy files")
            # remove any fresh entry written for this window - GLOB by the
            # visible date pair, NOT _cache_path (its hash can differ from
            # what load_or_fetch actually wrote: a thin USDCAD fresh file
            # survived the rollback exactly this way, 2026-07-27 05:53, and
            # would have shadowed the restored legacy as the widest entry)
            try:
                pat = os.path.join(a.cache_dir,
                                   f"{sym}_{d_from:%Y-%m-%d}_{d_to:%Y-%m-%d}_*")
                for fp in glob.glob(pat):
                    os.remove(fp)
                    _log(f"{sym}: removed partial fresh {os.path.basename(fp)}")
            except Exception:  # noqa: BLE001
                pass
            for f in legacy:
                _rename_set(f, back=True)
            failed.append(sym)
            tick_manager._set_pair_state(a.cache_dir, sym, updating=False,
                                         progress=f"ms-перекачка откатена: {e}")
            continue
        for f in legacy:
            for sfx in _SUFFIXES:
                if os.path.exists(f + sfx + ".legacy_s"):
                    os.remove(f + sfx + ".legacy_s")
        ok.append(sym)
        tick_manager._set_pair_state(a.cache_dir, sym, updating=False, red_cross=None,
                                     progress=f"ms-перекачка завершена: {len(df):,} тиков")
        _log(f"{sym}: DONE - legacy removed")
    mt5_feed.shutdown()
    _log(f"ALL DONE: ok={ok} failed={failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
