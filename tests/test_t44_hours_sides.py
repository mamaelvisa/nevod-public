# -*- coding: utf-8 -*-
"""Tests for scripts/t44_hours_sides.py (T44 offline census).

Synthetic wf_state + cards with KNOWN hour/side arithmetic:
  * ISO helpers and month arithmetic;
  * disjoint slices really are disjoint and cover the last WF step;
  * Pearson on constructed series (+1, -1, degenerate);
  * hour/side accumulators, session totals, losing-hours share;
  * process_leg end-to-end on a temp catalog;
  * main() writes summary.json + report.md via monkeypatched LEGS.
"""
from __future__ import annotations

import importlib.util
import json
import os

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SPEC = importlib.util.spec_from_file_location(
    "t44_hours_sides", os.path.join(_ROOT, "scripts", "t44_hours_sides.py"))
t44 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(t44)


# ------------------------------------------------------------- helpers


def cyc(direction, open_ts, close_ts, profit, closed=True, reason="tp"):
    return {
        "direction": direction,
        "levels": 1,
        "open_time": open_ts,
        "close_time": close_ts,
        "lifetime_hours": 1.0,
        "profit": profit,
        "closed": closed,
        "close_reason": reason if closed else None,
    }


FOLD0_CYCLES = [
    # buy, Asia hour 02, inside fold0 slice [2023-09-01, 2023-12-01)
    cyc(1, "2023-10-05T02:10:00.000000000", "2023-10-05T08:00:00.000000000", 10.0),
    # sell, London-open hour 10, before the slice
    cyc(-1, "2023-01-15T10:00:00.000000000", "2023-01-15T12:00:00.000000000", -4.0),
    # buy, hour 23 (neither session), inside slice
    cyc(1, "2023-11-20T23:30:00.000000000", "2023-11-20T23:50:00.000000000", 1.0),
    # hanging sell (floating at window cut) - must NOT enter realized stats
    cyc(-1, "2023-11-30T05:00:00.000000000", None, -50.0, closed=False),
]

FOLD1_CYCLES = [
    # sell, London-open hour 09, inside fold1 slice [2023-12-01, 2024-03-01)
    cyc(-1, "2024-01-10T09:15:00.000000000", "2024-01-11T09:15:00.000000000", -7.0),
    # buy, Asia hour 03, long before the slice
    cyc(1, "2022-10-01T03:00:00.000000000", "2022-10-01T05:00:00.000000000", 2.0),
]


def write_catalog(root, name="T44_TEST_LEG"):
    """Two-fold WF catalog in the real layout (wf_state + fold cards)."""
    cat = os.path.join(root, "run_catalog", name)
    state = {"folds": {
        "fold0": {"is": ["2022-06-01", "2023-12-01"],
                  "oos": ["2023-12-01", "2024-03-01"], "phase": "done",
                  "is_top": [{"run_id": "aaaa1111", "is_recf": 2.0},
                             {"run_id": "ffff9999", "is_recf": 1.9}]},
        "fold1": {"is": ["2022-09-01", "2024-03-01"],
                  "oos": ["2024-03-01", "2024-06-01"], "phase": "done",
                  "is_top": [{"run_id": "bbbb2222", "is_recf": 1.5}]},
    }}
    os.makedirs(cat, exist_ok=True)
    with open(os.path.join(cat, "wf_state.json"), "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    for fold, run_id, cycles in [("fold0", "aaaa1111", FOLD0_CYCLES),
                                 ("fold1", "bbbb2222", FOLD1_CYCLES)]:
        d = os.path.join(cat, fold + "_IS")
        os.makedirs(d, exist_ok=True)
        card = {"run_id": run_id, "test_runs": [{"cycles": cycles}]}
        fname = "TESTLEG_NA_NA_NA_BS_%s.json" % run_id
        with open(os.path.join(d, fname), "w", encoding="utf-8") as fh:
            json.dump(card, fh)
        # decoy card of a non-champion (must be ignored)
        with open(os.path.join(d, "TESTLEG_NA_NA_NA_BS_ffff9999.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"run_id": "ffff9999",
                       "test_runs": [{"cycles": [cyc(1, "2023-10-05T02:00:00",
                                                     "2023-10-05T03:00:00",
                                                     999.0)]}]}, fh)
    return os.path.join("run_catalog", name)


# ---------------------------------------------------------- pure pieces


def test_iso_helpers():
    ts = "2023-10-05T02:10:33.123000000"
    assert t44.iso_hour(ts) == 2
    assert t44.iso_date(ts) == "2023-10-05"
    assert t44.iso_month(ts) == "2023-10"
    assert t44.iso_weekday("2026-08-09T00:00:00") == 6  # a Sunday
    assert t44.iso_weekday("2026-08-10T00:00:00") == 0  # a Monday


def test_month_arithmetic():
    assert t44.shift_months("2023-12-01", -3) == "2023-09-01"
    assert t44.shift_months("2024-01-01", -1) == "2023-12-01"
    assert t44.shift_months("2023-11-01", 2) == "2024-01-01"
    assert t44.month_span("2022-06-01", "2023-12-01") == 18
    assert t44.month_span("2023-12-01", "2024-03-01") == 3


def test_disjoint_slices_cover_last_step_without_overlap():
    folds = [{"is": ["2022-06-01", "2023-12-01"]},
             {"is": ["2022-09-01", "2024-03-01"]},
             {"is": ["2022-12-01", "2024-06-01"]}]
    slices = t44.disjoint_slices(folds)
    assert slices == [("2023-09-01", "2023-12-01"),
                      ("2023-12-01", "2024-03-01"),
                      ("2024-03-01", "2024-06-01")]
    # pairwise disjoint, ordered, contiguous
    for (lo1, hi1), (lo2, hi2) in zip(slices, slices[1:]):
        assert hi1 == lo2 and lo1 < hi1 <= lo2 < hi2


def test_disjoint_slices_single_fold_falls_back():
    slices = t44.disjoint_slices([{"is": ["2022-06-01", "2023-12-01"]}])
    assert slices == [("2023-09-01", "2023-12-01")]


def test_pearson_known_values():
    assert t44.pearson([1, 2, 3, 4], [2, 4, 6, 8]) == pytest.approx(1.0)
    assert t44.pearson([1, 2, 3, 4], [8, 6, 4, 2]) == pytest.approx(-1.0)
    assert t44.pearson([1, 2], [3, 4]) is None            # too short
    assert t44.pearson([1, 1, 1], [1, 2, 3]) is None      # zero variance
    r = t44.pearson([1, 2, 3, 4, 5], [2, 1, 4, 3, 5])
    assert -1.0 <= r <= 1.0


def test_median():
    assert t44.median([]) is None
    assert t44.median([3.0]) == 3.0
    assert t44.median([1.0, 9.0]) == 5.0
    assert t44.median([1.0, 100.0, 2.0]) == 2.0


def test_hour_and_side_accumulators():
    acc = t44.new_hour_acc()
    sides = t44.new_side_acc()
    for c in FOLD0_CYCLES:
        if c["closed"]:
            t44.add_hour(acc, c)
            t44.add_side(sides, c)
    rows = t44.hour_rows(acc)
    assert rows[2]["n"] == 1 and rows[2]["total"] == 10.0
    assert rows[10]["n"] == 1 and rows[10]["total"] == -4.0
    assert rows[23]["n"] == 1 and rows[23]["total"] == 1.0
    assert rows[5]["n"] == 0 and rows[5]["mean"] is None  # hanging excluded
    sr = t44.side_rows(sides)
    assert sr["buy"] == {"n": 2, "total": 11.0, "mean": 5.5, "win_rate": 1.0}
    assert sr["sell"]["n"] == 1 and sr["sell"]["win_rate"] == 0.0


def test_session_totals_and_losing_share():
    closed = [c for c in FOLD0_CYCLES if c["closed"]]
    st = t44.session_totals(closed)
    assert st == {"asia_n": 1, "asia_total": 10.0,
                  "london_n": 1, "london_total": -4.0}
    acc = t44.new_hour_acc()
    for c in closed:
        t44.add_hour(acc, c)
    # exactly one of the three populated hours (hour 10) is losing
    assert t44.losing_hours_share(acc) == pytest.approx(1.0 / 24.0)


# ------------------------------------------------------------ catalog IO


def test_champion_card_path_requires_exactly_one(tmp_path):
    cat = write_catalog(str(tmp_path))
    full = os.path.join(str(tmp_path), cat)
    p = t44.champion_card_path(full, "fold0", "aaaa1111")
    assert p.endswith("TESTLEG_NA_NA_NA_BS_aaaa1111.json")
    with pytest.raises(FileNotFoundError):
        t44.champion_card_path(full, "fold0", "00000000")


def test_process_leg_end_to_end(tmp_path):
    cat = write_catalog(str(tmp_path))
    res = t44.process_leg(str(tmp_path), "TESTLEG", cat, "solo")
    assert res["n_folds"] == 2
    f0, f1 = res["folds"]
    # champion selection = FIRST is_top entry, decoy ignored
    assert f0["run_id"] == "aaaa1111" and f1["run_id"] == "bbbb2222"
    assert f0["n_closed_full"] == 3 and f0["n_hanging"] == 1
    assert f0["n_closed_slice"] == 2          # cycles opened 2023-09..12
    assert f1["n_closed_slice"] == 1          # the 2024-01 sell
    # per-fold Asia-vs-London deltas: fold0 10-(-4)=14, fold1 2-(-7)=9
    assert f0["asia_minus_london"] == pytest.approx(14.0)
    assert f1["asia_minus_london"] == pytest.approx(9.0)
    assert res["asia_vs_london"]["folds_beyond_noise"] == 0
    # slice-scope sides: buy = +10 +1, sell = -7
    assert res["sides_slice"]["buy"] == {"n": 2, "total": 11.0,
                                         "mean": 5.5, "win_rate": 1.0}
    assert res["sides_slice"]["sell"]["total"] == -7.0
    # hanging sell tracked separately with its floating P&L
    assert res["unclosed"]["sell"] == {"n": 1, "floating_sum": -50.0}
    assert res["unclosed"]["buy"]["n"] == 0
    # 3 distinct months over the slices < MIN_MONTHS_FOR_R -> no r
    assert res["monthly_corr"]["pooled_slice_r"] is None
    # weekday census counts only closed cycles
    assert sum(res["weekday_open_counts"]) == 5
    # close-reason census over closed cycles; 2 of 5 closed in the red
    assert res["close_reasons_full"] == {"tp": 5}
    assert res["n_closed_negative_full"] == 2


def test_main_writes_outputs(tmp_path, monkeypatch):
    cat = write_catalog(str(tmp_path))
    monkeypatch.setattr(t44, "LEGS", [("TESTLEG", cat, "solo")])
    rc = t44.main(["--root", str(tmp_path), "--out",
                   os.path.join("run_catalog", "T44_OUT")])
    assert rc == 0
    out = os.path.join(str(tmp_path), "run_catalog", "T44_OUT")
    with open(os.path.join(out, "summary.json"), encoding="utf-8") as fh:
        summary = json.load(fh)
    assert summary["task"] == "T44"
    assert len(summary["legs"]) == 1
    # pooled hanging census made it into the serialized summary
    assert summary["pooled"]["unclosed"]["sell"]["n"] == 1
    assert summary["pooled"]["close_reasons_full"] == {"tp": 5}
    # private accumulators must not leak into the serialized summary
    assert not any(k.startswith("_") for k in summary["legs"][0])
    report = open(os.path.join(out, "report.md"), encoding="utf-8").read()
    assert "Т44" in report and "TESTLEG" in report
    # ASCII-math rule: no unicode minus / multiplication sign near digits
    for bad in ("−", "×", "≈", "≤", "≥"):
        assert bad not in report
