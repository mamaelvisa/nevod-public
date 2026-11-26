# -*- coding: utf-8 -*-
"""Parquet integrity guard (2026-07-25): an interrupted write leaves an all-zero
/ truncated *.parquet stub (6 EURUSD *_rates.parquet, 32KB of zeros, were found
this way) that raises ArrowInvalid only at READ time. _parquet_ok magic-byte
checks it so the covering-window scan SKIPS it (and callers re-fetch) instead of
crashing on the stale corrupt file."""
from datetime import datetime

import pandas as pd

from python_bridge import tick_cache as tc


def _good_parquet(path):
    pd.DataFrame({"time": pd.to_datetime([0, 1], unit="s"),
                  "bid": [1.0, 1.0], "ask": [1.1, 1.1]}).to_parquet(path)


def test_parquet_ok_detects_corrupt(tmp_path):
    good = tmp_path / "good.parquet"
    _good_parquet(good)
    assert tc._parquet_ok(str(good)) is True
    stub = tmp_path / "stub.parquet"
    stub.write_bytes(b"\x00" * 32768)          # interrupted-write all-zero stub
    assert tc._parquet_ok(str(stub)) is False
    empty = tmp_path / "empty.parquet"
    empty.write_bytes(b"")
    assert tc._parquet_ok(str(empty)) is False
    assert tc._parquet_ok(str(tmp_path / "missing.parquet")) is False


def test_find_covering_window_skips_corrupt(tmp_path):
    d0, d1 = datetime(2025, 1, 10), datetime(2025, 1, 20)
    # only candidate covers the request but is CORRUPT -> must be skipped (None)
    bad = tmp_path / "EURUSD_2025-01-01_2025-03-01_aaaaaaaaaaaaaaaa.parquet"
    bad.write_bytes(b"\x00" * 4096)
    assert tc._find_covering_window("EURUSD", d0, d1, str(tmp_path)) is None
    # a good wider window is now selected instead
    good = tmp_path / "EURUSD_2025-01-01_2025-06-01_bbbbbbbbbbbbbbbb.parquet"
    _good_parquet(good)
    assert tc._find_covering_window("EURUSD", d0, d1, str(tmp_path)) == str(good)


def test_find_covering_rate_window_skips_corrupt(tmp_path):
    d0, d1 = datetime(2025, 1, 10), datetime(2025, 1, 20)
    bad = tmp_path / "EURUSD_M1_2025-01-01_2025-03-01_aaaaaaaaaaaaaaaa_rates.parquet"
    bad.write_bytes(b"\x00" * 4096)
    assert tc._find_covering_rate_window("EURUSD", "M1", d0, d1, str(tmp_path)) is None
    good = tmp_path / "EURUSD_M1_2025-01-01_2025-06-01_bbbbbbbbbbbbbbbb_rates.parquet"
    _good_parquet(good)
    assert tc._find_covering_rate_window("EURUSD", "M1", d0, d1, str(tmp_path)) == str(good)
