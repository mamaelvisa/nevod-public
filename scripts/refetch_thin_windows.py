# -*- coding: utf-8 -*-
"""Refetch the THIN campaign tick windows fresh from the broker (2026-07-26).

Discovery (fleet density check, this session): five YEAR_VERIFY exact-window
entries hold 2.5-3x FEWER ticks than the broker's own history for the same
window - the documented stale-.tkc thinning class (ARCHITECTURE §5.9),
invisible to detect_gaps (ticks flow continuously, just at half density).
The warm-up of 2026-07-26 downloaded every campaign symbol fresh and logged
the broker's true per-window counts, which exposed the deficit:

    AUDUSD py 9.3M  vs broker 20.2M   (0.46)   conversion pair for *AUD
    EURUSD py 13.0M vs broker 31.2M   (0.42)   6 primary jobs
    USDCAD py 10.5M vs broker 25.4M   (0.41)   conversion pair for *CAD
    USDJPY py 12.7M vs broker 35.4M   (0.36)   conversion pair for *JPY
    XAUUSD py 30.0M vs broker 88.5M   (0.34)   2 primary jobs

48 of 88 campaign jobs computed their python side on this thin data (8 via
the primary symbol, 40 via the conversion pair) - while the MT5 baselines
are proven valid (a fresh CHFJPY_s5 re-dispatch reproduced the stored pass
to the cent). So the py side must be recomputed on dense data; this script
provides that data.

Mechanism: mt5_feed.fetch_ticks_range DIRECTLY (it deletes the .tkc first,
so this is a genuine fresh broker download - load_or_fetch would instead
serve a thin slice of the thin COVERING file via the covering-window
fallback, which is exactly how these entries got thin during campaign prep).
The thin entry is renamed *.thin_bak first (AUDCAD-incident lesson: keep the
original until the replacement is verified); the fresh count is fail-loud
checked against the warm-up truth (>=90%) before installing.

The determinism gate window (EURUSD 2025-01-01..2025-06-01) is a SEPARATE,
already-dense entry - untouched by design, and the gate keeps reproducing.
The anchor NUMBERS are deliberately not copied here: they were re-taken on
2026-08-18 when the T-091 rounding flags became default-on, and a copy of a
number in prose is exactly what goes stale. Authority is the gate itself,
scripts/verify_engine_determinism.py, which carries its expectations inline.

NEEDS the terminal (serial, ~1.5-2h for all five). Run detached:
    python scripts/refetch_thin_windows.py
"""
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.append(os.path.join(ROOT, "scripts"))      # stan_alert (T-483), appended LAST

from python_bridge import mt5_feed, tick_cache  # noqa: E402
import stan_alert  # noqa: E402

# broker-truth counts from logs/warm_terminal_bases.log (2026-07-26 downloads,
# same window) - the fail-loud floor for each refetch
TRUTH = {
    "AUDUSD": 20_213_030,
    "EURUSD": 31_172_473,
    "USDCAD": 25_447_194,
    "USDJPY": 35_356_433,
    "XAUUSD": 88_451_796,
}
D_FROM = datetime(2024, 7, 1)
D_TO = datetime(2025, 7, 6)
MIN_RATIO = 0.90


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def _alert(msg, severity="warn"):
    """T-483: a text to assistant via scripts/stan_alert.py (the old voice is its
    fallback); never raises."""
    stan_alert.notify("refetch_thin_windows.py", msg, severity=severity)


def refetch_one(sym: str) -> dict:
    path = tick_cache._cache_path(sym, D_FROM, D_TO, tick_cache._DEFAULT_CACHE_DIR)
    _log(f"{sym}: exact-window entry {os.path.basename(path)}")
    t0 = time.time()
    df = mt5_feed.fetch_ticks_range(sym, D_FROM, D_TO,
                                    progress_cb=lambda m, s=sym: _log(f"    {s}: {m}"))
    n = len(df)
    ratio = n / TRUTH[sym]
    _log(f"{sym}: fetched {n:,} ticks (truth {TRUTH[sym]:,}, ratio {ratio:.3f}, "
         f"{time.time()-t0:.0f}s)")
    if ratio < MIN_RATIO:
        # fail-loud: a thin RE-fetch means the broker served stale data again -
        # installing it would just re-poison the cache with a fresh mtime
        return {"symbol": sym, "ok": False,
                "err": f"refetch still thin ({n:,} < {MIN_RATIO:.0%} of {TRUTH[sym]:,}) - NOT installed"}

    # safety: keep the thin original as .thin_bak until the fleet re-run verifies
    for suffix in ("", ".quality.json", ".sha256", ".times.npy", ".bid.npy", ".ask.npy"):
        src = path + suffix
        if os.path.exists(src):
            bak = src + ".thin_bak"
            if os.path.exists(bak):
                os.remove(bak)
            os.rename(src, bak)
    df.to_parquet(path, index=False)
    quality = tick_cache._quality_from_gaps(
        sym, tick_cache.detect_gaps(df["time"].values), D_FROM, D_TO)
    tick_cache._write_quality(path, quality)
    tick_cache.mark_verified(sym, D_FROM, D_TO, verified_by="refetch_thin_windows 2026-07-26")
    _log(f"{sym}: INSTALLED dense entry ({n:,} rows); thin original kept as .thin_bak")
    return {"symbol": sym, "ok": True, "rows": n, "ratio": round(ratio, 3)}


def main() -> int:
    _log(f"refetching {len(TRUTH)} thin windows {D_FROM.date()}..{D_TO.date()} "
         f"(serial, genuine broker downloads)")
    try:
        mt5_feed.connect()
    except Exception as e:  # noqa: BLE001
        _log(f"MT5 connect failed: {e!r} - aborting")
        _alert("Перекачка тонких окон: MT5 недоступен, не запустилась")
        return 1
    results = []
    try:
        for i, sym in enumerate(sorted(TRUTH), 1):
            _log(f"[{i}/{len(TRUTH)}] {sym} ...")
            try:
                results.append(refetch_one(sym))
            except Exception as e:  # noqa: BLE001
                results.append({"symbol": sym, "ok": False, "err": f"{type(e).__name__}: {e}"})
                _log(f"{sym}: FAILED {results[-1]['err']}")
    finally:
        mt5_feed.shutdown()
    ok = [r for r in results if r.get("ok")]
    bad = [r for r in results if not r.get("ok")]
    with open(os.path.join(ROOT, "logs", "refetch_thin_windows_last.json"), "w",
              encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    msg = (f"Перекачка тонких окон: {len(ok)}/{len(results)} установлено"
           + (f", ПРОБЛЕМЫ: {', '.join(r['symbol'] for r in bad)}" if bad else
              " - можно перегонять py-сторону 48 джобов"))
    _log(f"DONE. {msg}")
    _alert(msg, severity="warn" if bad else "info")
    return 0 if not bad else 2


if __name__ == "__main__":
    raise SystemExit(main())
