# -*- coding: utf-8 -*-
"""T-520: the three defects the dw-05 review met on the way and did not fix (dw05-n1, n2, n3). Each test is RED on the code of the morning of 02.10 (checked by running the test body
against the previous version of the script)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard

CURVES = {"long": {"hour_epoch": [0, 3600, 7200], "floating_min": [-5.0, -7.0, -6.0],
                   "floating_max": [1.0, 2.0, 3.0], "floating_close": [-3.0, -4.0, -2.0]}}


def test_t364_side_value_is_floating_close_stamped_at_the_end_of_the_hour():
    """dw05-n1: t364_stolen_side kept its own copy of curves_of that read floating_max - the BEST tick of the hour - as the side's value at T (the defect t361 fixed as F05): every hour read
    as its most optimistic tick and the count leaned towards closing. The value is the END-of-hour mark, stamped at hour_epoch + 3600 (hour_epoch labels the hour's start); floating_min still
    feeds the floor."""
    import t364_stolen_side as SS
    ep, val, fmin = SS.curves_of({"hourly_curves": CURVES}, "long")
    assert val == [-3.0, -4.0, -2.0], "the value must be floating_close, got %s" % (val,)
    assert ep == [3600, 7200, 10800], "end-of-hour stamps expected, got %s" % (ep,)
    assert fmin == [-5.0, -7.0, -6.0]


def test_t364_without_a_close_series_there_is_no_curve_never_the_best_tick():
    """dw05-n1: a run with floating_max but no floating_close must give an EMPTY curve (the judge defers), not fall back to the optimistic series."""
    import t364_stolen_side as SS
    cur = {"long": {"hour_epoch": [0, 3600], "floating_min": [-5.0, -7.0], "floating_max": [1.0, 2.0]}}
    ep, val, fmin = SS.curves_of({"hourly_curves": cur}, "long")
    assert ep == [] and val == []
    assert fmin == [-5.0, -7.0]


def test_t364_card_facts_carries_the_close_curve_on_each_side():
    """dw05-n1: the facts of a card keep the side's close curve under 'fclose' (the key 'fmax' no longer exists, so a reader of the old name fails loudly instead of reading a wrong series)."""
    import t364_stolen_side as SS
    doc = {"run_id": "deadbeef00", "test_runs": [{
        "net_profit_liquidation": 0.0, "net_profit": 0.0, "trades": 0, "period": ["2022-06-01", "2026-07-15"], "deposit": 90000.0, "worker_flags": [],
        "hourly_curves": {"long": CURVES["long"], "short": {"hour_epoch": [0], "floating_min": [-1.0], "floating_close": [-1.0]}}, "cycles": []}]}
    f = SS.card_facts(doc)
    assert f["sides"]["buy"]["fclose"] == [-3.0, -4.0, -2.0]
    assert f["sides"]["buy"]["ep"] == [3600, 7200, 10800]
    assert "fmax" not in f["sides"]["buy"]


def test_t365_toxicity_reads_the_curve_of_the_side_under_the_cards_own_key(monkeypatch):
    """dw05-n3: toxicity() passed 'buy'/'sell' to t361.curves_of, whose keys are 'long'/'short', so the curve was always EMPTY (harmless only because rate_hi / rate do not read it). The key
    handed over must be the card's own."""
    import t365_perside_sweep as P
    import t361_toxic_exposure as TX
    import champions
    from python_bridge.catalog import cardfile
    seen = []
    monkeypatch.setattr(champions, "champion_card", lambda symbol: "stub.json")
    monkeypatch.setattr(cardfile, "read_json", lambda path: {"test_runs": [{"hourly_curves": CURVES}]})
    monkeypatch.setattr(P, "_side_rows", lambda symbol, side: [(0, 3600 * 5, 5.0, -1.0, 2), (0, 3600, 1.0, 1.0, 1)])
    real = TX.curves_of

    def spy(card, side_key):
        seen.append(side_key)
        return real(card, side_key)
    monkeypatch.setattr(TX, "curves_of", spy)
    P.toxicity("EURGBP", "buy")
    P.toxicity("EURGBP", "sell")
    assert seen == ["long", "short"], seen


TP = {"take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 3, "take_proffit_level1_corr_base_buy": -1,
      "take_proffit_level2_base_buy": 6, "take_proffit_level2_corr_base_buy": -2}


def test_t379_tp_target_tiers_one_and_two_are_unchanged():
    """dw05-n2: replacing the hand port by the engine's tp_pips must not move tiers 1 and 2 (the engine's count is the count AFTER the new order, the hand port's convention)."""
    import t379_resolution_sweep as T
    assert T.tp_target(TP, "buy", 2) == 10.0            # below level 1: the base
    assert T.tp_target(TP, "buy", 4) == 8.0             # 10 + (-1) * (4 + 1 - 3)
    assert T.tp_target(TP, "buy", 7) == 3.0             # tp(5) = 10 - 1 * (5 + 1 - 3) = 7, plus (7 - 5) * (-2)
    assert T.tp_target(TP, "buy", 4) == T.tp_target(dict(TP, take_proffit_level3_base_buy=0), "buy", 4)


def test_t379_tp_target_at_tier_three_is_the_absolute_fix_pips():
    """dw05-n2: at level 3 (take_proffit_level3_base > 0 and order_count >= it) the engine returns take_proffit_level3_fix_pips OUTRIGHT - not base plus the tier corrections. The hand port stopped at
    two tiers and gave -1.0 at order 9 here."""
    import t379_resolution_sweep as T
    tier3 = dict(TP, take_proffit_level3_base_buy=9, take_proffit_level3_fix_pips_base_buy=14)
    assert T.tp_target(tier3, "buy", 8) == 1.0          # tier 2 until level 3 starts: tp(5) = 7, plus (8 - 5) * (-2)
    assert T.tp_target(tier3, "buy", 9) == 14.0
    assert T.tp_target(tier3, "buy", 12) == 14.0
    below = dict(TP, take_proffit_level3_base_buy=5, take_proffit_level3_fix_pips_base_buy=14)
    assert T.tp_target(below, "buy", 6) == 14.0         # level 3 may start below level 2 (the EA checks it only against level 1) and then wins first
    assert T.tp_target(tier3, "sell", 12) == 0.0        # a side that has none of the keys reads as tiers off and base 0


def _wf_state(fold_rows):
    """{fold: [(run_id, oos_net, oos_net_liq)]} -> a wf_state.json dict whose champion is the first row of each fold."""
    return {"folds": {k: {"oos": ["2024-01-01", "2024-04-01"], "is_top": [{"run_id": rows[0][0]}],
                          "oos_rows": [{"run_id": r, "oos_net": n, "oos_net_liq": liq} for r, n, liq in rows]} for k, rows in fold_rows.items()}}


def test_t253_flat_rows_read_the_base_campaign_of_a_carry_one(tmp_path):
    """dw-06 F02, second half: a champion of the *_CARRY campaign inherits only its OWN earlier leg, never the baskets of the previous champion (walk_forward._carry_leg), so no sum over the carry rows is an
    account of the chain. The clean account is the base campaign: the same fold champions from a FLAT start, liquidated at the end of each fold."""
    import json
    import t253_chain_reselect as t
    carry = _wf_state({"fold0": [("aaaaaaaa", 0.0, -100.0)], "fold1": [("bbbbbbbb", -80.0, -80.0)]})
    flat = _wf_state({"fold0": [("aaaaaaaa", -100.0, -100.0)], "fold1": [("bbbbbbbb", 20.0, 20.0)]})
    for name, st in (("C_CARRY", carry), ("C", flat)):
        d = tmp_path / "run_catalog" / name
        d.mkdir(parents=True)
        (d / "wf_state.json").write_text(json.dumps(st))
    rows = t.flat_rows("C_CARRY", root=str(tmp_path))
    assert [(r["fold"], r["net_liq"]) for r in rows] == [("fold0", -100.0), ("fold1", 20.0)], rows
    assert t.flat_rows("C", root=str(tmp_path)) == []                 # a campaign without the suffix has no flat twin
    assert t.flat_rows("NOPE_CARRY", root=str(tmp_path)) == []        # nor does one whose base is missing


def test_t253_report_prints_the_three_accountings_of_the_chain(tmp_path):
    """The three sums of column A on the reviewer's 2-fold scene: carry-liq -180 (the published column: the hang priced twice), carry-net -80 (dw-06 F02: the abandoned hang never priced), flat -80 here."""
    import json
    import t253_chain_reselect as t
    carry = _wf_state({"fold0": [("aaaaaaaa", 0.0, -100.0)], "fold1": [("aaaaaaaa", -80.0, -80.0)]})
    flat = _wf_state({"fold0": [("aaaaaaaa", -100.0, -100.0)], "fold1": [("aaaaaaaa", 20.0, 20.0)]})
    for name, st in (("C_CARRY", carry), ("C", flat)):
        d = tmp_path / "run_catalog" / name
        d.mkdir(parents=True)
        (d / "wf_state.json").write_text(json.dumps(st))
    rows_a = t.reselect_rows("C_CARRY", str(tmp_path))
    rows = t.merge(rows_a, [], [], t.flat_rows("C_CARRY", root=str(tmp_path)))
    tt = t.tally(rows)
    assert tt["sum_al"] == -180.0 and tt["sum_a"] == -80.0 and tt["sum_af"] == -80.0, tt
    txt = t.render("TEST", "C_CARRY", rows, tt)
    assert "A carry -80, A плоск -80" in txt and "A carry-liq" in txt and "-180" in txt, txt


def test_t253_interval_verdict_names_a_winner_only_outside_the_span():
    """The chain has no exact account in the stored rows: two readings (A flat, A carry) span its plausible value, and a verdict against the frozen run is printed only where B lies outside the span."""
    import t253_chain_reselect as t
    assert t.interval_verdict(3000.0, 1000.0, 1600.0) == "B лучше"
    assert t.interval_verdict(500.0, 1000.0, 1600.0) == "A лучше"
    assert t.interval_verdict(1200.0, 1600.0, 1000.0) == "неопределённо"          # order of the two readings does not matter
    assert t.interval_verdict(1000.0, 1000.0, 1600.0) == "неопределённо" and t.interval_verdict(1600.0, 1000.0, 1600.0) == "неопределённо"


def test_t253_the_champion_is_the_same_config_by_param_hash_not_by_run_id(tmp_path):
    """run_id differs by fold even for the same config (walk_forward: the identity of a config is the param_hash of its card), so the boundaries where the champion stays are found through the cards."""
    import json
    import t253_chain_reselect as t
    folds = {}
    for i, (rid, h) in enumerate([("aaaaaaaa", "h1"), ("bbbbbbbb", "h1"), ("cccccccc", "h2"), ("dddddddd", "h2"), ("eeeeeeee", "h3")]):
        cat = tmp_path / "cat" / ("fold%d_IS" % i)
        cat.mkdir(parents=True)
        (cat / ("XXXUSD_NA_NA_NA_BS_%s.json" % rid)).write_text(json.dumps({"run_id": rid, "param_hash": h}))
        folds["fold%d" % i] = {"oos": ["2024-01-01", "2024-04-01"], "catalog": str(cat), "is_top": [{"run_id": rid}],
                               "oos_rows": [{"run_id": rid, "oos_net": 1.0, "oos_net_liq": 1.0}]}
    d = tmp_path / "run_catalog" / "C_CARRY"
    d.mkdir(parents=True)
    (d / "wf_state.json").write_text(json.dumps({"folds": folds}))
    hashes = t.champion_hashes("C_CARRY", root=str(tmp_path))
    assert hashes == {"fold0": "h1", "fold1": "h1", "fold2": "h2", "fold3": "h2", "fold4": "h3"}, hashes
    assert t.same_champion_boundaries(hashes) == ["fold0", "fold2"]
    rows = t.reselect_rows("C_CARRY", str(tmp_path))
    assert t.same_champion_boundaries({r["fold"]: h for r, h in zip(rows, ["h1", "h1", "h2", "h2", "h3"])}) == ["fold0", "fold2"]
