# -*- coding: utf-8 -*-
"""T-522 (dw-03 H1): a CLOSED hour (None in floating_close) must carry the last live floating value, not read as 0.

scripts/t508_floor_levers._leg and _leg_w and scripts/t354_short_ladder.leg_of read None as floating 0, and measure() books the liquidation income as closed profit + the floating of the LAST
hour of the cut, half_row and _slice_stats as the change of the floating between the hour before the slice and its last hour. Both Dukascopy common windows end on a closed hour (early
2014-12-01 00:00, mid 2022-05-01, both Sundays), so a basket that stands open at the end of the window never reached the income, and a slice starting after a closed hour lost the floating carried in.
The synthetic run below: 6 hours, live live closed closed live closed; one basket stands at -500 over the weekend, -400 at the end."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t354_short_ladder as S  # noqa: E402
import t508_floor_levers as T  # noqa: E402

pytestmark = pytest.mark.guard

EP = [0, 3600, 7200, 10800, 14400, 18000]
FL = [-100.0, -500.0, None, None, -400.0, None]
MG = [10.0, 10.0, None, None, 10.0, None]
ZERO = [0.0, 0.0, None, None, 0.0, None]


def _doc():
    return {"sides": {"long": {"hour_epoch": EP, "floating_close": FL, "margin_close": MG},
                      "short": {"hour_epoch": EP, "floating_close": ZERO, "margin_close": ZERO}}, "cycles_raw": []}


def test_leg_carries_the_standing_floating_over_closed_hours():
    hours = T._leg(_doc())["hours"]
    assert [round(h[1], 6) for h in hours] == [-100.0, -500.0, -500.0, -500.0, -400.0, -400.0], hours


def test_measure_books_the_basket_that_is_open_at_the_end_of_a_window_that_ends_on_a_closed_hour():
    assert T.measure(T._leg(_doc()))["income"] == -400.0


def test_weighted_leg_carries_too():
    hours = T._leg_w(_doc(), 1.0, 1.0)["hours"]
    assert [round(h[1], 6) for h in hours] == [-100.0, -500.0, -500.0, -500.0, -400.0, -400.0], hours
    half = T._leg_w(_doc(), 0.5, 1.0)["hours"]
    assert half[-1][1] == -200.0 and half[2][1] == -250.0, half


def test_t354_leg_of_carries_too():
    card = {"payload": {"hourly_curves": {"long": {"hour_epoch": EP, "floating_close": FL, "margin_close": MG},
                                          "short": {"hour_epoch": EP, "floating_close": ZERO, "margin_close": ZERO}}, "cycles": []}}
    hours = S.leg_of(card)["hours"]
    assert [round(h[1], 6) for h in hours] == [-100.0, -500.0, -500.0, -500.0, -400.0, -400.0], hours


def test_half_row_edge_readings_are_the_standing_floating_not_zero():
    leg = T._leg(_doc())
    row = S.half_row(leg, 10800, 21600)                     # starts on a closed hour (-500 stands), ends on a closed hour (-400 stands)
    assert row["income"] == 100.0, row


def test_slice_stats_carried_in_floating_is_part_of_the_slice():
    full = T._leg(_doc())
    st = T._slice_stats(full, 10800, 21600)
    assert st["liq"] == 100.0, st


def test_a_window_that_ends_on_a_live_hour_is_not_touched():
    doc = {"sides": {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [-100.0, None, -300.0], "margin_close": [10.0, None, 10.0]},
                     "short": {"hour_epoch": [0, 3600, 7200], "floating_close": [0.0, None, 0.0], "margin_close": [0.0, None, 0.0]}}, "cycles_raw": []}
    assert T.measure(T._leg(doc))["income"] == -300.0


def test_leading_closed_hours_read_zero_until_the_first_live_hour():
    doc = {"sides": {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [None, None, -50.0], "margin_close": [None, None, 5.0]},
                     "short": {"hour_epoch": [0, 3600, 7200], "floating_close": [None, None, 0.0], "margin_close": [None, None, 0.0]}}, "cycles_raw": []}
    assert [h[1] for h in T._leg(doc)["hours"]] == [0.0, 0.0, -50.0]
