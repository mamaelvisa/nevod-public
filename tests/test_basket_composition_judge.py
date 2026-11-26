# -*- coding: utf-8 -*-
"""Tests for scripts/basket_composition_judge.py (T60 directions 1+3).

Synthetic curves with KNOWN joint minima:
  * two anti-correlated legs -> the joint minimum is strictly better
    (shallower) than the sum of the individual minima (the diversification
    benefit joint_drawdown measures);
  * two perfectly correlated legs -> the joint minimum equals the sum of
    the individual minima (no benefit);
  * subset enumeration counts, ratio ranking, capital-floor formula and
    the direction-3 anti-correlation flag.
"""
from __future__ import annotations

import importlib.util
import json
import os

import numpy as np
import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SPEC = importlib.util.spec_from_file_location(
    "basket_composition_judge",
    os.path.join(_ROOT, "scripts", "basket_composition_judge.py"))
bcj = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bcj)

HOUR = 3600
T0 = 1701388800  # 2023-12-01 00:00 UTC


def write_leg(catalog, run, folds, margin_value=100.0):
    """Write a synthetic run_catalog leg: wf_state.json + curve files.

    folds: list of (oos_from, oos_to, realized, fmin_array). Hour grid
    starts at T0 for every fold shifted by fold index * 1000 hours so
    grids of the same fold coincide across legs.
    """
    run_dir = os.path.join(catalog, run)
    os.makedirs(run_dir, exist_ok=True)
    state = {"folds": {}}
    for k, (f, t, realized, fmin) in enumerate(folds):
        rid = f"rid{k}"
        state["folds"][f"fold{k}"] = {
            "oos": [f, t],
            "is_top": [{"run_id": rid}],
            "oos_rows": [{"run_id": rid, "oos_net_liq": realized}],
        }
        hours = [T0 + (k * 1000 + i) * HOUR for i in range(len(fmin))]
        cdir = os.path.join(run_dir, f"fold{k}_OOS_curves")
        os.makedirs(cdir, exist_ok=True)
        with open(os.path.join(cdir, f"{rid}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"hour_epoch": hours,
                       "floating_min": list(map(float, fmin)),
                       "margin_close": [margin_value] * len(fmin),
                       "deposit": 10000}, fh)
    with open(os.path.join(run_dir, "wf_state.json"), "w",
              encoding="utf-8") as fh:
        json.dump(state, fh)


# ---------------------------------------------------------------------------
# enumeration
# ---------------------------------------------------------------------------

def test_subset_enumeration_counts():
    # 6 accepted legs, sizes 2..6: 15 + 20 + 15 + 6 + 1 = 57
    assert len(bcj.enumerate_subsets(6, 2, 6)) == 57
    # 4 legs, sizes 2..4: 6 + 4 + 1 = 11
    assert len(bcj.enumerate_subsets(4, 2, 4)) == 11
    # size_max above n_legs is clamped
    assert len(bcj.enumerate_subsets(3, 2, 99)) == 4


# ---------------------------------------------------------------------------
# joint minima on synthetic anti-correlated / correlated pairs
# ---------------------------------------------------------------------------

def _panel_for(tmp_path, legs_spec):
    catalog = str(tmp_path)
    for run, folds in legs_spec.items():
        write_leg(catalog, run, folds)
    per_leg = {run: bcj.load_leg_curves(catalog, run) for run in legs_spec}
    return bcj.build_panel(per_leg)


def test_anticorrelated_pair_beats_sum_of_worsts(tmp_path):
    n = 48
    # A is deep (-100) on even hours, shallow (-1) on odd; B is the mirror.
    a = np.where(np.arange(n) % 2 == 0, -100.0, -1.0)
    b = np.where(np.arange(n) % 2 == 0, -1.0, -100.0)
    windows, hours, FM, MG, R, dropped, legs = _panel_for(tmp_path, {
        "LEG_A": [("2024-01-01", "2024-04-01", 500.0, a)],
        "LEG_B": [("2024-01-01", "2024-04-01", 500.0, b)],
    })
    assert not dropped and len(windows) == 1 and hours.size == n
    joint = FM.sum(axis=0)
    jmin = float(joint.min())
    solo_sum = float(FM[0].min() + FM[1].min())  # -200
    assert jmin == -101.0
    assert abs(jmin) < abs(solo_sum)  # diversification benefit is real


def test_correlated_pair_gets_no_benefit(tmp_path):
    n = 48
    c = np.where(np.arange(n) % 2 == 0, -100.0, -1.0)
    windows, hours, FM, MG, R, dropped, legs = _panel_for(tmp_path, {
        "LEG_C": [("2024-01-01", "2024-04-01", 500.0, c)],
        "LEG_D": [("2024-01-01", "2024-04-01", 500.0, c.copy())],
    })
    joint = FM.sum(axis=0)
    assert float(joint.min()) == pytest.approx(
        float(FM[0].min() + FM[1].min()))  # -200: worst hours coincide


# ---------------------------------------------------------------------------
# ratio ranking
# ---------------------------------------------------------------------------

def test_ratio_ranking_prefers_anticorrelated_pair(tmp_path):
    """Three legs, equal income. A+B anti-correlated (joint min -101),
    A+C correlated (joint min -200): ranking by income/|jmin| must put
    A+B first among the pairs."""
    n = 48
    a = np.where(np.arange(n) % 2 == 0, -100.0, -1.0)
    b = np.where(np.arange(n) % 2 == 0, -1.0, -100.0)
    windows, hours, FM, MG, R, dropped, legs = _panel_for(tmp_path, {
        "T_A": [("2024-01-01", "2024-04-01", 500.0, a)],
        "T_B": [("2024-01-01", "2024-04-01", 500.0, b)],
        "T_C": [("2024-01-01", "2024-04-01", 500.0, a.copy())],
    })
    months = bcj.month_labels(hours)
    subsets = bcj.enumerate_subsets(len(legs), 2, 2)
    rows = [bcj.composition_metrics(s, FM, MG, R, hours, months, windows,
                                    1.25, 100.0) for s in subsets]
    rows.sort(key=lambda r: -r["ratio"])
    top = rows[0]
    top_labels = {bcj.leg_label(legs[i]) for i in top["legs_idx"]}
    assert top_labels == {"A", "B"}
    assert top["ratio"] == pytest.approx(1000.0 / 101.0, rel=1e-6)
    # correlated pair is measurably worse
    ac = next(r for r in rows
              if {bcj.leg_label(legs[i]) for i in r["legs_idx"]} == {"A", "C"})
    assert ac["ratio"] == pytest.approx(1000.0 / 200.0, rel=1e-6)


# ---------------------------------------------------------------------------
# capital floor formula (10.08 method)
# ---------------------------------------------------------------------------

def test_capital_floor_formula(tmp_path):
    n = 24
    a = np.full(n, -50.0)
    a[5] = -300.0
    windows, hours, FM, MG, R, dropped, legs = _panel_for(tmp_path, {
        "F_A": [("2024-01-01", "2024-04-01", 100.0, a)],
        "F_B": [("2024-01-01", "2024-04-01", 100.0, a.copy())],
    })
    months = bcj.month_labels(hours)
    row = bcj.composition_metrics((0, 1), FM, MG, R, hours, months,
                                  windows, 1.25, 999.0)
    # margin comes from data: 100 per leg per hour -> peak 200
    assert row["margin_source"] == "data"
    assert row["margin_peak"] == pytest.approx(200.0)
    # floor = (|jmin| + margin_peak) * 1.25 = (600 + 200) * 1.25 = 1000
    assert row["joint_floating_min"] == pytest.approx(-600.0)
    assert row["capital_floor"] == pytest.approx(1000.0)


def test_capital_floor_margin_proxy_when_missing(tmp_path):
    catalog = str(tmp_path)
    n = 24
    a = np.full(n, -100.0)
    # write a leg WITHOUT margin_close
    run_dir = os.path.join(catalog, "NM_A")
    cdir = os.path.join(run_dir, "fold0_OOS_curves")
    os.makedirs(cdir)
    hours = [T0 + i * HOUR for i in range(n)]
    with open(os.path.join(cdir, "rid0.json"), "w", encoding="utf-8") as fh:
        json.dump({"hour_epoch": hours, "floating_min": list(a)}, fh)
    with open(os.path.join(run_dir, "wf_state.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"folds": {"fold0": {
            "oos": ["2024-01-01", "2024-04-01"],
            "is_top": [{"run_id": "rid0"}],
            "oos_rows": [{"run_id": "rid0", "oos_net_liq": 50.0}]}}}, fh)
    write_leg(catalog, "NM_B", [("2024-01-01", "2024-04-01", 50.0, a)])
    per_leg = {r: bcj.load_leg_curves(catalog, r) for r in ["NM_A", "NM_B"]}
    windows, hours_, FM, MG, R, dropped, legs = bcj.build_panel(per_leg)
    months = bcj.month_labels(hours_)
    row = bcj.composition_metrics((0, 1), FM, MG, R, hours_, months,
                                  windows, 1.25, 170.0)
    assert row["margin_source"] == "proxy"
    assert row["margin_peak"] == pytest.approx(340.0)  # 170 x 2 legs


# ---------------------------------------------------------------------------
# direction 3: anti-correlation flag in the composition's worst hours
# ---------------------------------------------------------------------------

def test_anticorrelated_candidate_flagged_correlated_not():
    rng = np.random.default_rng(7)
    n = 2000
    joint = -np.abs(rng.normal(50, 30, n))
    joint[100:120] = -np.linspace(500, 900, 20)  # a distinct worst cluster
    # anti-correlated candidate: shallow exactly where the basket is deep
    anti = -900.0 - joint  # joint -900 -> 0; joint 0 -> -900
    j_anti = bcj.judge_candidate(joint, anti, 5.0)
    assert j_anti["rho_worst"] < 0
    # correlated candidate: deepens together with the basket
    corr = joint * 0.5 + rng.normal(0, 5, n)
    j_corr = bcj.judge_candidate(joint, corr, 5.0)
    assert j_corr["rho_worst"] > 0
    # adding the correlated one deepens the joint min more
    assert j_corr["delta_jmin"] < j_anti["delta_jmin"] <= 0


def test_judge_candidate_handles_partial_coverage():
    joint = -np.abs(np.sin(np.arange(300) / 7.0)) * 200
    cand = np.full(300, np.nan)
    cand[:150] = -10.0
    j = bcj.judge_candidate(joint, cand, 5.0)
    assert j["coverage"] == pytest.approx(0.5)
    assert np.isfinite(j["jmin_without"])


# ---------------------------------------------------------------------------
# loader tolerance (wave-1 legs still computing)
# ---------------------------------------------------------------------------

def test_loader_skips_incomplete_folds_and_panel_intersects(tmp_path):
    catalog = str(tmp_path)
    n = 24
    a = np.full(n, -10.0)
    write_leg(catalog, "P_FULL", [
        ("2024-01-01", "2024-04-01", 100.0, a),
        ("2024-04-01", "2024-07-01", 200.0, a),
    ])
    # partial leg: second fold has no is_top yet (still computing)
    run_dir = os.path.join(catalog, "P_PART")
    os.makedirs(run_dir)
    write_leg(catalog, "P_PART", [("2024-01-01", "2024-04-01", 50.0, a)])
    st_path = os.path.join(run_dir, "wf_state.json")
    st = json.load(open(st_path, encoding="utf-8"))
    st["folds"]["fold1"] = {"oos": ["2024-04-01", "2024-07-01"],
                            "is_top": [], "oos_rows": []}
    json.dump(st, open(st_path, "w", encoding="utf-8"))
    per_leg = {r: bcj.load_leg_curves(catalog, r)
               for r in ["P_FULL", "P_PART"]}
    assert len(per_leg["P_FULL"]) == 2
    assert len(per_leg["P_PART"]) == 1
    windows, hours, FM, MG, R, dropped, legs = bcj.build_panel(per_leg)
    # shared history shrinks to the one window both legs cover
    assert len(windows) == 1 and windows[0][0] == "2024-01-01"
    assert FM.shape == (2, n)
    assert not dropped
