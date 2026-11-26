from datetime import datetime

from python_bridge.walkforward import generate_folds, sub_period_boundaries


def test_generate_folds_basic_coverage():
    folds = generate_folds(datetime(2018, 1, 1), datetime(2025, 1, 1), train_months=24, test_months=6)
    assert len(folds) > 0
    for f in folds:
        assert f.train_end == f.test_start
        assert (f.train_end.year - f.train_start.year) * 12 + (f.train_end.month - f.train_start.month) == 24
        assert (f.test_end.year - f.test_start.year) * 12 + (f.test_end.month - f.test_start.month) == 6


def test_generate_folds_rolls_forward_by_test_months():
    folds = generate_folds(datetime(2018, 1, 1), datetime(2022, 1, 1), train_months=24, test_months=6)
    assert len(folds) >= 2
    delta_months = (folds[1].train_start.year - folds[0].train_start.year) * 12 + \
                    (folds[1].train_start.month - folds[0].train_start.month)
    assert delta_months == 6


def test_generate_folds_drops_incomplete_trailing_fold():
    # exactly enough for 1 fold (24+6=30 months), nothing left for a second
    folds = generate_folds(datetime(2020, 1, 1), datetime(2022, 7, 1), train_months=24, test_months=6)
    assert len(folds) == 1

    # a day short of a second fold's out-of-sample window - still just 1
    folds_short = generate_folds(datetime(2020, 1, 1), datetime(2022, 12, 31), train_months=24, test_months=6)
    assert len(folds_short) == 1

    # exactly enough for a second fold too
    folds_two = generate_folds(datetime(2020, 1, 1), datetime(2023, 1, 1), train_months=24, test_months=6)
    assert len(folds_two) == 2


def test_generate_folds_out_of_sample_periods_never_overlap():
    folds = generate_folds(datetime(2018, 1, 1), datetime(2025, 6, 1), train_months=24, test_months=6)
    for a, b in zip(folds, folds[1:]):
        assert a.test_end <= b.test_start


def test_sub_period_boundaries_monthly():
    bounds = sub_period_boundaries(datetime(2025, 1, 1), datetime(2025, 4, 15), months=1)
    assert bounds == [
        (datetime(2025, 1, 1), datetime(2025, 2, 1)),
        (datetime(2025, 2, 1), datetime(2025, 3, 1)),
        (datetime(2025, 3, 1), datetime(2025, 4, 1)),
        (datetime(2025, 4, 1), datetime(2025, 4, 15)),  # truncated trailing slice, not dropped
    ]


def test_sub_period_boundaries_quarterly():
    bounds = sub_period_boundaries(datetime(2025, 1, 1), datetime(2025, 7, 1), months=3)
    assert bounds == [
        (datetime(2025, 1, 1), datetime(2025, 4, 1)),
        (datetime(2025, 4, 1), datetime(2025, 7, 1)),
    ]
