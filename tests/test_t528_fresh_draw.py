# -*- coding: utf-8 -*-
"""T-528 stage 0b (04.10.2026): the FRESH wide random candidate source of scripts/t509_rank_transfer.py.

Stage 0b of the whole-history campaign (docs/reports/cloud_dn-05-campaign-design.md, 3.4-3.7, finding F7) re-runs the T-509 pre-check on a fresh set of N configs drawn uniformly from the whole band of
the campaign's geometry, instead of the passport-gated pool of T-215. These tests pin what that set must be: the same set for the same seed and a different one for another, exactly N candidates with
names that can never be a pool name, every drawn value inside the declared band (the take from its floor), nothing outside the sixteen drawn fields moved, a document the farm table, the run launcher
and the report read as they read the pool's - and, as the other half, that the DEFAULT path (--source pool, no flag at all) is the old path word for word.

Hermetic: the champion registry, the card store and the passport judge are stubs, the engine and the farm are never started.

    python -X utf8 -m pytest tests/test_t528_fresh_draw.py -q -p no:cacheprovider
"""
import dataclasses
import hashlib
import json
import os
import subprocess
import sys

import pytest

from conftest import requires_data

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard

#: the declared bands of the sixteen drawn fields (design dn-05 3.1; config.SEARCH_BANDS FX, LADDER_BANDS and the sane multi_lots_factor band). A band edit is a comparability break between
#: campaigns (config.py, band epochs): if one of these literals ever needs to change, the fresh set of stage 0b is no longer the set the design describes and the change must be a decision.
BANDS = {"grid_step_base_pips": (2, 50), "take_proffit_base_pips": (5, 40), "multi_lots_factor_base": (1.0, 2.5), "mult_stop_base": (0, 37), "mult_start_base": (2, 8),
         "grid_level2_start_base": (0, 15), "multi_lots_level2_start_base": (0, 14), "multi_lots_level2_corr_base": (0.0, 0.05)}
#: the fields whose top is the side's max_open_orders when that is lower (the coupled rules of search_space.suggest_config)
CAPPED = ("mult_stop_base", "mult_start_base", "grid_level2_start_base", "multi_lots_level2_start_base")


@pytest.fixture(scope="module")
def K():
    import t509_rank_transfer as mod
    return mod


@pytest.fixture(scope="module")
def base():
    from python_bridge.config import SupervisorConfig
    return SupervisorConfig(symbol="EURUSD")


def _band(field):
    return BANDS[field[:-4] if field.endswith("_buy") else field[:-5]]


def _tp_values(patches):
    return [v for p in patches for f, v in p.items() if f.startswith("take_proffit_base_pips_")]


# --- the draw ---------------------------------------------------------------------------------

def test_the_same_seed_gives_the_same_set(K, base):
    assert K.fresh_draw(base, "EURUSD", 15, 1004) == K.fresh_draw(base, "EURUSD", 15, 1004)


def test_the_set_does_not_depend_on_the_interpreter_hash_seed(K, base):
    """Names and patches must be reproducible across processes: a set (or a dict order) leaking into the draw would make a re-run of --candidates another set under the same seed."""
    here = json.loads(json.dumps(K.fresh_draw(base, "EURUSD", 8, 1004)["patch"], sort_keys=True))
    code = ("import sys, json; sys.path.insert(0, %r); sys.path.insert(0, %r); import t509_rank_transfer as K; from python_bridge.config import SupervisorConfig; "
            "d = K.fresh_draw(SupervisorConfig(symbol='EURUSD'), 'EURUSD', 8, 1004); print(json.dumps(d['patch'], sort_keys=True))" % (ROOT, os.path.join(ROOT, "scripts")))
    for hs in ("1", "424242"):
        out = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONHASHSEED=hs), timeout=180)
        assert out.returncode == 0, out.stderr[-500:]
        assert json.loads(out.stdout.strip().splitlines()[-1]) == here


def test_distinct_seeds_give_distinct_sets(K, base):
    sets = [K.fresh_draw(base, "EURUSD", 12, s) for s in (1, 2, 3, 1004, 1005)]
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            assert not set(sets[i]["names"]) & set(sets[j]["names"]), (i, j)
            assert sets[i]["patch"] != sets[j]["patch"]


def test_the_symbol_is_part_of_the_draw(K, base):
    assert list(K.fresh_draw(base, "USDJPY", 10, 1004)["patch"].values()) != list(K.fresh_draw(base, "NZDCHF", 10, 1004)["patch"].values())


@pytest.mark.parametrize("n", [1, 7, 60])
def test_n_is_respected(K, base, n):
    d = K.fresh_draw(base, "EURUSD", n, 1004)
    assert len(d["names"]) == n == len(set(d["names"])) == len(d["patch"]) and list(d["patch"]) == d["names"]


def test_the_first_n_of_a_longer_draw_are_the_shorter_draw(K, base):
    assert K.fresh_draw(base, "EURUSD", 60, 1004)["names"][:25] == K.fresh_draw(base, "EURUSD", 25, 1004)["names"]


def test_names_are_unique_and_can_never_be_a_pool_name(K, base):
    d = K.fresh_draw(base, "EURUSD", 300, 1004)
    assert len(set(d["names"])) == 300
    assert K.name_of("C:/x/EURCAD_NA_NA_NA_BS_402c713f.json.gz") == "c_402c713f"          # the pool's naming: c_<hash of the campaign card>
    for nm in d["names"]:
        assert nm.startswith("f_") and len(nm) == 10 and not nm.startswith("c_") and int(nm[2:], 16) >= 0
        assert nm == K.fresh_name("EURUSD", d["patch"][nm])


def test_the_name_follows_the_content_not_the_order(K):
    assert K.fresh_name("EURUSD", {"a": 1, "b": 2.5}) == K.fresh_name("EURUSD", {"b": 2.5, "a": 1})
    assert K.fresh_name("EURUSD", {"a": 1}) != K.fresh_name("EURUSD", {"a": 2}) and K.fresh_name("EURUSD", {"a": 1}) != K.fresh_name("USDJPY", {"a": 1})


def test_the_declared_bands_are_the_designs(K, base):
    bd = K.fresh_bounds("EURUSD", base)
    assert sorted(bd) == sorted(K.FRESH_FIELDS) and len(bd) == 16
    for f, (lo, hi) in bd.items():
        assert (lo, hi) == _band(f), (f, lo, hi)


def test_every_value_lies_inside_its_band_and_the_set_is_wide(K, base):
    d = K.fresh_draw(base, "EURUSD", 300, 1004)
    seen = {f: [] for f in K.FRESH_FIELDS}
    for nm in d["names"]:
        cfg = dataclasses.replace(base, **d["patch"][nm])
        for f in K.FRESH_FIELDS:
            v = getattr(cfg, f)
            lo, hi = _band(f)
            assert lo <= v <= hi, (nm, f, v)
            seen[f].append(v)
    for f, vs in seen.items():
        lo, hi = _band(f)
        top = min(hi, getattr(base, "max_open_orders_base_" + f.rsplit("_", 1)[1])) if f.startswith(CAPPED) else hi
        assert min(vs) <= lo + 0.2 * (top - lo) and max(vs) >= lo + 0.8 * (top - lo), (f, min(vs), max(vs), lo, top)       # the whole band is visited, not a corner of it
        assert len(set(vs)) >= min(300, top - lo + 1, 40) // 2, f                                                           # and not a handful of values


def test_the_take_floor_is_the_designs_five_pips_and_a_flag_moves_it(K, base):
    tp = _tp_values(K.fresh_draw(base, "EURUSD", 200, 1004)["patch"].values())
    assert tp and 5 <= min(tp) <= 7 and max(tp) >= 38
    tp20 = _tp_values(K.fresh_draw(base, "EURUSD", 100, 1004, tp_floor=20)["patch"].values())
    assert tp20 and min(tp20) >= 20
    tp2 = _tp_values(K.fresh_draw(base, "EURUSD", 200, 1004, tp_floor=2)["patch"].values())
    assert min(tp2) < 5 and K.fresh_bounds("EURUSD", base, tp_floor=2)["take_proffit_base_pips_sell"] == (2, 40)      # floor 2 is the campaign's own band
    with pytest.raises(SystemExit):
        K.fresh_bounds("EURUSD", base, tp_floor=41)


def test_only_the_sixteen_drawn_fields_move_and_every_config_is_valid(K, base):
    d = K.fresh_draw(base, "EURUSD", 120, 1004)
    other = {f.name: getattr(base, f.name) for f in dataclasses.fields(base) if f.name not in K.FRESH_FIELDS}
    for nm in d["names"]:
        p = d["patch"][nm]
        assert p and set(p) <= set(K.FRESH_FIELDS) and "spread_pad_pips" not in p and "symbol" not in p
        assert all(getattr(base, f) != v for f, v in p.items())                  # the patch holds only what differs from the champion
        cfg = dataclasses.replace(base, **p)
        assert cfg.validate() == [], (nm, cfg.validate())
        assert {f.name: getattr(cfg, f.name) for f in dataclasses.fields(cfg) if f.name not in K.FRESH_FIELDS} == other
        assert cfg.mult_stop_base_buy <= cfg.max_open_orders_base_buy and cfg.mult_stop_base_sell <= cfg.max_open_orders_base_sell      # the sampler's coupled rules hold for every draw
        for side in ("buy", "sell"):
            l2, gl = getattr(cfg, "grid_level2_start_base_" + side), getattr(cfg, "grid_level_base_" + side)
            assert l2 == 0 or l2 > gl


def test_a_draw_validate_refuses_is_drawn_again(K, base, monkeypatch):
    from python_bridge.config import SupervisorConfig
    even = dataclasses.replace(base, grid_step_base_pips_buy=10)                  # the baseline passes the rule below, about half of the draws do not
    monkeypatch.setattr(SupervisorConfig, "validate", lambda self: ["odd step"] if self.grid_step_base_pips_buy % 2 else [])
    d = K.fresh_draw(even, "EURUSD", 20, 1004)
    assert len(d["names"]) == 20 and d["invalid"] > 5 and d["tries"] == d["indices"] + d["invalid"]
    assert all(p.get("grid_step_base_pips_buy", 10) % 2 == 0 for p in d["patch"].values())


def test_a_baseline_that_does_not_validate_stops_the_draw(K, base, monkeypatch):
    from python_bridge.config import SupervisorConfig
    monkeypatch.setattr(SupervisorConfig, "validate", lambda self: ["broken champion"])
    with pytest.raises(SystemExit):
        K.fresh_draw(base, "EURUSD", 3, 1004)


def test_a_set_that_cannot_be_filled_stops_instead_of_looping(K, base, monkeypatch):
    from python_bridge.config import SupervisorConfig
    monkeypatch.setattr(SupervisorConfig, "validate", lambda self: [] if self is base else ["refused"])
    monkeypatch.setattr(K, "FRESH_MAX_TRIES", 1)
    with pytest.raises(SystemExit):
        K.fresh_draw(base, "EURUSD", 1, 1004)


def test_the_uniform_trial_draws_what_a_random_sampler_would(K):
    import random
    t = K._UniformTrial(random.Random(5))
    assert {t.suggest_int("i", 1, 3) for _ in range(400)} == {1, 2, 3}                       # inclusive at both ends
    fl = [t.suggest_float("f", 1.0, 2.5) for _ in range(400)]
    assert min(fl) >= 1.0 and max(fl) <= 2.5 and min(fl) < 1.1 and max(fl) > 2.4
    assert {t.suggest_float("s", 0.0, 0.3, step=0.1) for _ in range(400)} == {0.0, 0.1, 0.2, 0.3}
    assert t.suggest_int("pt", 4, 4) == 4 and t.suggest_categorical("c", ["a", "b"]) in ("a", "b")
    with pytest.raises(ValueError):
        t.suggest_float("f", 1.0, 2.0, log=True)


# --- the document and what reads it -----------------------------------------------------------

def _champ_card(base):
    """A card config the way the T-215 cards carry it: a plain dict of the config fields, the symbol among them, the campaign's pad zero."""
    return dict(dataclasses.asdict(base), symbol="EURUSD", spread_pad_pips=0.0)


def test_the_document_has_the_shape_of_the_pools_and_survives_json(K, base):
    doc = K.fresh_doc("EURUSD", _champ_card(base), 0.3, {"champion": "cfg"}, ("CAT", "abcd1234"), 10, 1004)
    for key in ("symbol", "chosen", "patch", "padded", "champion_padded", "note", "gate_applied", "champion"):         # everything run_one, run_pair, farm_jobs, metrics and report read
        assert key in doc, key
    assert doc["chosen"][0] == "champion" and doc["chosen"][1:] == list(doc["patch"]) == list(doc["padded"]) and len(doc["chosen"]) == 11
    assert doc["gate_applied"] is False and doc["source"] == "fresh" and doc["seed"] == 1004 and doc["tp_floor"] == 5 and doc["fields"] == list(K.FRESH_FIELDS)
    assert doc["champion_ref"] == {"catalog": "CAT", "run_id": "abcd1234"} and doc["bounds"]["take_proffit_base_pips_buy"] == [5, 40] and doc["bounds"]["mult_stop_base_sell"] == [0, 37]
    assert doc["draw"]["invalid"] + 10 <= doc["draw"]["tries"] and doc["coupled_caps"] == {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15}
    assert json.loads(json.dumps(doc)) == doc


def test_a_fresh_candidate_is_dispatched_the_way_a_pool_candidate_is(K, base):
    champ = _champ_card(base)
    champ_padded = dict({k: v for k, v in champ.items() if k != "symbol"}, spread_pad_pips=0.3)
    doc = K.fresh_doc("EURUSD", champ, 0.3, champ_padded, ("CAT", "abcd1234"), 12, 1004)
    jobs = K.farm_jobs(doc)
    assert list(jobs) == ["champion"] + doc["chosen"][1:] and jobs["champion"] == champ_padded
    for nm in doc["chosen"][1:]:
        assert set(jobs[nm]) == set(champ_padded) and "symbol" not in jobs[nm] and jobs[nm]["spread_pad_pips"] == 0.3     # the champion's farm key set, the book pad inside
        assert jobs[nm] == dict(champ_padded, **doc["patch"][nm])                                                         # the champion's farm config with the patch, nothing else
    pool = {"champion_padded": champ_padded, "chosen": ["champion", "c_a"], "padded": {"c_a": dict(champ_padded, grid_step_base_pips_buy=3)}}      # a pool document goes through the same function
    assert set(K.farm_jobs(pool)["c_a"]) == set(jobs[doc["chosen"][1]])


def _stub_registry(monkeypatch, tmp_path, K, champ, ref=("CAT", "abcd1234")):
    """The champion registry, the card store and the book pad as stubs; the candidate store in a temp directory."""
    import t215_realmoney as rm
    import t485_reserve as R
    from python_bridge.catalog import cardfile
    monkeypatch.setattr(K, "STORE", str(tmp_path / "t509"))
    monkeypatch.setattr(rm, "set_profile", lambda p: None)
    monkeypatch.setattr(rm, "champion_of", lambda sym, root=None: {"source": "C:/cards/champ.json.gz", "catalog": ref[0], "run_id": ref[1] + "ffff"})
    monkeypatch.setattr(rm, "book_pad", lambda sym, prof=None: 0.3)
    monkeypatch.setattr(rm, "champion_config", lambda sym, prof=None, root=None: dict({k: v for k, v in champ.items() if k != "symbol"}, spread_pad_pips=0.3))
    monkeypatch.setattr(cardfile, "resolve", lambda s: s)
    monkeypatch.setattr(cardfile, "read_json", lambda p: {"config": dict(champ)})
    monkeypatch.setattr(R, "champion_ref", lambda sym: ref)
    monkeypatch.setattr(R, "HIST_DIR", str(tmp_path / "hist"))
    return rm, R


def test_fresh_pick_writes_its_file_and_the_same_draw_rewrites_it_identically(K, base, monkeypatch, tmp_path):
    _stub_registry(monkeypatch, tmp_path, K, _champ_card(base))
    logs = []
    doc = K.fresh_pick("EURUSD", n=6, seed=11, log=logs.append)
    path = K.cand_path("EURUSD", "fresh")
    assert os.path.basename(path) == "fresh_EURUSD.json" and os.path.exists(path) and not os.path.exists(K.cand_path("EURUSD"))      # the pool's file is not touched
    raw = open(path, "rb").read()
    assert json.loads(raw.decode("utf-8")) == doc and K.load_cands("EURUSD", "fresh") == doc and len(doc["chosen"]) == 7 and len(logs) == 1 and "в файле 7 с чемпионом" in logs[0]
    assert K.fresh_pick("EURUSD", n=6, seed=11, log=lambda m: None) == doc and open(path, "rb").read() == raw                            # idempotent, byte for byte
    longer = K.fresh_pick("EURUSD", n=10, seed=11, log=lambda m: None)                                                                   # a longer N extends the same set
    assert longer["chosen"][:7] == doc["chosen"] and len(longer["chosen"]) == 11
    assert not [f for f in os.listdir(os.path.dirname(path)) if f.endswith(".tmp")]


def test_fresh_pick_never_overwrites_another_draw(K, base, monkeypatch, tmp_path):
    champ = _champ_card(base)
    _stub_registry(monkeypatch, tmp_path, K, champ)
    K.fresh_pick("EURUSD", n=5, seed=11, log=lambda m: None)
    path = K.cand_path("EURUSD", "fresh")
    raw = open(path, "rb").read()
    for kw in ({"seed": 12}, {"tp_floor": 8}):
        with pytest.raises(SystemExit) as e:
            K.fresh_pick("EURUSD", log=lambda m: None, **dict({"n": 5, "seed": 11}, **kw))
        assert "ДРУГОЙ набор" in str(e.value) and open(path, "rb").read() == raw, kw
    _stub_registry(monkeypatch, tmp_path, K, champ, ref=("CAT", "ffffffff"))          # the champion changed: the patches would mean something else
    with pytest.raises(SystemExit) as e:
        K.fresh_pick("EURUSD", n=5, seed=11, log=lambda m: None)
    assert "champion_ref" in str(e.value) and open(path, "rb").read() == raw


def test_run_one_runs_the_patch_of_the_fresh_set(K, base, monkeypatch, tmp_path):
    rm, R = _stub_registry(monkeypatch, tmp_path, K, _champ_card(base))
    doc = K.fresh_pick("EURUSD", n=3, seed=11, log=lambda m: None)
    nm = doc["chosen"][1]
    ran = []
    monkeypatch.setattr(R, "run_history", lambda sym, d0, d1, log=print, config_patch=None, arm="", sub="", enable_swap=True: ran.append((sym, d0, d1, config_patch, arm, sub)) or "OUT")
    assert K.run_one("EURUSD", "early", nm, log=lambda m: None, source="fresh") == "OUT"
    assert ran == [("EURUSD", "2010-05-20", "2014-12-01", doc["patch"][nm], nm, "pool")]
    with pytest.raises(SystemExit):                                              # a pool name is not in the fresh set
        K.run_one("EURUSD", "early", "c_deadbeef", log=lambda m: None, source="fresh")


def test_run_pair_starts_the_children_with_the_source(K, base, monkeypatch, tmp_path):
    _stub_registry(monkeypatch, tmp_path, K, _champ_card(base))
    doc = K.fresh_pick("EURUSD", n=2, seed=11, log=lambda m: None)
    started = []

    class Done:
        def poll(self):
            return 0
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: started.append(list(cmd)) or Done())
    monkeypatch.setattr(K, "yielding", lambda *a, **k: False)
    kw = dict(log=lambda m: None, poll=0, sleep=lambda s: None, avail=lambda: 1e12, expected=lambda s, e: 0.0)
    assert K.run_pair("EURUSD", ["early"], 2, source="fresh", **kw) == 0
    assert all(c[:5] == [sys.executable, "-u", "-X", "utf8", os.path.abspath(K.__file__)] for c in started)
    assert sorted(c[5:] for c in started) == sorted(["--one", "EURUSD", "early", nm, "--source", "fresh"] for nm in doc["chosen"][1:])
    pool = {"chosen": ["champion", "c_a"], "patch": {"c_a": {"grid_step_base_pips_buy": 3}}}          # a pool run: the old command line, no source flag
    monkeypatch.setattr(K, "load_cands", lambda sym: pool)
    started.clear()
    assert K.run_pair("EURUSD", ["early"], 2, **kw) == 0
    assert [c[5:] for c in started] == [["--one", "EURUSD", "early", "c_a"]]


def test_farm_ours_reads_the_fresh_set_into_its_own_catalog_and_study(K, base, monkeypatch, tmp_path):
    import farm_cache_warm as FW
    import python_bridge.fleet_policy as fp
    import python_bridge.study as study
    rm, R = _stub_registry(monkeypatch, tmp_path, K, _champ_card(base))
    monkeypatch.setattr(rm, "flags_for", lambda arm, deposit=90000: ["--flag", arm])
    monkeypatch.setattr(FW, "warm", lambda sym, a, b: (True, []))
    monkeypatch.setattr(fp, "mem_per_worker_for", lambda sym, a, b: 3000.0)
    monkeypatch.setattr(K, "FARM_CATALOG", str(tmp_path / "T509_POOL"))
    monkeypatch.setattr(K, "FARM_CATALOG_FRESH", str(tmp_path / "T528_FRESH"))
    doc = K.fresh_pick("EURUSD", n=4, seed=11, log=lambda m: None)
    seen = []

    def fake_dispatch(name, jobs, sym, d0, d1, flags, cat, **kw):
        seen.append((name, sorted(jobs), sym, d0, d1, flags, cat, kw["allow_local_fallback"]))
        return {k: 1 for k in jobs}, {}
    monkeypatch.setattr(study, "dispatch_configs", fake_dispatch)
    assert K.farm_ours("EURUSD", log=lambda m: None, source="fresh") == 0
    assert seen == [("t528_fresh", sorted(["champion"] + doc["chosen"][1:]), "EURUSD", "2022-06-01", "2026-07-15", ["--flag", "control"], str(tmp_path / "T528_FRESH" / "EURUSD"), False)], seen
    assert os.path.isdir(tmp_path / "T528_FRESH" / "EURUSD") and not os.path.exists(tmp_path / "T509_POOL")                  # the pool's catalog is not touched
    pool = {"champion_padded": {"p": 0}, "chosen": ["champion", "c_a"], "padded": {"c_a": {"p": 1}}}                        # the pool goes where it always went, under its own study name
    monkeypatch.setattr(K, "load_cands", lambda sym: pool)
    seen.clear()
    assert K.farm_ours("EURUSD", log=lambda m: None) == 0
    assert seen[0][0] == "t509_rank_transfer" and seen[0][1] == ["c_a", "champion"] and seen[0][6] == str(tmp_path / "T509_POOL" / "EURUSD"), seen


def test_metrics_of_the_fresh_set_use_their_own_cache_and_catalog(K, base, monkeypatch, tmp_path):
    import t508_floor_levers as T
    from python_bridge.catalog import cardfile
    rm, R = _stub_registry(monkeypatch, tmp_path, K, _champ_card(base))
    monkeypatch.setattr(K, "FARM_CATALOG", str(tmp_path / "T509_POOL"))
    monkeypatch.setattr(K, "FARM_CATALOG_FRESH", str(tmp_path / "T528_FRESH"))
    doc = K.fresh_pick("EURUSD", n=2, seed=11, log=lambda m: None)
    a, b = doc["chosen"][1:]
    for era in ("early", "mid"):                                                 # the era documents of the first candidate exist, the second one's do not
        p = K.run_path("EURUSD", era, a)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(b"x")
    os.makedirs(tmp_path / "T528_FRESH" / "EURUSD")
    open(tmp_path / "T528_FRESH" / "EURUSD" / (a + ".json"), "wb").write(b"x")
    os.makedirs(tmp_path / "T509_POOL" / "EURUSD")
    open(tmp_path / "T509_POOL" / "EURUSD" / (b + ".json"), "wb").write(b"x")       # a card of the second candidate in the POOL catalog must not be read for the fresh set
    monkeypatch.setattr(T, "era_docs", lambda sym, with_cards=True: [])
    monkeypatch.setattr(K, "_load_gz", lambda p: {"gz": p})
    monkeypatch.setattr(K, "_metric", lambda doc, a_, b_: {"yearly": 0.5, "income": 1.0, "floor": 2.0, "trades": 3})
    monkeypatch.setattr(T, "_doc_of_card", lambda c, p="": {"card": p})
    monkeypatch.setattr(cardfile, "read_json", lambda p: {"p": p})
    t = K.metrics("EURUSD", log=lambda m: None, source="fresh")
    assert sorted(t[a]) == ["early", "mid", "ours"] and t[b] == {} and t["champion"] == {}, t
    assert os.path.exists(K.cache_path("EURUSD", "fresh")) and not os.path.exists(K.cache_path("EURUSD")) and os.path.basename(K.cache_path("EURUSD", "fresh")) == "metrics_fresh_EURUSD.json"
    assert K.cache_load("EURUSD") == {} and set(K.cache_load("EURUSD", "fresh")) == {"%s|early|%d|%d" % (a, T._ep("2010-05-20"), T._ep("2014-12-01")),
                                                                                      "%s|mid|%d|%d" % (a, T._ep("2015-01-20"), T._ep("2022-05-01")),
                                                                                      "%s|ours|%d|%d" % (a, T._ep("2022-06-01"), T._ep("2026-07-15"))}


# --- the default path is the old path ---------------------------------------------------------

def _recorders(K, monkeypatch):
    """main() with every driver replaced by a recorder: {name: (args, kwargs)} of the call it made."""
    calls = {}
    returns = {"pick": None, "fresh_pick": None, "run_one": None, "run_pair": 0, "farm_ours": 0, "mini": 0, "report": "TEXT"}

    def make(name):
        def fake(*a, **k):
            calls[name] = (a, k)
            return returns[name]
        return fake
    for name in returns:
        monkeypatch.setattr(K, name, make(name))
    return calls


def test_the_default_command_line_makes_the_old_calls(K, monkeypatch, tmp_path):
    calls = _recorders(K, monkeypatch)
    assert K.main(["--candidates", "eurcad"]) == 0 and calls.pop("pick") == (("EURCAD", 30, 120), {})            # the old defaults: 30 candidates out of 120 judged
    assert K.main(["--candidates", "x", "--n", "7", "--sample", "50"]) == 0 and calls.pop("pick") == (("X", 7, 50), {})
    assert K.main(["--one", "x", "early", "c_a"]) == 0 and calls.pop("run_one") == (("X", "early", "c_a"), {})
    assert K.main(["--run", "x"]) == 0 and calls.pop("run_pair") == (("X", ["early", "mid"], 2), {})
    assert K.main(["--run", "x", "--eras", "early", "--workers", "3"]) == 0 and calls.pop("run_pair") == (("X", ["early"], 3), {})
    assert K.main(["--farm", "x"]) == 0 and calls.pop("farm_ours") == (("X",), {})
    assert K.main(["--mini", "x"]) == 0 and calls.pop("mini") == (("X",), {})
    out = tmp_path / "r.txt"
    assert K.main(["--report", "a, b", "--write", str(out)]) == 0 and calls.pop("report") == ((["A", "B"],), {}) and out.read_text(encoding="utf-8") == "TEXT"
    assert not calls


def test_the_fresh_flag_selects_the_fresh_calls(K, monkeypatch, tmp_path):
    calls = _recorders(K, monkeypatch)
    assert K.main(["--candidates", "usdjpy", "--source", "fresh"]) == 0 and calls.pop("fresh_pick") == (("USDJPY", 60, 1004, 5), {})
    assert K.main(["--candidates", "usdjpy", "--source", "fresh", "--n", "100", "--seed", "3", "--tp-floor", "8"]) == 0 and calls.pop("fresh_pick") == (("USDJPY", 100, 3, 8), {})
    assert K.main(["--one", "x", "mid", "f_a", "--source", "fresh"]) == 0 and calls.pop("run_one") == (("X", "mid", "f_a"), {"source": "fresh"})
    assert K.main(["--run", "x", "--source", "fresh", "--workers", "2"]) == 0 and calls.pop("run_pair") == (("X", ["early", "mid"], 2), {"source": "fresh"})
    assert K.main(["--farm", "x", "--source", "fresh"]) == 0 and calls.pop("farm_ours") == (("X",), {"source": "fresh"})
    assert K.main(["--report", "a,b", "--source", "fresh", "--write", str(tmp_path / "r.txt")]) == 0 and calls.pop("report") == ((["A", "B"],), {"source": "fresh"})
    assert not calls
    for argv in (["--candidates", "x", "--seed", "3"], ["--mini", "x", "--source", "fresh"], ["--run", "x", "--source", "nope"]):          # a seed means nothing for the pool; the mini-run judges the pool path
        with pytest.raises(SystemExit) as e:
            K.main(argv)
        assert e.value.code == 2, argv
    assert not calls


def test_the_pools_paths_and_command_line_are_the_old_ones(K):
    assert K.cand_path("X") == os.path.join(K.STORE, "candidates_X.json") == K.cand_path("X", "pool")
    assert K.cache_path("X") == os.path.join(K.STORE, "metrics_X.json") == K.cache_path("X", "pool")
    assert K.farm_catalog() == K.FARM_CATALOG == os.path.join(ROOT, "run_catalog", "T509_POOL") and K.farm_catalog("fresh") == os.path.join(ROOT, "run_catalog", "T528_FRESH")
    assert K.cand_path("X", "fresh") == os.path.join(K.STORE, "fresh_X.json") and K.cache_path("X", "fresh") == os.path.join(K.STORE, "metrics_fresh_X.json")
    assert K.child_argv("X", "early", "c_a") == [sys.executable, "-u", "-X", "utf8", os.path.abspath(K.__file__), "--one", "X", "early", "c_a"]
    assert K.SEED == 509 and K.GATE_MIN == 8 and K.SUB == "pool" and K.FARM_STUDY["pool"] == "t509_rank_transfer"
    for fn in (K.cand_path, K.cache_path):
        with pytest.raises(ValueError):
            fn("X", "nope")


#: the world of the golden test below: twenty cards of a pool and a champion; every number is arithmetic, no random generator feeds the WORLD (the draw under test has its own, seeded by the symbol)
_CHAMP = {"symbol": "TST", "grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 12, "take_proffit_base_pips_buy": 8, "take_proffit_base_pips_sell": 9,
          "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.6, "mult_stop_base_buy": 6, "mult_stop_base_sell": 6, "spread_pad_pips": 0.0}
_CHAMP_PATH = "C:/pool/TST_NA_NA_NA_BS_cafebabe.json.gz"


def pool_world(mp, mod, store, gate):
    """Stub the registry, the cards and the passport judge so that mod.pick() (t509_rank_transfer, or its git-HEAD copy) runs on twenty synthetic cards; gate(i) says whether card i passes the gate.
    `mp` is anything with setattr(obj, name, value) - pytest's monkeypatch, or a plain shim when the golden values are produced."""
    import t215_realmoney as rm
    import t274_honest_pool as H
    from python_bridge.catalog import cardfile
    cards, paths = {}, []
    for i in range(20):
        p = "C:/pool/TST_NA_NA_NA_BS_%08x.json.gz" % (0x2545F491 * (i + 1) % 2 ** 32)
        cfg = dict(_CHAMP, grid_step_base_pips_buy=2 + (i * 7) % 49, take_proffit_base_pips_buy=2 + (i * 11) % 39,
                   multi_lots_factor_base_buy=round(1.0 + ((i * 37) % 150) / 100.0, 2), mult_stop_base_sell=(i * 5) % 16)
        if i % 7 == 3:
            cfg = dict(_CHAMP)                                                   # a config equal to the champion: pick() drops it, it is the champion and not a candidate
        cards[p] = {"config": cfg, "gate": bool(gate(i))}
        paths.append(p)
    cards[_CHAMP_PATH] = {"config": dict(_CHAMP), "gate": True}
    mp.setattr(mod, "STORE", store)
    mp.setattr(mod, "pool_paths", lambda sym: list(paths) + [_CHAMP_PATH])
    mp.setattr(rm, "set_profile", lambda p: None)
    mp.setattr(rm, "champion_of", lambda sym, root=None: {"source": _CHAMP_PATH, "catalog": "CAT", "run_id": "cafebabe99"})
    mp.setattr(rm, "book_pad", lambda sym, prof=None: 0.3)
    mp.setattr(rm, "champion_config", lambda sym, prof=None, root=None: dict({k: v for k, v in _CHAMP.items() if k != "symbol"}, spread_pad_pips=0.3))
    mp.setattr(cardfile, "resolve", lambda s: s)
    mp.setattr(cardfile, "read_json", lambda p: cards[p])
    mp.setattr(H, "passport_of", lambda card, sym, nm: card["gate"])


def digest(doc):
    return hashlib.sha1(json.dumps(doc, sort_keys=True, ensure_ascii=True).encode("ascii")).hexdigest()


def pool_table(chosen):
    """The metric table of the synthetic pool's candidates, by arithmetic: {name: {era: {yearly, income, floor, trades}}}; the champion has its early and mid eras and ours (the farm card)."""
    cell = lambda y, i, f, t: {"yearly": y, "income": i, "floor": f, "trades": t}                         # noqa: E731
    tbl = {"champion": {"early": cell(0.5, 50.0, 100.0, 9), "mid": cell(0.1, 80.0, 400.0, 9), "ours": cell(1.5, 150.0, 100.0, 9)}}
    for i, nm in enumerate(chosen[1:]):
        tbl[nm] = {e: cell(0.1 * ((i * k) % 7), 10.0 * ((i + k) % 5), 100.0 + 10 * i, 3 + i) for k, e in enumerate(("early", "mid", "ours"), 1)}
    return tbl


def pool_report(mod, mp, table):
    """mod.report(["TST"]) over `table` with the clock stubbed: the text the default (pool) source prints."""
    mp.setattr(mod, "metrics", lambda sym, log=print: {k: dict(v) for k, v in table.items()})
    mp.setattr(mod.time, "strftime", lambda fmt: "2026-10-04 00:00")
    return mod.report(["TST"])


GATES = {"gated": lambda i: i % 5 != 3, "ungated": lambda i: (i * 3) % 5 == 1}      # four fifths of the cards pass the gate (and it removes one of the first five drawn) / one fifth (fewer than GATE_MIN passers)
#: produced by running scripts/t509_rank_transfer.py of git HEAD 4da67e4b (the file before T-528) through pool_world: pick("TST", n=6, sample=12); sha1 = digest() of the whole document
GOLDEN = {"gated": {"chosen": ["champion", "c_04e9aff7", "c_bf4776cc", "c_6fd1ddb3", "c_e48d6b5d", "c_2545f491"], "passers": 10, "judged": 11, "sha1": "229db9bdf0106e0794c011d362d9431d850c7d45"},
          "ungated": {"chosen": ["champion", "c_04e9aff7", "c_c43126c3", "c_bf4776cc", "c_6fd1ddb3", "c_e48d6b5d"], "passers": 2, "judged": 11, "sha1": "4e3d736b8b74c7040df649c838b4812f583c4b15"}}


@pytest.mark.parametrize("name", ["gated", "ungated"])
def test_the_pools_candidate_list_is_what_it_was_before_the_fresh_source(K, monkeypatch, tmp_path, name):
    pool_world(monkeypatch, K, str(tmp_path), GATES[name])
    doc = K.pick("TST", n=6, sample=12, log=lambda m: None)
    golden = GOLDEN[name]
    assert doc["chosen"] == golden["chosen"] and doc["passers"] == golden["passers"] and doc["judged"] == golden["judged"], doc["chosen"]
    assert digest(doc) == golden["sha1"]
    assert doc["gate_applied"] is (name == "gated")
    assert json.loads(open(K.cand_path("TST"), encoding="utf-8").read()) == doc                                   # and the file is the document


#: sha1 of the report text of git HEAD 4da67e4b for the gated pool world above and pool_table() of its candidates (the clock stubbed): the default report, byte for byte
GOLDEN_REPORT_SHA1 = "87f4f789182264c892a82d6914e8e3a66273c453"


def test_the_pools_report_is_what_it_was_before_the_fresh_source(K, monkeypatch, tmp_path):
    pool_world(monkeypatch, K, str(tmp_path), GATES["gated"])
    doc = K.pick("TST", n=6, sample=12, log=lambda m: None)
    txt = pool_report(K, monkeypatch, pool_table(doc["chosen"]))
    assert hashlib.sha1(txt.encode("utf-8")).hexdigest() == GOLDEN_REPORT_SHA1
    assert "T-528" not in txt and "РАЗБРОС НАБОРА" not in txt and "по замыслу" not in txt and "--source" not in txt


@pytest.mark.slow
@requires_data("path:logs/t509/candidates_USDJPY.json")
def test_the_pools_pick_reproduces_the_stored_t509_file_on_real_data(K, monkeypatch, tmp_path):
    """The default path on the real corpus: pick() for USDJPY (same seed, same sample, same gate) gives the list T-509 stored on 01.10 (candidates, patches, padded configs, champion). Runs in the main tree."""
    stored = json.load(open(os.path.join(ROOT, "logs", "t509", "candidates_USDJPY.json"), encoding="utf-8"))
    monkeypatch.setattr(K, "STORE", str(tmp_path))
    doc = K.pick("USDJPY", n=len(stored["chosen"]), sample=120, log=lambda m: None)
    for key in ("chosen", "patch", "padded", "champion_padded", "passers", "judged", "gate_applied"):
        assert doc[key] == stored[key], key


# --- E3: the same fresh set on our tape with the book pad off ----------------------------------

def test_farm_ours_pad0_goes_to_its_own_catalog_and_study_with_the_pad_off(K, base, monkeypatch, tmp_path):
    """E3 of T-528: pad0 dispatches the SAME candidates under spread_pad_pips 0.0 (the champion too: one world), into their own catalog and study; the document and the padded catalog stay as they are."""
    import farm_cache_warm as FW
    import python_bridge.fleet_policy as fp
    import python_bridge.study as study
    rm, R = _stub_registry(monkeypatch, tmp_path, K, _champ_card(base))
    monkeypatch.setattr(rm, "flags_for", lambda arm, deposit=90000: ["--flag", arm])
    monkeypatch.setattr(FW, "warm", lambda sym, a, b: (True, []))
    monkeypatch.setattr(fp, "mem_per_worker_for", lambda sym, a, b: 3000.0)
    monkeypatch.setattr(K, "FARM_CATALOG_FRESH", str(tmp_path / "T528_FRESH"))
    monkeypatch.setattr(K, "FARM_CATALOG_FRESH_PAD0", str(tmp_path / "T528_FRESH_PAD0"))
    doc = K.fresh_pick("EURUSD", n=4, seed=11, log=lambda m: None)
    seen = []

    def fake_dispatch(name, jobs, sym, d0, d1, flags, cat, **kw):
        seen.append((name, {k: v.get("spread_pad_pips") for k, v in jobs.items()}, cat))
        return {k: 1 for k in jobs}, {}
    monkeypatch.setattr(study, "dispatch_configs", fake_dispatch)
    assert K.farm_ours("EURUSD", log=lambda m: None, source="fresh", pad0=True) == 0
    names = ["champion"] + doc["chosen"][1:]
    assert seen == [("t528_fresh_pad0", {nm: 0.0 for nm in names}, str(tmp_path / "T528_FRESH_PAD0" / "EURUSD"))], seen
    assert os.path.isdir(tmp_path / "T528_FRESH_PAD0" / "EURUSD") and not os.path.exists(tmp_path / "T528_FRESH")             # the padded catalog is not touched
    assert all(doc["padded"][nm]["spread_pad_pips"] == K.fresh_pick("EURUSD", n=4, seed=11, log=lambda m: None)["padded"][nm]["spread_pad_pips"] for nm in doc["chosen"][1:])
    seen.clear()
    assert K.farm_ours("EURUSD", log=lambda m: None, source="fresh") == 0                                                    # the padded world still goes where it went, with the book pad
    assert seen[0][0] == "t528_fresh" and all(v != 0.0 for v in seen[0][1].values()) and seen[0][2] == str(tmp_path / "T528_FRESH" / "EURUSD"), seen


def test_pad0_belongs_to_the_fresh_source(K):
    assert K.farm_catalog("fresh", True) == K.FARM_CATALOG_FRESH_PAD0 and K.farm_catalog("fresh") == K.FARM_CATALOG_FRESH and K.farm_catalog() == K.FARM_CATALOG
    with pytest.raises(ValueError):
        K.farm_catalog("pool", True)
    assert K.farm_jobs({"champion_padded": {"p": 0}, "chosen": ["champion", "c_a"], "padded": {"c_a": {"p": 1}}}) == {"champion": {"p": 0}, "c_a": {"p": 1}}      # the default call
    assert K.farm_jobs({"champion_padded": {"p": 0, "spread_pad_pips": 0.3}, "chosen": ["champion", "c_a"], "padded": {"c_a": {"p": 1, "spread_pad_pips": 0.3}}}, 0.0) == {
        "champion": {"p": 0, "spread_pad_pips": 0.0}, "c_a": {"p": 1, "spread_pad_pips": 0.0}}


def _e3_world(K, monkeypatch, tmp_path, pad, zero, takes=None):
    """A fresh document of eight candidates in a scratch store and a reader that answers the two catalogs from `pad` and `zero`."""
    names = ["f_%d" % i for i in range(8)]
    takes = takes or {n: 10 for n in names}
    monkeypatch.setattr(K, "STORE", str(tmp_path))
    with open(K.cand_path("TST", "fresh"), "w", encoding="utf-8") as f:
        json.dump({"chosen": ["champion"] + names, "patch": {}, "note": "t", "gate_applied": False,
                   "padded": {n: {"take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": takes[n]} for n in names}}, f)
    return names, (lambda sym, nms, cat: dict(pad) if cat == K.farm_catalog("fresh") else dict(zero))


def test_e3_judges_the_cost_worlds_by_rank_correlation(K, monkeypatch, tmp_path):
    names = ["f_%d" % i for i in range(8)]
    pad = {n: float(i) for i, n in enumerate(names)}
    _, reader = _e3_world(K, monkeypatch, tmp_path, pad, {n: v + 0.5 for n, v in pad.items()})
    r = K.e3_padworld("TST", reader=reader)
    assert r["n"] == 8 and r["missing"] == 0 and r["lower"] == 8 and r["rho"] == pytest.approx(1.0) and r["med_pad"] == 3.5 and r["med_zero"] == 4.0, r
    text = K.render_e3(r)
    assert "СБЫЛОСЬ" in text and "Spearman rho годового отношения 1.00" in text and "НЕ ПРОВЕРЯЕМО" in text and "TST" in text, text       # takes all 10: the TP < 5 half cannot be checked
    for zero_values, word in (((7, 6, 5, 4, 3, 2, 1, 0), "F6 СУЩЕСТВЕННА"), ((3, 0, 2, 1, 7, 4, 6, 5), "F6 СУЩЕСТВЕННА"),
                             ((2, 1, 0, 4, 3, 5, 7, 6), "ПРОМАХ ВНИЗ, но F6 не существенна")):
        _, reader = _e3_world(K, monkeypatch, tmp_path, pad, dict(zip(names, map(float, zero_values))))
        res = K.e3_padworld("TST", reader=reader)
        assert word in K.render_e3(res), (word, res)


def test_e3_on_low_takes_and_on_a_half_missing_world(K, monkeypatch, tmp_path):
    names = ["f_%d" % i for i in range(8)]
    pad = {n: float(i) for i, n in enumerate(names)}
    takes = {n: (3 if i < 5 else 10) for i, n in enumerate(names)}                    # five candidates with a take under 5 pips
    _, reader = _e3_world(K, monkeypatch, tmp_path, pad, {n: v + 0.5 for n, v in pad.items()}, takes)
    r = K.e3_padworld("TST", reader=reader)
    assert r["tp_low_n"] == 5 and r["tp_low_rho"] == pytest.approx(1.0) and "rho 1.00 на 5" in K.render_e3(r), r
    few = {n: (4 if i < 3 else 10) for i, n in enumerate(names)}                      # three low takes: too few for a rank correlation
    _, reader = _e3_world(K, monkeypatch, tmp_path, pad, {n: v + 0.5 for n, v in pad.items()}, few)
    r = K.e3_padworld("TST", reader=reader)
    assert r["tp_low_n"] == 3 and r["tp_low_rho"] is None and "НЕ ПРОВЕРЯЕМО: 3 конфигов" in K.render_e3(r), r
    _, reader = _e3_world(K, monkeypatch, tmp_path, pad, {n: pad[n] for n in names[:3]})
    r = K.e3_padworld("TST", reader=reader)
    assert r["n"] == 3 and r["missing"] == 5 and r["rho"] is None and "НЕ СУДИТСЯ" in K.render_e3(r), r
    _, reader = _e3_world(K, monkeypatch, tmp_path, {}, {})
    assert K.e3_padworld("TST", reader=reader)["n"] == 0 and "НЕ СУДИТСЯ" in K.render_e3(K.e3_padworld("TST", reader=reader))


def test_the_command_line_of_e3(K, monkeypatch, tmp_path):
    calls = _recorders(K, monkeypatch)
    assert K.main(["--farm", "x", "--source", "fresh", "--pad0"]) == 0 and calls.pop("farm_ours") == (("X",), {"source": "fresh", "pad0": True})
    seen = []
    monkeypatch.setattr(K, "e3_padworld", lambda sym: (seen.append(sym) or {"symbol": sym}))
    monkeypatch.setattr(K, "render_e3", lambda res: "E3 TEXT for %s" % res["symbol"])
    out = tmp_path / "e3.txt"
    assert K.main(["--e3", "usdjpy", "--source", "fresh", "--write", str(out)]) == 0 and seen == ["USDJPY"]
    written = out.read_text(encoding="utf-8")
    assert written.startswith("ПРОИСХОЖДЕНИЕ: scripts/t509_rank_transfer.py --e3 --source fresh") and written.endswith("E3 TEXT for USDJPY" + chr(10)), written     # the provenance line first (provenance_gate)
    assert "ПРОИСХОЖДЕНИЕ" in "".join(written.splitlines(True)[:8]) and "T528_FRESH_PAD0" in written.splitlines()[0]
    assert not calls
    for argv in (["--pad0"], ["--farm", "x", "--pad0"], ["--e3", "usdjpy"], ["--run", "x", "--source", "fresh", "--pad0"]):      # E3 means nothing for the pool, and pad0 only for the farm dispatch
        with pytest.raises(SystemExit) as e:
            K.main(argv)
        assert e.value.code == 2, argv
    assert not calls


def test_ours_yearly_reads_the_cards_of_a_catalog(K, monkeypatch, tmp_path):
    """The reader of E3: a card in .json.gz or .json is read through the common card reader and the common metric; a missing card, a card without a curve document and a ratio of None leave the candidate out."""
    import t508_floor_levers as T
    from python_bridge.catalog import cardfile
    cat = tmp_path / "CAT" / "EURUSD"
    cat.mkdir(parents=True)
    for nm, ext in (("f_a", ".json.gz"), ("f_b", ".json"), ("f_nodoc", ".json"), ("f_none", ".json.gz")):
        (cat / (nm + ext)).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cardfile, "read_json", lambda path: {"path": os.path.basename(path)})
    monkeypatch.setattr(T, "_doc_of_card", lambda card, path: None if "nodoc" in path else {"doc": card["path"]})
    monkeypatch.setattr(K, "_metric", lambda doc, a, b: {"yearly": None if "none" in doc["doc"] else float(len(doc["doc"]))})
    got = K.ours_yearly("EURUSD", ["f_a", "f_b", "f_nodoc", "f_none", "f_absent"], str(tmp_path / "CAT"))
    assert got == {"f_a": float(len("f_a.json.gz")), "f_b": float(len("f_b.json"))}, got

