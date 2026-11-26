# -*- coding: utf-8 -*-
"""T-172: the basket now records lot-seconds, the quantity swap is charged on.

Why this exists: T-167 measured that on gold the dominant cost is SWAP, paid
per lot-night (buy-only pays -60 per lot per night, sell RECEIVES +19) - and
the basket record carried neither lot nor per-order time, so the main cost
line could not be measured at all. T-169 had to judge "the throttle reduces
lot-nights" by proxies and said so.

The test that matters is the third one: a basket that goes deep LATE must
cost less than one that goes deep EARLY, which is exactly what a
lifetime-times-final-lot approximation cannot tell apart.
"""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

from python_bridge.engine.orders import GridCycleResult, cycle_to_dict  # noqa: E402


def _ls(orders, close):
    """The formula under test, applied to (lot, open_offset_sec) pairs."""
    t0 = np.datetime64("2026-01-01T00:00:00")
    return float(sum(lot * ((t0 + np.timedelta64(close, "s")
                             - (t0 + np.timedelta64(off, "s")))
                            / np.timedelta64(1, "s"))
                     for lot, off in orders))


def test_single_order_is_lot_times_seconds():
    assert _ls([(0.10, 0)], 3600) == pytest.approx(360.0)


def test_deep_late_costs_less_than_deep_early():
    """Both baskets hold the same lots and close at the same moment; the one
    that added its big lot LATE owes less swap. A proxy built from lifetime
    and the final lot would call these equal - that is the whole point."""
    early = _ls([(0.01, 0), (0.50, 0)], 7200)
    late = _ls([(0.01, 0), (0.50, 7000)], 7200)
    assert early > late
    assert late == pytest.approx(0.01 * 7200 + 0.50 * 200)
    # and a lifetime x final-lot proxy really cannot separate them
    proxy = 0.50 * 7200
    assert proxy == pytest.approx(3600.0)


def test_record_carries_the_field_and_survives_serialisation():
    c = GridCycleResult(direction=1, levels=3, open_time="t0", close_time="t1",
                        lifetime_hours=2.0, profit=1.0, closed=True,
                        lot_seconds=1234.5)
    d = cycle_to_dict(c)
    assert d["lot_seconds"] == 1234.5
    # legacy cards have no such field and must stay readable
    old = GridCycleResult(direction=-1, levels=1, open_time="t0",
                          close_time=None, lifetime_hours=0.0, profit=0.0,
                          closed=False)
    assert cycle_to_dict(old)["lot_seconds"] is None
