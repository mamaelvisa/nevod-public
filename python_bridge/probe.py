from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class ProbeReading:
    levels: int          # 0 = flat, >=1 = currently holding a grid this deep
    direction: int        # +1 long, -1 short, 0 if flat
    distance_pips: float  # current price vs weighted-average entry, signed so >0 means "moving toward TP"
    bars_since_open: int


def simulate_probe(
    df: pd.DataFrame,
    pip_size: float,
    grid_step_pips: int,
    take_profit_pips: int,
    multi_lots_factor: float,
    direction: int,
    base_lot: float = 0.01,
    max_levels: int = 20,
) -> list[ProbeReading]:
    """Walks bars forward (no lookahead - only this bar's high/low/close are
    used) simulating a minimal, fixed-parameter grid on one side, the way the
    EA's own creator described running a demo copy "playing the game" as a
    live risk sensor: not to predict, but to show - cheaply, using the same
    grid geometry as the real strategy - how deep and in what direction the
    current price action would already be pulling a grid that started now.

    Deliberately simplified vs. the real Setka: no gap control, no candle-
    pattern entry filter, no multi-tier lot corrections - reopens immediately
    on close so it's always "in the game", since the point is a continuous
    read of grid depth/direction, not a faithful P&L replica.
    """
    if direction not in (1, -1):
        raise ValueError("direction must be 1 (long) or -1 (short)")

    is_long = direction == 1
    grid_step = grid_step_pips * pip_size
    tp = take_profit_pips * pip_size

    levels = 0
    weighted_sum = 0.0
    total_lot = 0.0
    last_level_price = 0.0
    bars_since_open = 0

    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    closes = df["close"].to_numpy()

    readings: list[ProbeReading] = []

    for i in range(len(df)):
        high = highs[i]
        low = lows[i]
        close = closes[i]

        if levels == 0:
            levels = 1
            lot = base_lot
            weighted_sum = close * lot
            total_lot = lot
            last_level_price = close
            bars_since_open = 0
        else:
            bars_since_open += 1
            avg_price = weighted_sum / total_lot

            if is_long:
                next_level_price = last_level_price - grid_step

                if low <= next_level_price and levels < max_levels:
                    levels += 1
                    lot = base_lot * (multi_lots_factor ** (levels - 1))
                    weighted_sum += next_level_price * lot
                    total_lot += lot
                    last_level_price = next_level_price
                    avg_price = weighted_sum / total_lot

                if high >= avg_price + tp:
                    levels = 0
            else:
                next_level_price = last_level_price + grid_step

                if high >= next_level_price and levels < max_levels:
                    levels += 1
                    lot = base_lot * (multi_lots_factor ** (levels - 1))
                    weighted_sum += next_level_price * lot
                    total_lot += lot
                    last_level_price = next_level_price
                    avg_price = weighted_sum / total_lot

                if low <= avg_price - tp:
                    levels = 0

        if levels > 0:
            avg_price = weighted_sum / total_lot
            distance_pips = (close - avg_price) / pip_size if is_long else (avg_price - close) / pip_size
            readings.append(ProbeReading(levels, direction, distance_pips, bars_since_open))
        else:
            readings.append(ProbeReading(0, 0, 0.0, 0))

    return readings
