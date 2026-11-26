# -*- coding: utf-8 -*-
"""dw-05 (rv-shared-1 H7): scripts/year_verify_campaign.py _review_window merged a refetched span with a
GLOBAL drop_duplicates(subset="time"), the merge python_bridge/tick_cache.py:211-215 bans on tick data.

On a second-floored tape the honest file keeps several distinct ticks in one second; a global exact-time
dedupe collapses them to one per second all over the file, and the millisecond rows of the refetched
span that duplicate the flanking ticks survive it (12:00:05.000 vs 12:00:05.300 never compare equal).
The merge must splice ONLY the rows strictly inside each gap, through tick_cache.splice_into_gap.
Hermetic: temp parquet, stubbed tick_cache I/O and a fake mt5_feed; no terminal, no cache.
"""
import os
import sys
import types
from datetime import datetime

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import python_bridge  # noqa: E402
import year_verify_campaign as YV  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

T = pd.Timestamp


def _frame(rows):
    return pd.DataFrame({"time": pd.to_datetime([r[0] for r in rows]).astype("datetime64[ns]"),
                         "bid": [r[1] for r in rows], "ask": [r[1] + 0.0001 for r in rows]})


def test_refill_splices_inside_gap_and_keeps_same_second_ticks(tmp_path, monkeypatch):
    # second-floored base: three DISTINCT ticks inside 10:00:05, a two-hour hole, two ticks in 12:00:00
    base = _frame([("2025-06-13 10:00:04", 1.0990),
                   ("2025-06-13 10:00:05", 1.1000), ("2025-06-13 10:00:05", 1.1010),
                   ("2025-06-13 10:00:05", 1.1020),
                   ("2025-06-13 12:00:00", 1.1200), ("2025-06-13 12:00:00", 1.1210)])
    path = str(tmp_path / "entry.parquet")
    base.to_parquet(path)
    # the broker's ms answer covers the flanks too: they are the SAME real ticks as the base's
    span = _frame([("2025-06-13 10:00:05.300", 1.1010), ("2025-06-13 11:00:00.500", 1.1100),
                   ("2025-06-13 12:00:00.100", 1.1200)])
    gap = {"start": "2025-06-13T10:00:05", "end": "2025-06-13T12:00:00", "duration_hours": 2.0}
    written = {}
    tc = YV.tick_cache
    monkeypatch.setattr(tc, "assemble_window", lambda *a, **k: None)
    monkeypatch.setattr(tc, "load_quality", lambda *a, **k: {"gaps": [dict(gap)]})
    monkeypatch.setattr(tc, "_cache_path", lambda *a, **k: path)
    monkeypatch.setattr(tc, "_write_entry_atomic", lambda p, df, *a, **k: written.setdefault("df", df))
    monkeypatch.setattr(tc, "mark_verified", lambda *a, **k: None)
    fake = types.ModuleType("python_bridge.mt5_feed")
    fake.fetch_ticks_range = lambda sym, lo, hi, **k: span.copy()
    monkeypatch.setitem(sys.modules, "python_bridge.mt5_feed", fake)
    monkeypatch.setattr(python_bridge, "mt5_feed", fake, raising=False)

    verdict, _detail = YV._review_window("EURUSD", datetime(2025, 6, 1), datetime(2025, 7, 1))
    got = written["df"]
    assert verdict == "verified"
    # every base tick kept (6), plus exactly the one tick strictly inside the hole, floored to seconds
    assert len(got) == 7, got
    assert (got["time"] == T("2025-06-13 10:00:05")).sum() == 3
    assert (got["time"] == T("2025-06-13 12:00:00")).sum() == 2
    assert T("2025-06-13 11:00:00") in set(got["time"])
    assert not (got["time"].astype("int64") % 1_000_000_000).any()      # no ms row in an s file
    assert got["time"].is_monotonic_increasing
