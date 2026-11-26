# -*- coding: utf-8 -*-
"""T-504 (cloud run fx-key, 30.09): one fingerprint of the INPUT in every
reuse and resume key.

NEEDS THE PATCH docs/cloud/patches/fx-key/python_bridge.patch APPLIED
(`git apply docs/cloud/patches/fx-key/python_bridge.patch`): the tests of items
a-d exercise python_bridge/catalog/fingerprint.py, catalog/freshness.py,
study.py and optimize_supervisor_config_fast.py as changed by that patch, and
the scripts of items e-j import python_bridge.catalog.fingerprint.

Hermetic: temp dirs, stubs, synthetic cards; no ticks, no farm, no MT5 (a
MetaTrader5 stub module is installed below, as the reviewers' repros did).
Each test names the reproduction it was seeded from.

    python -X utf8 -m pytest tests/test_fx_key_0930.py -q -p no:cacheprovider
"""
import concurrent.futures as cf
import io
import json
import os
import sys
import types
from datetime import datetime, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)


class _M(types.ModuleType):
    def __getattr__(self, n):
        return 0


sys.modules.setdefault("MetaTrader5", _M("MetaTrader5"))

NOW = datetime(2026, 9, 30, tzinfo=timezone.utc)
P = ("2026-06-01", "2026-09-01")


class _Serial:
    """Serial stand-in for a process pool (no fork in a unit test)."""

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def map(self, f, it):
        return map(f, it)


# ------------------------------------------------------------ a. the helper --

def test_a_fingerprint_is_canonical_and_complete():
    from python_bridge.catalog.fingerprint import config_fingerprint as fp
    base = dict(config={"a": 1, "b": 2.5, "symbol": "EURUSD"}, window=P,
                worker_flags=["--x", "1"], deposit=10000, ledger_sweep=True,
                recipe={"spread_pad": 0.3}, engine_fp="core1")
    ref = fp(**base)
    assert len(ref) == 40
    # stable across dict order, int 1 vs float 1.0, window as str vs datetime
    assert fp(**dict(base, config={"symbol": "EURUSD", "b": 2.5, "a": 1.0})) == ref
    assert fp(**dict(base, deposit=10000.0)) == ref
    assert fp(**dict(base, window=(datetime(2026, 6, 1), datetime(2026, 9, 1)))) == ref
    # every input part moves the key
    for k, v in (("config", {"a": 1, "b": 2.5, "symbol": "XAUUSD"}),
                 ("window", ("2026-06-01", "2026-09-02")),
                 ("worker_flags", ["--x", "2"]), ("deposit", 1_000_000),
                 ("ledger_sweep", False), ("recipe", {"spread_pad": 1.7}),
                 ("engine_fp", "core2")):
        assert fp(**dict(base, **{k: v})) != ref, k
    # bool is a switch, not the number 1
    assert fp(**dict(base, config={"a": True, "b": 2.5, "symbol": "EURUSD"})) != ref


# --------------------------------------------- b. catalog find_reusable_result --

def _cat(tmp_path):
    from python_bridge.catalog import RunCatalog
    return RunCatalog(str(tmp_path))


def test_b_r1_foreign_symbol_and_deposit_not_reused(tmp_path):
    """rv-loadtest R1 (F01): an XAUUSD 1 000 000 card served to EURUSD 10 000."""
    from python_bridge.catalog.freshness import find_reusable_result
    cat = _cat(tmp_path)
    cfg = {"grid_step_base_pips_buy": 33}
    rid = cat.create_run("XAUUSD", "BS", cfg)
    cat.add_test_result(rid, "python", P, {"net_profit": 99999.0, "trades": 7},
                        deposit=1_000_000.0, ledger_sweep=False)
    hit = find_reusable_result(cat, cfg, P, now=NOW)
    assert hit is None, "foreign card reused: %r" % (hit and hit.get("deposit"))


def test_b_h1_b6_exec_fields_not_reused(tmp_path):
    """rv-bridge-2 H1 / rv-tests-2 b6 (B1): spread-stress config handed the
    no-stress card of the same geometry."""
    from python_bridge.catalog.freshness import find_reusable_result
    from python_bridge.config import SupervisorConfig
    from python_bridge.optimize_supervisor_config_fast import _config_dict
    cat = _cat(tmp_path)
    a = SupervisorConfig(symbol="EURUSD")
    rid = cat.create_run("EURUSD", "BS", _config_dict(a))
    cat.add_test_result(rid, "python", P, {"trades": 40, "net_profit": 1234.0},
                        deposit=10000.0, ledger_sweep=False)
    b = SupervisorConfig(symbol="GBPUSD")
    b.force_max_spread, b.max_spread, b.spread_pad_pips = True, 0.4, 0.3
    assert find_reusable_result(cat, _config_dict(b), P, now=NOW) is None


def _fp_for(cfg, deposit=10000.0):
    from python_bridge.catalog.fingerprint import config_fingerprint
    return config_fingerprint(dict(cfg, symbol="EURUSD", direction="BS"), P,
                              worker_flags=["--reference-deposit", str(deposit)],
                              deposit=deposit, ledger_sweep=False)


def test_b_matching_fingerprint_is_reused_and_foreign_is_not(tmp_path):
    from python_bridge.catalog.freshness import find_reusable_result
    cat = _cat(tmp_path)
    cfg = {"grid_step_base_pips_buy": 33}
    fp = _fp_for(cfg)
    rid = cat.create_run("EURUSD", "BS", cfg)
    cat.add_test_result(rid, "python", P,
                        {"net_profit": 10.0, "trades": 7, "input_fp": fp},
                        deposit=10000.0, ledger_sweep=False)
    hit = find_reusable_result(cat, cfg, P, now=NOW, fingerprint=fp)
    assert hit is not None and hit["source_run_id"] == rid
    other = _fp_for(cfg, deposit=1_000_000.0)
    assert find_reusable_result(cat, cfg, P, now=NOW, fingerprint=other) is None


def test_b_h2_error_and_pruned_cards_never_reused(tmp_path):
    """rv-bridge-2 H2: a FAIL card reused as a scored dead config (-1000)."""
    from python_bridge.catalog.freshness import find_reusable_result
    cat = _cat(tmp_path)
    cfg = {"grid_step_base_pips_buy": 33}
    fp = _fp_for(cfg)
    rid = cat.create_run("EURUSD", "BS", cfg)
    cat.add_test_result(rid, "python", P,
                        {"error": "OSError: [Errno 28] No space left", "input_fp": fp},
                        deposit=10000.0, ledger_sweep=False)
    rid2 = cat.create_run("EURUSD", "BS", cfg)
    cat.add_test_result(rid2, "python", P,
                        {"pruned_reason": "margin", "input_fp": fp},
                        deposit=10000.0, ledger_sweep=False)
    assert find_reusable_result(cat, cfg, P, now=NOW, fingerprint=fp) is None


def test_b_h2_driver_retry_of_failed_campaign_recomputes(tmp_path, monkeypatch):
    """rv-bridge-2 H2, driver level: optimize() twice on one catalog, run 1
    fails every trial (disk full); the retry must COMPUTE, not tell -1000."""
    import python_bridge.optimize_supervisor_config_fast as of
    from python_bridge.loadtest.scheduler import JobResult

    class Sched:
        def __init__(s, rc):
            s.rc, s.ran = rc, 0

        def run(s, jobs, on_complete=None, job_source=None, should_abort=None,
                source_done=None):
            while job_source and not (should_abort and should_abort()):
                j = job_source()
                if j is None:
                    break
                s.ran += 1
                on_complete(JobResult(job_id=j.job_id, returncode=s.rc, stdout="",
                                      stderr="OSError: [Errno 28] No space left on device",
                                      wall_seconds=0.01, estimated_memory_mb=1.0))
            return []

    def _no_calibration(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(of, "load_mem_calibration", _no_calibration)
    monkeypatch.setattr(of.provenance, "engine_fingerprint", lambda **k: {"engine": "t"})
    monkeypatch.setattr(of.mt5_feed, "connect", lambda *a, **k: None)
    monkeypatch.setattr(of.mt5_feed, "shutdown", lambda *a, **k: None)
    monkeypatch.setattr(of.mt5_feed, "representative_price", lambda *a, **k: 1.1)
    d = str(tmp_path)
    kw = dict(symbol="EURUSD", date_from=datetime(2026, 6, 1), date_to=datetime(2026, 9, 1),
              n_trials=8, catalog_dir=d + "/cat", max_workers=2,
              active_fields=("grid_step_base_pips_buy",), skip_validate=True,
              skip_margin_check=True, stall_timeout_min=0)
    s1 = Sched(1)
    monkeypatch.setattr(of, "AdaptiveScheduler", lambda **k: s1)
    st1, _ = of.optimize(scratch_dir=d + "/s1", **kw)
    n1 = len(st1.trials)
    s2 = Sched(99)
    monkeypatch.setattr(of, "AdaptiveScheduler", lambda **k: s2)
    st2, _ = of.optimize(scratch_dir=d + "/s2", **kw)
    told = [t.value for t in st2.trials]
    assert -1000.0 not in told, told
    assert s2.ran == len(st2.trials) - n1 > 0, (s2.ran, n1, len(st2.trials))


# -------------------------------------------------------------- d. OSCF guard --

def test_d_h3_multiobjective_reuse_guard_applies_to_every_axis():
    """rv-bridge-2 H3: in multi-objective mode a card without hourly_curves
    was told -1000 on income_per_floor instead of being recomputed."""
    import python_bridge.optimize_supervisor_config_fast as m
    card = {"trades": 120, "net_profit": 4200.0, "equity_recovery_factor": 3.1,
            "net_profit_liquidation": 3900.0}
    objectives = m._parse_objectives("income_per_floor,net_profit")
    assert objectives, "two valid objectives expected"
    assert m._reuse_ok(card, "income_per_floor", objectives) is False
    assert m._reuse_ok(card, "income_per_floor", ()) is False
    assert m._reuse_ok(card, "net_profit", ("net_profit", "equity_recovery_factor")) is True


def test_d_config_dict_carries_exec_fields():
    from python_bridge.config import SupervisorConfig
    from python_bridge.optimize_supervisor_config_fast import _config_dict
    d = _config_dict(SupervisorConfig(symbol="EURUSD"))
    for k in ("force_max_spread", "max_spread", "spread_pad_pips"):
        assert k in d


# ----------------------------------------------------------- c. study resume --

def _study_card(cat, key, **extra):
    card = {"study": "s", "key": key, "window": ["2023-01-01", "2023-07-01"],
            "worker_flags": ["--old"], "payload": {"profit": 123.0}}
    card.update(extra)
    with open(os.path.join(cat, key + ".json"), "w", encoding="utf-8") as f:
        json.dump(card, f)


def test_c_r6_multi_resume_refuses_changed_input(tmp_path, capsys):
    """rv-bridge-3 R6 (F3): a card of another window/flags/config skipped as
    'all N cards present', exit 0."""
    from python_bridge import study
    cat = str(tmp_path)
    _study_card(cat, "EURUSD_s1")          # an old card: no fingerprint at all
    res, fail = study.dispatch_multi_symbol(
        "s", {"EURUSD_s1": ("EURUSD", {"grid_step_base_pips_buy": 99})},
        "2024-01-01", "2024-12-31", ["--new-flag"], cat)
    code = study.study_exit("s", res, fail)
    assert code != 0 and "EURUSD_s1" in fail, (res, fail, code)
    # never deleted
    assert os.path.exists(os.path.join(cat, "EURUSD_s1.json"))


def test_c_multi_resume_skips_a_matching_card_and_refuses_a_foreign_one(tmp_path):
    from python_bridge import study
    cat = str(tmp_path)
    cfg = {"grid_step_base_pips_buy": 99}
    ok = study.card_fingerprint("EURUSD", cfg, "2024-01-01", "2024-12-31", ["--f"])
    _study_card(cat, "EURUSD_a", input_fp=ok)
    res, fail = study.dispatch_multi_symbol(
        "s", {"EURUSD_a": ("EURUSD", cfg)}, "2024-01-01", "2024-12-31", ["--f"], cat)
    assert (res, fail) == ({}, {})
    # the same card asked with another window is refused, not skipped
    res, fail = study.dispatch_multi_symbol(
        "s", {"EURUSD_a": ("EURUSD", cfg)}, "2024-01-01", "2024-12-30", ["--f"], cat)
    assert "EURUSD_a" in fail


def test_c_dispatch_configs_resume_refuses_changed_input(tmp_path, monkeypatch):
    from python_bridge import study
    monkeypatch.setattr(study, "clamp_window_to_cache",
                        lambda s, a, b, clamp=True: b)
    cat = str(tmp_path)
    _study_card(cat, "k1")
    res, fail = study.dispatch_configs("s", {"k1": {"grid_step_base_pips_buy": 5}},
                                       "EURUSD", "2024-01-01", "2024-12-31",
                                       ["--new"], cat, remote=False)
    assert "k1" in fail and res == {}


def test_c_written_card_carries_its_fingerprint(tmp_path):
    from python_bridge import study
    cat = str(tmp_path)
    study._write_cards("s", "EURUSD", "2024-01-01", "2024-12-31", ["--f"], cat,
                       {"k": {"profit": 1.0}}, configs={"k": {"g": 1}})
    card = json.load(open(os.path.join(cat, "k.json"), encoding="utf-8"))
    assert card["input_fp"] == study.card_fingerprint(
        "EURUSD", {"g": 1}, "2024-01-01", "2024-12-31", ["--f"])


# ---------------------------------------------------------- e. config_ab H6 --

def _config_ab_env(tmp_path, monkeypatch):
    import config_ab
    d = str(tmp_path)
    census = os.path.join(d, "q.json")
    out = os.path.join(d, "out")
    W = ["2024-01-01", "2024-04-01"]
    json.dump({"rows": [{"window": W, "net_profit": 1.0,
                         "net_profit_liquidation": 1.0}]}, open(census, "w"))
    os.makedirs(out)
    monkeypatch.setitem(sys.modules, "hang_side", types.SimpleNamespace(
        load_config=lambda c, r: {"max_open_orders_base_buy": 15}))
    monkeypatch.setattr(config_ab, "report", lambda rows, out_dir: None)
    monkeypatch.setattr(cf, "ProcessPoolExecutor", _Serial)
    ran = []

    def fake_one(job):
        cfg_dict, symbol, a, b, deposit, arm, interleaved = job
        ran.append((arm["name"], a))
        return {"arm": arm["name"], "window": [a, b], "net_profit": 5.0,
                "net_profit_liquidation": 5.0, "hang": 0.0, "trades": 3,
                "seconds": 0.0, "error": None}
    monkeypatch.setattr(config_ab, "_one", fake_one)
    return config_ab, census, out, W, ran


def test_e_h6_config_ab_resume_keys_by_values_and_retries_errors(tmp_path, monkeypatch, capsys):
    """rv-shared-1 H6: freeze13 computed with :13 reused for :9; an errored
    close13 never retried."""
    config_ab, census, out, W, ran = _config_ab_env(tmp_path, monkeypatch)
    json.dump([{"arm": "freeze13", "window": W, "net_profit_liquidation": 777.0, "error": None},
               {"arm": "close13", "window": W, "error": "LostJobsError: channel died"}],
              open(os.path.join(out, "runs.json"), "w"))
    argv = ["config_ab", "cat", "rid", "XAUUSD", "--census", census, "--out", out,
            "--deposit", "5000", "--arms", "freeze13=max_open_orders_base_buy:9",
            "close13=guard_close_all_by_drawdown_money:1546"]
    monkeypatch.setattr(sys, "argv", argv)
    config_ab.main()
    assert "к счёту 2" in capsys.readouterr().out
    assert sorted(ran) == [("close13", W[0]), ("freeze13", W[0])]
    rows = json.load(open(os.path.join(out, "runs.json"), encoding="utf-8"))
    assert all(r.get("net_profit_liquidation") != 777.0 for r in rows)
    # the old row is not deleted - it moves to the superseded sidecar
    sup = json.load(open(os.path.join(out, "runs_superseded.json"), encoding="utf-8"))
    assert any(r.get("net_profit_liquidation") == 777.0 for r in sup)
    # an identical re-run reuses everything; another deposit reuses nothing
    ran.clear()
    config_ab.main()
    assert "к счёту 0" in capsys.readouterr().out and ran == []
    monkeypatch.setattr(sys, "argv", [x if x != "5000" else "6000" for x in argv])
    config_ab.main()
    assert "к счёту 2" in capsys.readouterr().out


# -------------------------------------------------------------- f. t190 R19 --

def test_f_r19_t190_new_champion_does_not_reuse_old_legs(tmp_path, monkeypatch, capsys):
    """rv-drivers-3 R19 (H3): legs of the OLD fold champion replayed under the
    new champion's name."""
    import t190_step_wf as W
    import python_bridge.dispatch as dsp
    monkeypatch.setattr(W, "GRID", str(tmp_path / "grid.json"))
    monkeypatch.setattr(W, "CHAMPS", str(tmp_path / "fold_champions.json"))
    monkeypatch.setattr(W, "GRID_SUPERSEDED", str(tmp_path / "grid_superseded.json"),
                        raising=False)
    old = [{"key": "T190__f%d__q%d__%s__%s" % (j, k, *W.QUARTERS[k]),
            "net_profit_liquidation": 1.0, "error": None}
           for j in range(10) for k in range(j, 10)]
    json.dump(old, open(W.GRID, "w"))
    json.dump([{"fold": j, "run_id": "NEW%05d" % j,
                "config": {"grid_step_base_pips_buy": 99}} for j in range(10)],
              open(W.CHAMPS, "w"))
    seen = {}

    def fake_run_jobs(jobs, *a, on_result=None, **k):
        seen["n"] = len(jobs)
        for key in list(jobs)[:2]:
            on_result(key, {"metrics": {"net_profit": 2.0, "net_profit_liquidation": 2.0,
                                        "trades": 4}})
        return {}, {}
    monkeypatch.setattr(dsp, "run_jobs", fake_run_jobs)
    W.run_legs(1, False)
    assert seen.get("n") == 55, capsys.readouterr().out
    grid = W._grid_rows()
    assert len(grid) == 2 and all(r.get("input_fp") for r in grid.values())
    sup = json.load(open(W.GRID_SUPERSEDED, encoding="utf-8"))
    assert len(sup) == 2       # the two replaced legacy rows are kept, not lost


# -------------------------------------------------------------- g. t294 H2 --

def test_g_h2_t294_old_card_not_relabelled(tmp_path, capsys):
    """rv-shared-3 H2: stamp_config wrote the NEW config on an OLD card."""
    import t294_live_passport_run as T
    cat = str(tmp_path)
    d_from, d_to = T.window("2022-06-01", 48)
    name = "%s_%s_%s" % ("LIVE_FAMILY_ALFA_AUDNZD".lower(), d_from, d_to)
    old_card = {"study": "t294_live", "key": name,
                "payload": {"metrics": {"net_profit_liquidation": 5000.0}}}
    json.dump(old_card, io.open(os.path.join(cat, name + ".json"), "w", encoding="utf-8"))
    new_cfg = {"take_proffit_base_pips_buy": 19, "grid_step_base_pips_buy": 27}
    T.stamp_config(cat, name, new_cfg, "AUDNZD")
    got = json.load(io.open(os.path.join(cat, name + ".json"), encoding="utf-8"))
    assert "config" not in got, got


def test_g_t294_card_name_carries_the_config():
    import t294_live_passport_run as T
    a = T.card_name("BOT", "2022-06-01", "2026-06-01", {"t": 30}, "AUDNZD", ["--x"])
    b = T.card_name("BOT", "2022-06-01", "2026-06-01", {"t": 19}, "AUDNZD", ["--x"])
    c = T.card_name("BOT", "2022-06-01", "2026-06-01", {"t": 30}, "AUDNZD", ["--y"])
    assert a.startswith("bot_2022-06-01_2026-06-01_") and len({a, b, c}) == 3


# -------------------------------------------------------------- h. kmk_key --

def test_h_h4_kmk_key_window_pause_deposit_exact():
    """rv-shared-4 H4 (r3_kmk_window.py)."""
    from kmk_key import card_key, log_name
    p = dict(symbol="EURGBP", step=None, tp=None, mult=4, dep=10000.0)
    a = card_key(**p, date_from=datetime(2022, 6, 1), date_to=datetime(2026, 7, 15))
    b = card_key(**p, date_from=datetime(2022, 6, 20), date_to=datetime(2026, 7, 13))
    assert a != b
    assert log_name(**p) != log_name(**p, date_from=datetime(2022, 6, 15))
    assert card_key(**p, pause_hours=0.5) != card_key(**p)
    assert card_key(**dict(p, dep=341.7)) != card_key(**dict(p, dep=341.0))
    # existing names stay byte-identical (the module's own self-test)
    import kmk_key
    assert kmk_key.self_test() == 0


def test_h_h5_kmk_key_has_a_base_card_slot():
    """rv-shared-4 H5: --base-card sets the whole base geometry, no slot."""
    from kmk_key import card_key
    p = dict(symbol="EURGBP", step=None, tp=None, mult=4, dep=10000.0)
    k1 = card_key(**p, base_card={"grid_step_base_pips_buy": 23})
    k2 = card_key(**p, base_card={"grid_step_base_pips_buy": 24})
    assert k1 != k2 and k1 != card_key(**p)
    assert card_key(**p, base_card=None) == card_key(**p)


# -------------------------------------------------------------- i. t173 G4-H1 --

def test_i_g4h1_t173_load_cards_refuses_stale_recipe(tmp_path, monkeypatch):
    """rv-tests-4 G4-H1 (R3): whichever card sorted last was judged."""
    import t173_symbol_holdout as HO
    from leg_key import leg_key, fingerprint
    d = str(tmp_path)
    monkeypatch.setattr(HO, "holdout_dir", lambda s: d)
    W = ("2025-01-01", "2025-04-01")

    def card(cfg, liq):
        k = leg_key("HOLDOUT", cfg, *W)
        json.dump({"key": k, "window": list(W), "payload": {"metrics": {
            "net_profit_liquidation": liq, "equity_max_drawdown": -100.0, "trades": 9}}},
            open(os.path.join(d, k + ".json"), "w"))
    card({"g": 23}, -5000.0)
    card({"g": 24}, +300.0)
    # arms.json names the CURRENT recipe
    json.dump({"fingerprints": {"holdout": fingerprint({"g": 24})}},
              open(os.path.join(d, "arms.json"), "w"))
    cards = HO.load_cards("XXX")
    assert cards[("holdout",) + W][0]["net_profit_liquidation"] == 300.0
    # current recipe = the OLD one: the other card is picked
    json.dump({"fingerprints": {"holdout": fingerprint({"g": 23})}},
              open(os.path.join(d, "arms.json"), "w"))
    assert HO.load_cards("XXX")[("holdout",) + W][0]["net_profit_liquidation"] == -5000.0
    # no arms.json: two recipes at one address is a refusal, not a coin toss
    os.remove(os.path.join(d, "arms.json"))
    with pytest.raises(SystemExit):
        HO.load_cards("XXX")


# ----------------------------------------------------------- j. v2 judge H2 --

def test_j_h2_v2_judge_resume_does_not_mix_champions(tmp_path, monkeypatch):
    """rv-drivers-5 H2 (r_v2.py): rows of champion A kept under champion B."""
    import v2_champion_judge as V
    tmp = str(tmp_path)
    monkeypatch.setattr(V, "ROOT", tmp)
    cat = os.path.join(tmp, "cat")
    os.makedirs(cat)

    def card(rid, liq):
        json.dump({"run_id": rid, "config": {"k": rid}, "test_runs": [
            {"net_profit_liquidation": liq,
             "hourly_curves": {"long": {"floating_min": [-100.0]}}}]},
            open(os.path.join(cat, "AUDUSD_%s.json" % rid), "w"))
    card("champA", 100.0)
    monkeypatch.setattr(V, "census_windows", lambda rid: [
        ("2022-01-01", "2022-04-01"), ("2022-04-01", "2022-07-01")])
    monkeypatch.setattr(cf, "ProcessPoolExecutor", _Serial)
    monkeypatch.setattr(V, "_one", lambda job: {
        "arm": "v2champ", "window": [job[2], job[3]], "champion_cfg": job[0]["k"],
        "net_profit_liquidation": 1.0, "seconds": 0.0})
    V.run(cat, 1)
    os.remove(os.path.join(cat, "AUDUSD_champA.json"))
    card("champB", 900.0)
    monkeypatch.setattr(V, "census_windows", lambda rid: [
        ("2022-01-01", "2022-04-01"), ("2022-04-01", "2022-07-01"),
        ("2022-07-01", "2022-10-01")])
    V.run(cat, 1)
    d = os.path.join(tmp, "run_catalog", "V2JUDGE_cat")
    rows = json.load(open(os.path.join(d, "runs.json")))
    assert [r["champion_cfg"] for r in rows] == ["champB"] * 3
    sup = json.load(open(os.path.join(d, "runs_superseded.json")))
    assert [r["champion_cfg"] for r in sup] == ["champA"] * 2
    # the judge reads only rows of the champion in champion.json
    assert len(V.current_rows(d)) == 3
