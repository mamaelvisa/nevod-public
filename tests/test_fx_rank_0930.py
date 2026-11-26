# -*- coding: utf-8 -*-
"""T-505 part 2 (30.09.2026): ranks with ties, ratio signs, gz cards, small fixes.

Every test is hermetic (temp dirs, stubs, synthetic data: no network, no ticks, no MT5) and was
written to be RED on the code as it stood before the fix.  The reproductions are the seeds from
docs/cloud/reports_wave2/cloud_<run>.md (ids in the test names).

    python -X utf8 -m pytest tests/test_fx_rank_0930.py -q -p no:cacheprovider
"""
import contextlib
import gzip
import io
import json
import lzma
import os
import random
import struct
import sys
import datetime as dt

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _capture(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ret = fn(*a, **kw)
    return ret, buf.getvalue()


# ---------------------------------------------------------------- item 1: ranks with ties

def test_t361_constant_gain_column_has_no_rho_F06():
    """rv-shared-2 F06: no basket past 24 h on any side -> the gain column is constant -> rho undefined."""
    import t361_toxic_exposure as X
    rows = []
    for sym, rate_hi in (("AAA", 0.2), ("BBB", 0.5), ("CCC", 0.9), ("DDD", 1.3), ("EEE", 2.0)):
        a = {"n": 10, "span": 100.0, "busy": 50.0, "occ": 0.5, "overlap": 0.0, "rate": 0.1,
             "rate_hi": rate_hi, "total_p": 5.0, "bands": [(24.0, 0, 0, 0, 0.0, 0.0, 0.0)]}
        rows.append((sym, "buy", a))
    line = [ln for ln in X.render(rows).splitlines() if "rho =" in ln][0]
    assert "+1.000" not in line, line
    assert "не определ" in line, line


def test_t361_rho_uses_average_ranks_for_tied_gains_F06():
    """Tied gains must share a mean rank; ordinal ranks inherit the ratio's order and read +1.000."""
    import t361_toxic_exposure as X
    import rank_signal
    gains = [0.0, 0.0, 0.0, 5.0, 9.0]
    ratios = []
    rows = []
    for k, (rate_hi, g) in enumerate(zip((0.2, 0.5, 0.9, 1.3, 2.0), gains)):
        a = {"n": 10, "span": 100.0, "busy": 50.0, "occ": 0.5, "overlap": 0.0, "rate": 0.1,
             "rate_hi": rate_hi, "total_p": 5.0, "bands": [(24.0, 1, 10, 0, 1.0, g, g)]}
        ratios.append(rate_hi / 0.1)
        rows.append(("S%d" % k, "buy", a))
    want = rank_signal.spearman(ratios, gains)
    assert 0.85 < want < 0.95, want
    line = [ln for ln in X.render(rows).splitlines() if "rho =" in ln][0]
    assert ("rho = %+.3f" % want) in line, (want, line)


def _install_fake_run_one_trial(monkeypatch, res):
    """python_bridge.loadtest.supervisor_worker / pit_profile are not importable hermetically."""
    import types
    sw = types.ModuleType("python_bridge.loadtest.supervisor_worker")
    sw.run_one_trial = lambda *a, **k: res
    pp = types.ModuleType("python_bridge.pit_profile")
    seen = {}

    def profile_cycles(cycles, deposit):
        seen["cycles"] = cycles
        for _c in cycles:          # the real one iterates the list; an int raises TypeError
            pass
        return types.SimpleNamespace(pit_score=0.5)
    pp.profile_cycles = profile_cycles
    lt = types.ModuleType("python_bridge.loadtest")
    lt.supervisor_worker = sw
    monkeypatch.setitem(sys.modules, "python_bridge.loadtest", lt)
    monkeypatch.setitem(sys.modules, "python_bridge.loadtest.supervisor_worker", sw)
    monkeypatch.setitem(sys.modules, "python_bridge.pit_profile", pp)
    return seen


def test_spread_regime_trial_is_not_an_error_row_A2(monkeypatch):
    """rv-drivers-2 A2: metrics['cycles'] is an INT; the cycle list lives in res['cycles']."""
    import spread_regime_check as S
    res = {"metrics": {"cycles": 3, "deposit": 10000.0, "equity_recovery_factor": 1.5,
                       "net_profit": 10.0, "net_profit_liquidation": 9.0, "trades": 3},
           "cycles": [{"profit": 1.0}, {"profit": 2.0}, {"profit": 3.0}]}
    seen = _install_fake_run_one_trial(monkeypatch, res)
    row = S._one(("r1", "real", {}, "EURUSD", "2024-01-01", "2024-02-01", 0.4, 3.0))
    assert row["error"] is None, row
    assert seen["cycles"] == res["cycles"]
    assert row["pit_score"] == 0.5


def test_spread_regime_spearman_ties_are_position_free_A3():
    """rv-drivers-2 A3: four exactly tied finalists must not read as rho 1.0 or 0.0 by list order."""
    import spread_regime_check as S
    a = [5, 5, 5, 5, 9]
    up = S.spearman(a, [1, 2, 3, 4, 9])
    down = S.spearman(a, [4, 3, 2, 1, 9])
    assert up == pytest.approx(down, abs=1e-9), (up, down)
    import rank_signal
    assert up == pytest.approx(rank_signal.spearman(a, [1, 2, 3, 4, 9]), abs=1e-9)
    assert S.spearman([3, 3, 3, 3], [1, 2, 3, 4]) is None          # constant column stays undefined


def test_t025_sweep_cuts_only_at_group_boundaries_A6():
    """rv-drivers-2 A6: a cut inside a tie group in row order is 'the k earliest rows of the lowest group'."""
    import t025_filter_economics as T
    x = np.array([0.0, 0.0, 0.0, 1.0])
    profit = np.array([-5.0, 10.0, 10.0, 0.0])
    val, frac, side = T.sweep(x, profit)
    # lawful cuts: block x==1 (value 0), block x<=0 (value -15) or everything (-15); a cut after the
    # first row of the x==0 group would read +5 and is not a filter at all
    assert val == pytest.approx(0.0), (val, frac, side)
    assert frac == pytest.approx(0.25) and side == "выше порога"


def test_t025_sweep_is_invariant_to_row_order_A6():
    """The independent-3-level repro: the value may not depend on the order of rows inside a tie group."""
    import t025_filter_economics as T
    rng = np.random.default_rng(5)
    n = 3000
    x = rng.integers(0, 3, n).astype(float)
    profit = rng.normal(2.0, 20.0, n)
    profit[100:500] = -40.0                                       # one early crash of 400 rows
    v1 = T.sweep(x, profit)[0]
    perm = rng.permutation(n)
    v2 = T.sweep(x[perm], profit[perm])[0]
    assert v1 == pytest.approx(v2, abs=1e-6), (v1, v2)
    v1c = T.sweep(x, profit, max_frac=0.05)
    v2c = T.sweep(x[perm], profit[perm], max_frac=0.05)
    assert v1c[0] == pytest.approx(v2c[0], abs=1e-6), (v1c, v2c)


def test_t025_day_concentration_is_row_order_free_A6():
    import t025_filter_economics as T
    rng = np.random.default_rng(9)
    n = 600
    x = rng.integers(0, 3, n).astype(float)
    profit = rng.normal(0.0, 10.0, n)
    day = np.arange(n) // 20
    val, frac, side = T.sweep(x, profit)
    a = T.day_concentration(x, profit, day, val, frac, side)
    perm = rng.permutation(n)
    val2, frac2, side2 = T.sweep(x[perm], profit[perm])
    b = T.day_concentration(x[perm], profit[perm], day[perm], val2, frac2, side2)
    assert a[0] == b[0] and a[1] == pytest.approx(b[1]), (a, b)


def _write_fsd_catalog(tmp, knob_of):
    rnd = random.Random(1)
    for sym in ("AAA", "BBB", "CCC", "DDD"):
        d = os.path.join(tmp, "run_catalog", "V9_%s_CONS" % sym)
        os.makedirs(d)
        for i in range(60):
            cfg = {"knob": knob_of(rnd)}
            cyc = [{"levels": 8, "profit": rnd.gauss(-1000, 300), "close_reason": "sl"} for _ in range(3)]
            with open(os.path.join(d, "c%d.json" % i), "w") as fh:
                json.dump({"config": cfg, "test_runs": [{"cycles": cyc}]}, fh)


def _run_fsd(tmp):
    import failure_size_drivers as F
    old = F.ROOT
    F.ROOT = tmp
    argv = sys.argv
    sys.argv = ["x", "--symbols", "AAA,BBB,CCC,DDD", "--out", os.path.join(tmp, "o.txt")]
    try:
        _rc, out = _capture(F.main)
    finally:
        F.ROOT, sys.argv = old, argv
    return [ln for ln in out.splitlines() if ln.startswith("knob")][0]


def test_failure_size_binary_knob_without_relation_is_not_a_finding_F03(tmp_path):
    """rv-drivers-1 r2 / F03: a binary knob independent of failure size gave mean diff +342, 4 of 4 symbols."""
    _write_fsd_catalog(str(tmp_path), lambda rnd: rnd.choice([0, 1]))
    line = _run_fsd(str(tmp_path))
    mean_diff = float(line.split()[1])
    assert abs(mean_diff) < 150, line                 # the tie-break artefact was +342
    assert "СОГЛАСЕН" not in line or abs(mean_diff) < 150, line


def test_failure_size_tercile_groups_ignore_profit_order_F03():
    import failure_size_drivers as F
    # the same knob values with the profits in two different orders inside each tie group
    pts_a = [(0, -900.0), (0, -100.0), (0, -500.0), (1, -300.0), (1, -800.0), (1, -200.0)] * 2
    pts_b = [(x, y) for x, y in sorted(pts_a, key=lambda p: (p[0], -p[1]))]
    ga, gb = F.tercile_groups(pts_a), F.tercile_groups(pts_b)
    assert ga is not None and gb is not None
    assert sorted(ga[0]) == sorted(gb[0]) and sorted(ga[1]) == sorted(gb[1])
    # the whole tie group goes to one side
    assert len(ga[0]) == 6 and len(ga[1]) == 6


# ---------------------------------------------------------------- item 2: ratio without a sign check

def _t390_leg(monkeypatch, ctrl, flat):
    import t390_tier_flat as T
    base = {"take_proffit_base_pips_buy": 3, "take_proffit_level1_base_buy": 2,
            "take_proffit_level1_corr_base_buy": -1, "max_open_orders_base_buy": 15,
            "max_open_orders_base_sell": 15}
    money = {"control": ctrl, "flat100": flat}
    monkeypatch.setattr(T.T362, "base_config", lambda sym, prof: base)
    monkeypatch.setattr(T, "_collect", lambda sym, prof: (
        {k: ({"arm": k}, []) for k in ("control", "flat100")}, {"control": base, "flat100": base}))
    monkeypatch.setattr(T, "_money", lambda m, cyc: money[m["arm"]])
    return T.leg_result("XXX")


def test_t390_negative_control_does_not_make_a_worse_arm_win_H6(monkeypatch):
    """rv-shared-4 H6: control dp -0.50, flat100 dp -2.00 (4x worse) -> ratio 4.0 -> won=True."""
    r = _t390_leg(monkeypatch, (-500.0, 1000.0), (-2000.0, 1000.0))
    assert r["won"] is False, r
    assert r["hit"] is True, r                        # 'проигрыш' predicted and the arm did lose


def test_t390_negative_control_better_arm_counts_as_won_H6(monkeypatch):
    r = _t390_leg(monkeypatch, (-500.0, 1000.0), (-250.0, 1000.0))
    assert r["won"] is True, r


def test_t390_positive_control_unchanged_H6(monkeypatch):
    assert _t390_leg(monkeypatch, (500.0, 1000.0), (750.0, 1000.0))["won"] is True
    assert _t390_leg(monkeypatch, (500.0, 1000.0), (250.0, 1000.0))["won"] is False


def test_t388_holdout_count_needs_a_positive_control_H7(monkeypatch, tmp_path):
    """rv-shared-4 H7: with control dp -0.50 a 4x worse arm counted 1/1 won and a better arm 0/1."""
    import t388_reach_band as T

    def arm(c, inc, fl):
        return {"c": c, "inc": inc, "floor": fl, "p_inc": 0.0, "p_fl": 0.0, "idx": None, "word": "",
                "dp": inc / fl}
    legs = {"EURCAD": {"_ctrl": {"inc": -500.0, "floor": 1000.0, "dp": -0.5},
                       "c050": arm(0.5, -2000.0, 1000.0), "c200": arm(2.0, -250.0, 1000.0)}}
    monkeypatch.setattr(T, "_leg_band", lambda sym, prof: legs.get(sym))
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    os.makedirs(os.path.join(str(tmp_path), "docs", "reports"))
    _r, out = _capture(T.summary)
    line = [ln for ln in out.splitlines() if "ХОЛДАУТ" in ln and " дп" in ln][0]
    assert "1/1" not in line, line
    cells = [ln for ln in out.splitlines() if ln.strip().startswith("EURCAD") and "хол." in ln]
    assert all("4.000" not in c for c in cells), cells  # a ratio against a negative control is not printed


def test_t388_holdout_zero_control_does_not_divide_by_zero_H7(monkeypatch, tmp_path):
    import t388_reach_band as T
    legs = {"EURCAD": {"_ctrl": {"inc": 0.0, "floor": 1000.0, "dp": 0.0},
                       "c050": {"c": 0.5, "inc": 10.0, "floor": 1000.0, "p_inc": 0.0, "p_fl": 0.0,
                                "idx": None, "word": "", "dp": 0.01}}}
    monkeypatch.setattr(T, "_leg_band", lambda sym, prof: legs.get(sym))
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    os.makedirs(os.path.join(str(tmp_path), "docs", "reports"))
    _capture(T.summary)                              # ZeroDivisionError before


def test_t388_band_table_prints_no_ratio_against_a_negative_control_H7(monkeypatch, tmp_path):
    """rv-shared-4 H7, the :646 copy: the 'дп/контр' column divided by a control that earned nothing."""
    import types
    import t388_reach_band as T
    fake = types.ModuleType("verdict_table")
    fake.render = lambda *a, **k: "TABLE\n"
    monkeypatch.setitem(sys.modules, "verdict_table", fake)
    money = {"control": (-500.0, 1000.0), "c050": (-2000.0, 1000.0), "c200": (-250.0, 1000.0)}
    monkeypatch.setattr(T, "_collect", lambda s, p: (
        {k: ({"arm": k}, []) for k in money}, {k: {} for k in money}, []))
    monkeypatch.setattr(T, "_money", lambda m, c: (money[m["arm"]][0], money[m["arm"]][1], {}))
    monkeypatch.setattr(T, "_raw_cards", lambda s, p: [])
    monkeypatch.setattr(T, "_cap_of", lambda a: 15)
    monkeypatch.setattr(T.T379, "depth_and_hang", lambda *a, **k: {
        "orders": 1, "hang_share": 0.0, "cap": 15, "max": 3, "hang": 0})
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    os.makedirs(os.path.join(str(tmp_path), "docs", "reports"))
    _r, out = _capture(T.report, "XXX")
    rows = [ln for ln in out.splitlines() if ln.strip().startswith(("c050", "c200")) and "+nan" in ln]
    assert len(rows) == 2, out
    assert all("4.000" not in r and "n/a" in r for r in rows), rows


# ---------------------------------------------------------------- item 3

def test_t409_verdict_follows_the_null_and_the_R_cells_H2(monkeypatch, tmp_path):
    """rv-shared-5 H2: 'и нуль это выдерживает' and 'R нигде не подходит к единице' whatever the numbers."""
    import t409_reach_vs_target as R
    import t396_tape_predicts as TP
    found = None
    for seed in range(200):
        rng = random.Random(seed)
        syms = ["S%02d" % i for i in range(12)]
        reach = {s: rng.uniform(5, 50) for s in syms}         # reach SMALLER than target: R >= 1 everywhere
        cells = {}
        for s in syms:
            for d in R.DEPTHS:
                h = [0] * len(R.LIFE_EDGES)
                h[5] = 400
                h[13] = 100
                cells["%s|buy|%d" % (s, d)] = {"n": 500, "fatal": 1, "rate": rng.random(),   # pure noise
                                               "target": 60.0 + d, "hist": h}
        p = str(tmp_path / ("cells%d.json" % seed))
        with open(p, "w") as fh:
            json.dump({"book": "TEST", "cells": cells}, fh)
        monkeypatch.setattr(R, "CACHE", p)
        monkeypatch.setattr(R, "reach_pips", lambda s, days=30, _r=reach: _r[s])
        monkeypatch.setattr(TP, "features", lambda s: {"var_ratio": random.Random(s).random()})
        txt, out = R.run(perms=200)
        if out["win_R"] > out["win_VR"] and out["symbol_null"]["p_mean"] > 0.05:
            found = (txt, out)
            break
    assert found is not None, "no seed produced win_R > win_VR with a failed null"
    txt, out = found
    assert any(x["R"] >= 1 for x in out["rows"])
    flat = " ".join(txt.split())
    verdict = flat[flat.index("ВЕРДИКТ"):]
    assert "НУЛЬ НЕ ПРОЙДЕН" in flat
    assert "и нуль это выдерживает" not in verdict, verdict[:400]
    assert "R нигде не подходит к единице" not in verdict, verdict[:600]


def _mirror(h, l, c):
    return -np.asarray(l), -np.asarray(h), -np.asarray(c)


def test_reach_straddling_bar_takes_the_direction_of_its_close_H1():
    """rv-shared-5 H1: the bar after the anchor almost always contains the anchor; 'high >= anchor first'
    made every trip UP."""
    import reach_requirement as RR
    close = np.array([1.0, 0.9995])
    high = np.array([1.0, 1.0002])
    low = np.array([1.0, 0.9990])
    p = RR.excursions(high, low, close)
    assert p.size == 1 and p[0] == pytest.approx(0.0010, abs=1e-9), p   # the bar closed DOWN -> trip down


def test_reach_excursions_are_mirror_symmetric_H1():
    import reach_requirement as RR
    rng = np.random.RandomState(7)
    c = 1.0 + np.cumsum(rng.normal(0, 1e-4, 4000))
    o = np.r_[c[0], c[:-1]]
    hi = np.maximum(o, c) + np.abs(rng.normal(0, 3e-5, c.size))
    lo = np.minimum(o, c) - np.abs(rng.normal(0, 3e-5, c.size))
    p = RR.excursions(hi, lo, c)
    mh, ml, mc = _mirror(hi, lo, c)
    q = RR.excursions(mh, ml, mc)
    assert p.size == q.size
    assert np.allclose(np.sort(p), np.sort(q)), (p.mean(), q.mean())


def test_t253_tally_pairs_by_fold_F01():
    """rv-drivers-4 F01 (AUDCAD numbers): B-A and B-C were differences of sums over different fold sets."""
    import t253_chain_reselect as t
    A = [None, 18, 33, 205, 161, -137, -326, -629, 59, 242]
    B = [290, 202, 237, 399, 313, 652, 311, 285, 352, 582]
    C = [290, 200, 244, 402, 318, 653, 330, None, 339, 587]
    mk = lambda v: [{"fold": "fold%d" % i, "oos": ["2024-01-01", "2024-04-01"], "net_liq": x} for i, x in enumerate(v)]
    mki = lambda v: [{"fold": "fold%d" % i, "oos": ["2024-01-01", "2024-04-01"], "income": x} for i, x in enumerate(v)]
    tt = t.tally(t.merge(mk(A), mki(B), mki(C)))
    assert tt["d_ba"] == 3707 and tt["n_ab"] == 9, tt
    assert tt["d_bc"] == -25 and tt["n_bc"] == 9, tt
    assert tt["sum_b_ab"] - tt["sum_a_ab"] == tt["d_ba"]


def test_t253_summary_prints_the_paired_difference_F01(monkeypatch):
    import t253_chain_reselect as t
    A = [None, 18, 33, 205, 161, -137, -326, -629, 59, 242]
    B = [290, 202, 237, 399, 313, 652, 311, 285, 352, 582]
    rows_a = [{"fold": "fold%d" % i, "oos": ["2024-01-01", "2024-04-01"], "net_liq": x, "run_id": "r"}
              for i, x in enumerate(A)]
    rows_b = [{"fold": "fold%d" % i, "oos": ["2024-01-01", "2024-04-01"], "income": x} for i, x in enumerate(B)]
    monkeypatch.setattr(t, "reselect_rows", lambda camp: rows_a)
    monkeypatch.setattr(t, "frozen_rows", lambda sym, ra: rows_b)
    txt = t.summary(legs=(("AUDCAD", "T58_AUDCAD_CARRY"),))
    leg = [ln for ln in txt.splitlines() if ln.startswith("AUDCAD")][0]
    assert "3707" in leg and "3997" not in leg, leg


# ---------------------------------------------------------------- item 4: gz cards

def _gz_or_plain(path_no_suffix, doc, gz):
    data = json.dumps(doc).encode("utf-8")
    if gz:
        with gzip.open(path_no_suffix + ".gz", "wb") as fh:
            fh.write(data)
    else:
        with open(path_no_suffix, "wb") as fh:
            fh.write(data)


@pytest.mark.parametrize("gz", [False, True])
def test_t033_reads_gz_champion_cards_H8(monkeypatch, tmp_path, gz):
    """rv-shared-4 H8: fold_champions finds a .json.gz via cardfile, run() opened it with plain open()."""
    import t033_coord_choice as T
    monkeypatch.setattr(T, "side_axes", lambda cfg, sym, side: (500.0, 10.0, 15))
    monkeypatch.setattr(T, "symbol_scales", lambda sym: None)
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    for i in range(3):
        d = os.path.join(str(tmp_path), "run_catalog", "WF%d" % i)
        os.makedirs(d)
        with open(os.path.join(d, "wf_state.json"), "w") as fh:
            json.dump({"aggregate": {"folds_done": 8, "wf_efficiency_median": 0.5},
                       "folds": {"fold1": {"is_top": [{"run_id": "ab12cd34"}], "catalog": d,
                                           "oos_rows": [{"run_id": "ab12cd34", "oos_net_liq": 100.0}]}}}, fh)
        doc = {"config": {}, "test_runs": [{"cycles": [{"direction": 1}]}]}
        _gz_or_plain(os.path.join(d, ["EURUSD", "GBPUSD", "AUDCAD"][i] + "_x_ab12cd34.json"), doc, gz)
    _rc, out = _capture(T.run, 0.21)
    line = [ln for ln in out.splitlines() if "WF0" in ln][0]
    assert "стороны=['buy']" in line, line


def test_t206_reads_gz_catalog_H9(monkeypatch, tmp_path):
    """rv-shared-4 H9: the glob was '*.json' only; a gzipped V9_<SYM>_CONS catalog read as 'нет каталога'."""
    import t206_vol_prior as T
    days = np.arange(np.datetime64("2022-06-01"), np.datetime64("2023-03-01"))
    monkeypatch.setattr(T, "daily_range_pct", lambda sym, d_to: (days, np.ones(len(days))))
    monkeypatch.setattr(T, "prior_percentile", lambda dl, rng, lb: np.linspace(1.0, 99.0, len(dl)))
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    cat = os.path.join(str(tmp_path), "run_catalog", "V9_CADJPY_CONS")
    os.makedirs(cat)
    doc = {"test_runs": [{"cycles": [{"levels": 9, "open_time": "2023-01-02 10:00", "close_reason": "tp"}]}]}
    _gz_or_plain(os.path.join(cat, "CADJPY_x_ab12cd34.json"), doc, True)
    argv = sys.argv
    sys.argv = ["t206", "--symbols", "CADJPY", "--out", str(tmp_path / "o.txt")]
    try:
        _rc, out = _capture(T.main)
    finally:
        sys.argv = argv
    row = [ln for ln in out.splitlines() if ln.startswith("CADJPY")][0]
    assert "нет каталога" not in row and "нет глубоких" not in row, row
    assert row.split()[1] == "1", row                  # one basket read out of the gz card


def _sidelot_cards(root, sym, deposit, gz, arms):
    cat = os.path.join(root, "run_catalog", "T4_SIDELOT_%s_x2_d%d" % (sym, deposit))
    os.makedirs(cat)
    for arm, (inc, dd) in arms.items():
        card = {"payload": {"metrics": {"net_profit_liquidation": inc, "equity_max_drawdown": -dd}},
                "config": {}}
        _gz_or_plain(os.path.join(cat, arm + ".json"), card, gz)
    return cat


def test_side_lot_sweep_paired_sees_gz_control_A4(monkeypatch, tmp_path):
    """rv-drivers-2 A4: name[:-5] turned control.json.gz into control.js -> 'считается' for a finished symbol."""
    import side_lot_sweep as S
    monkeypatch.setattr(S, "ROOT", str(tmp_path))
    _sidelot_cards(str(tmp_path), "AAAUSD", 30000, True,
                   {"control": (1000.0, 10000.0), "sell_x2": (1500.0, 10500.0), "buy_x2": (900.0, 12000.0)})
    _r, out = _capture(S.paired)
    row = [ln for ln in out.splitlines() if ln.startswith("AAAUSD")][0]
    assert "считается" not in row, row
    assert "+50.0%" in row, row                         # sell x2 income +50 % at floor +5 %


def test_side_lot_sweep_report_sees_gz_control_A4(monkeypatch, tmp_path):
    import side_lot_sweep as S
    monkeypatch.setattr(S, "ROOT", str(tmp_path))
    cat = _sidelot_cards(str(tmp_path), "AAAUSD", 30000, True,
                         {"control": (1000.0, 10000.0), "sell_x2": (1500.0, 10500.0)})
    monkeypatch.setattr(S, "report_catalog", lambda *a, **k: cat)
    _r, out = _capture(S.report, "AAAUSD", 2.0, 30000)
    assert "нет контроля" not in out, out


@pytest.mark.parametrize("gz", [False, True])
def test_t128_counts_cards_of_a_relative_catalog_D1(monkeypatch, tmp_path, gz):
    """rv-drivers-2 D1: card_paths(ROOT, catalog) used the catalog as the glob PATTERN -> 0 cards."""
    import t128_resume_oos as T
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    rel = os.path.join("run_catalog", "T58_X", "fold1_IS")
    os.makedirs(os.path.join(str(tmp_path), rel))
    for i in range(6):
        _gz_or_plain(os.path.join(str(tmp_path), rel, "card%d.json" % i),
                     {"test_runs": [{"metrics": {"net_profit_liquidation": 1.0}}]}, gz)
    _gz_or_plain(os.path.join(str(tmp_path), rel, "_skipme.json"),
                 {"test_runs": [{"metrics": {"net_profit": 1.0}}]}, gz)
    assert T._cards(rel) == 6
    assert T._cards("") == 0                            # an empty catalog name must not scan ROOT


# ---------------------------------------------------------------- item 5: slippage model

def _xau_fixture(tmp_path):
    import slippage_model as sm
    pips = tmp_path / "pip_sizes.json"
    pips.write_text(json.dumps({"EURUSD": 0.0001, "XAUUSD": 0.01}))
    return sm, sm.PipResolver(str(pips), str(tmp_path), allow_builtin=False)


def test_slippage_spread_is_converted_into_the_model_pip_A1(tmp_path):
    """rv-drivers-2 A1: slippage pips (unit 0.01 for gold) were divided by snapshot pips (unit 0.1)."""
    sm, res = _xau_fixture(tmp_path)
    pipinfo = {"pip": 0.01, "pip_source": "t", "money_per_pip_per_001lot": 0.01, "money_source": "t"}
    stats = {"median_pips": 1.0, "p90_pips": 42.0, "mean_pips": 3.037}
    spreads = {"rows": {"XAUUSDrfd": {"median_pts": 46, "p90_pts": 60, "pips": 4.6, "n": 100}}}
    c = sm.cost_row("XAUUSD", stats, pipinfo, spreads)
    assert c["spread_pips"] == pytest.approx(46.0), c            # 4.6 snapshot pips of 0.1 = 46 points
    assert c["spread_usd_per_001lot"] == pytest.approx(0.46), c  # 46 points x 0.01 USD
    assert c["slip_over_spread"] == pytest.approx(1.0 / 46.0, abs=1e-4), c
    assert c["p90_over_spread"] == pytest.approx(42.0 / 46.0, abs=1e-4), c


def test_slippage_pip_definitions_agree_per_symbol_A1():
    """One definition: the pip the model divides by must equal the snapshot's pip_of for every symbol,
    or the row says so."""
    import slippage_model as sm
    import t161_alfa_spread_snapshot as snap
    for sym, model_pip in (("EURUSD", 0.0001), ("USDJPY", 0.01), ("XAUUSD", 0.01), ("XAUUSD", 0.1)):
        agrees = sm.pip_agrees(sym, model_pip)
        assert agrees == (abs(snap.pip_of(sym) - model_pip) < 1e-12), (sym, model_pip)
    assert sm.pip_agrees("EURUSD", 0.0001) and not sm.pip_agrees("XAUUSD", 0.01)


def test_slippage_cost_is_priced_from_the_mean_not_the_median_A8(tmp_path):
    """rv-drivers-2 A8 / rv-tests-4 G2-F01: 70 percent exact + 30 percent 5-pip fills -> median 0, mean 1.5."""
    import slippage_model as sm
    vals = [0.0] * 70 + [5.0] * 30
    st = sm.describe(vals)
    assert st["median_pips"] == 0.0 and st["mean_pips"] == pytest.approx(1.5)
    pipinfo = {"pip": 0.0001, "pip_source": "t", "money_per_pip_per_001lot": 0.10, "money_source": "t"}
    c = sm.cost_row("EURUSD", st, pipinfo, None)
    assert c["cost_usd_per_001lot"] == pytest.approx(0.15), c     # 1.5 pip x 0.10 USD, was 0.0
    assert c["roundtrip_cost_usd_per_001lot"] == pytest.approx(0.30), c
    assert c["slip_mean_usd_per_001lot"] == pytest.approx(0.15) and c["slip_usd_per_001lot"] == 0.0


def test_slippage_render_prints_mean_next_to_median_A8():
    import slippage_model as sm
    vals = [0.0] * 70 + [5.0] * 30
    pipinfo = {"pip": 0.0001, "pip_source": "t", "money_per_pip_per_001lot": 0.10, "money_source": "t"}
    model = {"symbols": {"EURUSD": {"all": sm.describe(vals), "buy": sm.describe(vals), "sell": sm.describe(vals)}},
             "by_hour_bucket": {"EURUSD": {}}, "by_exec": {"EURUSD": {}}, "by_op": {"EURUSD": {}},
             "cost": {"EURUSD": sm.cost_row("EURUSD", sm.describe(vals), pipinfo, None)},
             "pip_sizes": {"EURUSD": dict(pipinfo, pip_source="t")}, "n_judged": 100, "min_n": 10,
             "verdict": "СУДИМО"}
    meta = {"generated_at": "x", "fills_path": "x", "n_rows": 100, "n_bad": 0, "n_rows_dedup": 100,
            "spreads_path": None, "brokers": []}
    txt = sm.render(model, meta, {})
    assert "цена $ (по среднему)" in txt and "0.1500" in txt, txt


# ---------------------------------------------------------------- item 6: decode_hour

def _records(n=200):
    return b"".join(struct.pack(">IIIff", i * 1000, 108513, 108512, 1.0, 1.0) for i in range(n))


def test_decode_hour_whole_and_empty_bodies_still_work_H1():
    import fetch_dukascopy_ticks as F
    base = dt.datetime(2024, 3, 5, 10)
    good = lzma.compress(_records(), format=lzma.FORMAT_ALONE)
    assert len(F.decode_hour(good, 1e-5, base)) == 200
    assert F.decode_hour(b"", 1e-5, base) == []


def test_decode_hour_truncated_lzma_stream_raises_H1():
    """rv-shared-4 H1: a truncated 200 body fell into 'except LZMAError: data = raw' -> garbage ticks."""
    import fetch_dukascopy_ticks as F
    good = lzma.compress(_records(), format=lzma.FORMAT_ALONE)
    with pytest.raises(F.BadHourBody):
        F.decode_hour(good[: len(good) // 2], 1e-5, dt.datetime(2024, 3, 5, 10))


def test_decode_hour_html_body_raises_H1():
    import fetch_dukascopy_ticks as F
    html = b"<html><body>Service temporarily unavailable, please retry later.</body></html>"
    with pytest.raises(F.BadHourBody):
        F.decode_hour(html, 1e-5, dt.datetime(2024, 3, 5, 10))


def test_fetch_retries_a_bad_body_then_succeeds_H1(monkeypatch):
    """The download loop must treat the named error as a failed attempt (retry), not crash the pool."""
    import fetch_dukascopy_ticks as F
    good = lzma.compress(_records(3), format=lzma.FORMAT_ALONE)
    bodies = [(200, b"<html>busy</html>"), (200, good[:10]), (200, good)]
    calls = []

    def fake_get(conn, path):
        calls.append(path)
        return bodies[min(len(calls), len(bodies)) - 1]

    class _Conn:
        def close(self):
            pass
    monkeypatch.setattr(F, "_get", fake_get)
    monkeypatch.setattr(F.http.client, "HTTPSConnection", lambda *a, **k: _Conn())
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    monkeypatch.setattr(F, "_hours", lambda a, b: [(dt.date(2024, 3, 5), 10)])
    ticks, refused, empty = F.fetch_span("EURUSD", dt.date(2024, 3, 5), dt.date(2024, 3, 6),
                                         verbose=False, rate=1000.0, workers=1)
    assert len(calls) == 3 and len(ticks) == 3 and not refused, (calls, ticks, refused)
