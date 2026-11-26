# -*- coding: utf-8 -*-
"""T-525 item 1: a closed hour of an hourly curve (None) carries the last live value, it is not 0.0. One module (scripts/closed_hours.py), one audit (scripts/closed_hour_audit.py),
and every reader that is not a pure min/max over the hours goes through the module. Each reader test below is RED on the code of 02.10 morning (the zero reading)."""
import datetime
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard

N = None
EP = [0, 3600, 7200, 10800, 14400]


def card():
    """Two sides over five hours; hours 1 and 2 and the last hour are closed (None). Long: floating -10 then -4, short: 0 then 1; margins 5 / 2 then 3 / 0."""
    return {"payload": {"symbol": "X", "metrics": {}, "cycles": [],
                        "hourly_curves": {
                            "long": {"hour_epoch": EP, "floating_close": [-10.0, N, N, -4.0, N], "floating_min": [-12.0, N, N, -6.0, N], "margin_close": [5.0, N, N, 3.0, N]},
                            "short": {"hour_epoch": EP, "floating_close": [0.0, N, N, 1.0, N], "floating_min": [0.0, N, N, 0.5, N], "margin_close": [2.0, N, N, 0.0, N]}}}}


HOURS = [(0, -10.0, 7.0), (3600, -10.0, 7.0), (7200, -10.0, 7.0), (10800, -3.0, 3.0), (14400, -3.0, 3.0)]


def test_the_module_and_the_audit_pass_their_own_selftests():
    import closed_hour_audit as A
    import closed_hours as CH
    assert CH.self_test() == 0
    assert A.self_test() == 0


def test_no_script_reads_a_closed_hour_as_zero_without_a_reason():
    """The preflight check, pinned here so that it has a second caller: every place that reads a column element with `is not None else 0.0` is converted or carries `closed:ok <reason>`."""
    import closed_hour_audit as A
    debts = A.scan()
    assert debts == {}, "\n".join("%s:%d %s" % (f, ln, src) for f, items in debts.items() for ln, _w, src in items)


def test_t275_legs_of_carries_the_closed_hours():
    import t275_close_early as T
    assert T.legs_of({"X": card()})["X"]["hours"] == HOURS


def test_t328_curve_and_series_carry_the_closed_hours():
    import t328_lot_x2_probe as T
    assert T.curve(card())[0] == HOURS
    epo, tot = T.series(card())
    assert epo == EP and tot == [-10.0, -10.0, -10.0, -3.0, -3.0]


def test_t411_leg_of_carries_floating_margin_and_the_minimum():
    import t411_piggy_dd as T
    leg, fmin, _m = T.leg_of(card())
    assert leg["hours"] == HOURS
    # the minimum of a closed hour is the carried CLOSE (-10), not 0.0 and not the dip of the last live hour (-12)
    assert fmin == {0: -12.0, 3600: -10.0, 7200: -10.0, 10800: -5.5, 14400: -3.0}, fmin


def test_t452_curves_carry_the_floating():
    import t452_criterion_shape as T
    hours, _cyc = T.curves(card())
    assert hours == [(0, -10.0), (3600, -10.0), (7200, -10.0), (10800, -3.0), (14400, -3.0)]


def test_t466_a_slice_that_starts_on_a_closed_hour_keeps_the_floating_it_carries_in():
    """Friday 22:00 live at -10, the weekend closed, Sunday 22:00 live at -3. A slice from Saturday to Monday gains +7 (the basket recovers); with the zero reading it read -3 - 0."""
    import t466_search_arms as T
    base = T.ts("2020-01-03") + 22 * 3600
    ep = [int(base + 3600 * i) for i in range(60)]
    fl = [-10.0] + [N] * 47 + [-3.0] * 12
    pl = {"payload": {"cycles": [], "hourly_curves": {"long": {"hour_epoch": ep, "floating_close": fl}, "short": {"hour_epoch": ep, "floating_close": [0.0] + [N] * 47 + [0.0] * 12}}}}
    got = T.slice_incomes(pl, ["2020-01-04", "2020-01-06"])
    assert got == [pytest.approx(7.0)], got


def test_t252_load_card_carries_closes_and_minimums(tmp_path):
    import t252_window_shift as T
    p = tmp_path / "card.json"
    p.write_text(json.dumps(card()), encoding="utf-8")
    c = T.load_card(str(p))
    assert c["closes"] == [(0, -10.0), (3600, -10.0), (7200, -10.0), (10800, -3.0), (14400, -3.0)], c["closes"]
    assert c["hours"] == [(0, -12.0), (3600, -10.0), (7200, -10.0), (10800, -5.5), (14400, -3.0)], c["hours"]


def test_t485_cut_chain_joint_margin_of_a_closed_hour_is_the_live_margin():
    import t268_mutual_aid as M
    import t485_cut_chain as T
    leg = T.leg_of_rule(card(), x_over_c=1.0)
    want = [M.joint_margin(ml, ms, 1.0) for ml, ms in ((5.0, 2.0), (5.0, 2.0), (5.0, 2.0), (3.0, 0.0), (3.0, 0.0))]
    assert [h[2] for h in leg["hours"]] == pytest.approx(want), leg["hours"]
    assert [h[1] for h in leg["hours"]] == [-10.0, -10.0, -10.0, -3.0, -3.0]


def test_t354_leg_of_carries_floating_and_margin():
    import t354_short_ladder as S
    assert S.leg_of(card())["hours"] == HOURS


def test_t268_load_legs_carries_floating_and_margin(tmp_path):
    """The loader of the piggy machine: closed hours carry both, and the book's hedge rule joins the CARRIED margins (a closed hour used to join 0 and 0)."""
    import t268_mutual_aid as M
    root = tmp_path
    (root / "docs" / "reports").mkdir(parents=True)
    (root / "docs" / "reports" / "T215_plank_robo.json").write_text(json.dumps([{"symbol": "X", "capital_so50": 100.0}]), encoding="utf-8")
    d = root / "run_catalog" / "T215_ROBO_X__p1"
    d.mkdir(parents=True)
    c = card()
    c["symbol"] = "X"
    (d / "realmoney.json").write_text(json.dumps(c), encoding="utf-8")
    legs = M.load_legs(root=str(root), profile="robo")
    assert legs["X"]["hours"] == HOURS
    legs_h = M.load_legs(root=str(root), profile="robo", margin_x_over_c=1.0)
    want = [M.joint_margin(ml, ms, 1.0) for ml, ms in ((5.0, 2.0), (5.0, 2.0), (5.0, 2.0), (3.0, 0.0), (3.0, 0.0))]
    assert [h[2] for h in legs_h["X"]["hours"]] == pytest.approx(want)


def _side_doc():
    return {"sides": {"long": {"hour_epoch": EP, "floating_close": [-10.0, N, N, -4.0, N], "margin_close": [5.0, N, N, 3.0, N]},
                      "short": {"hour_epoch": EP, "floating_close": [0.0, N, N, 1.0, N], "margin_close": [2.0, N, N, 0.0, N]}},
            "cycles_raw": []}


def test_t508_leg_builders_carry_floating_and_margin():
    import t508_floor_levers as T
    both = T._leg(_side_doc())["hours"]
    assert both == HOURS, both
    buy_only = T._leg(_side_doc(), keep=("long",))["hours"]
    assert buy_only == [(0, -10.0, 5.0), (3600, -10.0, 5.0), (7200, -10.0, 5.0), (10800, -4.0, 3.0), (14400, -4.0, 3.0)], buy_only
    w = T._leg_w(_side_doc(), 2.0, 0.5)["hours"]
    assert w[1] == (3600, 2.0 * -10.0 + 0.5 * 0.0, 2.0 * 5.0 + 0.5 * 2.0) and w[4] == (14400, 2.0 * -4.0 + 0.5 * 1.0, 2.0 * 3.0 + 0.5 * 0.0), w


def test_t485_reserve_min_leg_joins_the_carried_margins():
    import t268_mutual_aid as M
    import t485_reserve as R
    hc = card()["payload"]["hourly_curves"]
    leg = R.min_leg(hc, [], x_over_c=1.0)
    want = [M.joint_margin(ml, ms, 1.0) for ml, ms in ((5.0, 2.0), (5.0, 2.0), (5.0, 2.0), (3.0, 0.0), (3.0, 0.0))]
    assert [h[2] for h in leg["hours"]] == pytest.approx(want), leg["hours"]
