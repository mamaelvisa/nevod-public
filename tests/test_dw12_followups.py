# -*- coding: utf-8 -*-
"""dw-12 follow-ups (02.10): the independent review of the code that landed that day found stale caches, an empty-registry trap, a report that called an unjudged cell safe, and one more
reader that turned a closed hour into 0. Each test below is RED on the code of that morning (checked by reverting the hunk)."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard


def test_t509_metric_cache_of_an_older_version_is_not_served(tmp_path, monkeypatch):
    """A-F1: measure() changed meaning (T-522) and METRIC_V stayed 1, so a cached cell served the old income (0.0 against -321.0)."""
    import t509_rank_transfer as R
    assert R.METRIC_V >= 2
    monkeypatch.setattr(R, "cache_path", lambda sym: str(tmp_path / ("metrics_%s.json" % sym)))
    with open(R.cache_path("X"), "w", encoding="utf-8") as f:
        json.dump({"v": 1, "cells": {"k": {"income": 0.0}}}, f)
    assert R.cache_load("X") == {}                                          # an old-version file is ignored, the cells are recomputed
    R.cache_save("X", {"k": {"income": -321.0}})
    assert R.cache_load("X") == {"k": {"income": -321.0}}


def test_t510_cells_cache_has_a_version():
    """A-F2: the cells cache was keyed by the document's file stamp only, so a document that did not change served the pre-T-522 income."""
    import t510_regime_markers as M
    assert M.CELLS_V >= 2


def test_champion_ref_refuses_a_registry_that_names_nothing(monkeypatch):
    """A-F3: an empty answer became ('', '') and resume() then called EVERY good saved document stale and moved it aside."""
    import t215_realmoney as rm
    import t485_reserve as R
    monkeypatch.setattr(rm, "champion_of", lambda sym: {})
    with pytest.raises(RuntimeError):
        R.champion_ref("AUDCAD")
    monkeypatch.setattr(rm, "champion_of", lambda sym: {"catalog": "C", "run_id": "0123456789abcdef"})
    assert R.champion_ref("AUDCAD") == ("C", "01234567")


def test_a_collapsed_cell_is_judged_even_without_a_ratio_and_an_unjudged_cell_is_not_safe():
    """B-L1 and B-L2: a cell that collapsed on the floor has no ratio (the control ratio is not positive) but it IS a result; a cell with no collapse and no ratio is 'not judged', and every
    column of the report says so instead of printing a last safe depth."""
    import t517_depth_search as D
    collapsed_floor_only = {1: {"collapsed": False, "d_ratio": None}, 2: {"collapsed": True, "d_ratio": None}}
    s = D.summarize_profile(collapsed_floor_only)
    assert s["first_collapse"] == 2 and not s["unjudged"] and D.safe_common({"early": s}) == 1      # not skipped: the safe depth is 1, not 'no data'
    nothing = {1: {"collapsed": False, "d_ratio": None}, 2: {"collapsed": False, "d_ratio": None}}
    u = D.summarize_profile(nothing)
    assert u["unjudged"] and D.safe_common({"early": u}) is None
    txt = D.render({"S": {"early": nothing, "mid": {1: {"collapsed": False, "d_ratio": 0.1}}, "ours": {}}})
    row = [ln for ln in txt.splitlines() if ln.startswith("S ") and " early " in ln][0]
    cols = [c.strip() for c in row.split("|")]
    assert cols[2] == "не судится" and cols[3] == "-", cols                                     # the first-collapse and the last-safe columns agree


def test_t319_closed_hours_carry_the_standing_floating_so_a_weekend_basket_is_one_episode():
    """A-F6: load_rich read a closed hour (None) as 0: the basket's underwater episode was cut in two and its floating dropped from the income."""
    import t319_floor_quality as Q
    hc = {"long": {"hour_epoch": [0, 3600, 7200, 10800], "floating_close": [-100.0, None, None, -50.0]},
          "short": {"floating_close": [0.0, None, None, 0.0]}}
    hours = Q._hours_of(hc)
    assert [round(h[1], 6) for h in hours] == [-100.0, -100.0, -100.0, -50.0], hours
    assert len(Q.episodes(hours)) == 1


def test_t034_an_uncovered_loss_weighs_on_the_hours_after_its_close():
    """C-F2: the mutation `out[i]` instead of `out[i:]` (the balance applies only to the close hour) stayed green in every test: all the fixtures had two hours and the danger in the close hour itself.
    Hours 0, 1, 2; margin 0, 0, 100; floating 0, 0, -400; a -100 loss closed at 00:00:10 stays on the account until later takes cover it; L = 50, deposit 1000: k* = 1000 / 550."""
    import t034_margin_to_cliff as K34
    card = {"test_runs": [{"deposit": 1000.0, "ledger_sweep": False,
                           "cycles": [{"closed": True, "close_time": "1970-01-01T00:00:10", "profit": -100.0}],
                           "hourly_curves": {"long": {"hour_epoch": [0, 3600, 7200], "margin_close": [0.0, 0.0, 100.0], "floating_min": [0.0, 0.0, -400.0]}}}]}
    assert K34.k_critical(card, 50.0)["k"] == pytest.approx(1000 / 550)
