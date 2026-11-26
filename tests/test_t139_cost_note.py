# -*- coding: utf-8 -*-
"""T-139 remainder: a champion take below 5 pips is printed WITH its cost
share, never alone. T-120 measured costs at 27-57% of gross for take 2 - a
final report naming such a take without the share invites reading an upper
estimate as money."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.optimize_supervisor_config_fast import (  # noqa: E402
    _tiny_take_cost_lines,
)

pytestmark = pytest.mark.guard


def test_in_band_takes_stay_silent():
    assert _tiny_take_cost_lines(
        "GBPUSD", {"take_proffit_base_pips_buy": 20,
                   "take_proffit_base_pips_sell": 8}) == []


def test_tiny_take_prints_share_from_threshold():
    lines = _tiny_take_cost_lines(
        "GBPUSD", {"take_proffit_base_pips_buy": 2,
                   "take_proffit_base_pips_sell": 30},
        thr_fn=lambda sym: 1.13)
    assert len(lines) == 1
    # 1.13 / 2 = 56.5% -> "%.0f" rounds half-to-even, prints 56%
    assert "56%" in lines[0] and "ВЕРХНЯЯ" in lines[0] and "buy" in lines[0]


def test_missing_sidecars_still_warn():
    lines = _tiny_take_cost_lines(
        "GBPUSD", {"take_proffit_base_pips_buy": 3},
        thr_fn=lambda sym: None)
    assert len(lines) == 1 and "не посчитан" in lines[0]


def test_threshold_failure_never_raises():
    def boom(sym):
        raise OSError("диск ушёл")
    lines = _tiny_take_cost_lines(
        "GBPUSD", {"take_proffit_base_pips_sell": 4}, thr_fn=boom)
    assert len(lines) == 1 and "не посчитан" in lines[0]


def test_real_threshold_source_works_when_cache_present():
    """The default thr_fn reads the live tick sidecars - only judged when
    the cache actually has them (GBPUSD does on the lab machine)."""
    import glob
    if not glob.glob(os.path.join(ROOT, "tick_cache", "GBPUSD_*.parquet.bid.npy")):
        pytest.skip("нет тиковых сайдкаров GBPUSD")
    lines = _tiny_take_cost_lines("GBPUSD", {"take_proffit_base_pips_buy": 2})
    assert len(lines) == 1 and ("%" in lines[0] or "не посчитан" in lines[0])
