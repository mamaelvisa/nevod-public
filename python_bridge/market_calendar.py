# -*- coding: utf-8 -*-
"""US-style market holiday calendar (2026-07-16) - closes a recurring
tick_cache friction: every holiday-spanning window needed a fresh human
tick_cache.mark_verified() call, because the existing gap detector
(tick_cache.py's detect_gaps()) only auto-recognizes two patterns - the
WEEKLY Fri-close/Sun-open closure (hardcoded) and a broker's own RECURRING
DAILY quiet window (auto-detected from ≥3 similar-time/duration repeats
within one window). A once-a-year holiday matches neither: it isn't
weekly, and unless the window happens to span the SAME holiday in
consecutive years, it never repeats often enough to trip the daily-pattern
detector. Real incidents this closed: XAUUSD gaps on MLK Day (2025-01-20)
and Presidents Day (2025-02-17), each requiring a fresh manual
mark_verified() call before being recognized as routine.

Not exhaustive or broker-verified per-holiday - BrokerR-ECN's actual FX/
metals reduced-hours schedule around each holiday isn't published anywhere
found so far; this is the standard US federal holiday set (the convention
most FX/CFD brokers follow for reduced-liquidity sessions around it), used
as a TOLERANT match (±1 day, see nearest_holiday) against the gap detector
rather than an authoritative trading-hours source. Grows as new real gaps
are found and confirmed to coincide with a holiday not yet listed here."""
from __future__ import annotations

from datetime import date, timedelta


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """weekday: Monday=0..Sunday=6. n>0 for the nth occurrence (1=first),
    n=-1 for the LAST occurrence in the month (e.g. Memorial Day)."""
    if n > 0:
        first = date(year, month, 1)
        offset = (weekday - first.weekday()) % 7
        return first + timedelta(days=offset + (n - 1) * 7)
    last_day = (date(year, month + 1, 1) - timedelta(days=1)) if month != 12 \
        else date(year, 12, 31)
    offset = (last_day.weekday() - weekday) % 7
    return last_day - timedelta(days=offset)


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher) - no external
    calendar dependency needed for one date a year."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    day = (h + m - 7 * n + 114) % 31 + 1
    return date(year, month, day)


def us_market_holidays(year: int) -> dict[date, str]:
    """The standard US federal-holiday set most FX/CFD brokers use for
    reduced-liquidity sessions around - see module docstring for caveats."""
    easter = _easter_sunday(year)
    return {
        date(year, 1, 1): "New Year's Day",
        _nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        _nth_weekday(year, 2, 0, 3): "Presidents Day",
        easter - timedelta(days=2): "Good Friday",
        _nth_weekday(year, 5, 0, -1): "Memorial Day",
        date(year, 6, 19): "Juneteenth",
        date(year, 7, 4): "Independence Day",
        _nth_weekday(year, 9, 0, 1): "Labor Day",
        _nth_weekday(year, 11, 3, 4): "Thanksgiving",
        date(year, 12, 25): "Christmas Day",
    }


def nearest_holiday(when, tolerance_days: int = 1) -> str | None:
    """The holiday name if `when`'s calendar date falls within
    tolerance_days of a known holiday (checks the surrounding 3 years so a
    window straddling New Year's or querying near a year boundary still
    matches), else None. `when`: anything with a `.date()` method
    (datetime/pd.Timestamp) or a plain `date`."""
    d = when.date() if hasattr(when, "date") else when
    for year in (d.year - 1, d.year, d.year + 1):
        for holiday_date, name in us_market_holidays(year).items():
            if abs((d - holiday_date).days) <= tolerance_days:
                return name
    return None
