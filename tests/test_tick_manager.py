"""Tick Manager backend (docs/TICK_MANAGER_SPEC.md) - status/segments/
gate logic against a synthetic cache dir; no MT5, no network."""

import json
import os
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from python_bridge import tick_cache, tick_manager


@pytest.fixture()
def cache(tmp_path, monkeypatch):
    """A synthetic broker cache with one GBPJPY window carrying one hole
    and one patched segment in its quality sidecar."""
    d = str(tmp_path)
    df = pd.DataFrame({
        "time": pd.date_range("2025-01-01", "2025-03-01", freq="1h"),
    })
    df["bid"] = 190.0
    df["ask"] = 190.01
    path = os.path.join(
        d, "GBPJPY_2025-01-01_2025-03-01_0123456789abcdef.parquet")
    df.to_parquet(path, index=False)
    quality = {
        "symbol": "GBPJPY", "bad_data_percent": 1.5,
        "gaps": [{"start": "2025-01-20T00:00:00", "end": "2025-01-21T00:00:00",
                  "duration_hours": 24.0, "holiday": "Martin Luther King Jr. Day"}],
        "synthetic_patches": [{"start": "2025-02-10T00:00:00", "end": "2025-02-10T12:00:00"}],
    }
    json.dump(quality, open(path + ".quality.json", "w"))
    return d


def test_status_segments_scale_and_colors(cache):
    st = tick_manager.pair_status("GBPJPY", cache, now=datetime(2025, 3, 10))
    assert st.covered_from == "2025-01-01" and st.covered_to == "2025-03-01"
    kinds = sorted(s["kind"] for s in st.segments)
    assert kinds == ["hole", "patched"]
    hole = next(s for s in st.segments if s["kind"] == "hole")
    # 24h of a 59-day range ~ 1.7%; offset ~ 19/59 ~ 32%
    assert 1.0 < hole["pct"] < 2.5
    assert 30.0 < hole["offset_pct"] < 34.0
    assert st.verdict == "defects"


def test_status_stale_and_green(cache):
    # remove defects -> stale (age > 21d from 2025-05-01)
    path = os.path.join(cache, "GBPJPY_2025-01-01_2025-03-01_0123456789abcdef.parquet")
    json.dump({"symbol": "GBPJPY", "gaps": [], "synthetic_patches": []},
              open(path + ".quality.json", "w"))
    st = tick_manager.pair_status("GBPJPY", cache, now=datetime(2025, 5, 1))
    assert st.verdict == "stale" and "устарели" in st.reason
    st2 = tick_manager.pair_status("GBPJPY", cache, now=datetime(2025, 3, 10))
    assert st2.verdict == "green"


def test_gate_rejects_defects_stale_and_uncovered(cache):
    # defects present
    r = tick_manager.assert_ready("GBPJPY", datetime(2025, 1, 5), datetime(2025, 2, 1), cache)
    assert not r["ready"] and "дефект" in r["reason"]
    # clean sidecar: coverage checks
    path = os.path.join(cache, "GBPJPY_2025-01-01_2025-03-01_0123456789abcdef.parquet")
    json.dump({"symbol": "GBPJPY", "gaps": [], "synthetic_patches": []},
              open(path + ".quality.json", "w"))
    r = tick_manager.assert_ready("GBPJPY", datetime(2024, 12, 1), datetime(2025, 2, 1), cache)
    assert not r["ready"] and "покрывают только с" in r["reason"]
    r = tick_manager.assert_ready("GBPJPY", datetime(2025, 1, 5), datetime(2025, 6, 1), cache)
    assert not r["ready"] and "не покрыта" in r["reason"]
    r = tick_manager.assert_ready("GBPJPY", datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert r["ready"]


def test_red_cross_state_round_trip(cache):
    tick_manager._set_pair_state(cache, "GBPJPY", red_cross="test reason")
    st = tick_manager.pair_status("GBPJPY", cache, now=datetime(2025, 3, 10))
    assert st.verdict == "red_cross" and st.reason == "test reason"
    tick_manager._set_pair_state(cache, "GBPJPY", red_cross=None)
    st = tick_manager.pair_status("GBPJPY", cache, now=datetime(2025, 3, 10))
    assert st.verdict == "defects"  # falls back to the sidecar's holes


def test_config_bootstrap_lists_cached_symbols(cache):
    cfg = tick_manager.load_config(cache)
    broker = tick_cache.get_active_broker()
    assert cfg["brokers"][broker]["pairs"] == ["GBPJPY"]
    assert cfg["brokers"][broker]["freshness_days"] == 21
    assert os.path.exists(os.path.join(cache, "manager_config.json"))


def test_broker_cache_dir_default_stays_flat(tmp_path):
    # migration constraint: the default broker keeps the legacy flat layout
    assert tick_cache.broker_cache_dir(str(tmp_path)) == str(tmp_path)
    other = tick_cache.broker_cache_dir(str(tmp_path), "ICMarkets-Demo")
    assert other.endswith("ICMarkets-Demo") and os.path.isdir(other)


def test_verified_window_holes_do_not_block_verdict(cache):
    # a human-accepted window (mark_verified) keeps its holes drawn on the
    # bar but the verdict stops being "defects" (XAUUSD holiday closures)
    import json as _json
    from datetime import datetime as _dt
    path = os.path.join(cache, "GBPJPY_2025-01-01_2025-03-01_0123456789abcdef.parquet")
    q = _json.load(open(path + ".quality.json"))
    q["verified"] = True
    _json.dump(q, open(path + ".quality.json", "w"))
    st = tick_manager.pair_status("GBPJPY", cache, now=_dt(2025, 3, 10))
    assert st.verdict == "green"
    assert any(s["kind"] == "hole" for s in st.segments)  # still on the bar


# --- spec §8: partial-run semantics (pause, don't kill) ---------------------
# The section's whole point: a 3-pair task where 2 pairs have bad ticks must
# run the healthy one and PAUSE for the rest, not die. assert_ready() answers
# for a single symbol, so a caller looping over it can only take
# all-or-nothing - the split is what makes the pause decidable.

def _clean_sidecar(cache_dir, symbol="GBPJPY"):
    path = os.path.join(
        cache_dir, f"{symbol}_2025-01-01_2025-03-01_0123456789abcdef.parquet")
    json.dump({"symbol": symbol, "gaps": [], "synthetic_patches": []},
              open(path + ".quality.json", "w"))


def test_partition_splits_healthy_pairs_from_blocked_ones(cache):
    _clean_sidecar(cache)
    part = tick_manager.partition_ready(
        ["GBPJPY", "EURUSD"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert part["ready"] == ["GBPJPY"]
    assert list(part["blocked"]) == ["EURUSD"]      # no data at all
    assert part["verdict"] == "partial"
    # the ready pair's checksum rides along for the §7 hash gate (None in
    # this synthetic cache - what matters is that only ready pairs get one)
    assert list(part["checksums"]) == ["GBPJPY"]


def test_partition_verdicts_at_both_extremes(cache):
    _clean_sidecar(cache)
    allr = tick_manager.partition_ready(
        ["GBPJPY"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert allr["verdict"] == "all_ready" and not allr["blocked"]
    none = tick_manager.partition_ready(
        ["EURUSD", "USDJPY"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert none["verdict"] == "none_ready" and not none["ready"]


def test_partition_preserves_caller_order(cache):
    _clean_sidecar(cache)
    _clean_sidecar(cache, "GBPJPY")
    part = tick_manager.partition_ready(
        ["EURUSD", "GBPJPY", "USDJPY"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert list(part["blocked"]) == ["EURUSD", "USDJPY"]


def test_resume_only_when_every_blocked_pair_is_repaired(cache):
    """A paused ticket goes back to queued once nothing is blocking it."""
    r = tick_manager.resume_ready(
        ["GBPJPY"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert not r["resumable"] and r["now_ready"] == []   # defects still there
    _clean_sidecar(cache)
    r = tick_manager.resume_ready(
        ["GBPJPY"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert r["resumable"] and r["now_ready"] == ["GBPJPY"]
    mixed = tick_manager.resume_ready(
        ["GBPJPY", "EURUSD"], datetime(2025, 1, 5), datetime(2025, 2, 20), cache)
    assert not mixed["resumable"]
    assert mixed["now_ready"] == ["GBPJPY"]             # partial progress is visible
