# -*- coding: utf-8 -*-
"""dw-09: seeded tests of the PURE parts of scripts/t517_depth_search.py (collapsed, judged, search_cell with fake ev/run, profile summary, safe_common).

ARMS / DEPTH membership of t514 is NOT pinned (T-517 edits it): the tests use K.DEPTH / KS / ARM_OF as declared.
"""
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t514_lever_tournament as K  # noqa: E402
import t517_depth_search as D  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)


def mk(y, fl, inc=10.0, tr=100):
    return {"yearly": y, "floor": fl, "income": inc, "trades": tr, "years": 1.0, "fires": None, "leaks": None}


def pre_registered(m, c):
    """The definition of docs/tasks.yaml T-517 accept 1, restated from the module docstring, independent of the implementation:
    verdict 'loss' AND (ratio change <= -30% OR floor change >= +30%)."""
    if K.verdict(c["yearly"], m["yearly"]) != "loss":
        return False
    floor_up = c["floor"] > 0 and (m["floor"] - c["floor"]) / c["floor"] >= 0.30
    ratio_down = bool(c["yearly"]) and c["yearly"] > 0 and m["yearly"] is not None and (m["yearly"] / c["yearly"] - 1.0) <= -0.30
    return floor_up or ratio_down


def test_constants_are_the_pre_registered_ones():
    assert D.COLLAPSE_RATIO == -0.30 and D.COLLAPSE_FLOOR == 0.30 and D.STOP_AFTER == 2


def test_collapsed_hand_cases():
    c = mk(1.0, 100.0)
    assert D.collapsed(mk(0.6, 100.0), c)                                      # ratio -40%, loss
    assert D.collapsed(mk(0.9, 140.0), c)                                      # mild loss but floor +40%
    assert D.collapsed(mk(0.7, 100.0), c)                                      # ratio exactly -30%: collapses
    assert D.collapsed(mk(0.985, 130.0), c) is False                            # floor +30% but ratio within the 2% tie: not a 'loss' -> no collapse
    assert not D.collapsed(mk(0.93, 100.0), c)                                 # a loss, but neither threshold
    assert not D.collapsed(mk(1.01, 100.0), c) and not D.collapsed(mk(1.5, 100.0), c)
    assert not D.collapsed(mk(1.5, 300.0), c)                                  # floor tripled but the ratio WON: not a loss
    assert not D.collapsed(mk(None, 500.0), c)                                 # no ratio in the arm: verdict None
    assert not D.collapsed(mk(0.7, 100.0), mk(None, 0.0))                      # no ratio in the control
    assert not D.collapsed(mk(0.5, 50.0), mk(-0.01, 100.0))
    assert D.collapsed(mk(0.9, 130.0), c) and not D.collapsed(mk(0.9, 129.9), c)


def test_collapsed_equals_pre_registered_definition_seeded():
    rng = random.Random(517)
    n_true = 0
    for _ in range(4000):
        c = mk(rng.choice([None, 0.0, -0.5, rng.uniform(0.05, 3)]), rng.choice([0.0, rng.uniform(10, 300)]))
        m = mk(rng.choice([None, 0.0, -0.2, rng.uniform(0.01, 4)]), rng.uniform(1, 500))
        got = D.collapsed(m, c)
        assert got == pre_registered(m, c), (m, c)
        n_true += got
    assert 100 < n_true < 3900                                                  # the generator exercises both branches


def test_collapsed_edges_just_inside_and_outside():
    c = mk(1.0, 100.0)
    for fl, want in ((129.0, False), (131.0, True)):
        assert D.collapsed(mk(0.9, fl), c) is want
    for y, want in ((0.71, False), (0.69, True)):
        assert D.collapsed(mk(y, 100.0), c) is want


def test_judged_fields():
    c = mk(1.0, 100.0, inc=20.0, tr=100)
    j = D.judged(mk(0.6, 150.0, inc=12.0, tr=50), c)
    assert j["collapsed"] is True and j["verdict"] == "loss"
    assert j["d_ratio"] == pytest.approx(-0.4) and j["d_floor"] == pytest.approx(0.5) and j["trades"] == pytest.approx(0.5)
    assert j["yearly"] == 0.6 and j["income"] == 12.0 and j["floor"] == 150.0
    j = D.judged(mk(None, 150.0), mk(None, 0.0, tr=0))
    assert j["d_ratio"] is None and j["d_floor"] is None and j["trades"] is None and j["verdict"] is None and j["collapsed"] is False


def test_arm_of_inverts_depth_and_ks_are_known_arms():
    for arm, k in K.DEPTH.items():
        assert D.ARM_OF[k] == arm
    assert set(D.KS) <= set(D.ARM_OF) and list(D.KS) == sorted(D.KS)


# ------------------------------------------------------------------ search_cell

QUIET = lambda *_a, **_k: None          # noqa: E731
ALWAYS = lambda s, e, k: True           # noqa: E731


def _res(collapsed):
    return {"collapsed": collapsed, "verdict": "loss" if collapsed else "win", "d_ratio": -0.5 if collapsed else 0.2, "d_floor": 0.0}


class Fake:
    """docs = {arm: collapsed-bool} already on disk; run() 'creates' the document of an arm from `will` and records the call; rc overrides the return code."""

    def __init__(self, docs=None, will=None, rc=None):
        self.docs = dict(docs or {})
        self.will = dict(will or {})
        self.rc = dict(rc or {})
        self.calls = []

    def ev(self, sym, era, arm):
        return None if arm not in self.docs else _res(self.docs[arm])

    def run(self, sym, era, arm):
        self.calls.append(arm)
        rc = self.rc.get(arm, 0)
        if rc == 0 and arm in self.will:
            self.docs[arm] = self.will[arm]
        return rc


def _arm(k):
    return D.ARM_OF[k]


def _cell(f, binds=ALWAYS):
    return D.search_cell("S", "early", f.ev, f.run, binds, log=QUIET)


def test_search_clean_run_visits_every_depth_in_order():
    f = Fake(will={_arm(k): False for k in D.KS})
    r = _cell(f)
    assert r["first_collapse"] is None and [s["k"] for s in r["steps"]] == list(D.KS) and f.calls == [_arm(k) for k in D.KS]
    assert r["known_cliff"] is None and r["sym"] == "S" and r["era"] == "early"


def test_search_stops_after_two_collapses_in_a_row():
    ks = list(D.KS)
    f = Fake()
    f.will = {_arm(ks[0]): False, _arm(ks[1]): True, _arm(ks[2]): True, _arm(ks[3]): False}
    r = _cell(f)
    assert r["first_collapse"] == ks[1] and [s["k"] for s in r["steps"]] == ks[:3] and f.calls == [_arm(k) for k in ks[:3]]


def test_search_lone_collapse_does_not_stop_and_first_is_kept():
    ks = list(D.KS)
    f = Fake(will={_arm(ks[0]): False, _arm(ks[1]): True, _arm(ks[2]): False, _arm(ks[3]): True})
    r = _cell(f)
    assert r["first_collapse"] == ks[1] and [s["k"] for s in r["steps"]] == ks


def test_search_resumes_from_existing_documents_without_running_them():
    ks = list(D.KS)
    # the first collapse and its successor are already on disk: no run at all, the cell stops after them
    f = Fake(docs={_arm(ks[0]): False, _arm(ks[1]): True, _arm(ks[2]): True})
    r = _cell(f)
    assert f.calls == [_arm(ks[0]), _arm(ks[1]), _arm(ks[2])]                   # run() is asked, but the real run_arm answers 0 at once for an existing document (see below)
    assert r["first_collapse"] == ks[1] and [s["k"] for s in r["steps"]] == ks[:3]
    assert all("failed" not in s for s in r["steps"])


def test_run_arm_does_not_rerun_an_existing_document(tmp_path, monkeypatch):
    p = tmp_path / "doc.json.gz"
    p.write_bytes(b"x")
    monkeypatch.setattr(K, "run_path", lambda sym, era, arm: str(p))

    def boom(*a, **k):
        raise AssertionError("a subprocess was started for an existing document")
    monkeypatch.setattr(D.subprocess, "call", boom)
    assert D.run_arm("S", "early", "cap4", log=QUIET) == 0


def test_search_known_cliff_means_no_run_and_no_steps():
    for known in (1, 2, 3):
        def ev(sym, era, arm, known=known):
            k = K.DEPTH[arm]
            return _res(True) if k == known else (_res(False) if k < 4 else None)
        calls = []
        r = D.search_cell("S", "early", ev, lambda *a: calls.append(a) or 0, ALWAYS, log=QUIET)
        # the cap, cap2, cap3 are scanned in order: the FIRST collapsed one is the known cliff
        assert r["known_cliff"] == known and r["first_collapse"] == known and r["steps"] == [] and calls == []


def test_known_cliff_none_when_no_shallow_arm_collapsed():
    assert D.known_cliff("S", "early", lambda s, e, a: _res(False) if K.DEPTH[a] < 4 else None) is None
    assert D.known_cliff("S", "early", lambda s, e, a: None) is None


def test_search_skips_non_binding_caps_and_resets_the_streak():
    ks = list(D.KS)
    f = Fake(will={_arm(k): True for k in ks})
    binds = lambda s, e, k: k != ks[1]          # noqa: E731
    r = _cell(f, binds)
    steps = r["steps"]
    assert steps[1] == {"k": ks[1], "arm": _arm(ks[1]), "skipped": "потолок не связывает"}
    assert _arm(ks[1]) not in f.calls                                            # a non-binding arm is never run
    # collapse at ks[0], skip ks[1] (streak reset), collapse at ks[2] (streak 1), collapse at ks[3] (streak 2) -> all four visited, then stop
    assert [s["k"] for s in steps] == ks and r["first_collapse"] == ks[0]
    f = Fake(will={_arm(k): True for k in ks})
    r = _cell(f, lambda s, e, k: k not in (ks[1],))
    assert f.calls == [_arm(ks[0]), _arm(ks[2]), _arm(ks[3])]
    # nothing binds anywhere: no run, no collapse, every step is a skip
    f = Fake()
    r = _cell(f, lambda s, e, k: False)
    assert f.calls == [] and r["first_collapse"] is None and all("skipped" in s for s in r["steps"]) and len(r["steps"]) == len(ks)


def test_search_failed_run_stops_the_cell():
    ks = list(D.KS)
    f = Fake(will={_arm(k): False for k in ks}, rc={_arm(ks[1]): 5})
    r = _cell(f)
    assert [s.get("failed") for s in r["steps"]][-1] == 5 and [s["k"] for s in r["steps"]] == ks[:2] and f.calls == [_arm(ks[0]), _arm(ks[1])]
    # rc 0 but no document: also a failed step with the code 0, and the cell stops
    f = Fake(will={_arm(ks[0]): False})
    r = _cell(f)
    assert r["steps"][-1] == {"k": ks[1], "arm": _arm(ks[1]), "failed": 0} and len(r["steps"]) == 2


def test_search_default_binds_goes_through_cap_binds(monkeypatch):
    seen = []
    monkeypatch.setattr(K, "champion_card_config", lambda sym: {"cfg": sym})
    monkeypatch.setattr(K, "cap_binds", lambda sym, era, cfg, k: seen.append((sym, era, cfg, k)) or False)
    f = Fake()
    r = D.search_cell("S", "mid", f.ev, f.run, None, log=QUIET)
    assert [x[3] for x in seen] == list(D.KS) and all(x[:3] == ("S", "mid", {"cfg": "S"}) for x in seen)
    assert f.calls == [] and r["first_collapse"] is None


def test_search_property_seeded_streak_and_first_collapse():
    rng = random.Random(1002)
    ks = list(D.KS)
    for _ in range(200):
        flags = [rng.choice([False, True, None]) for _ in ks]                    # None = does not bind
        f = Fake(will={_arm(k): fl for k, fl in zip(ks, flags) if fl is not None})
        binds = lambda s, e, k, flags=flags: flags[ks.index(k)] is not None      # noqa: E731
        r = _cell(f, binds)
        visited = [s for s in r["steps"]]
        # replay the rule independently
        streak, first, exp = 0, None, []
        for k, fl in zip(ks, flags):
            if fl is None:
                exp.append(k)
                streak = 0
                continue
            exp.append(k)
            streak = streak + 1 if fl else 0
            first = k if (fl and first is None) else first
            if streak >= D.STOP_AFTER:
                break
        assert [s["k"] for s in visited] == exp and r["first_collapse"] == first


# ------------------------------------------------------------------ profile summary and the safe common depth

def pr_of(spec):
    """{k: (collapsed, d_ratio)} -> the judged-cell dicts."""
    return {k: {"collapsed": c, "d_ratio": d} for k, (c, d) in spec.items()}


def test_summarize_profile_cases():
    pr = pr_of({1: (False, 0.04), 2: (False, 0.06), 3: (False, 0.10), 4: (True, -0.4)})
    s = D.summarize_profile(pr)
    assert (s["first_collapse"], s["last_safe"], s["best"], s["deepest"]) == (4, 3, 3, 4) and s["best_gain"] == 0.10 and s["rises_to_cliff"] is True
    s = D.summarize_profile(pr_of({1: (False, 0.04), 2: (False, 0.05)}))
    assert s["first_collapse"] is None and s["last_safe"] == 2 and s["deepest"] == 2 and s["best"] == 2
    s = D.summarize_profile({})
    assert s == {"first_collapse": None, "last_safe": None, "best": None, "best_gain": None, "deepest": None, "rises_to_cliff": False, "unjudged": False}
    s = D.summarize_profile(pr_of({1: (True, -0.5), 2: (True, -0.6)}))
    assert s["first_collapse"] == 1 and s["last_safe"] is None and s["best"] is None and s["rises_to_cliff"] is False
    # the ratio falls from the best safe depth by more than the tie: the profile does not rise to the cliff
    s = D.summarize_profile(pr_of({1: (False, 0.10), 2: (False, 0.02), 3: (True, -0.4)}))
    assert s["best"] == 1 and s["last_safe"] == 2 and s["rises_to_cliff"] is False
    # a depth with no ratio is a safe depth but never the best
    s = D.summarize_profile(pr_of({1: (False, None), 2: (False, 0.03)}))
    assert s["best"] == 2 and s["last_safe"] == 2


def test_safe_common_cases():
    sm = lambda fc, deepest: {"first_collapse": fc, "deepest": deepest}      # noqa: E731
    assert D.safe_common({"early": sm(4, 6), "mid": sm(None, 2)}) == 2
    assert D.safe_common({"early": sm(4, 6), "mid": sm(7, 7)}) == 3          # min over eras of (first collapse - 1)
    assert D.safe_common({"early": sm(None, 7), "mid": sm(None, 5)}) == 5    # no collapse: counts at the deepest probed depth
    assert D.safe_common({"early": sm(1, 3)}) == 0                           # a collapse at the first depth: nothing is safe
    assert D.safe_common({"early": sm(None, None), "mid": sm(None, None)}) is None
    assert D.safe_common({}) is None
    assert D.safe_common({"early": sm(None, None), "mid": sm(3, 4)}) == 2    # an era with nothing probed does not drag the minimum to 0


def test_safe_common_property_seeded():
    rng = random.Random(7)
    for _ in range(300):
        eras = {}
        for e in ("early", "mid", "ours"):
            if rng.random() < 0.8:
                deepest = rng.choice([None] + list(range(1, 8)))
                fc = rng.choice([None] + list(range(1, 8)))
                eras[e] = {"first_collapse": fc, "deepest": deepest}
        vals = [(s["first_collapse"] - 1) if s["first_collapse"] is not None else s["deepest"] for s in eras.values()]
        vals = [v for v in vals if v is not None]
        assert D.safe_common(eras) == (min(vals) if vals else None)
        # permutation of the eras does not change it
        assert D.safe_common(dict(reversed(list(eras.items())))) == D.safe_common(eras)


def test_profile_and_render_roundtrip_smoke():
    judged = {k: {"collapsed": k >= 5, "verdict": "loss" if k >= 5 else "win", "d_ratio": -0.4 if k >= 5 else 0.05 * k, "d_floor": 0.0, "trades": 1.0, "yearly": 1.0, "income": 1.0, "floor": 1.0} for k in range(1, 8)}
    txt = D.render({"S": {"early": judged, "mid": {}, "ours": {}}})
    assert "БЕЗОПАСНАЯ ОБЩАЯ ГЛУБИНА" in txt and "X" in txt
    sums = {e: D.summarize_profile(judged if e == "early" else {}) for e in ("early", "mid", "ours")}
    assert D.safe_common(sums) == 4
