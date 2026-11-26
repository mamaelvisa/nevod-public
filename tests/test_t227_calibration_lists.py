# -*- coding: utf-8 -*-
"""T-227 (06.09): the memory-calibration bootstrap died on a LIST read as a card.
Source: run_catalog/CRASH_CATALOG/replay_EURCAD_dc36b475.json - a replay list
whose name ends in a real run id, so the run_id -> card index (basename split
on the last '_') pointed a log line's run_id at it and doc.get() raised
AttributeError, which the loader did not catch: «bootstrap failed, falling
back to the plain formula». The index now takes card-shaped names only and a
non-dict document is skipped."""
import json
import os
import sys

import pytest

from conftest import requires_windows  # noqa: E402

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.loadtest import mem_calibration as mc  # noqa: E402


def _card(cfg):
    return {"run_id": "dc36b475", "symbol": "EURCAD", "config": cfg}


def _setup(tmp_path):
    cat = tmp_path / "run_catalog"
    (cat / "CRASH_CATALOG").mkdir(parents=True)
    (cat / "V9_EURCAD_CONS").mkdir()
    # the list that shares the run id, sorted BEFORE the real catalog
    (cat / "CRASH_CATALOG" / "replay_EURCAD_dc36b475.json").write_text(json.dumps([{"x": 1}]), encoding="utf-8")
    (cat / "V9_EURCAD_CONS" / "EURCAD_NA_NA_NA_BS_dc36b475.json").write_text(
        json.dumps(_card({"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 20})), encoding="utf-8")
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "campaign.log").write_text(
        "[mem-calibration] run=dc36b475 tick_count=1000000 peak_memory_mb=1234.5\n", encoding="utf-8")
    return str(logs / "*.log"), str(cat / "*" / "*.json")


def test_list_named_like_a_card_does_not_poison_the_index(tmp_path):
    log_glob, cat_glob = _setup(tmp_path)
    store = mc.load_from_logs(log_glob, cat_glob)
    assert len(store.records) == 1 and store.records[0].symbol == "EURCAD"


def test_cached_loader_survives_the_same_list(tmp_path):
    log_glob, cat_glob = _setup(tmp_path)
    store = mc.load_from_logs_cached(log_glob, cat_glob, cache_path=str(tmp_path / "cache.json"))
    assert len(store.records) == 1
    # a second call served from the cache gives the same answer
    store2 = mc.load_from_logs_cached(log_glob, cat_glob, cache_path=str(tmp_path / "cache.json"))
    assert len(store2.records) == 1


def test_index_prefers_the_card_even_when_the_list_sorts_first(tmp_path):
    log_glob, cat_glob = _setup(tmp_path)
    idx = mc.card_index(cat_glob)
    assert idx["dc36b475"].endswith("EURCAD_NA_NA_NA_BS_dc36b475.json")


@requires_windows("case-insensitive paths (os.path.normcase)")
def test_cache_key_ignores_case_and_separator_spelling(tmp_path):
    p = tmp_path / "Camp.log"
    p.write_text("x", encoding="utf-8")
    a = mc.cache_key(str(p))
    b = mc.cache_key(str(p).replace("\\", "/").upper())
    assert a == b


@requires_windows("case-insensitive paths (os.path.normcase)")
def test_cached_loader_reuses_a_cache_written_under_another_spelling(tmp_path, capsys):
    log_glob, cat_glob = _setup(tmp_path)
    cache = str(tmp_path / "cache.json")
    mc.load_from_logs_cached(log_glob, cat_glob, cache_path=cache)
    capsys.readouterr()
    # the same files, spelled differently (case) - the watchdog's 8.3 CWD case
    other_glob = log_glob.upper() if log_glob != log_glob.upper() else log_glob.lower()
    store = mc.load_from_logs_cached(other_glob, cat_glob, cache_path=cache)
    out = capsys.readouterr().out
    assert len(store.records) == 1
    assert "1 log files reused, 0 parsed fresh" in out, out
