# -*- coding: utf-8 -*-
"""T-582 (11.10.2026): the STATIC arm of the long-history windows.

scripts/run_fixed_pass.py decides static_mode from the card's own fields, and every champion has the ADX gate on, so a champion is ALWAYS adaptive there; the live bots trade WITHOUT a
schedule. `force_static=True` switches the schedule off whatever the fields say (the twin of scripts/t556_static_twin.py reaches the same mode through run_one_trial(static_mode=True)),
and scripts/t485_reserve.run_history(static=True) names the arm, patches the ADX field off as the twin does and passes the switch on. The default of both stays the old behaviour word for word.

Hermetic: the engine and the tape gates are stubs; nothing reads a tick.

    python -X utf8 -m pytest tests/test_t582_force_static.py -q -p no:cacheprovider
"""
import gzip
import json
import os
import sys
import types

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import run_fixed_pass as RFP  # noqa: E402

CHAMP = ("CAT_EFFECTIVE", "aaaaaaaa")
H = 3600


class FakeCatalog:
    def __init__(self, config):
        self.root = "fake"
        self.doc = {"run_id": "rid", "config": config, "test_runs": [{"engine": "python", "period": ["2025-01-01", "2025-01-10"]}]}

    def get_document(self, run_id):
        return self.doc


def _fixed_pass(monkeypatch, config, **kw):
    seen = {}

    def fake_trial(cfg, symbol, d0, d1, **kwargs):
        seen["cfg"], seen["kwargs"] = cfg, kwargs
        return {"metrics": {"net_profit": 1.0}, "stop_out": None}
    monkeypatch.setattr(RFP, "run_one_trial", fake_trial)
    RFP.run_fixed_pass(FakeCatalog(config), "rid", "EURUSD", 90000.0, "none", save=False, **kw)
    return seen


CHAMPION_LIKE = {"use_adx_gate": True, "use_probe": False, "vol_ratio_min": 0.5, "vol_ratio_max": 3.0}
STATIC_LIKE = {"use_adx_gate": False, "use_probe": False, "vol_ratio_min": 1.0, "vol_ratio_max": 1.0}


def test_a_champion_stays_adaptive_by_default_and_static_when_forced(monkeypatch):
    assert _fixed_pass(monkeypatch, CHAMPION_LIKE)["kwargs"]["static_mode"] is False            # the detection, word for word
    assert _fixed_pass(monkeypatch, CHAMPION_LIKE, force_static=False)["kwargs"]["static_mode"] is False
    assert _fixed_pass(monkeypatch, CHAMPION_LIKE, force_static=True)["kwargs"]["static_mode"] is True


def test_a_compatible_card_is_static_either_way(monkeypatch):
    assert _fixed_pass(monkeypatch, STATIC_LIKE)["kwargs"]["static_mode"] is True
    assert _fixed_pass(monkeypatch, STATIC_LIKE, force_static=True)["kwargs"]["static_mode"] is True


def test_b_force_static_changes_nothing_but_the_mode(monkeypatch):
    base = _fixed_pass(monkeypatch, CHAMPION_LIKE)
    forced = _fixed_pass(monkeypatch, CHAMPION_LIKE, force_static=True)
    kb, kf = dict(base["kwargs"]), dict(forced["kwargs"])
    assert kb.pop("static_mode") is False and kf.pop("static_mode") is True
    assert kb == kf and base["cfg"] == forced["cfg"], (kb, kf)                                  # deposit, stop-out, swap, commission, grace: the same run


def test_c_the_remote_call_still_carries_the_forced_mode():
    src = open(os.path.join(ROOT, "scripts", "run_fixed_pass.py"), encoding="utf-8").read()
    i, j = src.index("if force_static:"), src.index("run_remote_fixed_pass(")
    assert i < j and "static_mode = True" in src[i:j], "the switch must be applied BEFORE either path reads static_mode"
    k = src.index("else:", j)
    assert "static_mode=static_mode" in src[j:k]


def _curves(n=48):
    ep = [1262563200 + H * i for i in range(n)]
    side = [-float(i % 7) for i in range(n)]
    mg = [10.0] * n
    return {"long": {"hour_epoch": ep, "floating_close": side, "floating_min": side, "margin_close": mg},
            "short": {"hour_epoch": ep, "floating_close": side, "floating_min": side, "margin_close": mg}}


@pytest.fixture
def engine(monkeypatch, tmp_path):
    import t485_reserve as R
    import t215_realmoney as rm
    monkeypatch.setattr(R, "HIST_DIR", str(tmp_path / "hist"))
    monkeypatch.setattr(R, "ensure_signed", lambda *a, **k: "tape.parquet")
    monkeypatch.setattr(rm, "champion_of", lambda sym, root=None: {"symbol": sym, "catalog": CHAMP[0], "run_id": CHAMP[1] + "-full-id", "source": ""})
    state = types.SimpleNamespace(calls=[])

    def run_fixed_pass(catalog, rid, sym, dep, mode, **kw):
        state.calls.append(dict(kw))
        return {"hourly_curves": _curves(), "cycles": []}

    class RunCatalog:
        def __init__(self, root):
            self.root = root
    fakes = {
        "t470_gauntlet": types.SimpleNamespace(ensure_bars=lambda *a, **k: None, ensure_window=lambda *a, **k: None),
        "t470_history": types.SimpleNamespace(GRACE_DAYS=21, conv_pair=lambda sym: None, CACHE=str(tmp_path / "cache")),
        "run_fixed_pass": types.SimpleNamespace(run_fixed_pass=run_fixed_pass),
        "python_bridge.catalog.store": types.SimpleNamespace(RunCatalog=RunCatalog),
    }
    for k, v in fakes.items():
        monkeypatch.setitem(sys.modules, k, v)
    state.R = R
    return state


def _read(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def test_d_run_history_static_names_the_arm_patches_the_field_and_passes_the_switch(engine):
    R = engine.R
    out = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None, sub="roll_static", static=True)
    kw = engine.calls[-1]
    assert kw["force_static"] is True and kw["config_patch"] == {"use_adx_gate": False}, kw
    doc = _read(out)
    assert doc["arm"] == "static" and doc["static"] is True and doc["config_patch"] == {"use_adx_gate": False}
    assert out.replace("\\", "/").endswith("/roll_static/NZDUSD_static_2010-01-04_2010-01-06.json.gz"), out


def test_d_the_default_run_is_the_control_word_for_word(engine):
    R = engine.R
    out = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None)
    kw = engine.calls[-1]
    assert kw["force_static"] is False and kw["config_patch"] is None, kw
    doc = _read(out)
    assert doc["arm"] == "control" and doc["static"] is False and doc["config_patch"] == {}
    assert out.replace("\\", "/").endswith("/hist/NZDUSD_2010-01-04_2010-01-06.json.gz"), out


def test_e_static_keeps_an_explicit_patch_and_arm(engine):
    R = engine.R
    out = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None, config_patch={"grid_step_base": 40}, arm="mine", sub="pool", static=True)
    kw = engine.calls[-1]
    assert kw["config_patch"] == {"grid_step_base": 40, "use_adx_gate": False} and kw["force_static"] is True, kw
    doc = _read(out)
    assert doc["arm"] == "mine" and doc["config_patch"] == {"grid_step_base": 40, "use_adx_gate": False}


def test_e_the_caller_patch_is_not_mutated(engine):
    R = engine.R
    mine = {"grid_step_base": 40}
    R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None, config_patch=mine, arm="mine", sub="pool", static=True)
    assert mine == {"grid_step_base": 40}
