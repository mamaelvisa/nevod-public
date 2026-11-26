# -*- coding: utf-8 -*-
"""dw-05 (rv-shared-2 F05): scripts/t361_toxic_exposure.py curves_of read floating_max as the side value.

floating_max is the BEST tick of the hour, so "value of the side at time T" and "price part at close"
were the most optimistic reading of every hour; on a flat basket the cautious gain of "close at 48h" was
-228 with max against -456 with close - a bias towards CLOSING, while the docstring promises the only
bias is against the hypothesis. The value must come from floating_close, the value at the END of the
hour (hour_epoch labels the hour's START, python_bridge/loadtest/supervisor_worker.py hour_edges[:-1]),
so it is stamped at hour_epoch + 3600: a reading at time t never sees the rest of its own hour, and the
reading just before a basket closes is not the post-close value of the close hour.
The public names (curves_of, curve_at, judge_side) stay: t362..t373 import them. Hermetic, synthetic.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t361_toxic_exposure as X  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

H = 3600


def _card(close, fmin=None, fmax=None, n=300):
    ep = list(range(0, n * H, H))
    return ep, {"payload": {"hourly_curves": {"long": {
        "hour_epoch": ep,
        "floating_min": fmin if fmin is not None else [-900.0] * n,
        "floating_close": close,
        "floating_max": fmax if fmax is not None else [-300.0] * n}}}}


def test_reviewer_scene_flat_basket_reads_close():
    ep, card = _card([-600.0] * 300)
    e, v = X.curves_of(card, "long")
    assert v[0] == -600.0, "curves_of returned %r (floating_max is -300, close -600)" % v[0]
    rows = [(0, 200 * H, 200.0, 10.0, 12)]
    b = X.judge_side(rows, e, v, thresholds=(48.0,))["bands"][0]
    assert b[5] == pytest.approx(-456.0)                     # was -228.0 on floating_max


def test_value_at_close_is_last_end_of_hour_mark_before_close():
    # basket alive hours 0..99, closes at 100h + 30 min; inside the close hour the side flips to a fresh
    # basket, so floating_close of hour 100 (the post-close state) is 0 and must not be read as the
    # price part of the old basket
    n = 300
    close = [-500.0] * 100 + [0.0] * (n - 100)
    ep, card = _card(close, n=n)
    e, v = X.curves_of(card, "long")
    t1 = 100 * H + 1800
    assert X.curve_at(e, v, t1 - 1) == -500.0
    assert X.curve_at(e, v, 48 * H) == -500.0                 # hour 47 closed at 48h


def test_missing_close_series_is_empty_not_max():
    ep = list(range(0, 10 * H, H))
    card = {"payload": {"hourly_curves": {"long": {"hour_epoch": ep, "floating_max": [1.0] * 10}}}}
    e, v = X.curves_of(card, "long")
    assert not v                                             # no silent fallback to the best tick
