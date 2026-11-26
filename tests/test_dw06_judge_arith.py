# -*- coding: utf-8 -*-
"""dw-06 (02.10.2026): verdict-arithmetic defects the fx-* waves did not cover.

Every test is hermetic (temp dirs, monkeypatched module paths, synthetic rows: no network, no ticks,
no MT5) and was written to be RED on the code as it stood before the fix. Seeds:
docs/cloud/reports_wave2/cloud_rv-drivers-3.md (R18 -> H1, R3 -> H2, R11 -> H4),
docs/cloud/reports_wave2/cloud_rv-drivers-2.md (E1, B1 - no stored repro, written from the report row),
docs/cloud/reports_wave2/cloud_rv-drivers-4.md (F02).

    python -X utf8 -m pytest tests/test_dw06_judge_arith.py -q -p no:cacheprovider
"""
import contextlib
import gzip
import io
import json
import os
import sys

import pytest

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _capture(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ret = fn(*a, **kw)
    return ret, buf.getvalue()


# ------------------------------------------------- H1: t162 judge over an arm's own legs

def _t162_rows():
    def row(fold, arm, nl, wf, err=None):
        return {"fold": fold, "arm": arm, "error": err, "net_profit_liquidation": nl,
                "worst_floating": wf, "trades": 100, "hang": 0.0, "net_profit": nl, "wf_net_liq": None}
    # the crash leg (fold9) of cbm1 died on a timeout, so cbm1 holds fold0 only
    return [row("fold0", "base", 500.0, -1000.0), row("fold9", "base", -200000.0, -900000.0),
            row("fold0", "cbm1", 400.0, -900.0), row("fold9", "cbm1", None, None, err="TimeoutError")]


def test_t162_arm_without_crash_leg_is_not_better_H1(tmp_path, monkeypatch):
    """rv-drivers-3 R18: cbm1 lost fold9; the old judge printed 'worst leg BETTER (+400 vs -200,000)'."""
    import t162_gold_cbm_ladder as G
    state = tmp_path / "runs.json"
    state.write_text(json.dumps(_t162_rows()))
    monkeypatch.setattr(G, "STATE", str(state))
    rc, out = _capture(G.judge)
    assert "ЛУЧШЕ базовой (+400 против -200,000)" not in out, out
    # the mismatch is named and the judge refuses with a non-zero code
    assert "fold9" in out and "ОТКАЗ" in out, out
    assert rc != 0, rc
    # every statistic is over the common legs: base shows n=1, worst 500, not -200,000 over 2 legs
    base_line = [ln for ln in out.splitlines() if ln.startswith("base ")][0]
    assert "-200,000" not in base_line and base_line.split()[1] == "1", base_line


def test_t162_arm_stats_restricted_to_folds_H1():
    import t162_gold_cbm_ladder as G
    rows = _t162_rows()
    s = G.arm_stats(rows, "base", folds={"fold0"})
    assert s["n"] == 1 and s["worst"] == 500.0 and s["floor"] == 1000.0, s


def test_t162_equal_leg_sets_still_judge_H1(tmp_path, monkeypatch):
    """Control: when every arm holds the same legs nothing is refused and the verdict line appears."""
    import t162_gold_cbm_ladder as G
    rows = _t162_rows()
    rows[3] = dict(rows[3], error=None, net_profit_liquidation=-150000.0, worst_floating=-700000.0,
                   net_profit=-150000.0)
    state = tmp_path / "runs.json"
    state.write_text(json.dumps(rows))
    monkeypatch.setattr(G, "STATE", str(state))
    rc, out = _capture(G.judge)
    assert rc == 0, out
    assert "ЛУЧШЕ базовой (-150,000 против -200,000)" in out, out


# ------------------------------------------------- H2: t169 floor_table over an arm's own windows

def _t169_setup(tmp_path, monkeypatch, arm_windows):
    import t169_mts_ladder as T
    import t163_blind_axes as t163
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    d = tmp_path / t163.out_dir("7c0a3368")
    d.mkdir(parents=True, exist_ok=True)
    W = [["2024-01-01", "2024-04-01"], ["2024-04-01", "2024-07-01"], ["2024-07-01", "2024-10-01"]]

    def row(arm, w, floor, liq):
        return {"arm": arm, "window": w, "error": None, "worst_floating": floor,
                "net_profit_liquidation": liq, "trades": 70, "hang": 0.0}
    base = {0: (-400, 50), 1: (-9000, -800), 2: (-300, 40)}
    rows = [row("base_il", W[i], *base[i]) for i in range(3)]
    rows += [row("mts86400", W[i], *base[i]) for i in arm_windows]
    (d / "runs.json").write_text(json.dumps(rows))
    return T


def test_t169_floor_table_arm_missing_crash_window_H2(tmp_path, monkeypatch):
    """rv-drivers-3 R3: identical money in the shared windows; the old table showed 400 vs 9000, BETTER 1/1."""
    T = _t169_setup(tmp_path, monkeypatch, arm_windows=(0, 2))
    _, out = _capture(T.floor_table, ["base_il", "mts86400"])
    arm = [ln for ln in out.splitlines() if ln.startswith("mts86400")][0]
    assert "-95.6%" not in arm and " 400 " not in arm, arm
    assert "1/1" not in arm, arm
    # the refused config is counted and named
    assert "отказ" in out.lower() and "7c0a3368" in out, out


def test_t169_floor_table_complete_pairs_unchanged_H2(tmp_path, monkeypatch):
    """Control: an arm with all windows is judged as before (same money -> same floor, 0/1 better)."""
    T = _t169_setup(tmp_path, monkeypatch, arm_windows=(0, 1, 2))
    _, out = _capture(T.floor_table, ["base_il", "mts86400"])
    arm = [ln for ln in out.splitlines() if ln.startswith("mts86400")][0]
    assert "9000" in arm and "+0.0%" in arm and "0/1" in arm, arm


# ------------------------------------------------- H4: t200 bankroll rows by nearest bucket

def _t200_rows(G, tag):
    fl = G.FLOORS["EURGBP"]

    def leg(D, w, liq, so, mode):
        r = {"key": "%s_%s_%s" % (mode, D, w), "family": "cons", "symbol": "EURGBP", "L": 1.0, "G": 0.0,
             "D": float(D), "window": [w, w + "x"], "net_profit_liquidation": liq, "stopped_out": so,
             "trades": 50}
        if tag:
            r["mode"] = mode
        return r
    rows = [leg(round(fl * 3.0), "w%d" % i, 300.0, False, "bankroll") for i in range(4)]
    rows += [leg(10000, "j%d" % i, -9000.0, True, "joker") for i in range(4)]
    return rows


@pytest.mark.parametrize("tag", [False, True])
def test_t200_bankroll_ignores_joker_base_legs_H4(tmp_path, monkeypatch, tag):
    """rv-drivers-3 R11: the joker base legs (D=10000) landed in bucket 3.00: n=8, q=0.50, objective -0.451."""
    import t200_leg_grid as G
    grid = tmp_path / "grid.json"
    grid.write_text(json.dumps(_t200_rows(G, tag)))
    monkeypatch.setattr(G, "GRID", str(grid))
    _, out = _capture(G.report_bankroll)
    b3 = [ln for ln in out.splitlines() if ln.startswith("  3.00")]
    assert b3, out
    cols = b3[0].split()
    assert cols[1] == "4" and cols[2] == "0.00", b3[0]
    assert "-0.451" not in out, out


def test_t200_run_tags_rows_with_mode_H4():
    """The row writer in run() must carry the mode so the two reports never share rows by accident."""
    import inspect
    import t200_leg_grid as G
    src = inspect.getsource(G.run)
    assert '"mode": mode' in src, "run() does not tag its rows with the mode"


def test_t200_card_config_reads_gz_card_H4(tmp_path, monkeypatch):
    """Since T-231 cards may be .json.gz; the '*.json' glob at line 78 did not see them."""
    import t200_leg_grid as G
    cat = tmp_path / "run_catalog" / "V9_EURGBP_CONS"
    cat.mkdir(parents=True)
    with gzip.open(str(cat / "EURGBP_x_ab12cd34.json.gz"), "wt", encoding="utf-8") as fh:
        json.dump({"config": {"lots_base_buy": 0.01}}, fh)
    monkeypatch.setattr(G, "ROOT", str(tmp_path))
    assert G._card_config("V9_EURGBP_CONS", "ab12cd34ffff") == {"lots_base_buy": 0.01}


# ------------------------------------------------- E1: t157 joint floor vs solo floors, hour sets

def _t157_legs():
    # A's worst hour is hour 0, which leg B does not have (19/20 = 95% overlap, above MIN_OVERLAP)
    H = [3600 * i for i in range(20)]
    A = {"hour_epoch": H, "floating": [-1000.0, -10.0] + [0.0] * 18, "margin": [500.0, 100.0] + [0.0] * 18}
    B = {"hour_epoch": H[1:], "floating": [-50.0] + [0.0] * 18, "margin": [40.0] + [0.0] * 18}
    w = ("w0", "w1")
    legs = {("A", w): {"symbol": "A", "window": list(w), "net_profit_liquidation": 100.0, "trades": 5,
                       "worst_floating": -1000.0, "margin_peak": 500.0},
            ("B", w): {"symbol": "B", "window": list(w), "net_profit_liquidation": 100.0, "trades": 5,
                       "worst_floating": -50.0, "margin_peak": 40.0}}
    return legs, {("A", w): A, ("B", w): B}


def test_t157_solo_floors_on_the_joint_hour_set_E1():
    """rv-drivers-2 E1: A's worst hour (hour 0) is missing from B, so the joint floor drops it
    (joint worst 0.0) while A's solo floor keeps it (-1000): ratio 0 - subadditivity manufactured."""
    import t157_joint_floor as T
    legs, curves = _t157_legs()
    v = T.basket_verdict(("A", "B"), legs, curves)
    assert v is not None
    # joint over hours 1..19: worst -60, margin peak 140 -> (60 + 0.5 * 140) * 1.25 = 162.5
    assert v["joint_floor"] == pytest.approx(162.5), v["joint_floor"]
    # solo on the SAME hours: A (10 + 50) * 1.25 = 75, B (50 + 20) * 1.25 = 87.5 -> 162.5, ratio 1.0.
    # Old code: A over its full curve (1000 + 250) * 1.25 = 1562.5 -> sum 1650, ratio 0.098.
    assert v["sum_floor"] == pytest.approx(162.5), v["sum_floor"]
    assert v["ratio"] == pytest.approx(1.0), v["ratio"]


def test_t157_selftest_still_passes_E1():
    import t157_joint_floor as T
    rc, out = _capture(T.self_test)
    assert rc == 0, out


# ------------------------------------------------- B1: t034 realized profit counted as cushion

def _t034_card(cycles):
    return {"test_runs": [{"deposit": 1000.0, "cycles": cycles, "ledger_sweep": False,
                           "hourly_curves": {"long": {"hour_epoch": [0, 3600],
                                                      "margin_close": [0.0, 100.0],
                                                      "floating_min": [0.0, -400.0]}}}]}


def test_t034_realized_profit_is_not_cushion_B1():
    """rv-drivers-2 B1 (hand arithmetic from the report row): D=1000, m=100, L=50, floating -400.
    No realized: k* = 1000/450 = 2.22. A +200 TP before the danger hour gave k* = 4.00; under the
    piggy bank that 200 has left the account, so k* stays 2.22."""
    import t034_margin_to_cliff as T
    tp = [{"closed": True, "close_time": "1970-01-01T00:00:10", "profit": 200.0}]
    r = T.k_critical(_t034_card(tp), level_pct=50.0)
    assert r["k"] == pytest.approx(1000.0 / 450.0), r


def test_t034_realized_loss_stays_until_covered_B1():
    """The piggy bank keeps a LOSS on the account until later TPs cover it (ledger.run_withdrawal):
    -100 then +30 before the danger hour leaves -70: need = 50 - (-400 - 70) = 520 -> k* = 1000/520."""
    import t034_margin_to_cliff as T
    cyc = [{"closed": True, "close_time": "1970-01-01T00:00:10", "profit": -100.0},
           {"closed": True, "close_time": "1970-01-01T00:00:20", "profit": 30.0}]
    r = T.k_critical(_t034_card(cyc), level_pct=50.0)
    assert r["k"] == pytest.approx(1000.0 / 520.0), r
    # a later TP that more than covers the loss refills only up to the deposit, never above it
    cyc.append({"closed": True, "close_time": "1970-01-01T00:00:30", "profit": 500.0})
    r = T.k_critical(_t034_card(cyc), level_pct=50.0)
    assert r["k"] == pytest.approx(1000.0 / 450.0), r


def test_t034_selftest_still_passes_B1():
    import t034_margin_to_cliff as T
    rc, out = _capture(T.self_test)
    assert rc == 0, out


# ------------------------------------------------- F02: one chain-sum function for t221 and t253

def _f02_state():
    # fold0: nothing closed, a basket floats -100 at the end; fold1: it closes at -100, +20 new.
    # The true 2-fold account P&L is -80.
    return {"folds": {
        "fold0": {"oos": ["2024-01-01", "2024-04-01"], "is_top": [{"run_id": "aaaaaaaa"}],
                  "oos_rows": [{"run_id": "aaaaaaaa", "oos_net": 0.0, "oos_net_liq": -100.0}]},
        "fold1": {"oos": ["2024-04-01", "2024-07-01"], "is_top": [{"run_id": "aaaaaaaa"}],
                  "oos_rows": [{"run_id": "aaaaaaaa", "oos_net": -80.0, "oos_net_liq": -80.0}]}}}


def test_t253_column_a_uses_the_t221_chain_sum_F02(tmp_path):
    """rv-drivers-4 F02: t221 -> -80 (true), t253 column A -> -180 (the cut hang priced twice)."""
    import t221_carry_judge as t221
    import t253_chain_reselect as t253
    st = _f02_state()
    d = tmp_path / "run_catalog" / "C"
    d.mkdir(parents=True)
    (d / "wf_state.json").write_text(json.dumps(st))
    want = t221.judge(st, st)["chain_sum_carry"]
    assert want == -80.0
    rows = t253.merge(t253.reselect_rows("C", str(tmp_path)), [], [])
    assert t253.tally(rows)["sum_a"] == want, t253.tally(rows)


def test_t221_exposes_the_shared_chain_function_F02():
    import t221_carry_judge as t221
    import t253_chain_reselect as t253
    assert hasattr(t221, "chain_sum"), "no shared chain-sum function in t221"
    assert t253.chain_value is t221.chain_value
    folds = [{"oos_net": 0.0, "oos_net_liq": -100.0}, {"oos_net": -80.0, "oos_net_liq": -80.0}]
    assert t221.chain_sum(folds) == -80.0


def test_t221_t253_selftests_still_pass_F02():
    import t221_carry_judge as t221
    import t253_chain_reselect as t253
    for fn in (t221.self_test, t253.self_test):
        rc, out = _capture(fn)
        assert rc == 0, out
