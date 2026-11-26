# -*- coding: utf-8 -*-
"""Density gate (2026-07-26): the broker-truth registry + the thin-data refusal
in assert_data_verified. Born from the 48-jobs-on-thin-ticks incident - §5.9
thinning is invisible to detect_gaps (ticks flow continuously, just 2-3x
sparser), so density is judged against per-month truth recorded at genuine
fresh downloads. Real files in tmp_path, no mocks of the code under test."""
from __future__ import annotations

import json
import os
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from python_bridge import tick_cache

D_FROM = datetime(2024, 1, 1)
D_TO = datetime(2024, 4, 1)


def _make_times(months: dict[str, int]) -> np.ndarray:
    """Synthetic tick times: `months` maps 'YYYY-MM' -> tick count, spread
    evenly through the month (density is about COUNT, spacing is irrelevant
    to the gate)."""
    parts = []
    for mk, n in months.items():
        m0 = pd.Timestamp(mk + "-01")
        m1 = m0 + pd.offsets.MonthBegin(1)
        idx = pd.date_range(m0, m1, periods=n + 2, inclusive="neither")[:n]
        # Метки обязаны нести доли секунды: кэш стандартизован на настоящие
        # ms-тики, и entry_resolution() объявляет запись из ровных секунд
        # наследием ('s'), после чего assert_data_verified её отвергает.
        # Плотность, ради которой этот тест написан, от сдвига внутри
        # секунды не меняется - речь о КОЛИЧЕСТВЕ тиков, не о расстановке.
        idx = idx + pd.to_timedelta((np.arange(n) % 900) + 1, unit="ms")
        parts.append(idx.values)
    return np.sort(np.concatenate(parts))


def _write_entry(cache_dir, symbol, months, d_from=D_FROM, d_to=D_TO):
    times = _make_times(months)
    df = pd.DataFrame({"time": times,
                       "bid": np.full(len(times), 1.1),
                       "ask": np.full(len(times), 1.10002)})
    path = tick_cache._cache_path(symbol, d_from, d_to, cache_dir)
    os.makedirs(cache_dir, exist_ok=True)
    df.to_parquet(path, index=False)
    quality = tick_cache._quality_from_gaps(
        symbol, [], d_from, d_to)  # no gaps - density is the ONLY defect
    tick_cache._write_quality(path, quality)
    return path


def test_record_density_full_months_only_and_max_semantics(tmp_path):
    cache = str(tmp_path)
    # window ends mid-April: April is a partial month and must NOT be recorded
    times = _make_times({"2024-01": 1000, "2024-02": 900, "2024-03": 1100})
    extra = pd.date_range("2024-04-01", "2024-04-10", periods=50).values
    all_times = np.sort(np.concatenate([times, extra]))
    n = tick_cache.record_density("EURXXX", all_times, D_FROM, datetime(2024, 4, 10), cache)
    assert n == 3
    reg = tick_cache.load_density_registry(cache)["EURXXX"]
    assert set(reg) == {"2024-01", "2024-02", "2024-03"}
    assert reg["2024-02"]["n"] == 900
    # max-semantics: a later THIN re-record must never lower the truth
    thin = _make_times({"2024-02": 300})
    tick_cache.record_density("EURXXX", thin, datetime(2024, 2, 1), datetime(2024, 3, 1), cache)
    assert tick_cache.load_density_registry(cache)["EURXXX"]["2024-02"]["n"] == 900
    # ... while a DENSER one raises it
    dense = _make_times({"2024-02": 1500})
    tick_cache.record_density("EURXXX", dense, datetime(2024, 2, 1), datetime(2024, 3, 1), cache)
    assert tick_cache.load_density_registry(cache)["EURXXX"]["2024-02"]["n"] == 1500


def test_density_verdict_ok_thin_and_unknown(tmp_path):
    cache = str(tmp_path)
    truth = _make_times({"2024-01": 1000, "2024-02": 1000, "2024-03": 1000})
    tick_cache.record_density("AAABBB", truth, D_FROM, D_TO, cache)
    # dense entry -> ok
    _write_entry(cache, "AAABBB", {"2024-01": 990, "2024-02": 1005, "2024-03": 970})
    dv = tick_cache.density_verdict("AAABBB", D_FROM, D_TO, cache)
    assert dv["status"] == "ok" and dv["months_checked"] == 3
    # thin entry (one month at 40%) -> thin, worst month identified
    _write_entry(cache, "CCCDDD", {"2024-01": 1000, "2024-02": 400, "2024-03": 1000})
    tick_cache.record_density("CCCDDD", truth, D_FROM, D_TO, cache)
    dv = tick_cache.density_verdict("CCCDDD", D_FROM, D_TO, cache)
    assert dv["status"] == "thin"
    assert dv["worst_month"] == "2024-02"
    assert dv["worst_ratio"] == pytest.approx(0.4, abs=0.01)
    # no registry truth at all -> unknown (gate stays silent)
    _write_entry(cache, "EEEFFF", {"2024-01": 10})
    assert tick_cache.density_verdict("EEEFFF", D_FROM, D_TO, cache)["status"] == "unknown"


def test_density_verdict_n_ticks_posthoc_mode(tmp_path):
    cache = str(tmp_path)
    truth = _make_times({"2024-01": 1000, "2024-02": 1000, "2024-03": 1000})
    tick_cache.record_density("GGGHHH", truth, D_FROM, D_TO, cache)
    thin = tick_cache.density_verdict("GGGHHH", D_FROM, D_TO, cache, n_ticks=1100)
    assert thin["status"] == "thin"
    ok = tick_cache.density_verdict("GGGHHH", D_FROM, D_TO, cache, n_ticks=2900)
    assert ok["status"] == "ok"


def test_assert_data_verified_refuses_thin_and_honors_accepted_thin(tmp_path):
    cache = str(tmp_path)
    truth = _make_times({"2024-01": 1000, "2024-02": 1000, "2024-03": 1000})
    tick_cache.record_density("IIIJJJ", truth, D_FROM, D_TO, cache)
    _write_entry(cache, "IIIJJJ", {"2024-01": 300, "2024-02": 300, "2024-03": 300})
    with pytest.raises(tick_cache.UnverifiedDataError, match="THIN"):
        tick_cache.assert_data_verified("IIIJJJ", D_FROM, D_TO, cache)
    # conscious sign-off lets it through (and still surfaces a warning)
    tick_cache.mark_verified("IIIJJJ", D_FROM, D_TO, cache,
                             verified_by="test", allow_thin=True)
    q = tick_cache.assert_data_verified("IIIJJJ", D_FROM, D_TO, cache)
    assert q is not None and q.get("accepted_thin")


def test_assert_data_verified_dense_and_unknown_pass(tmp_path):
    cache = str(tmp_path)
    truth = _make_times({"2024-01": 1000, "2024-02": 1000, "2024-03": 1000})
    tick_cache.record_density("KKKLLL", truth, D_FROM, D_TO, cache)
    _write_entry(cache, "KKKLLL", {"2024-01": 980, "2024-02": 1000, "2024-03": 950})
    assert tick_cache.assert_data_verified("KKKLLL", D_FROM, D_TO, cache) is not None
    # a symbol with NO registry truth is never blocked by the density gate
    _write_entry(cache, "MMMNNN", {"2024-01": 5})
    assert tick_cache.assert_data_verified("MMMNNN", D_FROM, D_TO, cache) is not None
