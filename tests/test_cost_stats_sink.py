# -*- coding: utf-8 -*-
"""NEVOD_COST_STATS: the instrument worked and still answered nobody (T-020).

The original phrasing of the task was "cost_stats does not work". Reading
the code corrected it: the gate always worked, it just put the numbers in
the run payload while whoever wanted them went looking for a FILE. An
instrument that reports where nobody reads is the same failure as no
instrument - the class this project keeps paying for.

So the variable takes a path too. What must not break is the old
behaviour: "1" writes into the payload and nothing else, because campaigns
set it that way and a surprise file per trial would be litter at best.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.loadtest.supervisor_worker import emit_cost_stats  # noqa: E402

SNAPSHOT = {"swap": -12.54, "commission": -6.26, "lot_nights": 6.78, "orders": 182}


def _run(monkeypatch, value):
    monkeypatch.setenv("NEVOD_COST_STATS", value)
    monkeypatch.setattr("python_bridge.engine.costs.cost_stats_snapshot",
                        lambda: dict(SNAPSHOT))
    payload = {}
    written = emit_cost_stats(payload, "EURUSD", "2025-01-01", "2025-02-01")
    return payload, written


def test_unset_touches_nothing(monkeypatch):
    monkeypatch.delenv("NEVOD_COST_STATS", raising=False)
    payload = {}
    assert emit_cost_stats(payload, "EURUSD", "2025-01-01", "2025-02-01") is None
    assert payload == {}


def test_one_keeps_the_old_payload_only_behaviour(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    payload, written = _run(monkeypatch, "1")
    assert payload["cost_stats"]["orders"] == 182
    assert written is None
    assert list(tmp_path.iterdir()) == []          # no surprise file


def test_a_path_gets_the_numbers_written_to_it(monkeypatch, tmp_path):
    dst = tmp_path / "sub" / "costs.json"
    payload, written = _run(monkeypatch, str(dst))
    assert written == str(dst)
    doc = json.loads(dst.read_text(encoding="utf-8"))
    assert doc["cost_stats"] == payload["cost_stats"]
    assert doc["symbol"] == "EURUSD"
    assert doc["period"] == ["2025-01-01", "2025-02-01"]


def test_a_directory_gets_a_named_file_inside_it(monkeypatch, tmp_path):
    _run(monkeypatch, str(tmp_path))
    assert (tmp_path / "cost_stats.json").exists()


def test_a_failed_write_is_loud_and_does_not_kill_the_trial(monkeypatch,
                                                            tmp_path, capsys):
    """Costs are a diagnostic; losing them must never lose the run. But an
    empty place where a file was expected is exactly what started this
    task, so the failure has to be said out loud."""
    blocked = tmp_path / "file.txt"
    blocked.write_text("x", encoding="utf-8")
    payload, written = _run(monkeypatch, str(blocked / "nested" / "c.json"))
    assert payload["cost_stats"]["orders"] == 182     # the trial survived
    assert written is None
    assert "НЕ ЗАПИСАН" in capsys.readouterr().err


def test_the_period_is_taken_from_the_run_not_invented(monkeypatch, tmp_path):
    """A costs file that cannot say WHICH window it measured is a number
    without a subject - the shape of finding this project already regrets."""
    from datetime import datetime
    monkeypatch.setenv("NEVOD_COST_STATS", str(tmp_path / "c.json"))
    monkeypatch.setattr("python_bridge.engine.costs.cost_stats_snapshot",
                        lambda: dict(SNAPSHOT))
    emit_cost_stats({}, "XAUUSD", datetime(2024, 6, 1), datetime(2024, 9, 1))
    doc = json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))
    assert doc["symbol"] == "XAUUSD"
    assert doc["period"] == ["2024-06-01", "2024-09-01"]
