"""Day-of-week / hour-of-day breakdown of grid-cycle P&L - user request
(2026-07-05): rather than guessing scheduler config values (trade_pauses,
etc.) in advance, run first and let the data show which periods (e.g.
illiquid pre-New-Year trading) are actually bad and worth pausing on.

Works on any iterable of records with open_time/profit/closed/levels -
GridCycleResult from either engine, or dicts parsed from a real MT5
setka_grid_stats.jsonl file, both qualify."""

from __future__ import annotations

import pandas as pd

_WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _to_frame(cycles) -> pd.DataFrame:
    rows = []
    for c in cycles:
        row = c if isinstance(c, dict) else {
            "open_time": c.open_time, "profit": c.profit, "closed": c.closed, "levels": c.levels,
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    if "closed" in df:
        df = df[df["closed"].astype(bool)]
    df["open_time"] = pd.to_datetime(df["open_time"], format="mixed")
    return df


def by_day_of_week(cycles) -> pd.DataFrame:
    """count/sum/mean profit per weekday, ordered Monday->Sunday."""
    df = _to_frame(cycles)
    if df.empty:
        return pd.DataFrame(columns=["count", "sum", "mean"])
    df["day_of_week"] = df["open_time"].dt.day_name()
    grouped = df.groupby("day_of_week")["profit"].agg(["count", "sum", "mean"])
    return grouped.reindex([d for d in _WEEKDAY_ORDER if d in grouped.index])


def by_hour_of_day(cycles) -> pd.DataFrame:
    """count/sum/mean profit per hour-of-day (0-23), server/broker time."""
    df = _to_frame(cycles)
    if df.empty:
        return pd.DataFrame(columns=["count", "sum", "mean"])
    df["hour"] = df["open_time"].dt.hour
    return df.groupby("hour")["profit"].agg(["count", "sum", "mean"]).sort_index()


def by_calendar_week(cycles) -> pd.DataFrame:
    """count/sum/mean profit per ISO calendar week - the level this is
    actually aimed at catching things like a specific bad week (e.g. the
    week straddling New Year), not just a recurring day-of-week pattern."""
    df = _to_frame(cycles)
    if df.empty:
        return pd.DataFrame(columns=["count", "sum", "mean"])
    iso = df["open_time"].dt.isocalendar()
    df["year_week"] = iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    return df.groupby("year_week")["profit"].agg(["count", "sum", "mean"])


def worst_cycles(cycles, top_n: int = 10) -> pd.DataFrame:
    """The single worst-profit cycles and when they opened - a quick 'what
    happened and when' list to complement the aggregated views above."""
    df = _to_frame(cycles)
    if df.empty:
        return pd.DataFrame(columns=["open_time", "profit", "levels"])
    return df.sort_values("profit").head(top_n)[["open_time", "profit", "levels"]].reset_index(drop=True)
