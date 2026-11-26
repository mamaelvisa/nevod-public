# -*- coding: utf-8 -*-
"""T-212: the price of a farm slot follows the window, not a gold constant.

05.09: a four-year FX worker (100-115M ticks) peaks at 8.6-9.1 GB while the
policy priced it at 2552 (kamikaze) or 3000 (drivers' literal) - 26 workers
went into 188 GB, 8 GB of swap, 15 percent iowait, zero results in 40 min.
"""
import pytest

from python_bridge.fleet_policy import (KMK_SLOT_MB, kamikaze_cap, mem_per_worker_for,
                                        slot_mb_for_ticks, window_ticks)

pytestmark = pytest.mark.guard


def test_price_is_monotonic_and_never_below_the_gold_constant():
    prev = 0.0
    for n in (0, 1e6, 8.9e6, 24.5e6, 50e6, 100e6, 115e6):
        v = slot_mb_for_ticks(n)
        assert v >= KMK_SLOT_MB and v >= prev
        prev = v


def test_price_covers_every_measured_point_from_above():
    """Historical peaks, re-priced by T-222's measured saving.

    07.09: three derived arrays (days, minutes, bar_range_pips - 8 bytes per
    tick each) stopped being private per worker. The peaks below were taken
    05.09 on the OLD code, and the only honest way to keep them as evidence
    is to subtract what was actually measured: on EURUSD 14 984 349 ticks the
    PEAK fell 1396.6 -> 1265.5 MB, i.e. 8.7 MB per million ticks (the engine
    PLATEAU fell 23.0 B/tick - three times more - but these points are peaks,
    so the peak figure is the one applied). The formula must still stand
    above every re-priced point.
    """
    saving_mb_per_mtick = 8.7
    measured = {8.9e6: 785, 24.5e6: 1546, 100.1e6: 8596, 100.6e6: 8786, 115.2e6: 9135}
    for n, peak in measured.items():
        repriced = peak - saving_mb_per_mtick * n / 1e6
        assert slot_mb_for_ticks(n) >= repriced, (n, peak, repriced)
        assert slot_mb_for_ticks(n) <= 2.0 * max(peak, KMK_SLOT_MB), "цена не должна быть и вдвое выше замера"


def test_price_covers_the_t222_measurement_itself():
    """The one point measured AFTER the change, not extrapolated:
    EURUSD 2025-01-01..2025-06-22, 14 984 349 ticks, interleaved driver,
    peak private 1265.5 MB (scripts/mem_probe.py, 07.09.2026)."""
    assert slot_mb_for_ticks(14_984_349) >= 1265.5


def test_unknown_window_is_priced_as_four_year_fx():
    # the CLAIM, not a literal: an unknown window costs what a four-year FX
    # window costs. The literal 8500 outlived exactly one refit (T-222,
    # 07.09: 85 -> 76 MB per million ticks) and then failed for being a
    # transcription of the old slope rather than the rule it stood for.
    assert slot_mb_for_ticks(None) == slot_mb_for_ticks(100e6)
    assert slot_mb_for_ticks(None) >= 7000


def test_kamikaze_cap_shrinks_with_the_fx_price():
    gold = kamikaze_cap(120.0, 120)
    fx = kamikaze_cap(120.0, 120, slot_mb=slot_mb_for_ticks(100e6))
    assert fx < gold and fx >= 2


def test_window_ticks_reads_parquet_metadata(tmp_path):
    pq = pytest.importorskip("pyarrow.parquet")
    import pyarrow as pa
    d = tmp_path / "tick_cache"
    d.mkdir()
    pq.write_table(pa.table({"t": list(range(1234))}), str(d / "EURGBP_2022-06-01_2026-07-28_abcdef.parquet"))
    pq.write_table(pa.table({"t": list(range(10))}), str(d / "EURGBP_2025-01-01_2025-06-01_012345.parquet"))
    assert window_ticks("EURGBP", "2022-06-01", "2026-07-15", root=str(tmp_path)) == 1234
    assert window_ticks("EURGBP", "2025-01-01", "2025-03-01", root=str(tmp_path)) == 10
    assert window_ticks("GBPUSD", "2022-06-01", "2026-07-15", root=str(tmp_path)) is None
    assert mem_per_worker_for("GBPUSD", "2022-06-01", "2026-07-15") >= KMK_SLOT_MB
