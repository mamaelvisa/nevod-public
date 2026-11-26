# -*- coding: utf-8 -*-
"""T-145 wiring: the leg-release verdict (leg_pipeline.stage_verdict) now
runs the reach gate over the leg's own WF catalog. A ceiling-leaning
champion turns the verdict to REFUSED even when the money judge accepts;
missing basket data refuses too (the champion is OBLIGED to pass, --force
is the operator's valve)."""
import importlib.util
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard


def _leg_pipeline():
    sp = importlib.util.spec_from_file_location(
        "leg_pipeline", os.path.join(ROOT, "scripts", "leg_pipeline.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def _make_wf(tmp_path, symbol: str, ceiling_share: float):
    """A minimal T58_<symbol> WF catalog: one fold, one champion card whose
    cycles hit the cap at the given share."""
    wf = tmp_path / "run_catalog" / f"T58_{symbol}"
    fold = wf / "fold0_IS"
    fold.mkdir(parents=True)
    n = 1000
    n_cap = int(n * ceiling_share)
    card = {
        "run_id": "aabbccdd",
        "config": {"max_open_orders_base_buy": 10},
        "test_runs": [{"cycles": [{"levels": 3}] * (n - n_cap)
                       + [{"levels": 10}] * n_cap}],
    }
    (fold / "SYM_aabbccdd.json").write_text(json.dumps(card), encoding="utf-8")
    state = {"folds": {"fold0": {
        "is_top": [{"run_id": "aabbccdd", "is_recf": 1.0}],
        "oos_rows": [{"run_id": "aabbccdd", "oos_net_liq": 500.0}],
        "catalog": str(fold),
    }}, "aggregate": {"folds_done": 1}}
    (wf / "wf_state.json").write_text(json.dumps(state), encoding="utf-8")
    return wf


def test_clean_champion_passes_with_gate_named(tmp_path, monkeypatch, capsys):
    lp = _leg_pipeline()
    monkeypatch.setattr(lp, "ROOT", str(tmp_path))
    _make_wf(tmp_path, "AAAUSD", ceiling_share=0.0)
    out = lp.stage_verdict(["AAAUSD"], 10000.0)
    info = out["AAAUSD"]
    assert info["reach_gate"].startswith("ПРОШЁЛ")
    # money verdict may accept or not on one fold - the gate field must not
    # be the thing that refused
    assert "ОТКАЗ" not in info["reach_gate"]


def test_ceiling_leaner_is_refused(tmp_path, monkeypatch, capsys):
    lp = _leg_pipeline()
    monkeypatch.setattr(lp, "ROOT", str(tmp_path))
    _make_wf(tmp_path, "BBBUSD", ceiling_share=0.05)   # 5% >> 0.006
    out = lp.stage_verdict(["BBBUSD"], 10000.0)
    info = out["BBBUSD"]
    assert info["ok"] is False
    assert info["reach_gate"].startswith("ОТКАЗ")


def test_crash_rows_verdict_is_pure_and_strict():
    """T-154 half 2: SO refuses, deep floating refuses at the named share,
    survivors pass with the number printed; errors are never quietly ok."""
    sp = importlib.util.spec_from_file_location(
        "t154_crash_catalog",
        os.path.join(ROOT, "scripts", "t154_crash_catalog.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    ok, why = m.crash_rows_verdict(
        [{"worst_floating": -1135.0, "stopped_out": False}], 10000.0)
    assert ok and "11%" in why
    ok, why = m.crash_rows_verdict(
        [{"worst_floating": -80549.0, "stopped_out": True}], 10000.0)
    assert not ok and "СТОП-АУТ" in why
    ok, why = m.crash_rows_verdict(
        [{"worst_floating": -5001.0, "stopped_out": False}], 10000.0)
    assert not ok and "50%" in why
    ok, _ = m.crash_rows_verdict([{"error": "x"}], 10000.0)
    assert not ok
    ok, _ = m.crash_rows_verdict([], 10000.0)
    assert not ok


def test_no_basket_data_refuses_not_passes(tmp_path, monkeypatch, capsys):
    lp = _leg_pipeline()
    monkeypatch.setattr(lp, "ROOT", str(tmp_path))
    wf = _make_wf(tmp_path, "CCCUSD", ceiling_share=0.0)
    # strip cycles from the card - old catalogs without basket data
    card_p = wf / "fold0_IS" / "SYM_aabbccdd.json"
    card = json.loads(card_p.read_text(encoding="utf-8"))
    card["test_runs"][0]["cycles"] = []
    card_p.write_text(json.dumps(card), encoding="utf-8")
    out = lp.stage_verdict(["CCCUSD"], 10000.0)
    info = out["CCCUSD"]
    assert info["ok"] is False
    assert "вне суда" in info["reach_gate"]
