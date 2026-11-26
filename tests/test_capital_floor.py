# -*- coding: utf-8 -*-
"""T38 capital floor: canonical function invariants + reference
reproduction + an end-to-end CLI run on a fabricated catalog in tmp_path
(never the real run_catalog).

Reference anchors (STATE.md 11.08 header / T60 judge / Alfa verdict):
- 4-leg basket: floating min -4641, margin peak 677;
  margin_full -> (4641 + 677) x 1.25 = 6647.5
  so50        -> (4641 + 338.5) x 1.25 = 6224.375 (the "~6200" of STATE)
- Alfa arithmetic: (4641 + 8460) x 1.25 = 16376.25 (~16400).
"""

import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.capital_floor import (
    FloorEstimate,
    floor_estimate,
    floor_from_windows,
    floor_worst_dd,
    joint_curves,
    load_floor_samples,
    load_leg_curves,
    months_of,
    pct_per_month,
    pick_widest,
    window_coverage,
    main,
)


# ---------------------------------------------------------------------------
# T-024: the sample is half the estimate
# ---------------------------------------------------------------------------

def _quarters(n, start_year=2022):
    """n consecutive quarterly observations, deepening over time.

    The 18th quarter is the one that holds the real gold minimum, so a
    sample cut at 8 cannot see it - which is precisely the T-024 defect
    reproduced in miniature.
    """
    rows = []
    y, q = start_year, 0
    for i in range(n):
        a = f"{y}-{3 * q + 1:02d}-01"
        q += 1
        if q == 4:
            q, y = 0, y + 1
        b = f"{y}-{3 * q + 1:02d}-01"
        rows.append({"window": [a, b],
                     "worst_floating": -1000.0 * (i + 1),
                     "margin_peak": 100.0 + 10.0 * i})
    return rows


def test_eight_and_eighteen_observations_give_different_floors():
    """The whole of T-024 in one assertion: same method, same code, two
    samples, two floors - and the wider sample is the deeper one."""
    small = floor_from_windows(_quarters(8))
    big = floor_from_windows(_quarters(18))
    assert small.n_obs == 8 and big.n_obs == 18
    assert small.floor != big.floor
    assert big.floor > small.floor
    # 8 quarters: fmin -8000, margin peak 170 -> (8000 + 85) x 1.25
    assert small.floor == pytest.approx((8000.0 + 85.0) * 1.25)
    # 18 quarters: fmin -18000, margin peak 270 -> (18000 + 135) x 1.25
    assert big.floor == pytest.approx((18000.0 + 135.0) * 1.25)


def test_both_samples_are_named_in_print():
    """A floor may not be printed without its size AND its coverage."""
    small = floor_from_windows(_quarters(8))
    big = floor_from_windows(_quarters(18))
    assert "по 8 кварталам" in small.sample_text()
    assert "по 18 кварталам" in big.sample_text()
    for est, last in ((small, "2024-01-01"), (big, "2026-07-01")):
        assert f"охват 2022-01-01..{last}" in est.sample_text()


def test_sample_text_is_loud_when_provenance_is_missing():
    """An estimate with no sample must read as a defect, not as a detail -
    otherwise the silent case is the comfortable one."""
    assert floor_estimate([-10.0]).sample_text() == "ВЫБОРКА НЕ УКАЗАНА"


def test_window_coverage_counts_holes():
    """The T42 gold walk-forward runs to 2025-12 and resumes at 2026-03,
    skipping the quarter that actually sets the floor."""
    cov, holes = window_coverage([("2023-12-01", "2024-03-01"),
                                  ("2024-03-01", "2024-06-01"),
                                  ("2026-03-01", "2026-06-01")])
    assert cov == ["2023-12-01", "2026-06-01"]
    assert holes == 1
    _, none = window_coverage([("2024-01-01", "2024-04-01"),
                               ("2024-04-01", "2024-07-01")])
    assert none == 0
    assert window_coverage([]) == (None, 0)


def test_floor_from_windows_drops_unusable_rows():
    rows = _quarters(4)
    rows.append({"window": ["2023-01-01", "2023-04-01"], "error": "boom",
                 "worst_floating": -999999.0, "margin_peak": 9999.0})
    rows.append({"window": ["2023-04-01", "2023-07-01"],
                 "worst_floating": None, "margin_peak": 5.0})
    est = floor_from_windows(rows)
    assert est.n_obs == 4                     # a failed quarter is not a quarter
    assert est.fmin == -4000.0
    with pytest.raises(ValueError):
        floor_from_windows([{"window": ["a", "b"], "worst_floating": None}])


def test_pick_widest_prefers_observations_over_recency():
    """T-024's actual failure: the NEWEST run carried the thinnest sample
    and its floor had never met the worst quarter."""
    thin = {"floor": 35041.0, "n_obs": 9, "gaps": 1, "mtime": 100.0}
    wide = {"floor": 122799.0, "n_obs": 18, "gaps": 0, "mtime": 1.0}
    assert pick_widest([thin, wide]) is wide
    assert pick_widest([]) is None
    assert pick_widest([{"floor": None, "n_obs": 99}]) is None
    # equal n: fewer holes wins, then the deeper floor
    a = {"floor": 10.0, "n_obs": 5, "gaps": 2, "mtime": 9.0}
    b = {"floor": 20.0, "n_obs": 5, "gaps": 0, "mtime": 1.0}
    assert pick_widest([a, b]) is b


def test_load_floor_samples_matches_symbol_only(tmp_path):
    cat = tmp_path / "cat"
    for run, sym in (("WIDE", "XAUUSD"), ("OTHER", "EURCAD")):
        d = cat / run
        d.mkdir(parents=True)
        (d / "floor.json").write_text(json.dumps({
            "symbol": sym, "primary_arm": "base",
            "floors": [{"arm": "base", "floor": 1.0, "n_obs": 18},
                       {"arm": "levels40", "floor": 9.0, "n_obs": 18}],
        }), encoding="utf-8")
    got = load_floor_samples(str(cat), "xauusd")
    assert {r["arm"] for r in got} == {"base", "levels40"}
    assert [r["primary"] for r in got if r["arm"] == "base"] == [True]
    assert [r["primary"] for r in got if r["arm"] == "levels40"] == [False]
    assert load_floor_samples(str(cat), "GBPJPY") == []


# ---------------------------------------------------------------------------
# canonical floor_estimate
# ---------------------------------------------------------------------------

def test_so50_is_the_project_default():
    """Operator decision 2026-08-11: the floor answers 'what deposit
    survives the worst hour seen', i.e. equity on the 50% stop-out line -
    not the softer 'what keeps free margin positive there'."""
    est = floor_estimate([-4641.0], margin_const=677.0)
    assert est.reserve_rule == "so50"
    assert est.floor == pytest.approx((4641.0 + 0.5 * 677.0) * 1.25)


def test_reference_basket_margin_full():
    est = floor_estimate([-100.0, -4641.0, -3.0], margin_const=677.0,
                         reserve_rule="margin_full")
    assert est.fmin == -4641.0
    assert est.margin_peak == 677.0
    assert est.margin_source == "const"
    assert est.base == pytest.approx(4641.0 + 677.0)
    assert est.floor == pytest.approx(6647.5)


def test_reference_basket_so50_matches_state_6200():
    est = floor_estimate([-4641.0], margin_const=677.0, reserve_rule="so50")
    assert est.floor == pytest.approx((4641.0 + 0.5 * 677.0) * 1.25)
    # the "~$6200" of the STATE 11.08 header
    assert abs(est.floor - 6200.0) < 50.0


def test_alfa_arithmetic():
    est = floor_estimate([-4641.0], margin_const=8460.0,
                         reserve_rule="margin_full")
    assert est.floor == pytest.approx((4641.0 + 8460.0) * 1.25)
    assert round(est.floor, -2) == 16400.0


def test_margin_series_beats_const_and_nan_tolerated():
    est = floor_estimate([-10.0, -20.0], margin=[5.0, None, 40.0, np.nan],
                         margin_const=999.0)
    assert est.margin_peak == 40.0
    assert est.margin_source == "data"


def test_margin_all_nan_falls_back_to_const():
    est = floor_estimate([-10.0], margin=[None, np.nan], margin_const=7.0)
    assert est.margin_peak == 7.0
    assert est.margin_source == "const"


def test_no_margin_at_all_is_zero_and_labeled():
    est = floor_estimate([-10.0])
    assert est.margin_peak == 0.0
    assert est.margin_source == "none"
    assert est.floor == pytest.approx(12.5)


def test_positive_only_curve_needs_no_drawdown_capital():
    est = floor_estimate([5.0, 100.0], margin_const=80.0,
                         reserve_rule="margin_full")
    assert est.fmin == 0.0
    assert est.floor == pytest.approx(80.0 * 1.25)


def test_curve_nan_entries_skipped_but_not_all():
    est = floor_estimate([None, -50.0, np.nan], margin_const=0.0)
    assert est.fmin == -50.0


def test_empty_or_all_nan_curve_raises():
    with pytest.raises(ValueError):
        floor_estimate([])
    with pytest.raises(ValueError):
        floor_estimate([None, np.nan])


def test_float_weight_and_callable_rules():
    w = floor_estimate([-100.0], margin_const=50.0, reserve_rule=0.5)
    assert w.base == pytest.approx(125.0)
    assert w.reserve_rule == "margin_x0.5"
    c = floor_estimate([-100.0], margin_const=50.0,
                       reserve_rule=lambda f, m: f + 2 * m)
    assert c.base == pytest.approx(200.0)


def test_unknown_rule_and_bad_mult_raise():
    with pytest.raises(ValueError):
        floor_estimate([-1.0], reserve_rule="nonsense")
    with pytest.raises(ValueError):
        floor_estimate([-1.0], reserve_mult=0.0)


def test_as_dict_roundtrip():
    est = floor_estimate([-1.0], margin_const=2.0)
    d = est.as_dict()
    assert d["floor"] == est.floor and isinstance(est, FloorEstimate)


# ---------------------------------------------------------------------------
# xau_phase1 variant + efficiency metric
# ---------------------------------------------------------------------------

def test_floor_worst_dd_sign_insensitive():
    assert floor_worst_dd(26909.0) == pytest.approx(33636.25)
    assert floor_worst_dd(-26909.0) == pytest.approx(33636.25)


def test_pct_per_month():
    # 3529 over 30 months on a 6647.5 floor
    assert pct_per_month(3529.0, 30, 6647.5) == pytest.approx(1.7695, abs=1e-3)
    assert np.isnan(pct_per_month(1.0, 0, 5.0))
    assert np.isnan(pct_per_month(1.0, 5, 0.0))


def test_months_of():
    assert months_of([("2023-12-01", "2024-03-01"),
                      ("2024-03-01", "2024-06-01")]) == 6


# ---------------------------------------------------------------------------
# loaders + joint construction + CLI on a fabricated catalog
# ---------------------------------------------------------------------------

def _write_leg(catalog, run, folds):
    """folds: list of (fold_key, oos_window, run_id, net_liq, hours,
    fmin, margin)."""
    d = os.path.join(catalog, run)
    os.makedirs(d, exist_ok=True)
    state = {"folds": {}}
    for fk, oos, rid, net, hours, fmin, margin in folds:
        state["folds"][fk] = {
            "oos": list(oos),
            "is_top": [{"run_id": rid}, {"run_id": "loser"}],
            "oos_rows": [{"run_id": rid, "oos_net_liq": net}],
        }
        cd = os.path.join(d, f"{fk}_OOS_curves")
        os.makedirs(cd, exist_ok=True)
        with open(os.path.join(cd, f"{rid}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"hour_epoch": hours, "floating_min": fmin,
                       "margin_close": margin, "deposit": None}, fh)
    with open(os.path.join(d, "wf_state.json"), "w", encoding="utf-8") as fh:
        json.dump(state, fh)


W1 = ("2023-12-01", "2024-03-01")
W2 = ("2024-03-01", "2024-06-01")


def _fixture_catalog(tmp_path):
    cat = str(tmp_path / "cat")
    _write_leg(cat, "LEG_A", [
        ("fold0", W1, "aaa", 100.0, [0, 3600], [-500.0, -100.0],
         [10.0, 30.0]),
        ("fold1", W2, "aab", 50.0, [7200, 10800], [-200.0, -900.0],
         [20.0, 5.0]),
    ])
    _write_leg(cat, "LEG_B", [
        ("fold0", W1, "bbb", 40.0, [0, 3600], [-300.0, -700.0],
         [15.0, 25.0]),
        ("fold1", W2, "bbc", -10.0, [7200, 10800], [-100.0, -100.0],
         [5.0, 5.0]),
    ])
    # gold: second fold's floating dives below the kamikaze deposit
    _write_leg(cat, "GOLD", [
        ("fold0", W1, "ggg", 500.0, [0, 3600], [-2000.0, -1000.0],
         [100.0, 200.0]),
        ("fold1", W2, "ggh", -800.0, [7200, 10800], [-15000.0, -400.0],
         [300.0, 100.0]),
    ])
    # incomplete fold: is_top exists, no oos_rows entry -> must be skipped
    _write_leg(cat, "LEG_HALF", [
        ("fold0", W1, "hhh", 1.0, [0], [-1.0], [1.0]),
    ])
    state_path = os.path.join(cat, "LEG_HALF", "wf_state.json")
    with open(state_path, encoding="utf-8") as fh:
        st = json.load(fh)
    st["folds"]["fold1"] = {"oos": list(W2), "is_top": [{"run_id": "zzz"}],
                            "oos_rows": []}
    with open(state_path, "w", encoding="utf-8") as fh:
        json.dump(st, fh)
    return cat


def test_load_leg_curves_deploy_honest_and_tolerant(tmp_path):
    cat = _fixture_catalog(tmp_path)
    a = load_leg_curves(cat, "LEG_A")
    assert set(a) == {W1, W2}
    assert a[W1]["realized"] == 100.0
    assert a[W1]["run_id"] == "aaa"          # is_top[0], never "loser"
    half = load_leg_curves(cat, "LEG_HALF")
    assert set(half) == {W1}                  # incomplete fold skipped
    assert load_leg_curves(cat, "NO_SUCH_RUN") == {}


def test_joint_curves_sums_aligned_hours(tmp_path):
    cat = _fixture_catalog(tmp_path)
    legs = {r: load_leg_curves(cat, r) for r in ["LEG_A", "LEG_B"]}
    windows, jfm, jmg, jreal = joint_curves(legs)
    assert windows == sorted([W1, W2])
    # W1 hours: [-500-300, -100-700] = [-800, -800]; W2: [-300, -1000]
    assert float(jfm.min()) == pytest.approx(-1000.0)
    assert float(np.nanmax(jmg)) == pytest.approx(55.0)  # 30+25 at hour 3600
    assert jreal == pytest.approx(100 + 50 + 40 - 10)


def test_cli_end_to_end(tmp_path, capsys):
    cat = _fixture_catalog(tmp_path)
    out = str(tmp_path / "out")
    rc = main(["--catalog", cat,
               "--legs", "LEG_A", "LEG_B",
               "--basket", "LEG_A", "LEG_B",
               "--gold", "GOLD",
               "--out-dir", out])
    assert rc == 0
    with open(os.path.join(out, "floors.json"), encoding="utf-8") as fh:
        payload = json.load(fh)
    rows = {r["run"]: r for r in payload["legs"]}
    # LEG_A: fmin -900, margin peak 30 -> floor (900+30)*1.25 = 1162.5
    assert rows["LEG_A"]["floor_margin_full"] == pytest.approx(1162.5)
    assert rows["LEG_A"]["total_oos_net_liq"] == pytest.approx(150.0)
    assert rows["LEG_A"]["months"] == 6
    # income per floor dollar
    assert rows["LEG_A"]["income_per_floor_dollar"] == pytest.approx(
        150.0 / 1162.5)
    # shared-deposit contrast columns exist
    assert rows["LEG_A"]["pct_mo_at_10000"] == pytest.approx(
        150.0 / 6 / 10000 * 100)
    # joint row uses the summed curve
    j = payload["joint_basket4"]
    assert j["worst_floating_min"] == pytest.approx(-1000.0)
    assert j["total_oos_net_liq"] == pytest.approx(180.0)
    # kamikaze block: GOLD fold1 dives to -15000 <= -10000
    kam = payload["gold_kamikaze"]
    assert kam["folds_wiped"] == 1
    assert kam["hours_below_deposit"] == 1
    assert kam["first_breach_utc"] is not None
    # report written and ASCII-math-clean around digits
    rep_path = os.path.join(out, "report.txt")
    assert os.path.exists(rep_path)
    with open(rep_path, encoding="utf-8") as fh:
        text = fh.read()
    for glyph in "−×≈≤≥":
        assert glyph not in text


def test_cli_survives_missing_gold(tmp_path):
    cat = _fixture_catalog(tmp_path)
    out = str(tmp_path / "out2")
    rc = main(["--catalog", cat, "--legs", "LEG_A", "LEG_B",
               "--basket", "LEG_A", "LEG_B", "--gold", "ABSENT",
               "--out-dir", out])
    assert rc == 0
    with open(os.path.join(out, "floors.json"), encoding="utf-8") as fh:
        payload = json.load(fh)
    assert payload["gold_kamikaze"] is None
    assert "ABSENT" in payload["runs_without_curves"]
