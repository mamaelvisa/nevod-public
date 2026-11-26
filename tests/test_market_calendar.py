# -*- coding: utf-8 -*-
"""market_calendar.py - real incidents this closes: XAUUSD tick-history
gaps on 2025-01-20 (MLK Day) and 2025-02-17 (Presidents Day) each needed a
fresh manual tick_cache.mark_verified() call before task #61's live probe
could use that window - see tick_cache.py's _drop_known_holiday_gaps."""
from datetime import date, datetime

from python_bridge.market_calendar import nearest_holiday, us_market_holidays


def test_known_2025_holidays_match_real_calendar_dates():
    holidays = us_market_holidays(2025)
    assert holidays[date(2025, 1, 1)] == "New Year's Day"
    assert holidays[date(2025, 1, 20)] == "Martin Luther King Jr. Day"
    assert holidays[date(2025, 2, 17)] == "Presidents Day"
    assert holidays[date(2025, 4, 18)] == "Good Friday"
    assert holidays[date(2025, 5, 26)] == "Memorial Day"
    assert holidays[date(2025, 6, 19)] == "Juneteenth"
    assert holidays[date(2025, 7, 4)] == "Independence Day"
    assert holidays[date(2025, 9, 1)] == "Labor Day"
    assert holidays[date(2025, 11, 27)] == "Thanksgiving"
    assert holidays[date(2025, 12, 25)] == "Christmas Day"


def test_nearest_holiday_matches_the_two_real_incident_dates():
    # the exact XAUUSD tick-history gaps found during task #61's probe
    assert nearest_holiday(date(2025, 1, 20)) == "Martin Luther King Jr. Day"
    assert nearest_holiday(date(2025, 2, 17)) == "Presidents Day"


def test_nearest_holiday_accepts_datetime_and_timestamp_too():
    import pandas as pd
    assert nearest_holiday(datetime(2025, 1, 20, 19, 45)) == "Martin Luther King Jr. Day"
    assert nearest_holiday(pd.Timestamp("2025-01-20 19:45:59")) == "Martin Luther King Jr. Day"


def test_nearest_holiday_respects_tolerance():
    # 2 days after Christmas - outside the default 1-day tolerance
    assert nearest_holiday(date(2025, 12, 27)) is None
    assert nearest_holiday(date(2025, 12, 27), tolerance_days=2) == "Christmas Day"


def test_nearest_holiday_returns_none_for_an_ordinary_day():
    assert nearest_holiday(date(2025, 3, 10)) is None


def test_nearest_holiday_handles_year_boundary_correctly():
    # New Year's Eve should still resolve against the NEXT year's Jan 1
    assert nearest_holiday(date(2025, 12, 31)) == "New Year's Day"
