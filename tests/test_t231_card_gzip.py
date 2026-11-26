# -*- coding: utf-8 -*-
"""T-231 (06.09): catalog cards may be *.json.gz. The store, the judges and the
drivers read both forms through python_bridge/catalog/cardfile.py; the
compressor takes only finished catalogs and verifies every card byte-for-byte
before the plain file goes; a script that globs *.json past the helper is
named by the lint (it would see an EMPTY catalog, silently)."""
import gzip
import importlib.util
import json
import os
import sqlite3
import sys
import time

import pytest

from conftest import requires_exe  # noqa: E402

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402


def _mod(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _gz():
    return _mod("catalog_gzip_t", "scripts/catalog_gzip.py")


def _old(path, days=2.0):
    t = time.time() - days * 86400
    os.utime(path, (t, t))


# ---------------- cardfile ----------------

def test_cardfile_reads_both_forms_and_lists_each_card_once(tmp_path):
    a = tmp_path / "EURUSD_NA_NA_NA_BS_aaaa1111.json"
    cardfile.write_json(str(a), {"run_id": "aaaa1111", "x": [1, 2, 3]})
    b = tmp_path / "EURUSD_NA_NA_NA_BS_bbbb2222.json.gz"
    cardfile.write_json(str(b), {"run_id": "bbbb2222"})
    assert cardfile.read_json(str(a))["x"] == [1, 2, 3]
    assert cardfile.read_json(str(b))["run_id"] == "bbbb2222"
    # the twin is tried when the named form is missing
    assert cardfile.read_json(str(tmp_path / "EURUSD_NA_NA_NA_BS_bbbb2222.json"))["run_id"] == "bbbb2222"
    assert cardfile.resolve(str(a) + ".gz") == str(a)
    assert cardfile.card_names(str(tmp_path)) == ["EURUSD_NA_NA_NA_BS_aaaa1111.json", "EURUSD_NA_NA_NA_BS_bbbb2222.json.gz"]
    assert cardfile.find_card(str(tmp_path), "*_bbbb2222") == str(b)
    assert cardfile.stem(str(b)) == "EURUSD_NA_NA_NA_BS_bbbb2222"


def test_cardfile_plain_wins_over_its_gz_twin(tmp_path):
    p = tmp_path / "X_NA_NA_NA_BS_cccc3333.json"
    cardfile.write_json(str(p) + ".gz", {"v": "old"})
    cardfile.write_json(str(p), {"v": "new"})
    paths = cardfile.card_paths(str(tmp_path))
    assert paths == [str(p)]
    assert cardfile.read_json(str(p))["v"] == "new"


# ---------------- store ----------------

def test_store_reads_rebuilds_and_deletes_compressed_cards(tmp_path):
    cat = RunCatalog(str(tmp_path))
    rid = cat.create_run(config={"grid_step_base_pips_buy": 20}, symbol="EURCAD", broker="x", direction="BS")
    cat.close()
    gz = _gz()
    plain = [p for p in os.listdir(tmp_path) if p.endswith(".json")]
    assert len(plain) == 1 and gz.is_card_file(plain[0])
    src = os.path.join(str(tmp_path), plain[0])
    a, b = gz.compress_card(src)
    assert a > b > 0 and not os.path.exists(src) and os.path.exists(src + ".gz")
    # registry updated by basename, keeping the column's own style
    assert gz.update_registry(str(tmp_path), [(src, src + ".gz")]) == 1
    fp = sqlite3.connect(os.path.join(str(tmp_path), "registry.sqlite3")).execute(
        "select file_path from runs").fetchone()[0]
    assert fp.endswith(".json.gz")
    cat = RunCatalog(str(tmp_path))
    assert cat.get_document(rid)["config"]["grid_step_base_pips_buy"] == 20
    assert cat.rebuild_index() == 1
    assert cat.get_document(rid)["run_id"] == rid
    cat.delete_run(rid)
    cat.close()
    assert not os.path.exists(src + ".gz")


def test_store_resolves_a_registry_that_still_names_the_plain_file(tmp_path):
    cat = RunCatalog(str(tmp_path))
    rid = cat.create_run(config={"grid_step_base_pips_buy": 25}, symbol="EURCAD", broker="x", direction="BS")
    cat.close()
    src = os.path.join(str(tmp_path), [p for p in os.listdir(tmp_path) if p.endswith(".json")][0])
    _gz().compress_card(src)            # registry NOT updated on purpose
    cat = RunCatalog(str(tmp_path))
    assert cat.get_document(rid)["config"]["grid_step_base_pips_buy"] == 25
    # a rewrite (set_scores renames) removes the gz twin and leaves one plain card
    cat.set_scores(rid, overall=1.0)
    cat.close()
    names = cardfile.card_names(str(tmp_path))
    assert len(names) == 1 and names[0].endswith(".json")


# ---------------- compressor ----------------

def test_card_name_rule_leaves_state_files_alone():
    gz = _gz()
    assert gz.is_card_file("EURUSD_NA_NA_NA_BS_79ae8b33.json")
    assert gz.is_card_file("BSK_EURCAD_2025_1a2b3c4d5e.json")
    for name in ("wf_state.json", "manifest.json", "arms.json", "_pareto_front.json", "champions.json",
                 "quarters.json", "EURUSD_NA_NA_NA_BS_79ae8b33.cert.json", "registry.sqlite3",
                 "EURUSD_NA_NA_NA_BS_79ae8b33.json.corrupt-2026-09-06"):
        assert not gz.is_card_file(name), name


def _catalog(root, name, n=3, days_old=2.0):
    d = root / name
    d.mkdir(parents=True)
    for i in range(n):
        p = d / ("EURUSD_NA_NA_NA_BS_%08x.json" % (0xa0000 + i))
        p.write_text(json.dumps({"run_id": "%08x" % (0xa0000 + i), "cycles": list(range(200))}), encoding="utf-8")
        _old(str(p), days_old)
    (d / "wf_state.json").write_text("{}", encoding="utf-8")
    _old(str(d / "wf_state.json"), days_old)
    _old(str(d), days_old)
    return d


def test_plan_takes_finished_catalogs_and_skips_young_live_tracked_and_unknown(tmp_path):
    gz = _gz()
    _catalog(tmp_path, "V9_DONE")
    _catalog(tmp_path, "V9_YOUNG", days_old=0.01)
    _catalog(tmp_path, "V9_LIVE")
    _catalog(tmp_path, "YEAR_VERIFY")
    (tmp_path / "_queue").mkdir()
    pl = gz.plan(str(tmp_path), quiet_hours=2.0, cmdlines=["python x.py --catalog V9_LIVE"], tracked={"YEAR_VERIFY"})
    assert [os.path.basename(c) for c, _, _ in pl["todo"]] == ["V9_DONE"]
    assert len(pl["todo"][0][1]) == 3
    why = dict(pl["skipped"])
    assert "V9_YOUNG" in why and "V9_LIVE" in why and "YEAR_VERIFY" in why
    # an empty process table is UNKNOWN, not "nobody writes"
    pl2 = gz.plan(str(tmp_path), quiet_hours=2.0, cmdlines=[], tracked=set())
    assert pl2["todo"] == [] and all("процесс" in w for _, w in pl2["skipped"] if _ != "_queue" and _ != "YEAR_VERIFY")
    # the compressor's own command line names its target and is not a writer
    pl3 = gz.plan(str(tmp_path), quiet_hours=2.0, tracked={"YEAR_VERIFY"},
                  cmdlines=["python scripts/catalog_gzip.py --apply --only V9_DONE", "gui_server.py"])
    assert [os.path.basename(c) for c, _, _ in pl3["todo"]] == ["V9_DONE", "V9_LIVE"]


def test_nested_fold_cards_are_taken_with_their_own_registry(tmp_path):
    gz = _gz()
    top = _catalog(tmp_path, "WF_X", n=1)
    fold = _catalog(top, "fold3", n=2)
    cat = RunCatalog(str(fold))                     # a registry inside the fold
    rid = cat.create_run(config={"grid_step_base_pips_buy": 30}, symbol="EURCAD", broker="x", direction="BS")
    cat.close()
    for p in fold.glob("*.json"):
        _old(str(p))
    _old(str(fold / "registry.sqlite3"))
    _old(str(fold))
    _old(str(top))
    pl = gz.plan(str(tmp_path), quiet_hours=2.0, cmdlines=["x"], tracked=set())
    assert len(pl["todo"]) == 1 and len(pl["todo"][0][1]) == 4
    r = gz.apply_catalog(str(top), pl["todo"][0][1], workers=2)
    assert r["n"] == 4 and not r["errors"] and r["registry_rows"] == 1
    cat = RunCatalog(str(fold))
    assert cat.get_document(rid)["config"]["grid_step_base_pips_buy"] == 30
    cat.close()


def test_apply_round_trips_bytes_keeps_mtime_and_inflates_back(tmp_path):
    gz = _gz()
    d = _catalog(tmp_path, "V9_DONE")
    cards = sorted(str(p) for p in d.glob("*.json") if gz.is_card_file(p.name))
    raw = {p: open(p, "rb").read() for p in cards}
    mt = {p: os.path.getmtime(p) for p in cards}
    r = gz.apply_catalog(str(d), cards, workers=2)
    assert r["n"] == 3 and not r["errors"] and r["out"] < r["in"]
    for p in cards:
        assert not os.path.exists(p)
        with gzip.open(p + ".gz", "rb") as f:
            assert f.read() == raw[p]
        assert abs(os.path.getmtime(p + ".gz") - mt[p]) < 2
    assert (d / "wf_state.json").exists()
    r2 = gz.apply_catalog(str(d), [p + ".gz" for p in cards], workers=2, direction="inflate")
    assert r2["n"] == 3 and not r2["errors"]
    for p in cards:
        assert open(p, "rb").read() == raw[p] and not os.path.exists(p + ".gz")


@requires_exe("powershell")   # process table comes from Get-CimInstance
def test_run_dry_changes_nothing_and_budget_bounds_a_pass(tmp_path, monkeypatch):
    gz = _gz()
    _catalog(tmp_path, "V9_A", n=4)
    _catalog(tmp_path, "V9_B", n=4)
    monkeypatch.setattr(gz, "CATALOG_ROOT", str(tmp_path))
    monkeypatch.setattr(gz, "local_cmdlines", lambda: ["something alive"])
    monkeypatch.setattr(gz, "tracked_catalogs", lambda root=None: set())
    monkeypatch.setattr(gz, "LOG", str(tmp_path / "log.txt"))
    monkeypatch.setattr(gz, "LOCK", str(tmp_path / "gz.lock"))   # never the production lock
    monkeypatch.setattr(gz, "plan", lambda **kw: gz.__dict__["_plan_orig"](root=str(tmp_path), **kw))
    gz.__dict__["_plan_orig"] = _mod("catalog_gzip_t2", "scripts/catalog_gzip.py").plan
    r = gz.run(False, 2.0, None, 2, 0.0)
    assert r["cats"] == 2 and r["cards"] == 8
    assert len(list(tmp_path.glob("*/*.json.gz"))) == 0
    tiny = 1e-6                                  # smaller than one catalog: the first still goes
    r = gz.run(True, 2.0, None, 2, tiny)
    assert r["cats"] == 1 and r["cards"] == 4
    assert len(list(tmp_path.glob("*/*.json.gz"))) == 4


def test_second_compressor_yields_to_the_lock(tmp_path, monkeypatch):
    gz = _gz()
    lock = tmp_path / "gz.lock"
    monkeypatch.setattr(gz, "LOCK", str(lock))
    # the worker is stubbed: on 06.09 this very test took the REAL lock (default
    # argument bound at import) and compressed 31 real catalogs before the
    # timeout - a test of the compressor must never reach run_catalog/
    calls = []
    monkeypatch.setattr(gz, "_run", lambda *a, **k: calls.append(a) or {"cats": 1, "cards": 0, "in": 0, "out": 0, "skipped": []})
    assert gz.take_lock(str(lock)) is True
    assert gz.take_lock(str(lock)) is False              # held
    r = gz.run(True, 2.0, None, 2, 0.0)
    assert r["cats"] == 0 and r["skipped"] == [("*", "замок занят")] and calls == []
    _old(str(lock), days=1.0)                            # a dead owner's lock is taken over
    assert gz.take_lock(str(lock)) is True
    gz.release_lock(str(lock))
    assert not lock.exists()
    r = gz.run(True, 2.0, None, 2, 0.0)                  # free lock: the worker runs once, lock released after
    assert r["cats"] == 1 and len(calls) == 1 and not lock.exists()


# ---------------- callers and the lint ----------------

def test_fleet_heal_calls_the_compressor_and_preflight_runs_the_lint():
    src = open(os.path.join(ROOT, "scripts", "fleet_heal.py"), encoding="utf-8").read()
    assert "catalog_gzip.py" in src and "gzip_cards(a.apply)" in src
    pre = open(os.path.join(ROOT, "scripts", "preflight.py"), encoding="utf-8").read()
    assert "cardfile_lint.py" in pre
    # the task script logs only passes matching its word list: without "gzip:"
    # the first automatic pass (36 catalogs, 7.82 -> 1.54 GB) left no trace
    ps1 = open(os.path.join(ROOT, "scripts", "fleet_heal_task.ps1"), encoding="utf-8-sig").read()
    assert "gzip:" in ps1


def test_lint_names_a_json_glob_past_cardfile(tmp_path):
    lint = _mod("cardfile_lint_t", "scripts/cardfile_lint.py")
    bad = tmp_path / "bad.py"
    bad.write_text('import glob\nfor p in glob.glob(os.path.join(cat_dir, "*.json")):\n    pass\n', encoding="utf-8")
    good = tmp_path / "good.py"
    good.write_text('from python_bridge.catalog import cardfile\nfor p in cardfile.card_paths(cat_dir):\n    pass\n', encoding="utf-8")
    valve = tmp_path / "valve.py"
    valve.write_text('# cards:ok - these are state files\nfor p in glob.glob(os.path.join(cat_dir, "*.json")):\n    pass\n', encoding="utf-8")
    off = lint.offenders([str(bad), str(good), str(valve)])
    assert [os.path.basename(f) for f, _ in off] == ["bad.py"]


def test_living_readers_import_cardfile():
    for rel in ("scripts/champions.py", "scripts/champion_judge.py", "scripts/t215_certify_catalog.py",
                "scripts/t215_champions_update.py", "scripts/side_lot_sweep.py", "scripts/t180_zero_lot_census.py",
                "scripts/t215_passport_batch.py", "scripts/t215_realmoney.py", "scripts/walk_forward.py",
                "scripts/wf_reselect.py", "scripts/t159_v2_judge.py", "scripts/t173_symbol_holdout.py",
                "scripts/t214_reselect.py", "scripts/catalog_doctor.py", "python_bridge/manager/launch_gates.py",
                "python_bridge/loadtest/mem_calibration.py"):
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "cardfile" in src, rel


def test_cert_path_is_the_same_for_a_card_and_its_gz_twin():
    """06.09 night: after compression every passported champion read as uncertified -
    the cert name was derived from "...json.gz"[:-5]."""
    cj = _mod("champion_judge_t", "scripts/champion_judge.py")
    plain = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_X", "X_NA_NA_NA_BS_deadbeef.json")
    assert cj.cert_path(plain) == cj.cert_path(plain + ".gz")
    assert cj.cert_path(plain).endswith("T215_PASSPORT_X__X_NA_NA_NA_BS_deadbeef.cert.json")


def test_kamikaze_launcher_inflates_a_compressed_base_card(tmp_path, monkeypatch):
    """06.09 22:00: the T-236 mini died on FileNotFoundError - the champion card named
    on the command line existed only as .json.gz."""
    km = _mod("kmk_launch_t", "scripts/kmk_launch.py")
    monkeypatch.setattr(km, "ROOT", str(tmp_path))
    card = tmp_path / "EURGBP_NA_NA_NA_BS_91c989d4.json"
    cardfile.write_json(str(card) + ".gz", {"run_id": "91c989d4", "config": {"lots_base_buy": 0.01}})
    plain = km.plain_base_card(str(card))            # asked by its .json name, exists as .gz
    assert plain.endswith(os.path.join("scratch", "kmk_base", "EURGBP_NA_NA_NA_BS_91c989d4.json"))
    assert json.load(open(plain, encoding="utf-8"))["run_id"] == "91c989d4"
    assert km.plain_base_card(plain) == plain           # a plain card passes through
