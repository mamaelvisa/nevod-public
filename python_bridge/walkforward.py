"""Walk-forward window generator.

Chosen (2026-07-06) to balance two competing needs the user raised: grid/
martingale strategies need enough history to prove they survive rare,
low-frequency tail events (the original author's own claim is 5+ years of
live monitoring without blowing up) - but training/optimizing against
market structure old enough to no longer be representative (e.g. the
near-zero-rate 2018-2021 regime vs the post-2022 hiking cycle) isn't
useful either.

Scheme: TRAIN_MONTHS (default 24) of history to optimize/select a config,
followed immediately by TEST_MONTHS (default 6) of genuinely unseen
out-of-sample data to validate it, then roll forward by TEST_MONTHS and
repeat - covering the whole available history in a series of
NON-OVERLAPPING out-of-sample folds. The combined out-of-sample result
across every fold is what should be compared against "5+ years without
blowing up", not any single fold in isolation (a single train/test split
says nothing about how a config would have fared in a DIFFERENT stretch of
history).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from dateutil.relativedelta import relativedelta


@dataclass
class WalkForwardFold:
    fold_index: int
    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime

    @property
    def train_period(self) -> tuple[str, str]:
        return (self.train_start.strftime("%Y-%m-%d"), self.train_end.strftime("%Y-%m-%d"))

    @property
    def test_period(self) -> tuple[str, str]:
        return (self.test_start.strftime("%Y-%m-%d"), self.test_end.strftime("%Y-%m-%d"))


def generate_folds(
    history_start: datetime,
    history_end: datetime,
    train_months: int = 24,
    test_months: int = 6,
) -> list[WalkForwardFold]:
    """Returns every fold that fully fits within [history_start, history_end] -
    the last, partial fold (not enough history left for a full test_months
    out-of-sample window) is dropped rather than silently shortened, so
    every fold in the result is directly comparable to every other."""
    folds = []
    train_start = history_start
    idx = 0

    while True:
        train_end = train_start + relativedelta(months=train_months)
        test_start = train_end
        test_end = test_start + relativedelta(months=test_months)

        if test_end > history_end:
            break

        folds.append(WalkForwardFold(idx, train_start, train_end, test_start, test_end))
        idx += 1
        train_start = train_start + relativedelta(months=test_months)

    return folds


def sub_period_boundaries(period_start: datetime, period_end: datetime, months: int = 1) -> list[tuple[datetime, datetime]]:
    """Slices ONE period into consecutive `months`-long sub-periods (for the
    per-run "behavioral picture" breakdown - see catalog schema's
    sub_periods field) - the last slice is truncated to period_end rather
    than dropped (unlike generate_folds's folds, a partial trailing month of
    real results is still meaningful data to report, not a fold to be
    compared apples-to-apples against full ones)."""
    boundaries = []
    start = period_start
    while start < period_end:
        end = min(start + relativedelta(months=months), period_end)
        boundaries.append((start, end))
        start = end
    return boundaries
