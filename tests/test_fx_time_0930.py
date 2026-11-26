# -*- coding: utf-8 -*-
"""T-505 part 1 (cloud brief fx-time, 30.09): time splits, selection leaks,
carry sums. One test per item of the brief; every test was run RED on the
unchanged code first (the red lines are quoted in docs/reports/cloud_fx-time.md).

Hermetic: synthetic legs/cards/tapes only, no ticks, no run_catalog, no MT5.
No test here needs a python_bridge patch.

    python -X utf8 -m pytest tests/test_fx_time_0930.py -q -p no:cacheprovider
"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

H = 3600


def _iso(e):
    return dt.datetime.utcfromtimestamp(e).strftime("%Y-%m-%dT%H:%M:%S")


# --- item 1: t399 / t400 - the last month belongs to half B ------------------

def test_t399_window_bounds_keep_the_last_month_in_half_b():
    """rv-shared-1 H10: hi_all was the FIRST second of the last month."""
    import t399_gross_summary as T
    months = ["2022-06", "2022-07", "2022-08", "2022-09"]
    lo_all, hi_all, t_mid = T.window_bounds(months)
    assert lo_all == T.month_epoch("2022-06")
    assert t_mid == T.month_epoch("2022-08")
    assert hi_all == T.month_epoch("2022-10")
    flo = {T.month_epoch(k) + H * 24 * 10: -100.0 for k in months}
    flo[T.month_epoch("2022-09") + H * 24 * 15] = -5000.0   # worst hour: mid-September
    mar = {h: 0.0 for h in flo}
    judged = T.floor_of(flo, mar, t_mid, hi_all).floor
    assert judged == T.floor_of(flo, mar, t_mid, None).floor == 6250.0, judged
    # December rolls the year over
    assert T.month_after("2022-12") == "2023-01"


def _t400_legs():
    """Three legs over 2022-06..2022-09, one hour per day; leg X has its only
    deep dip (-5000) in the LAST month, September."""
    import t399_gross_summary as G
    months = ["2022-06", "2022-07", "2022-08", "2022-09"]
    t0 = G.month_epoch("2022-06")
    t1 = G.month_epoch("2022-10")
    hours = list(range(t0, t1, 24 * H))
    dip = G.month_epoch("2022-09") + 15 * 24 * H
    legs = []
    for i, s in enumerate(("XXX", "YYY", "ZZZ")):
        flo = {h: -10.0 - i for h in hours}
        if s == "XXX":
            flo[dip] = -5000.0
        legs.append({"symbol": s, "banned": "", "flo": flo,
                     "mar": {h: 0.0 for h in hours},
                     "monthly": {k: 100.0 + i for k in months}, "m": {}})
    return legs


def test_t400_half_b_floor_sees_the_last_month(monkeypatch):
    """rv-shared-2 F04: half B was credited with September's income but its
    floor never saw a September hour."""
    import t399_gross_summary as G
    import t400_leg_weights as W
    legs = _t400_legs()
    monkeypatch.setattr(G, "load_legs", lambda verbose=True: (
        legs, [], ("robo", ("2022-06-01", "2022-10-01"), 1e6, [])))
    _text, out = W.run(perms=5, wmax=3.0)
    cc = out["common_crisis"]["B"]
    assert cc["worst_hour"].startswith("2022-09-16"), cc
    assert cc["joint"] >= 5000.0, cc


def test_t399_one_sided_significance_is_not_works():
    """rv-shared-1 H9: 3 of 6 cells significant, all on ONE side, printed
    'holds on BOTH sides - the rule WORKS'."""
    import t399_gross_summary as T
    sig = ["3:A -> B", "6:A -> B", "12:A -> B"]
    assert T.selection_verdict(sig, 6) == "one_side"
    assert T.selection_verdict(sig + ["3:B -> A"], 6) == "both"
    assert T.selection_verdict([], 6) == "none"


# --- item 2: t274 halves_of - half income is NAV -----------------------------

def _t274_card(end_floating):
    ep = [i * H for i in range(200)]
    fl = [0.0] * 150 + [end_floating] * 50      # basket opens at hour 150, still open at the end
    return {"payload": {"hourly_curves": {
        "long": {"hour_epoch": ep, "floating_min": fl, "floating_close": fl},
        "short": {"hour_epoch": ep, "floating_min": [-10.0] * 200}},
        "cycles": [{"direction": 1, "profit": 30.0, "close_time": "1970-01-02T00:00:00"},
                   {"direction": 1, "profit": 30.0, "close_time": "1970-01-06T00:00:00"},
                   {"direction": 1, "profit": 0.0, "close_time": None}]}}


def test_t274_halves_income_carries_the_open_basket():
    """rv-shared-2 F02: a basket open at the end added nothing to half B."""
    import t274_side_doctor as D
    h = D.halves_of(_t274_card(-4000.0), "sell")
    assert h["a"]["income"] == pytest.approx(30.0)
    assert h["b"]["income"] == pytest.approx(30.0 - 4000.0), h["b"]
    assert h["b"]["ipf"] < 0
    # the weak side here is sell (short curve, no basket): its income is untouched
    assert h["b"]["weak_income"] == pytest.approx(0.0)
    # income of the two halves adds up to the liquidation of the whole window
    assert h["a"]["income"] + h["b"]["income"] == pytest.approx(60.0 - 4000.0)


def test_t274_halves_basket_open_across_the_cut_is_split_by_nav():
    """A basket open at the midpoint: its floating at the cut belongs to A,
    the rest of its outcome to B."""
    import t274_side_doctor as D
    ep = [i * H for i in range(100)]              # mid = 49.5 h -> 178200 s
    fl = [0.0] * 40 + [-300.0] * 20 + [0.0] * 40  # open hours 40..59
    card = {"payload": {"hourly_curves": {
        "long": {"hour_epoch": ep, "floating_min": fl, "floating_close": fl}},
        "cycles": [{"direction": 1, "profit": 50.0, "close_time": _iso(60 * H)}]}}
    h = D.halves_of(card, "buy")
    assert h["a"]["income"] == pytest.approx(-300.0)
    assert h["b"]["income"] == pytest.approx(350.0)
    assert h["a"]["weak_income"] == pytest.approx(-300.0)


# --- item 3: t204 - the split is in TIME -------------------------------------

def test_t204_split_by_time_not_by_count(tmp_path):
    """rv-drivers-3 R15 (H5): a deep loss realised in June was scored in the
    first half because the split counted cycles."""
    import t204_bucket_rank as B

    def cyc(o, c, lv, pr):
        return {"open_time": o, "close_time": c, "levels": lv, "profit": pr,
                "closed": True}
    cycles = [cyc("2025-01-%02d 00:00" % d, "2025-01-%02d 06:00" % d, 1, 5.0)
              for d in range(1, 10)]
    cycles.insert(3, cyc("2025-01-04 12:00", "2025-06-20 00:00", 9, -900.0))
    cycles += [cyc("2025-04-%02d 00:00" % d, "2025-04-%02d 06:00" % d, 1, 5.0)
               for d in range(1, 11)]
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"test_runs": [{"cycles": cycles}]}), encoding="utf-8")
    cy, _rid = B.load_card(str(p))
    first, second = B.split_in_time(cy)
    # window 2025-01-01 .. 2025-06-20 -> midpoint 2025-03-27: the deep loss
    # closes in June, so it is known only in the second half
    assert B.score(first, "deep") == 0.0
    assert -900.0 in [c[2] for c in second]
    assert len(first) == 9 and len(second) == 11


# --- item 4: t450 halves - deposit sized on the SELECTION half ---------------

def test_t450_halves_deposit_comes_from_the_selection_half():
    """rv-shared-5 H3 (r07): the judged half's own crisis sized its deposit."""
    import t450_best_basket as B
    import t268_mutual_aid as M
    legs = B._synth()
    t0, t1 = B.window_of(legs)
    mid = t0 + (t1 - t0) // 2
    for v in legs.values():       # a crisis inside the SECOND half only
        v["hours"] = [(e, fl - (3000.0 if mid + 86400 * 10 <= e < mid + 86400 * 11 else 0.0), mg)
                      for e, fl, mg in v["hours"]]
    A = B.slice_legs(legs, t0, mid)
    hv = B.halves(legs, width=3, cap=9, draws=2, seed=7)
    h = [x for x in hv if x["tag"] == "первая -> вторая"][0]
    cap_a = M.joint_capital({s: A[s] for s in h["chosen"]})
    assert h["arm"]["deposit"] == pytest.approx(cap_a), (h["arm"]["deposit"], cap_a)
    assert h["base"]["deposit"] == pytest.approx(M.joint_capital(A))
    for c in h["control"]:
        sub = {s: A[s] for s in c["symbols"]}
        assert c["deposit"] == pytest.approx(M.joint_capital(sub))


# --- item 5: t417 drawdown from zero -----------------------------------------

def test_t417_one_profitable_hour_does_not_merge_episodes():
    """rv-shared-5 H4 (r05): +2 once, then two separate dips of 10 and 8 read
    as ONE episode of depth 12."""
    import t417_floor_lottery as T
    flo = np.array([0., 2., 0., -10., 0., 0., -8., 0., 0.])
    dd = T.drawdown(flo)
    assert dd.tolist() == [0., 0., 0., 10., 0., 0., 8., 0., 0.]
    eps = T.episodes(dd)
    assert [e[2] for e in eps] == [10.0, 8.0], eps
    c = T.concentration(dd)
    assert c["floor"] == 10.0 and c["n_episodes"] == 2
    assert c["share_of_second"] == pytest.approx(0.8)


# --- item 6: wf_floor_oos.floor_block - numerator and floor over one set -----

def _leg(run_id, net, fl=-10000.0, mg=2000.0, window=("2024-01-01", "2024-07-01")):
    return {"fold": "f1", "run_id": run_id, "window": list(window),
            "net_profit_liquidation": net, "worst_floating": fl,
            "margin_peak": mg, "error": None}


def test_floor_block_pairs_income_with_the_joint_floor_of_the_same_legs():
    """rv-shared-4 H2: 5 identical legs read 5x the income/floor of one."""
    import wf_floor_oos as W
    one = W.floor_block([_leg("a", 3000.0)])
    five = W.floor_block([_leg(c, 3000.0) for c in "abcde"])
    assert one[4] == pytest.approx(3000.0 / 13750.0)
    assert five[4] == pytest.approx(one[4]), (five[4], one[4])
    assert five[3] == pytest.approx(5 * 13750.0)
    # a leg without curves leaves the numerator too
    nocurve = W.floor_block([_leg("a", 3000.0), _leg("b", 3000.0, fl=None, mg=None)])
    assert nocurve[0] == pytest.approx(3000.0)
    assert nocurve[4] == pytest.approx(one[4])
    # sequential windows of ONE leg: the floor is the worst window, unchanged
    seq = W.floor_block([_leg("a", 1000.0, fl=-4000.0, window=("2024-01-01", "2024-07-01")),
                         _leg("a", 2000.0, fl=-8000.0, window=("2024-07-01", "2025-01-01"))])
    assert seq[0] == pytest.approx(3000.0)
    assert seq[3] == pytest.approx((8000.0 + 0.5 * 2000.0) * 1.25)
    # a resampled path that draws the SAME window twice is sequential, not concurrent
    rep = W.floor_block([_leg("a", 1000.0), _leg("a", 1000.0)])
    assert rep[3] == pytest.approx(13750.0) and rep[0] == pytest.approx(2000.0)


# --- item 7: walk_forward._carry_report - no double count on a chain ---------

def _chain_state():
    row0 = {"run_id": "abc12345", "oos_net_liq": -2653.0, "oos_closed": 900.5,
            "oos_terminal": -3553.5, "oos_open_age_days": 212, "oos_trades": 125,
            "carry_in_lots": 0.0, "carry_in_orders": 0, "error": None}
    # fold1 inherits the -3553.5 basket; it closes there at +200 (realised),
    # a fresh basket is left open at -400 at the end of the chain
    row1 = {"run_id": "abc12345", "oos_net_liq": -200.0, "oos_closed": 200.0,
            "oos_terminal": -400.0, "oos_open_age_days": 30, "oos_trades": 90,
            "carry_in_lots": 0.42, "carry_in_orders": 4, "error": None}
    return {"folds": {
        "fold0": {"oos": ["2024-01-01", "2024-04-01"],
                  "carry": [{"run_id": "abc12345", "cfg_hash": "AAA", "inherits_from": None}],
                  "oos_rows": [row0]},
        "fold1": {"oos": ["2024-04-01", "2024-07-01"],
                  "carry": [{"run_id": "abc12345", "cfg_hash": "AAA", "inherits_from": 0}],
                  "oos_rows": [row1]}}}


def test_carry_report_liquidation_equals_the_continuous_run():
    """rv-tests-5 A1: split-versus-continuous check. The continuous run over
    both windows closes 900.5 + 200.0 and ends with the -400 basket open:
    liquidation 700.5. The per-fold sum counts the inherited basket twice
    (-3553.5 as fold0's floating AND its realisation inside fold1's closed)."""
    import walk_forward as wf
    continuous_liq = (900.5 + 200.0) + (-400.0)
    txt = wf._carry_report(_chain_state(), "fx-time")
    assert "ликвидация %.2f" % continuous_liq in txt, txt
    assert "-2853.00" not in txt          # the old per-fold sum


def test_carry_report_flat_chains_still_add_their_terminals():
    """Two flat (non-inheriting) folds: every terminal is liquidated."""
    import walk_forward as wf
    st = _chain_state()
    st["folds"]["fold1"]["carry"][0]["inherits_from"] = None
    txt = wf._carry_report(st, "fx-time")
    assert "ликвидация %.2f" % (900.5 - 3553.5 + 200.0 - 400.0) in txt, txt


# --- item 8: t343 - an open basket is its own column ------------------------

def test_t343_open_basket_is_not_scored_as_realised():
    """rv-drivers-5 H1: a basket open at the end of the tape had profit 0 and
    carry_all = -price_close."""
    import t343_eject as E
    closed = E.score_card(E._synth_card(), "час")
    c = E._synth_card()
    cy = c["payload"]["cycles"][1]
    cy["close_time"] = None
    cy["profit"] = None
    opened = E.score_card(c, "час")
    rule = "деньги 0.10 пола"
    r_c, r_o = closed["rules"][rule], opened["rules"][rule]
    assert (r_c["fired"], r_c["saved"], r_c["carry"]) == (2, pytest.approx(530.0),
                                                         pytest.approx(80.0))
    # the open basket leaves the saved/cut/carry sums and is counted apart
    assert r_o["open_fired"] == 1
    assert r_o["fired"] == 1
    assert r_o["carry"] == pytest.approx(0.0)
    assert r_o["saved"] == pytest.approx(0.0)
    assert r_o["cut"] == pytest.approx(-60.0)
    assert opened["open"] == 1 and closed["open"] == 0


# --- item 9: hang_birth - features from CLOSED bars only ---------------------

def test_hang_birth_basket_at_1230_does_not_see_the_1300_close(monkeypatch):
    """rv-drivers-1 r1 (F02): the 12:00 bar is still forming at 12:30."""
    import pandas as pd
    from python_bridge import tick_cache
    import hang_birth
    n = 400
    t0 = np.datetime64("2024-01-01T00:00:00")
    times = (t0 + np.arange(n) * np.timedelta64(1, "h")).astype("datetime64[s]").astype("int64")
    close = np.full(n, 1.1000)
    close[300] = 1.2000            # the bar opened at 12:00 closes at 13:00 at 1.2000
    df = pd.DataFrame({"time": times, "open": close, "high": close + 1e-4,
                       "low": close - 1e-4, "close": close})
    monkeypatch.setattr(tick_cache, "load_or_fetch_rates", lambda *a, **k: df)
    monkeypatch.setattr(tick_cache, "load_pip_size", lambda s: 1e-4)
    bar = t0 + np.timedelta64(300, "h")
    period = ("2024-01-01", "2024-01-20")
    f_1230 = hang_birth.h1_features("EURUSD", period, np.array([bar + np.timedelta64(30, "m")]))
    f_1200 = hang_birth.h1_features("EURUSD", period, np.array([bar]))
    f_1300 = hang_birth.h1_features("EURUSD", period, np.array([bar + np.timedelta64(1, "h")]))
    assert float(f_1230["move_4h_pips"][0]) == pytest.approx(0.0)
    assert float(f_1200["move_4h_pips"][0]) == pytest.approx(0.0)
    # at 13:00 the bar HAS closed and the move is legitimately visible
    assert float(f_1300["move_4h_pips"][0]) == pytest.approx(1000.0)
