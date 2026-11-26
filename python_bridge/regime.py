from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import indicators


@dataclass
class RegimeReading:
    adx: float
    atr_price: float
    atr_pips: float
    vol_ratio: float
    is_trending: bool


class RegimeTracker:
    """Direction-agnostic trend/range classifier.

    ADX measures trend *strength*, never direction — we only ever decide
    "cut exposure on both sides", not "which side is about to lose". Hysteresis
    (separate enter/exit thresholds) keeps the flag from flapping when ADX
    sits near the boundary.
    """

    def __init__(self, enter_threshold: float, exit_threshold: float, baseline_bars: int):
        if exit_threshold > enter_threshold:
            raise ValueError("exit_threshold must be <= enter_threshold")

        self._enter = enter_threshold
        self._exit = exit_threshold
        self._baseline_bars = baseline_bars
        self.is_trending = False

    def update(self, df: pd.DataFrame, adx_period: int, atr_period: int, pip_size: float) -> RegimeReading | None:
        adx_series = indicators.adx(df, adx_period)
        atr_series = indicators.atr(df, atr_period)

        current_adx = adx_series.iloc[-1]
        current_atr = atr_series.iloc[-1]

        if pd.isna(current_adx) or pd.isna(current_atr):
            return None  # indicators not warmed up yet — caller should skip this cycle

        baseline_atr = atr_series.tail(self._baseline_bars).median()
        vol_ratio = current_atr / baseline_atr if baseline_atr else 1.0

        if self.is_trending:
            if current_adx < self._exit:
                self.is_trending = False
        else:
            if current_adx > self._enter:
                self.is_trending = True

        return RegimeReading(
            adx=float(current_adx),
            atr_price=float(current_atr),
            atr_pips=float(current_atr / pip_size),
            vol_ratio=float(vol_ratio),
            is_trending=self.is_trending,
        )

    def replay(
        self,
        df: pd.DataFrame,
        adx_period: int,
        atr_period: int,
        pip_size: float,
    ) -> list:
        """Batch equivalent of update(), for precomputing a whole backtest
        schedule in one pass instead of one MT5 round-trip per bar.

        ewm(adjust=False) is a pure forward recursion — the value at row i
        depends only on rows <= i — so computing the indicators once over the
        full frame is exactly equivalent to recomputing them on an expanding
        window at every step, just without the O(n^2) cost. Only the
        is_trending hysteresis is genuinely sequential, so that part still
        walks row by row.

        Returns a list of (time, RegimeReading | None) pairs, one per row of
        df, in the same order. None means "not warmed up yet at this row".

        Row access is via plain numpy arrays (task #88, 2026-07-17), not
        Series.iloc[i] - found via direct profiling (chasing a much smaller
        idea, caching the indicator series across a campaign's trials,
        which turned out to cost only ~12ms of this call's ~186ms and
        wasn't worth the correctness complexity of a cache keyed around
        adx_trend_threshold/adx_release_threshold varying per trial while
        adx_period/atr_period/vol_baseline_bars don't). The per-row
        .iloc[i] loop itself was the real cost - ~134ms of the ~186ms on a
        2800-row H1 campaign window - a well-known pandas anti-pattern
        (each .iloc[] call pays real per-call indexing overhead). Same
        loop over .to_numpy() arrays: ~7ms, ~19x faster, PROVEN bit-
        identical output (see tests/test_regime.py's own regression test)
        - a value-preserving implementation change, not a behavior change,
        so nothing downstream (thresholds, hysteresis state, warmup
        semantics) needed to move."""
        adx_series = indicators.adx(df, adx_period)
        atr_series = indicators.atr(df, atr_period)
        baseline_series = atr_series.rolling(window=self._baseline_bars, min_periods=1).median()

        adx_values = adx_series.to_numpy()
        atr_values = atr_series.to_numpy()
        baseline_values = baseline_series.to_numpy()
        time_values = df["time"].to_numpy()

        results = []

        for i in range(len(df)):
            current_adx = adx_values[i]
            current_atr = atr_values[i]

            if pd.isna(current_adx) or pd.isna(current_atr):
                results.append((time_values[i], None))
                continue

            baseline_atr = baseline_values[i]
            vol_ratio = current_atr / baseline_atr if baseline_atr else 1.0

            if self.is_trending:
                if current_adx < self._exit:
                    self.is_trending = False
            else:
                if current_adx > self._enter:
                    self.is_trending = True

            results.append((
                time_values[i],
                RegimeReading(
                    adx=float(current_adx),
                    atr_price=float(current_atr),
                    atr_pips=float(current_atr / pip_size),
                    vol_ratio=float(vol_ratio),
                    is_trending=self.is_trending,
                ),
            ))

        return results
