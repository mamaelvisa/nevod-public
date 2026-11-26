# -*- coding: utf-8 -*-
"""dw-11 (cloud brief dw-11-fix-floor-instruments, 02.10.2026): the t485 run
store - items M5 (resume by file name), M8 (two champion resolvers) and L11
(a re-run overwrote the evidence) of the dw-03 review.

Hermetic: the engine, the tape gates and the champion registries are replaced
by stubs (sys.modules / monkeypatch); the documents are seeded synthetic legs.
Every test here was RED on master d8296af.

    python -X utf8 -m pytest tests/test_dw11_run_store.py -q -p no:cacheprovider
"""
import gzip
import json
import os
import random
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

H = 3600
CHAMP = ("CAT_EFFECTIVE", "aaaaaaaa")          # what t215_realmoney.champion_of resolves (the patch base)
OTHER = ("CAT_T463", "bbbbbbbb")               # what t470_tape_overlap.champion resolved on master


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(doc, f)


def _read(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _curves(seed, n=48):
    rng = random.Random(seed)
    ep = [1262563200 + H * i for i in range(n)]                          # 2010-01-04 00:00, a Monday
    side = lambda: [-round(rng.uniform(0, 100), 2) for _ in range(n)]   # noqa: E731
    lf, sf = side(), side()
    mg = [10.0] * n
    return {"long": {"hour_epoch": ep, "floating_close": lf, "floating_min": lf, "margin_close": mg},
            "short": {"hour_epoch": ep, "floating_close": sf, "floating_min": sf, "margin_close": mg}}


@pytest.fixture
def engine(monkeypatch, tmp_path):
    """t485.run_history with the engine stubbed: records every run_fixed_pass call; `engine.seed` picks the curves of the next run."""
    import t485_reserve as R
    import t215_realmoney as rm
    monkeypatch.setattr(R, "HIST_DIR", str(tmp_path / "hist"))
    monkeypatch.setattr(R, "ensure_signed", lambda *a, **k: "tape.parquet")
    monkeypatch.setattr(rm, "champion_of", lambda sym, root=None: {"symbol": sym, "catalog": CHAMP[0], "run_id": CHAMP[1] + "-full-id", "source": ""})
    state = types.SimpleNamespace(calls=[], seed=1)

    def run_fixed_pass(catalog, rid, sym, dep, mode, **kw):
        state.calls.append({"catalog": catalog.root, "rid": rid, "patch": kw.get("config_patch")})
        return {"hourly_curves": _curves(state.seed), "cycles": []}

    class RunCatalog:
        def __init__(self, root):
            self.root = root
    fakes = {
        "t470_gauntlet": types.SimpleNamespace(ensure_bars=lambda *a, **k: None, ensure_window=lambda *a, **k: None),
        "t470_history": types.SimpleNamespace(GRACE_DAYS=21, conv_pair=lambda sym: None, CACHE=str(tmp_path / "cache")),
        "t470_tape_overlap": types.SimpleNamespace(champion=lambda sym: OTHER),
        "run_fixed_pass": types.SimpleNamespace(run_fixed_pass=run_fixed_pass),
        "python_bridge.catalog.store": types.SimpleNamespace(RunCatalog=RunCatalog),
    }
    for k, v in fakes.items():
        monkeypatch.setitem(sys.modules, k, v)
    state.R = R
    return state


# --- M8: one champion resolver ---------------------------------------------------

def test_m8_run_history_runs_the_champion_the_patch_was_computed_against(engine):
    R = engine.R
    out = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None, config_patch={"grid_step_base": 40}, arm="c1", sub="pool")
    call = engine.calls[-1]
    assert os.path.basename(call["catalog"]) == CHAMP[0] and call["rid"] == CHAMP[1], call      # master: the t463 card
    doc = _read(out)
    assert (doc["catalog"], doc["run_id"]) == CHAMP


# --- L11: a re-run never overwrites the saved document ---------------------------

def test_l11_run_history_writes_a_rerun_beside_the_old_document(engine):
    R = engine.R
    p1 = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None)
    first = _read(p1)
    engine.seed = 2
    p2 = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None)
    assert p2 != p1, "master: the re-run replaced the old document in place"
    assert _read(p1) == first
    assert not p2.endswith(".json.gz"), p2                             # never read as one more segment by load_history's glob
    assert list(R.load_history(["NZDUSD"])) == ["NZDUSD"] and len(R.load_history(["NZDUSD"])["NZDUSD"]) == 1


def test_l11_rerun_history_keeps_the_evidence_on_a_divergence(engine, monkeypatch):
    import t508_floor_levers as T
    R = engine.R
    monkeypatch.setattr(T, "HIST_DIR", R.HIST_DIR)
    p = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None)
    old = _read(p)
    engine.seed = 99                                                   # the engine "changed": different numbers
    res = T.rerun_history(["NZDUSD"], log=lambda m: None)
    assert res == [("NZDUSD", ("2010-01-04", "2010-01-06"), False)]
    assert _read(p) == old, "master: the РАЗОШЛОСЬ verdict destroyed its own evidence"
    besides = [f for f in os.listdir(os.path.dirname(p)) if f.startswith(os.path.basename(p) + ".rerun")]
    assert len(besides) == 1


def test_l11_rerun_history_replaces_on_a_match(engine, monkeypatch):
    import t508_floor_levers as T
    R = engine.R
    monkeypatch.setattr(T, "HIST_DIR", R.HIST_DIR)
    p = R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None)
    res = T.rerun_history(["NZDUSD"], log=lambda m: None)              # same seed: same numbers
    assert res == [("NZDUSD", ("2010-01-04", "2010-01-06"), True)]
    assert sorted(os.listdir(os.path.dirname(p))) == [os.path.basename(p)]


# --- M5: resume compares the document, not the file name -------------------------

def _old_doc(patch, champ=CHAMP):
    return {"arm": "c_402c713f", "catalog": champ[0], "run_id": champ[1], "config_patch": patch,
            "leg": {"hours": [[0, 0.0, 0.0]], "cycles": []}}


def test_m5_t509_run_one_reruns_a_document_of_an_old_patch(engine, monkeypatch):
    """The review's R5: run_one returned a document with grid_step_base 25 for a candidate whose patch is 40, and ran nothing."""
    import t509_rank_transfer as K
    monkeypatch.setattr(K, "load_cands", lambda sym: {"patch": {"c_402c713f": {"grid_step_base": 40}}})
    p = K.run_path("NZDUSD", "early", "c_402c713f")
    _write(p, _old_doc({"grid_step_base": 25}))
    ran = []
    monkeypatch.setattr(engine.R, "run_history", lambda *a, **k: ran.append(k.get("config_patch")) or "NEW")
    got = K.run_one("NZDUSD", "early", "c_402c713f", log=lambda m: None)
    assert got == "NEW" and ran == [{"grid_step_base": 40}], (got, ran)
    stale = [f for f in os.listdir(os.path.dirname(p)) if ".stale" in f]
    assert len(stale) == 1 and _read(os.path.join(os.path.dirname(p), stale[0]))["config_patch"] == {"grid_step_base": 25}   # moved aside, not lost


def test_m5_t509_run_one_reuses_a_matching_document(engine, monkeypatch):
    import t509_rank_transfer as K
    monkeypatch.setattr(K, "load_cands", lambda sym: {"patch": {"c_402c713f": {"grid_step_base": 40}}})
    p = K.run_path("NZDUSD", "early", "c_402c713f")
    _write(p, _old_doc({"grid_step_base": 40}))
    monkeypatch.setattr(engine.R, "run_history", lambda *a, **k: pytest.fail("a matching document must be reused"))
    assert K.run_one("NZDUSD", "early", "c_402c713f", log=lambda m: None) == p


def test_m5_t509_run_one_reruns_a_document_of_another_champion(engine, monkeypatch):
    import t509_rank_transfer as K
    monkeypatch.setattr(K, "load_cands", lambda sym: {"patch": {"c_402c713f": {"grid_step_base": 40}}})
    p = K.run_path("NZDUSD", "early", "c_402c713f")
    _write(p, _old_doc({"grid_step_base": 40}, champ=OTHER))
    ran = []
    monkeypatch.setattr(engine.R, "run_history", lambda *a, **k: ran.append(1) or "NEW")
    assert K.run_one("NZDUSD", "early", "c_402c713f", log=lambda m: None) == "NEW" and ran == [1]


def test_m5_t509_run_pair_counts_a_stale_document_as_todo(engine, monkeypatch):
    import t509_rank_transfer as K
    rng = random.Random(41)
    names = ["c_%02d" % i for i in range(6)]
    patches = {nm: {"grid_step_base": rng.randint(10, 60)} for nm in names}
    monkeypatch.setattr(K, "load_cands", lambda sym: {"chosen": ["champion"] + names, "patch": patches})
    monkeypatch.setattr(K, "yielding", lambda *a, **k: False)
    stale = set(rng.sample(names, 3))
    for nm in names:
        p = patches[nm] if nm not in stale else {"grid_step_base": patches[nm]["grid_step_base"] + 1}
        _write(K.run_path("NZDUSD", "early", nm), _old_doc(p))
    started = []

    class Done:
        def poll(self):
            return 0
    K.run_pair("NZDUSD", ["early"], workers=8, log=lambda m: None, starter=lambda e, nm: started.append(nm) or Done(),
               poll=0, sleep=lambda s: None, avail=lambda: 1e12, expected=lambda s, e: 0.0)
    assert set(started) == stale, (started, stale)                     # master: nothing started


def test_m5_t514_run_one_reruns_a_redefined_arm(engine, monkeypatch):
    import t514_lever_tournament as L
    monkeypatch.setattr(L, "champion_card_config", lambda sym: {"max_spread": 50})
    monkeypatch.setattr(L, "windows_for", lambda sym, era: {})
    monkeypatch.setattr(L, "patch_for", lambda arm, cfg, win: {"riskoff_cap": 3})       # the arm's CURRENT definition
    monkeypatch.setattr(L, "config_problems", lambda sym, cfg: [])
    p = L.run_path("NZDUSD", "early", "cap")
    _write(p, _old_doc({"riskoff_cap": 5}))                            # left by the arm's old definition
    ran = []
    monkeypatch.setattr(engine.R, "run_history", lambda *a, **k: ran.append(k.get("config_patch")) or "NEW")
    assert L.run_one("NZDUSD", "early", "cap", log=lambda m: None) == "NEW" and ran == [{"riskoff_cap": 3}]


def test_m5_t514_run_pair_counts_a_stale_document_as_todo(engine, monkeypatch, tmp_path):
    import subprocess
    import t509_rank_transfer as K
    import t514_lever_tournament as L
    monkeypatch.setattr(L, "STORE", str(tmp_path / "t514"))
    monkeypatch.setattr(L, "champion_card_config", lambda sym: {})
    monkeypatch.setattr(L, "windows_for", lambda sym, era: {})
    defs = {"a1": {"x": 1}, "a2": {"x": 2}, "a3": {"x": 3}}
    monkeypatch.setattr(L, "patch_for", lambda arm, cfg, win: defs[arm])
    monkeypatch.setattr(L, "skip_reason", lambda *a, **k: None)
    monkeypatch.setattr(K, "yielding", lambda *a, **k: False)
    monkeypatch.setattr(K, "mem_ok", lambda *a, **k: True)
    monkeypatch.setattr(K, "expected_peak_mb", lambda *a, **k: 0.0)
    _write(L.run_path("NZDUSD", "early", "a1"), _old_doc({"x": 1}))
    _write(L.run_path("NZDUSD", "early", "a2"), _old_doc({"x": 7}))    # stale
    started = []

    class Done:
        def poll(self):
            return 0
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: started.append(cmd[-1]) or Done())
    L.run_pair("NZDUSD", ["early"], ["a1", "a2", "a3"], workers=8, log=lambda m: None, poll=0, sleep=lambda s: None)
    assert sorted(started) == ["a2", "a3"], started                    # master: a2 was "done" by its name


def test_m5_t508_common_runs_resumes_by_content(engine, monkeypatch):
    import t508_floor_levers as T
    R = engine.R
    d0, d1 = T.COMMON_ERA["early"]
    monkeypatch.setattr(T, "era_docs", lambda sym, wc=False: [])
    monkeypatch.setattr(T, "_era_pick", lambda docs: {})
    p = R.hist_path("NZDUSD", d0, d1, sub="common")
    _write(p, _old_doc({}, champ=OTHER))                               # a common run of the previous champion
    ran = []
    monkeypatch.setattr(R, "run_history", lambda *a, **k: ran.append(1) or "NEW")
    assert T.common_runs("early", ["NZDUSD"], log=lambda m: None) == ["NEW"] and ran == [1]


def test_m5_stale_reason_names_the_field():
    import t485_reserve as R
    want = {"catalog": "C", "run_id": "12345678", "config_patch": {"a": 1, "b": [1, 2]}}
    assert R.stale_reason({"catalog": "C", "run_id": "12345678-long", "config_patch": {"b": [1, 2], "a": 1.0}}, want) is None
    assert R.stale_reason({"catalog": "C", "run_id": "12345678", "config_patch": {"a": 2, "b": [1, 2]}}, want).startswith("config_patch")
    assert R.stale_reason({"catalog": "D", "run_id": "12345678", "config_patch": want["config_patch"]}, want).startswith("catalog")
    assert R.stale_reason({"config_patch": want["config_patch"]}, want).startswith("catalog")
