# -*- coding: utf-8 -*-
"""Tests for scripts/tick_gc.py - the tick-cache garbage collector.

Core contract: SCAN flags ONLY windows that are fully covered by a wider
same-key window; --prune deletes exactly those (parquet + every sidecar)
and leaves the wide/independent windows untouched. Dry-run is the default.
"""
import os
import sys
from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import tick_cache  # noqa: E402
import tick_gc  # noqa: E402


def _dense_ticks(start, end):
    idx = pd.date_range(start, end, periods=40)
    return pd.DataFrame({"time": idx, "bid": [1.1] * len(idx), "ask": [1.1002] * len(idx)})


def _make_tick_window(cache_dir, symbol, date_from, date_to):
    """Create a genuine cache entry via load_or_fetch (parquet + quality
    sidecar), mocking MT5 so nothing real is contacted."""
    ticks = _dense_ticks(date_from, date_to)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=ticks):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
    return tick_cache._cache_path(symbol, date_from, date_to, cache_dir)


def _build_wide_narrow_independent(cache_dir, symbol="EURUSD"):
    wide = _make_tick_window(cache_dir, symbol, datetime(2025, 1, 1), datetime(2025, 3, 1))
    narrow = _make_tick_window(cache_dir, symbol, datetime(2025, 1, 10), datetime(2025, 1, 20))
    independent = _make_tick_window(cache_dir, symbol, datetime(2025, 6, 1), datetime(2025, 6, 10))
    return wide, narrow, independent


# --------------------------------------------------------------------------

def test_scan_flags_only_the_covered_narrow_window(tmp_path):
    cache_dir = str(tmp_path)
    wide, narrow, independent = _build_wide_narrow_independent(cache_dir)

    prunable = tick_gc._collect(cache_dir)
    assert len(prunable) == 1
    p = prunable[0]
    assert os.path.join(p.entry.directory, p.entry.name) == narrow
    # reported as covered by the wide window, not the independent one
    assert p.covering.date_from == datetime(2025, 1, 1)
    assert p.covering.date_to == datetime(2025, 3, 1)


def test_prune_removes_narrow_with_all_sidecars_keeps_others(tmp_path):
    cache_dir = str(tmp_path)
    wide, narrow, independent = _build_wide_narrow_independent(cache_dir)

    # give the narrow entry the full set of sidecars so we prove they all go
    symbol = "EURUSD"
    nf, nt = datetime(2025, 1, 10), datetime(2025, 1, 20)
    tick_cache.load_or_fetch_mmap(symbol, nf, nt, cache_dir)   # .times/.bid/.ask.npy
    tick_cache.window_checksum(symbol, nf, nt, cache_dir)       # .sha256

    sidecars = [narrow + s for s in
                (".quality.json", ".times.npy", ".bid.npy", ".ask.npy", ".sha256")]
    assert os.path.exists(narrow)
    for s in sidecars:
        assert os.path.exists(s), f"expected sidecar missing before prune: {s}"

    prunable = tick_gc._collect(cache_dir)
    freed = tick_gc._do_prune(prunable)
    assert freed > 0

    # narrow entry + every sidecar gone
    assert not os.path.exists(narrow)
    for s in sidecars:
        assert not os.path.exists(s), f"sidecar not cleaned: {s}"

    # wide + independent survive untouched
    assert os.path.exists(wide)
    assert os.path.exists(independent)


def test_dry_run_default_deletes_nothing(tmp_path):
    cache_dir = str(tmp_path)
    wide, narrow, independent = _build_wide_narrow_independent(cache_dir)

    rc = tick_gc.main(["--cache-dir", cache_dir])  # no --prune
    assert rc == 0
    # everything still present
    for p in (wide, narrow, independent):
        assert os.path.exists(p)


def test_prune_via_main_removes_only_redundant(tmp_path):
    cache_dir = str(tmp_path)
    wide, narrow, independent = _build_wide_narrow_independent(cache_dir)

    rc = tick_gc.main(["--cache-dir", cache_dir, "--prune"])
    assert rc == 0
    assert not os.path.exists(narrow)
    assert os.path.exists(wide)
    assert os.path.exists(independent)


def test_no_prune_when_no_containment(tmp_path):
    cache_dir = str(tmp_path)
    # two disjoint windows, neither contains the other
    a = _make_tick_window(cache_dir, "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 10))
    b = _make_tick_window(cache_dir, "EURUSD", datetime(2025, 2, 1), datetime(2025, 2, 10))
    assert tick_gc._collect(cache_dir) == []


def test_different_symbols_never_cross_prune(tmp_path):
    cache_dir = str(tmp_path)
    # a wide EURUSD and a narrow GBPUSD whose range sits inside EURUSD's -
    # different symbol, must NOT be pruned
    _make_tick_window(cache_dir, "EURUSD", datetime(2025, 1, 1), datetime(2025, 3, 1))
    gbp = _make_tick_window(cache_dir, "GBPUSD", datetime(2025, 1, 10), datetime(2025, 1, 20))
    prunable = tick_gc._collect(cache_dir)
    assert prunable == []
    assert os.path.exists(gbp)


# --- duplicate exact-range windows: keep exactly one representative --------

def _write_raw_tick_entry(cache_dir, symbol, dfrom, dto, digest):
    name = f"{symbol}_{dfrom}_{dto}_{digest}.parquet"
    path = os.path.join(cache_dir, name)
    _dense_ticks(dfrom, dto).to_parquet(path, index=False)
    return path


def test_exact_duplicate_range_keeps_one_prunes_the_rest(tmp_path):
    cache_dir = str(tmp_path)
    # three byte-distinct files for the IDENTICAL window - two are redundant
    d1 = _write_raw_tick_entry(cache_dir, "EURUSD", "2025-01-01", "2025-02-01", "a" * 16)
    d2 = _write_raw_tick_entry(cache_dir, "EURUSD", "2025-01-01", "2025-02-01", "b" * 16)
    d3 = _write_raw_tick_entry(cache_dir, "EURUSD", "2025-01-01", "2025-02-01", "c" * 16)

    prunable = tick_gc._collect(cache_dir)
    assert len(prunable) == 2  # exactly one representative survives
    pruned_names = {p.entry.name for p in prunable}
    # keeper is the lexicographically smallest filename (the "a" hash)
    assert os.path.basename(d1) not in pruned_names
    assert os.path.basename(d2) in pruned_names
    assert os.path.basename(d3) in pruned_names
    # every pruned twin is covered by a SURVIVING keeper
    for p in prunable:
        assert p.covering.name == os.path.basename(d1)


# --- rate cache (_rates.parquet) uses the same containment logic -----------

def _make_rate_window(cache_dir, symbol, tf, date_from, date_to):
    epoch = tick_cache._epoch_utc
    n = 30
    step = max(1, int((epoch(date_to) - epoch(date_from)) / n))
    bars = pd.DataFrame({
        "time": [epoch(date_from) + i * step for i in range(n)],
        "open": 1.1, "high": 1.11, "low": 1.09, "close": 1.1, "spread": 5,
    })
    with patch("python_bridge.mt5_feed.fetch_rates_range", return_value=bars):
        tick_cache.load_or_fetch_rates(symbol, tf, date_from, date_to, cache_dir)
    return tick_cache._rate_cache_path(symbol, tf, date_from, date_to, cache_dir)


def test_rate_cache_covered_window_is_flagged_and_pruned(tmp_path):
    cache_dir = str(tmp_path)
    wide = _make_rate_window(cache_dir, "EURUSD", "H1", datetime(2025, 1, 1), datetime(2025, 3, 1))
    narrow = _make_rate_window(cache_dir, "EURUSD", "H1", datetime(2025, 1, 10), datetime(2025, 1, 20))

    prunable = tick_gc._collect(cache_dir)
    assert len(prunable) == 1
    assert prunable[0].entry.name == os.path.basename(narrow)
    assert prunable[0].entry.kind == "rate"

    tick_gc._do_prune(prunable)
    assert not os.path.exists(narrow)
    assert os.path.exists(wide)


def test_rate_cache_different_timeframe_never_cross_prunes(tmp_path):
    cache_dir = str(tmp_path)
    # wide H1 and a narrow-range M5 inside it - different timeframe, keep both
    _make_rate_window(cache_dir, "EURUSD", "H1", datetime(2025, 1, 1), datetime(2025, 3, 1))
    m5 = _make_rate_window(cache_dir, "EURUSD", "M5", datetime(2025, 1, 10), datetime(2025, 1, 20))
    assert tick_gc._collect(cache_dir) == []
    assert os.path.exists(m5)


# --- stale *.fetching lock reporting (--caches), conservative --------------

def test_stale_fetching_locks_detected_by_age(tmp_path):
    cache_dir = str(tmp_path)
    stale = os.path.join(cache_dir, "EURUSD_2025-01-01_2025-02-01_deadbeefdeadbeef.parquet.fetching")
    fresh = os.path.join(cache_dir, "GBPUSD_2025-01-01_2025-02-01_cafecafecafecafe.parquet.fetching")
    open(stale, "w").close()
    open(fresh, "w").close()
    old = tick_gc._STALE_LOCK_SECONDS + 600
    now = os.path.getmtime(stale)
    os.utime(stale, (now - old, now - old))

    found = tick_gc._stale_locks(cache_dir)
    assert stale in found
    assert fresh not in found


def test_caches_prune_clears_stale_lock(tmp_path):
    cache_dir = str(tmp_path)
    stale = os.path.join(cache_dir, "EURUSD_2025-01-01_2025-02-01_deadbeefdeadbeef.parquet.fetching")
    open(stale, "w").close()
    now = os.path.getmtime(stale)
    old = tick_gc._STALE_LOCK_SECONDS + 600
    os.utime(stale, (now - old, now - old))

    rc = tick_gc.main(["--cache-dir", cache_dir, "--caches", "--prune"])
    assert rc == 0
    assert not os.path.exists(stale)


def test_verified_window_is_never_pruned(tmp_path):
    """A covered narrow window whose quality.json is verified/patched must be
    PROTECTED (kept), not pruned - it may be more complete than a staler wider
    window that merely contains its date range (2026-07-25 hardening)."""
    cache_dir = str(tmp_path)
    wide, narrow, _independent = _build_wide_narrow_independent(cache_dir)
    # without protection, `narrow` is prunable
    assert any(p.entry.path == narrow for p in tick_gc._collect(cache_dir))
    # stamp the narrow window verified -> it must drop out of the prune set
    import json
    qp = narrow + ".quality.json"
    q = json.load(open(qp, encoding="utf-8"))
    q["verified"] = True
    json.dump(q, open(qp, "w", encoding="utf-8"))
    prunable = tick_gc._collect(cache_dir)
    assert all(p.entry.path != narrow for p in prunable), "verified window must not be pruned"
