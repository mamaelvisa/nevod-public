# -*- coding: utf-8 -*-
"""Tests for the PURE statistics of scripts/drift_financing.py (T62).

Only the I/O-free layer is exercised, on hand-built inputs whose answers
are computable by hand: sign agreement, the binomial p, the Pearson r,
the with-drift split, and the symmetrised bound.  The catalog readers and
the H1 loader are deliberately not touched - they depend on 8 GB of cards
and the local tick cache, and a test that needs those is not a test of
the statistics.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import drift_financing as df  # noqa: E402


# ------------------------------------------------------------ median / mean


def test_median_odd_even_and_empty():
    assert df.median([3.0, 1.0, 2.0]) == 2.0
    assert df.median([1.0, 2.0, 3.0, 4.0]) == 2.5
    assert df.median([]) is None


def test_mean_stderr_known_sample():
    m, se, t = df.mean_stderr([2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0])
    assert m == pytest.approx(5.0)
    # sample sd = 2.13809..., se = sd / sqrt(8)
    assert se == pytest.approx(2.13809 / (8 ** 0.5), rel=1e-4)
    assert t == pytest.approx(m / se)


def test_mean_stderr_degenerate():
    assert df.mean_stderr([]) == (None, None, None)
    m, se, t = df.mean_stderr([3.0])
    assert (m, se, t) == (3.0, None, None)


# ------------------------------------------------------------------ pearson


def test_pearson_perfect_positive_and_negative():
    xs = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert df.pearson(xs, [2.0, 4.0, 6.0, 8.0, 10.0]) == pytest.approx(1.0)
    assert df.pearson(xs, [10.0, 8.0, 6.0, 4.0, 2.0]) == pytest.approx(-1.0)


def test_pearson_known_value():
    # dx = [-2,-1,0,1,2], dy = [-2,0,-1,2,1]
    # sxy = 8, sxx = syy = 10  ->  r = 0.8 exactly
    xs = [1.0, 2.0, 3.0, 4.0, 5.0]
    ys = [1.0, 3.0, 2.0, 5.0, 4.0]
    assert df.pearson(xs, ys) == pytest.approx(0.8, rel=1e-9)


def test_pearson_refuses_small_or_flat_samples():
    # fewer than MIN_POINTS_FOR_R points: a correlation there is decoration
    assert df.pearson([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) is None
    # zero variance on one axis
    assert df.pearson([1.0] * 6, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]) is None
    # mismatched lengths must not silently zip-truncate
    assert df.pearson([1.0, 2.0, 3.0, 4.0, 5.0], [1.0, 2.0]) is None


# ----------------------------------------------------------- sign agreement


def test_sign_agreement_all_agree():
    r = df.sign_agreement([1.0, -2.0, 3.0], [10.0, -5.0, 0.5])
    assert (r["agree"], r["disagree"], r["ties"]) == (3, 0, 0)
    assert r["rate"] == 1.0
    assert r["decided"] == 3


def test_sign_agreement_all_disagree():
    r = df.sign_agreement([1.0, -2.0], [-10.0, 5.0])
    assert (r["agree"], r["disagree"]) == (0, 2)
    assert r["rate"] == 0.0


def test_sign_agreement_zeros_are_ties_not_agreements():
    # a zero drift or a zero side difference carries no direction and must
    # never be counted as agreement - that is how a silent window would
    # otherwise inflate the rate.
    r = df.sign_agreement([0.0, 1.0, 2.0, -1.0], [5.0, 0.0, 3.0, -3.0])
    assert r["ties"] == 2
    assert r["decided"] == 2
    assert r["agree"] == 2
    assert r["rate"] == 1.0
    assert r["n"] == 4


def test_sign_agreement_empty():
    r = df.sign_agreement([], [])
    assert r["rate"] is None and r["p_two_sided"] is None


# ---------------------------------------------------------------- binomial


def test_binom_two_sided_p_fair_coin_middle():
    assert df.binom_two_sided_p(5, 10) == pytest.approx(1.0)


def test_binom_two_sided_p_extremes():
    # both tails of 10 flips: 2 * (1/1024)
    assert df.binom_two_sided_p(10, 10) == pytest.approx(2.0 / 1024.0)
    assert df.binom_two_sided_p(0, 10) == pytest.approx(2.0 / 1024.0)
    # 9 of 10: 2 * (10 + 1) / 1024
    assert df.binom_two_sided_p(9, 10) == pytest.approx(22.0 / 1024.0)


def test_binom_two_sided_p_never_exceeds_one_and_handles_zero_n():
    for k in range(0, 8):
        assert 0.0 < df.binom_two_sided_p(k, 7) <= 1.0
    assert df.binom_two_sided_p(0, 0) is None


# ------------------------------------------------------------ with-drift


def test_with_drift_split_positive_drift_uses_buy():
    # drift up -> buy is the with-drift side
    res = df.with_drift_split([(1.0, 100.0, 20.0)])
    assert res["with_drift_sum"] == 100.0
    assert res["counter_drift_sum"] == 20.0
    assert res["with_drift_share"] == pytest.approx(100.0 / 120.0)
    assert res["advantage_series"] == [80.0]


def test_with_drift_split_negative_drift_uses_sell():
    res = df.with_drift_split([(-1.0, 20.0, 100.0)])
    assert res["with_drift_sum"] == 100.0
    assert res["counter_drift_sum"] == 20.0
    assert res["advantage_series"] == [80.0]


def test_with_drift_split_neutral_case_is_half():
    rows = [(1.0, 50.0, 50.0), (-2.0, 50.0, 50.0), (3.0, 10.0, 10.0)]
    res = df.with_drift_split(rows)
    assert res["with_drift_share"] == pytest.approx(0.5)
    assert res["advantage_mean"] == pytest.approx(0.0)


def test_with_drift_split_skips_zero_drift_windows():
    rows = [(0.0, 999.0, 0.0), (1.0, 10.0, 4.0)]
    res = df.with_drift_split(rows)
    assert res["n_windows"] == 1
    assert res["with_drift_sum"] == 10.0
    assert res["counter_drift_sum"] == 4.0


def test_with_drift_split_counts_windows_beyond_fold_noise():
    rows = [(1.0, 600.0, 0.0),      # advantage 600 > 500
            (1.0, 100.0, 50.0),     # advantage 50
            (-1.0, 0.0, 900.0)]     # advantage 900 > 500
    res = df.with_drift_split(rows)
    assert res["windows_advantage_beyond_noise"] == 2


def test_with_drift_split_empty():
    res = df.with_drift_split([])
    assert res["n_windows"] == 0
    assert res["with_drift_share"] is None


# ------------------------------------------------------- symmetrised bound


def test_symmetrised_bound_hand_computed():
    # window A: 100 / 20 -> actual 120, symmetrised 40
    # window B: 30 / 30  -> actual  60, symmetrised 60
    res = df.symmetrised_bound([(100.0, 20.0), (30.0, 30.0)])
    assert res["actual"] == pytest.approx(180.0)
    assert res["symmetrised"] == pytest.approx(100.0)
    assert res["retained_share"] == pytest.approx(100.0 / 180.0)
    assert res["n_windows"] == 2


def test_symmetrised_bound_is_identity_on_symmetric_input():
    # a perfectly symmetric book loses nothing: the bound must not
    # invent damage where there is no side asymmetry at all.
    res = df.symmetrised_bound([(40.0, 40.0), (10.0, 10.0), (0.0, 0.0)])
    assert res["retained_share"] == pytest.approx(1.0)


def test_symmetrised_bound_handles_a_losing_side():
    # a negative weak side drags the symmetrised total below zero; the
    # bound must report that honestly rather than clamping at zero.
    res = df.symmetrised_bound([(300.0, -100.0)])
    assert res["symmetrised"] == pytest.approx(-200.0)
    assert res["retained_share"] == pytest.approx(-1.0)


def test_symmetrised_bound_zero_actual_gives_no_share():
    res = df.symmetrised_bound([(0.0, 0.0)])
    assert res["actual"] == 0.0
    assert res["retained_share"] is None


def test_symmetrised_bound_never_exceeds_actual():
    import random
    rnd = random.Random(4242)
    for _ in range(200):
        pairs = [(rnd.uniform(0, 500), rnd.uniform(0, 500))
                 for _ in range(rnd.randint(1, 8))]
        res = df.symmetrised_bound(pairs)
        assert res["symmetrised"] <= res["actual"] + 1e-9


# --------------------------------------------------------------- helpers


def test_relative_error():
    assert df.relative_error(110.0, 100.0) == pytest.approx(0.1)
    assert df.relative_error(0.0, 100.0) == pytest.approx(1.0)
    assert df.relative_error(50.0, 0.0) is None


def test_zscore_known_series_and_degenerate():
    z = df.zscore([1.0, 2.0, 3.0])
    assert z == pytest.approx([-1.0, 0.0, 1.0])
    assert df.zscore([5.0, 5.0, 5.0]) is None
    assert df.zscore([1.0]) is None


def test_month_bounds_tiles_a_quarter_exactly():
    assert df.month_bounds("2024-06-01", "2024-09-01") == [
        ("2024-06-01", "2024-07-01"),
        ("2024-07-01", "2024-08-01"),
        ("2024-08-01", "2024-09-01"),
    ]


def test_month_bounds_crosses_the_year_and_is_empty_when_degenerate():
    assert df.month_bounds("2025-12-01", "2026-03-01") == [
        ("2025-12-01", "2026-01-01"),
        ("2026-01-01", "2026-02-01"),
        ("2026-02-01", "2026-03-01"),
    ]
    assert df.month_bounds("2024-06-01", "2024-06-01") == []


# ------------------------------------------------------- cycle side split


def _cycle(direction, profit, close_day, closed=True):
    return {"direction": direction, "profit": profit,
            "close_time": close_day + "T12:00:00", "closed": closed}


def test_split_sides_uses_close_time_and_skips_open_cycles():
    cycles = [
        _cycle(1, 10.0, "2024-06-15"),
        _cycle(-1, 4.0, "2024-07-01"),
        _cycle(1, 99.0, "2024-09-01"),          # on the exclusive bound
        _cycle(1, 77.0, "2024-05-31"),          # before the window
        _cycle(-1, 50.0, "2024-08-20", False),  # still hanging
    ]
    res = df.split_sides(cycles, "2024-06-01", "2024-09-01")
    assert res == {"buy": 10.0, "sell": 4.0, "n_buy": 1, "n_sell": 1}


def test_hanging_by_side_splits_open_cycles_only():
    cycles = [
        _cycle(1, -100.0, "2024-06-15", False),
        _cycle(-1, -250.0, "2024-06-15", False),
        _cycle(-1, -70.0, "2024-06-15", False),
        _cycle(1, 5.0, "2024-06-15", True),
    ]
    res = df.hanging_by_side(cycles)
    assert res["buy"] == {"n": 1, "floating": -100.0}
    assert res["sell"] == {"n": 2, "floating": -320.0}


# ------------------------------------------------------------ stat blocks


def test_stat_block_on_a_clean_drift_financed_pattern():
    # every window: the with-drift side takes everything -> share 1.0,
    # sign agreement 1.0, and r must be positive.
    rows = []
    for d, b, s in [(1.0, 100.0, 0.0), (2.0, 200.0, 0.0), (-1.0, 0.0, 100.0),
                    (-3.0, 0.0, 300.0), (4.0, 400.0, 0.0), (1.5, 150.0, 0.0)]:
        rows.append({"drift_pct": d, "buy": b, "sell": s,
                     "buy_minus_sell": b - s})
    blk = df.stat_block(rows)
    assert blk["n"] == 6
    assert blk["with_drift"]["with_drift_share"] == pytest.approx(1.0)
    assert blk["sign_agreement"]["rate"] == pytest.approx(1.0)
    assert blk["r_drift_vs_buy_minus_sell"] > 0.9


def test_stat_block_on_a_drift_neutral_pattern():
    rows = []
    for d in (1.0, -1.0, 2.0, -2.0, 3.0, -3.0):
        rows.append({"drift_pct": d, "buy": 50.0, "sell": 50.0,
                     "buy_minus_sell": 0.0})
    blk = df.stat_block(rows)
    assert blk["with_drift"]["with_drift_share"] == pytest.approx(0.5)
    # every pair is a tie, so no rate can be claimed
    assert blk["sign_agreement"]["decided"] == 0
    assert blk["sign_agreement"]["rate"] is None


def test_stat_block_drops_rows_without_drift():
    rows = [{"drift_pct": None, "buy": 1.0, "sell": 0.0, "buy_minus_sell": 1.0},
            {"drift_pct": 1.0, "buy": 2.0, "sell": 0.0, "buy_minus_sell": 2.0}]
    assert df.stat_block(rows)["n"] == 1


def test_recorded_block_up_down_split():
    rows = [{"drift_pct": 2.0, "oos_net": 100.0, "oos_net_liq": 90.0},
            {"drift_pct": -1.0, "oos_net": 200.0, "oos_net_liq": 150.0},
            {"drift_pct": 3.0, "oos_net": 50.0, "oos_net_liq": 10.0}]
    blk = df.recorded_block(rows)
    assert blk["n"] == 3
    assert blk["n_up"] == 2 and blk["n_down"] == 1
    assert blk["net_liq_up_sum"] == pytest.approx(100.0)
    assert blk["net_liq_down_sum"] == pytest.approx(150.0)
    assert blk["net_liq_up_mean"] == pytest.approx(50.0)
    assert blk["net_liq_down_mean"] == pytest.approx(150.0)


# ------------------------------------------------------------- leg spec


def test_parse_leg_spec_variants():
    assert df.parse_leg_spec("eurcad=run_catalog/T3_EURCAD:basket") == \
        ("EURCAD", "run_catalog/T3_EURCAD", "basket")
    assert df.parse_leg_spec("GBPCHF=run_catalog/T36_GBPCHF") == \
        ("GBPCHF", "run_catalog/T36_GBPCHF", "basket")
    with pytest.raises(ValueError):
        df.parse_leg_spec("no_equals_sign")


# ----------------------------------------------------- report formatting


def test_pfmt_never_prints_a_bare_zero():
    assert df.pfmt(0.0000001) == "< 0.001"
    assert df.pfmt(0.5) == "0.500"
    assert df.pfmt(None) == "-"


def test_p_phrase_switches_the_relation_sign():
    # "p = < 0.001" would be a formatting bug the reader has to decode
    assert df.p_phrase(0.0000001) == "p < 0.001"
    assert df.p_phrase(0.243) == "p = 0.243"
    assert df.p_phrase(None) == "p = -"


def test_fmt_and_pct_are_ascii_only():
    # the project's standing rule: no non-ASCII math glyph next to a digit
    for s in (df.fmt(-2653.0, 2), df.fmt(None), df.pct(-12.94, 2),
              df.pct(3.5), df.pfmt(0.0001)):
        assert all(ord(ch) < 128 for ch in s), s
