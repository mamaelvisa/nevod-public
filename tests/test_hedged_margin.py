# -*- coding: utf-8 -*-
"""MT5's hedged used-margin rule (core #108).

The regression this pins: the post-hoc stop-out detector used to sum both
sides' margin, which overstates used margin by 2*contract/margin_hedged
whenever the grid holds both directions - its normal state. CHFJPY_s3 was
reported as a -9,633 wipeout against a real +29,104 MT5 pass whose agent
log contains no stop-out line at all.
"""
import numpy as np
import pytest

from python_bridge.engine.hedged_margin import additive_used_margin, hedged_used_margin

CONTRACT = 100_000.0
MH = 50_000.0        # MODE_MARGINHEDGED as the tester prints it for CHFJPY
LEV = 500.0
P = 170.0            # a CHFJPY-ish price


def _additive(bl, sl, price=P):
    """What the detector used to compute: each side's own margin, summed."""
    return additive_used_margin(bl * CONTRACT * price / LEV,
                                sl * CONTRACT * price / LEV)


def test_balanced_hedge_is_overstated_exactly_fourfold_by_summing():
    hedged = float(hedged_used_margin(2.0, 2.0 * P, 2.0, 2.0 * P, CONTRACT, MH, LEV))
    assert _additive(2.0, 2.0) / hedged == pytest.approx(2 * CONTRACT / MH)  # 4x


def test_one_sided_is_identical_under_both_models():
    """Why per-side verification never caught this: with nothing to overlap
    the rule reduces to the plain sum."""
    for lots in (0.5, 3.0, 12.0):
        hedged = float(hedged_used_margin(lots, lots * P, 0.0, 0.0, CONTRACT, MH, LEV))
        assert hedged == pytest.approx(_additive(lots, 0.0))
        mirrored = float(hedged_used_margin(0.0, 0.0, lots, lots * P, CONTRACT, MH, LEV))
        assert mirrored == pytest.approx(hedged)


def test_uncovered_leg_is_margined_at_the_full_contract():
    """3 buy vs 1 sell: 1 lot overlaps at MH, 2 lots stay uncovered at the
    full contract size."""
    got = float(hedged_used_margin(3.0, 3.0 * P, 1.0, 1.0 * P, CONTRACT, MH, LEV))
    expected = (2.0 * P * CONTRACT + 1.0 * P * MH) / LEV
    assert got == pytest.approx(expected)


def test_nothing_open_is_zero_not_a_division_error():
    assert float(hedged_used_margin(0.0, 0.0, 0.0, 0.0, CONTRACT, MH, LEV)) == 0.0


def test_vectorises_elementwise_over_a_tick_chunk():
    """The detector sweeps whole chunks; scalar and array paths must agree."""
    bl = np.array([0.0, 2.0, 3.0, 1.0])
    sl = np.array([0.0, 2.0, 1.0, 4.0])
    got = hedged_used_margin(bl, bl * P, sl, sl * P, CONTRACT, MH, LEV)
    for i in range(len(bl)):
        one = float(hedged_used_margin(float(bl[i]), float(bl[i]) * P,
                                       float(sl[i]), float(sl[i]) * P,
                                       CONTRACT, MH, LEV))
        assert got[i] == pytest.approx(one)


def test_margin_level_verdict_flips_at_a_realistic_stop_out():
    """The failure in one line: equity that is a comfortable ~200% of the
    real requirement reads as a 50% breach under the summed model."""
    # 0.15 lots a side is what a $10k account at 1:500 actually carries here
    equity = 3_000.0
    hedged = float(hedged_used_margin(0.15, 0.15 * P, 0.15, 0.15 * P, CONTRACT, MH, LEV))
    summed = _additive(0.15, 0.15)
    assert 100.0 * equity / hedged > 50.0     # MT5 keeps trading
    assert 100.0 * equity / summed <= 50.0    # the old detector liquidates
