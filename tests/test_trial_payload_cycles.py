# -*- coding: utf-8 -*-
"""The payload contract of run_one_trial: BASKETS LIVE BESIDE metrics.

run_one_trial returns {"metrics": {...}, "cycles": [...], "hourly_curves": ...}
- the baskets sit at the TOP LEVEL, next to metrics, not inside it
(supervisor_worker.py:819). Three lab drivers read them as m["cycles"] and
therefore got an empty list on every run they ever made:

  * config_ab.py     - open_baskets 0 in every row of every runs.json;
  * quarter_census.py- per_side {} in all 18 rows of the published T4B census
                       (761-1875 trades in each), which made section 2 of the
                       report count "0 of 18 quarters with an open basket"
                       while its own table listed three hangs;
  * wf_reselect.py   - oos_pit None in every OOS leg, so the pit rule was
                       compared against nothing.

Every one of those zeros looked exactly like a measurement. These tests pin
both halves of the fix: the baskets are actually found, and a payload that
traded without reporting baskets is flagged rather than counted as zero.

Nothing here touches the engine or the tick cache - run_one_trial is replaced
by a payload of the real shape.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CYCLES = [
    {"closed": True, "direction": 1, "profit": 120.0, "levels": 3,
     "close_time": "2024-01-05T10:00:00", "close_reason": "tp"},
    {"closed": True, "direction": 0, "profit": -80.0, "levels": 9,
     "close_time": "2024-01-09T11:00:00", "close_reason": "tp"},
    {"closed": False, "direction": 0, "profit": -1500.0, "levels": 14,
     "close_time": None, "close_reason": None},
]


def payload(cycles, trades=1200):
    """The real run_one_trial shape: cycles beside metrics, never inside."""
    return {
        "symbol": "XAUUSD",
        "metrics": {"net_profit": 900.0, "net_profit_liquidation": -600.0,
                    "trades": trades, "equity_recovery_factor": 1.4,
                    "stop_out": {"stopped_out": False}},
        "cycles": list(cycles),
        "hourly_curves": {"long": {"floating_min": [-10.0]},
                          "short": {"floating_min": [-1500.0]}},
    }


@pytest.fixture()
def fake_trial(monkeypatch):
    """Install a payload as run_one_trial's answer; return the setter."""
    import python_bridge.loadtest.supervisor_worker as sw

    def install(doc):
        monkeypatch.setattr(sw, "run_one_trial",
                            lambda *a, **k: doc, raising=True)
    return install


# --------------------------------------------------------------- config_ab --

def _ab_job():
    arm = {"name": "freeze13", "overrides": {}}
    return ({}, "XAUUSD", "2024-01-01", "2024-04-01", 1e6, arm, False)


def test_config_ab_counts_open_baskets_from_the_top_level(fake_trial):
    from scripts.config_ab import _one
    fake_trial(payload(CYCLES))
    row = _one(_ab_job())
    assert row["error"] is None
    assert row["open_baskets"] == 1          # was 0 for every run until 14.08
    assert row["silent_zero"] is False


def test_config_ab_flags_a_run_that_traded_without_baskets(fake_trial):
    from scripts.config_ab import _one
    doc = payload([])
    doc.pop("cycles")                        # instrument gone, trades intact
    fake_trial(doc)
    row = _one(_ab_job())
    assert row["silent_zero"] is True
    # None, never 0: an absent measurement must not pose as "no open baskets"
    assert row["open_baskets"] is None


def test_config_ab_zero_trades_is_not_a_broken_instrument(fake_trial):
    from scripts.config_ab import _one
    fake_trial(payload([], trades=0))
    row = _one(_ab_job())
    assert row["silent_zero"] is False
    assert row["open_baskets"] == 0


# ----------------------------------------------------------- quarter_census --

def _census_job():
    return ({}, "XAUUSD", "2024-01-01", "2024-04-01", 1e6)


def test_quarter_census_fills_per_side_from_the_top_level(fake_trial):
    from scripts.quarter_census import _one
    fake_trial(payload(CYCLES))
    row = _one(_census_job())
    assert row["error"] is None
    per = row["per_side"]
    assert per["buy"] == {"closed": 1, "open": 0, "realized": 120.0,
                          "floating": 0.0, "levels_max": 3}
    assert per["sell"]["open"] == 1
    assert per["sell"]["floating"] == -1500.0
    assert per["sell"]["levels_max"] == 14
    assert row["silent_zero"] is False


def test_quarter_census_flags_a_quarter_that_traded_without_baskets(fake_trial):
    from scripts.quarter_census import _one
    doc = payload([])
    doc.pop("cycles")
    fake_trial(doc)
    row = _one(_census_job())
    assert row["silent_zero"] is True
    assert row["per_side"] is None           # not {} - {} reads as "no hangs"


def test_baskets_measured_rejects_rows_written_before_the_fix():
    from scripts.quarter_census import baskets_measured
    # the shape of all 18 rows of T4B_QUARTER_CENSUS_73730c78
    assert not baskets_measured({"per_side": {}, "trades": 1499})
    assert not baskets_measured({"trades": 1499})
    assert not baskets_measured({"per_side": None, "trades": 1499})
    assert not baskets_measured({"per_side": {}, "trades": 1499,
                                 "silent_zero": True})
    # a genuinely tradeless quarter has an empty breakdown honestly
    assert baskets_measured({"per_side": {}, "trades": 0})
    assert baskets_measured({"per_side": {"sell": {"open": 1}}, "trades": 900})


# --- T-054: the hang count comes from the HANG COLUMN, per_side only checks it

def _row(window, net, liq, trades=1000, per_side=None):
    return {"window": [window, window], "net_profit": net,
            "net_profit_liquidation": liq, "hang": liq - net,
            "trades": trades, "per_side": per_side}


def test_hang_is_counted_from_a_field_that_cannot_go_empty():
    from scripts.quarter_census import hang_from_column
    assert hang_from_column(_row("2022-07-01", 250.6, -12270.44)) is True
    assert hang_from_column(_row("2022-01-01", 690.41, 690.41)) is False
    # a row with nothing to judge is NOT a quarter without a hang
    assert hang_from_column({"net_profit": None,
                             "net_profit_liquidation": 1.0}) is None
    assert hang_from_column({}) is None


def test_a_cent_of_float_noise_is_not_a_hang():
    """net and net_liq are computed by different paths; demanding exact
    equality would turn rounding into a fabricated hang."""
    from scripts.quarter_census import hang_from_column
    assert hang_from_column(_row("2023-01-01", 2897.82, 2897.8200001)) is False


def test_the_published_census_would_now_print_three_not_zero():
    """The regression this task exists for. These are the real 18 rows of
    T4B_QUARTER_CENSUS_73730c78: per_side {} in every one of them, while
    three carry a hang. The old count read per_side and printed 0 of 18 =
    0.0% directly under "ruin threshold 5.6%/mo"; the honest count is 3 of
    18 = 16.7% per quarter = 5.6%/mo, i.e. exactly ON the threshold."""
    from scripts.quarter_census import baskets_measured, hang_from_column
    real = [(690.41, 690.41), (2252.9, 2252.9), (250.6, -12270.44),
            (2754.64, 2754.64), (2897.82, 2897.82), (2422.26, 2422.26),
            (-622.43, -622.43), (1109.16, -9033.6), (2496.73, 2496.73),
            (1255.75, 1255.75), (2320.71, 2320.71), (1043.23, 1043.23),
            (2479.76, 2479.76), (2086.63, 2086.63), (2603.36, -43350.02),
            (1411.56, 1411.56), (1671.42, 1671.42), (2148.27, 2148.27)]
    rows = [_row(f"q{i}", net, liq, per_side={})
            for i, (net, liq) in enumerate(real)]
    assert sum(1 for r in rows if hang_from_column(r)) == 3
    # and the reason the old number was 0: not one row is measurable
    assert not any(baskets_measured(r) for r in rows)


def test_per_side_says_unknown_not_no_when_baskets_are_missing():
    """The exact substitution that printed the zero: `{}` must answer
    "I don't know", never "no hangs"."""
    from scripts.quarter_census import hang_from_per_side
    assert hang_from_per_side(_row("q", 1.0, 1.0, per_side={})) is None
    assert hang_from_per_side(_row("q", 1.0, 1.0, per_side=None)) is None
    assert hang_from_per_side(
        _row("q", 1.0, 1.0, per_side={"buy": {"open": 0}})) is False
    assert hang_from_per_side(
        _row("q", 1.0, 1.0, per_side={"sell": {"open": 2}})) is True


def test_a_basket_open_at_exactly_zero_is_the_columns_blind_spot():
    """Why per_side is kept as a cross-check rather than deleted: the hang
    column cannot see a basket sitting exactly at break-even. That is what
    the disagreement line in the report is for."""
    from scripts.quarter_census import hang_from_column, hang_from_per_side
    row = _row("q", 100.0, 100.0, per_side={"sell": {"open": 1}})
    assert hang_from_column(row) is False
    assert hang_from_per_side(row) is True


# ------------------------------------------------------------- wf_reselect --

def test_wf_reselect_measures_oos_pit(fake_trial):
    from scripts.wf_reselect import _oos_leg
    fake_trial(payload(CYCLES))
    row = _oos_leg(("abc123", {}, "EURUSD", "2024-01-01", "2024-04-01"))
    assert row["error"] is None
    assert row["oos_pit"] is not None        # was None in every leg until 14.08
    assert row["silent_zero"] is False


def test_wf_reselect_flags_a_leg_that_traded_without_baskets(fake_trial):
    from scripts.wf_reselect import _oos_leg
    doc = payload([])
    doc.pop("cycles")
    fake_trial(doc)
    row = _oos_leg(("abc123", {}, "EURUSD", "2024-01-01", "2024-04-01"))
    assert row["silent_zero"] is True
    assert row["oos_pit"] is None
