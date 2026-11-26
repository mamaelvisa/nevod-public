# -*- coding: utf-8 -*-
"""Reconcile the TWO tick sources - the py parquet cache vs the terminal's own
base - and (optionally) heal the py side (task #32 redesign, 2026-07-26).

WHY THE REDESIGN (the 2026-07-26 AUDCAD incident): the old compare set-diffed
EXACT timestamps. But the cache is MIXED-RESOLUTION per symbol - some parquets
carry real millisecond ticks (the 2022 widest cross files and everything
sliced from them), others are second-floored (EURUSD/AUDUSD/GBPUSD and the
EUR-cross 2025 files) - while fetch_ticks_range builds its "time" from the
SECONDS field (discarding the time_msc column the terminal serves for free).
Comparing an ms parquet against an s fetch finds ~no overlap, the old code
declared all 132M terminal ticks "py-missing" and union-appended them,
corrupting AUDCAD 132.7M -> 182.5M rows (restored from NAS).

The redesigned compare:
  - terminal side timestamps come from time_msc (true ms), then are floored
    to the PY FILE'S OWN resolution (auto-detected per file) - both sides
    always compare in one representation;
  - alignment is duplicate-safe: key = (timestamp, occurrence-within-
    timestamp), so second-floored stores with many ticks per second align
    positionally instead of collapsing;
  - a gross time OFFSET between the stores (GMT/DST/server-vintage class) is
    estimated by cross-correlating per-minute tick counts over +/-3h before
    anything else is compared, and reported;
  - cross-source holes are reported as SPANS (contiguous runs where one side
    has ticks and the other has none within 1s), not raw tick counts;
  - --heal only fills spans where py has STRICTLY ZERO ticks (no dedupe
    ambiguity), inserts terminal ticks converted to the file's own
    resolution, and still refuses wholesale when the overall unmatched
    fraction says "representation/vintage mismatch" rather than "holes".

Usage:
  python scripts/reconcile_ticks.py EURUSD USDJPY            # report only
  python scripts/reconcile_ticks.py all                      # report all
  python scripts/reconcile_ticks.py AUDCAD --heal            # fill strict holes
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import mt5_feed, tick_cache  # noqa: E402
from python_bridge import tick_manager  # noqa: E402

_NS = 1_000_000_000
_ALIGN_TOL_NS = 1 * _NS          # nearest-time tolerance for hole detection
_HOLE_MIN_SEC = 60               # a cross-source hole span must be at least this long
_HOLE_MIN_TICKS = 50             # ... and miss at least this many ticks
_UNMATCHED_HEAL_CEILING = 0.20   # >20% of terminal ticks unmatched => refuse heal
_OFFSET_SEARCH_MIN = 180         # +/- minutes for the offset scan


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def _non_holiday_hole_hours(times) -> float:
    gaps = [g for g in tick_cache.detect_gaps(times) if not g.get("holiday")]
    return round(sum(g["duration_hours"] for g in gaps), 1)


def _detect_resolution(t_ns: np.ndarray) -> str:
    """'ms' if the file carries sub-second timestamps, else 's'."""
    sample = t_ns[:: max(len(t_ns) // 100_000, 1)]
    return "ms" if float(((sample % _NS) != 0).mean()) > 0.5 else "s"


def _estimate_offset_minutes(py_ns: np.ndarray, term_ns: np.ndarray) -> tuple[int, float]:
    """Cross-correlate per-minute tick counts over +/-_OFFSET_SEARCH_MIN.
    Returns (best_lag_minutes, peak_ratio). lag > 0 means the terminal's
    clock reads LATER than py's for the same market events. peak_ratio is
    best/second-best - near 1.0 means 'no clear offset signal' (don't act).
    A ~30-day slice from the overlap middle keeps this cheap."""
    lo = max(py_ns[0], term_ns[0])
    hi = min(py_ns[-1], term_ns[-1])
    if hi <= lo:
        return 0, 1.0
    mid = lo + (hi - lo) // 2
    half = min((hi - lo) // 2, 15 * 86400 * _NS)
    w_lo, w_hi = mid - half, mid + half

    def _counts(t):
        t = t[(t >= w_lo) & (t <= w_hi)]
        if not len(t):
            return None
        m = ((t - w_lo) // (60 * _NS)).astype(np.int64)
        return np.bincount(m, minlength=int((w_hi - w_lo) // (60 * _NS)) + 1).astype(np.float64)

    a, b = _counts(py_ns), _counts(term_ns)
    if a is None or b is None:
        return 0, 1.0
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    lags = range(-_OFFSET_SEARCH_MIN, _OFFSET_SEARCH_MIN + 1)
    scores = []
    for lag in lags:
        if lag >= 0:
            s = float(np.dot(a[lag:], b[: n - lag])) if n > lag else 0.0
        else:
            s = float(np.dot(a[: n + lag], b[-lag:])) if n > -lag else 0.0
        scores.append(s)
    scores = np.array(scores)
    best_i = int(scores.argmax())
    best = scores[best_i]
    scores[best_i] = -np.inf
    second = scores.max()
    ratio = float(best / second) if second > 0 else float("inf")
    # sign flip: correlation lag +N means PY's events sit N minutes later;
    # report the TERMINAL-relative offset (+N = terminal clock reads later)
    return -list(lags)[best_i], round(ratio, 2)


def _dup_key(t_ns: np.ndarray) -> np.ndarray:
    """Occurrence index within equal consecutive timestamps (arrays are
    sorted): [t,t,t,u] -> [0,1,2,0]. Makes duplicate timestamps alignable."""
    if not len(t_ns):
        return np.zeros(0, dtype=np.int64)
    new_group = np.concatenate(([True], t_ns[1:] != t_ns[:-1]))
    idx = np.arange(len(t_ns), dtype=np.int64)
    starts = np.maximum.accumulate(np.where(new_group, idx, 0))
    return idx - starts


def _missing_spans(have_ns: np.ndarray, want_ns: np.ndarray):
    """Spans of `want` ticks with NO `have` tick within _ALIGN_TOL_NS.
    Returns list of dicts (start/end ISO, n_ticks, seconds); vectorized."""
    if not len(want_ns):
        return []
    if not len(have_ns):
        idxs = np.arange(len(want_ns))
        missing = np.ones(len(want_ns), dtype=bool)
    else:
        pos = np.searchsorted(have_ns, want_ns)
        left = have_ns[np.clip(pos - 1, 0, len(have_ns) - 1)]
        right = have_ns[np.clip(pos, 0, len(have_ns) - 1)]
        dist = np.minimum(np.abs(want_ns - left), np.abs(right - want_ns))
        missing = dist > _ALIGN_TOL_NS
        idxs = np.where(missing)[0]
        if not len(idxs):
            return []
    # contiguous index runs -> spans
    breaks = np.where(np.diff(idxs) > 1)[0]
    run_starts = np.concatenate(([0], breaks + 1))
    run_ends = np.concatenate((breaks, [len(idxs) - 1]))
    spans = []
    for s, e in zip(run_starts, run_ends):
        i0, i1 = idxs[s], idxs[e]
        dur = (want_ns[i1] - want_ns[i0]) / _NS
        n = i1 - i0 + 1
        if dur >= _HOLE_MIN_SEC and n >= _HOLE_MIN_TICKS:
            spans.append({
                "start": str(np.int64(want_ns[i0]).astype("datetime64[ns]")),
                "end": str(np.int64(want_ns[i1]).astype("datetime64[ns]")),
                "seconds": round(float(dur), 1), "n_ticks": int(n),
            })
    return spans


def reconcile_one(symbol: str, cache_dir: str, heal: bool) -> dict:
    entry = tick_manager._widest_entry(symbol, cache_dir)
    if entry is None:
        return {"symbol": symbol, "error": "no cached window"}
    path, d_from, d_to = entry
    py = pd.read_parquet(path)
    term = mt5_feed.fetch_ticks_range(symbol, d_from, d_to)

    py_ns = py["time"].values.astype("datetime64[ns]").astype("int64")
    res = _detect_resolution(py_ns)
    # terminal truth at TRUE ms, then floored to the py file's own resolution
    term_ms_ns = (term["time_msc"].values.astype("int64") * 1_000_000
                  if "time_msc" in term.columns
                  else term["time"].values.astype("datetime64[ns]").astype("int64"))
    order = np.argsort(term_ms_ns, kind="stable")
    term = term.iloc[order].reset_index(drop=True)
    term_ms_ns = term_ms_ns[order]
    term_ns = term_ms_ns if res == "ms" else (term_ms_ns // _NS) * _NS

    offset_min, offset_conf = _estimate_offset_minutes(py_ns, term_ns)

    # Duplicate-safe exact alignment in the file's own representation, pure
    # searchsorted (no hash joins - these arrays reach 132M+ rows): the k-th
    # tick of a timestamp on one side matches the k-th tick of the same
    # timestamp on the other. Both arrays are time-sorted, dup keys ascend.
    term_k = _dup_key(term_ns)
    py_k = _dup_key(py_ns)
    lo = np.searchsorted(py_ns, term_ns, "left")
    hi = np.searchsorted(py_ns, term_ns, "right")
    shared_mask_term = term_k < (hi - lo)
    n_shared = int(shared_mask_term.sum())
    frac_unmatched_term = 1.0 - n_shared / max(len(term), 1)
    t_lo = np.searchsorted(term_ns, py_ns, "left")
    t_hi = np.searchsorted(term_ns, py_ns, "right")
    frac_unmatched_py = 1.0 - int((py_k < (t_hi - t_lo)).sum()) / max(len(py), 1)

    # bid drift on aligned pairs (beyond the known 1-ulp copy noise)
    point = max(tick_cache.load_pip_size(symbol, cache_dir) / 10.0, 1e-9)
    py_pos = (lo + term_k)[shared_mask_term]
    real_diff = int((np.abs(py["bid"].values[py_pos]
                            - term["bid"].values[shared_mask_term]) > point).sum())

    py_missing = _missing_spans(py_ns, term_ns)     # terminal has, py doesn't
    term_missing = _missing_spans(term_ns, py_ns)   # py has, terminal doesn't

    out = {
        "symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
        "py_resolution": res,
        "n_py": len(py), "n_term": len(term), "n_shared": n_shared,
        "frac_unmatched_term": round(frac_unmatched_term, 4),
        "frac_unmatched_py": round(frac_unmatched_py, 4),
        "offset_minutes": offset_min, "offset_confidence": offset_conf,
        "real_diff_gt_point": real_diff,
        "py_missing_spans": py_missing,
        "term_missing_spans": term_missing,
        "py_hole_hours": _non_holiday_hole_hours(py["time"].values),
        "term_hole_hours": _non_holiday_hole_hours(term["time"].values),
        "healed_added": 0, "heal_refused": None,
    }

    if offset_min != 0 and offset_conf > 1.5:
        out["heal_refused"] = (f"clock offset detected ({offset_min} min, conf "
                               f"{offset_conf}) - fix representation first, never heal across an offset")
        return out

    if heal:
        if frac_unmatched_term > _UNMATCHED_HEAL_CEILING:
            out["heal_refused"] = (
                f"unmatched terminal fraction {frac_unmatched_term:.1%} > "
                f"{_UNMATCHED_HEAL_CEILING:.0%} - representation/vintage mismatch, "
                f"not fillable holes (2026-07-26 AUDCAD incident class)")
        elif py_missing:
            # STRICT-ZERO fills only: terminal rows inside spans where py has
            # no tick at all - no dedupe ambiguity, cache resolution preserved
            add_rows = []
            for span in py_missing:
                s_ns = np.datetime64(span["start"]).astype("datetime64[ns]").astype("int64")
                e_ns = np.datetime64(span["end"]).astype("datetime64[ns]").astype("int64")
                if np.any((py_ns >= s_ns - _ALIGN_TOL_NS) & (py_ns <= e_ns + _ALIGN_TOL_NS)):
                    continue  # not strictly empty on the py side - skip
                sel = (term_ns >= s_ns) & (term_ns <= e_ns)
                chunk = term.loc[sel, [c for c in py.columns if c in term.columns]].copy()
                chunk["time"] = pd.to_datetime(term_ns[sel])
                add_rows.append(chunk)
            if add_rows:
                added = pd.concat(add_rows, ignore_index=True)
                union = (pd.concat([py, added], ignore_index=True)
                         .sort_values("time", kind="stable").reset_index(drop=True))
                gaps = tick_cache.detect_gaps(union["time"].values)
                union.to_parquet(path, index=False)
                tick_cache._write_quality(path, tick_cache._quality_from_gaps(symbol, gaps, d_from, d_to))
                for sidecar in (path + ".times.npy", path + ".bid.npy", path + ".ask.npy", path + ".sha256"):
                    try:
                        os.remove(sidecar)
                    except OSError:
                        pass
                out["healed_added"] = len(added)
            else:
                out["heal_refused"] = "py-missing spans exist but none are strictly empty on the py side"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbols", nargs="+", help="symbols, or 'all'")
    ap.add_argument("--heal", action="store_true",
                    help="fill STRICT-ZERO py holes from the terminal (resolution-preserving)")
    ap.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR)
    a = ap.parse_args()
    symbols = (tick_cache.cached_symbols(a.cache_dir) if a.symbols == ["all"] else a.symbols)

    try:
        mt5_feed.connect()
    except Exception as e:  # noqa: BLE001
        _log(f"MT5 connect failed: {e!r} - aborting (need a live terminal)")
        return 1
    results = []
    try:
        for i, sym in enumerate(symbols, 1):
            _log(f"[{i}/{len(symbols)}] {sym}: reconciling ...")
            try:
                r = reconcile_one(sym, a.cache_dir, a.heal)
            except Exception as e:  # noqa: BLE001
                r = {"symbol": sym, "error": f"{type(e).__name__}: {e}"}
            results.append(r)
            if r.get("error"):
                _log(f"    {sym}: ERROR {r['error']}")
            else:
                _log(f"    {sym} {r['window']} [{r['py_resolution']}]: py={r['n_py']:,} "
                     f"term={r['n_term']:,} shared={r['n_shared']:,} "
                     f"(unmatched term {r['frac_unmatched_term']:.2%} / py {r['frac_unmatched_py']:.2%}) "
                     f"offset={r['offset_minutes']}m(conf {r['offset_confidence']}) "
                     f"drift>{1}pt={r['real_diff_gt_point']} | spans py-missing "
                     f"{len(r['py_missing_spans'])} term-missing {len(r['term_missing_spans'])}"
                     + (f" | HEALED +{r['healed_added']:,}" if r.get("healed_added") else "")
                     + (f" | HEAL REFUSED: {r['heal_refused']}" if r.get("heal_refused") else ""))
    finally:
        mt5_feed.shutdown()

    flagged = [r for r in results if not r.get("error")
               and (r["real_diff_gt_point"] or r["py_missing_spans"] or r["term_missing_spans"]
                    or r["offset_minutes"])]
    _log(f"DONE. {len(results)} symbol(s); {len(flagged)} flagged; "
         f"healed {sum(r.get('healed_added', 0) for r in results):,} ticks total")
    with open(os.path.join(ROOT, "logs", "reconcile_ticks_last.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, default=str, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
