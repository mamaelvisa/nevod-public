# -*- coding: utf-8 -*-
"""Tests for scripts/spread_hours_map.py (T55 offline half).

Pure in-memory aggregation tests - no tick cache, no parquet. The contract
under test: known hourly spreads in -> known per-hour quantiles, bad-hour
list and daily-range normalization out; server->UTC conversion is DST-aware
(EET/EEST) including the day boundary; empty hours never become "bad".
"""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import spread_hours_map as shm  # noqa: E402

PIP = 0.0001
POINT = 0.00001


def make_ticks(hour_spreads_pips: dict[int, list[float]], day: str = "2025-01-15",
               base: float = 1.10000):
    """Synthetic time-sorted ticks: for each hour, one tick per given spread."""
    times, bids, asks = [], [], []
    for hour in sorted(hour_spreads_pips):
        for k, sp in enumerate(hour_spreads_pips[hour]):
            times.append(np.datetime64(f"{day}T{hour:02d}:00:{k % 60:02d}"))
            bids.append(base)
            asks.append(base + sp * PIP)
    return np.array(times, dtype="datetime64[ns]"), np.array(bids), np.array(asks)


# ------------------------------------------------------- known medians in/out
def test_known_hourly_medians_and_bad_hours():
    # hours 0..9 quiet at 1.0 pip, hour 5 wide at 2.0 pips -> only 5 is bad
    spec = {h: [1.0] * 40 for h in range(10)}
    spec[5] = [2.0] * 40
    t, b, a = make_ticks(spec, day="2025-01-15")  # winter: server = UTC+2
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")  # no shift: pure math
    agg.add(t, b, a)
    st = agg.result(factor=1.5)

    med = {h["hour"]: h["median_pips"] for h in st["hours"]}
    assert med[0] == pytest.approx(1.0)
    assert med[5] == pytest.approx(2.0)
    # overall median: 360 ticks at 1.0, 40 at 2.0 -> 1.0
    assert st["overall_median_pips"] == pytest.approx(1.0)
    assert st["bad_hours_utc"] == [5]
    assert st["bad_hours_tick_share"] == pytest.approx(0.1)
    assert st["bad_hour_threshold_pips"] == pytest.approx(1.5)


def test_quantiles_p75_p95_exact():
    # hour 3: spreads 1..100 pips, one tick each -> p75 = 75, p95 = 95
    spec = {3: [float(v) for v in range(1, 101)]}
    t, b, a = make_ticks(spec)
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    agg.add(t, b, a)
    h3 = agg.result()["hours"][3]
    assert h3["median_pips"] == pytest.approx(50.0)
    assert h3["p75_pips"] == pytest.approx(75.0)
    assert h3["p95_pips"] == pytest.approx(95.0)


def test_zero_spreads_excluded_from_quantiles_but_counted():
    spec = {2: [1.0] * 10}
    t, b, a = make_ticks(spec)
    # append 10 zero-spread ticks in the same hour
    tz = np.array([np.datetime64("2025-01-15T02:30:00")] * 10, dtype="datetime64[ns]")
    bz = np.full(10, 1.10000)
    az = np.full(10, 1.10000)
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    agg.add(np.concatenate([t, tz]), np.concatenate([b, bz]),
            np.concatenate([a, az]))
    st = agg.result()
    h2 = st["hours"][2]
    assert h2["ticks"] == 20                       # share counts all ticks
    assert h2["median_pips"] == pytest.approx(1.0)  # quantile ignores zeros
    assert st["zero_spread_share"] == pytest.approx(0.5)


# --------------------------------------------------------- DST / day boundary
def test_dst_server_to_utc_hours_differ_winter_vs_summer():
    # same server wall-clock 12:00; winter EET = UTC+2, summer EEST = UTC+3
    winter = np.array([np.datetime64("2025-01-15T12:00:00")], dtype="datetime64[ns]")
    summer = np.array([np.datetime64("2025-07-15T12:00:00")], dtype="datetime64[ns]")
    assert shm.to_utc_index(winter, "Europe/Bucharest").hour[0] == 10
    assert shm.to_utc_index(summer, "Europe/Bucharest").hour[0] == 9


def test_day_boundary_server_midnight_lands_on_previous_utc_day():
    # 00:30 server winter -> 22:30 UTC of the PREVIOUS day
    t = np.array([np.datetime64("2025-01-15T00:30:00")], dtype="datetime64[ns]")
    idx = shm.to_utc_index(t, "Europe/Bucharest")
    assert idx.hour[0] == 22
    assert str(idx.date[0]) == "2025-01-14"

    # the aggregator books the tick into UTC hour 22 (a rollover hour)
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="Europe/Bucharest")
    agg.add(t, np.array([1.1]), np.array([1.1 + 1.0 * PIP]))
    st = agg.result()
    assert st["hours"][22]["ticks"] == 1
    assert st["hours"][22]["rollover"] is True
    assert st["hours"][0]["ticks"] == 0


def test_daily_range_split_by_utc_day_not_server_day():
    # two ticks, same SERVER day (00:30 and 12:00 on 2025-01-15), but the
    # first belongs to the previous UTC day -> two UTC days seen, each with
    # zero intraday range
    t = np.array([np.datetime64("2025-01-15T00:30:00"),
                  np.datetime64("2025-01-15T12:00:00")], dtype="datetime64[ns]")
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="Europe/Bucharest")
    agg.add(t, np.array([1.1, 1.2]), np.array([1.1001, 1.2001]))
    st = agg.result()
    assert st["days_seen"] == 2


# ------------------------------------------------------------ daily range
def test_median_daily_range_pips():
    # day 1: mid travels 1.10000..1.10500 (50 pips); day 2: 1.10000..1.10100
    # (10 pips) -> median of [50, 10] = 30 pips
    t = np.array(["2025-01-15T05:00:00", "2025-01-15T15:00:00",
                  "2025-01-16T05:00:00", "2025-01-16T15:00:00"],
                 dtype="datetime64[ns]")
    b = np.array([1.10000, 1.10500, 1.10000, 1.10100])
    a = b.copy()  # zero spread - excluded from quantiles, fine for range
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    agg.add(t, b, a)
    st = agg.result()
    assert st["median_daily_range_pips"] == pytest.approx(30.0)


# ------------------------------------------------------------- empty hours
def test_empty_hours_are_none_and_never_bad():
    spec = {10: [1.0] * 50}
    t, b, a = make_ticks(spec)
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    agg.add(t, b, a)
    st = agg.result(factor=1.5)
    for h in st["hours"]:
        if h["hour"] != 10:
            assert h["ticks"] == 0
            assert h["median_pips"] is None
            assert h["p75_pips"] is None
    assert st["bad_hours_utc"] == []  # a lone hour cannot exceed its own median x1.5


def test_no_ticks_at_all():
    agg = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    st = agg.result()
    assert st["ticks_total"] == 0
    assert st["overall_median_pips"] is None
    assert st["median_daily_range_pips"] is None
    assert st["bad_hours_utc"] == []


# -------------------------------------------------------- find_bad_hours unit
def test_find_bad_hours_min_share_guard():
    hours = [{"hour": 0, "median_pips": 1.0, "share": 0.5},
             {"hour": 1, "median_pips": 9.0, "share": 0.0001},  # too thin
             {"hour": 2, "median_pips": 2.0, "share": 0.4},
             {"hour": 3, "median_pips": None, "share": 0.0}]
    bad, share = shm.find_bad_hours(hours, overall_median_pips=1.0,
                                    factor=1.5, min_share=0.0005)
    assert bad == [2]
    assert share == pytest.approx(0.4)


def test_find_bad_hours_none_overall():
    assert shm.find_bad_hours([], None) == ([], 0.0)


# ----------------------------------------------------------- chunk streaming
def test_streaming_two_chunks_equals_one():
    spec = {h: [1.0 + 0.1 * h] * 30 for h in range(24)}
    t, b, a = make_ticks(spec)
    one = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    one.add(t, b, a)
    two = shm.SpreadHourAgg(POINT, PIP, server_tz="UTC")
    cut = len(t) // 2
    two.add(t[:cut], b[:cut], a[:cut])
    two.add(t[cut:], b[cut:], a[cut:])
    r1, r2 = one.result(), two.result()
    assert r1["overall_median_pips"] == r2["overall_median_pips"]
    assert [h["median_pips"] for h in r1["hours"]] == \
           [h["median_pips"] for h in r2["hours"]]
    assert r1["ticks_total"] == r2["ticks_total"]
