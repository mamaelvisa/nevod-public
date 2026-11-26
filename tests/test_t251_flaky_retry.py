# -*- coding: utf-8 -*-
"""T-251: a guard test that reddens under load must not cost a commit cycle.

08.09.2026, one morning: tests/test_cache_orphans.py, test_t226_lpt_and_arm_lock.py
and tests/test_dispatch_farm_return.py each failed once while the farm was under
load, blocked the commit, and passed on a plain re-run. Three cycles of 4-10
minutes bought nothing. So the fast sweep re-runs the FAILED IDS ONCE - and,
because "flaky" is an excuse that grows, it counts how often each test needs that
second chance and turns red when the habit sets in.

These tests pin the judgement, not the pytest plumbing: the rules are what will
be argued about later.
"""
import importlib.util
import json
import os
import sys
import time

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

_spec = importlib.util.spec_from_file_location("test_sweep", os.path.join(ROOT, "scripts", "test_sweep.py"))
sweep = importlib.util.module_from_spec(_spec)
sys.modules["test_sweep"] = sweep
_spec.loader.exec_module(sweep)


def test_a_test_that_passes_on_the_retry_is_not_red():
    red, lines = sweep.judge_rerun(["tests/test_a.py::t"], [], {})
    assert red is False
    assert any("нестабильный" in ln for ln in lines)


def test_a_test_that_fails_twice_stays_red():
    red, lines = sweep.judge_rerun([], ["tests/test_a.py::t"], {})
    assert red is True
    assert any("упал и на повторе" in ln for ln in lines)


def test_habitual_flakiness_is_a_broken_test_not_load():
    """Прощаем нагрузку, но не привычку: страж, которому раз за разом нужен
    второй шанс, ничего не охраняет."""
    red, lines = sweep.judge_rerun(["tests/test_a.py::t"], [], {"tests/test_a.py::t": sweep.FLAKY_MAX})
    assert red is True
    assert any("сломанный тест" in ln for ln in lines)
    red_ok, _ = sweep.judge_rerun(["tests/test_a.py::t"], [], {"tests/test_a.py::t": sweep.FLAKY_MAX - 2})
    assert red_ok is False


def test_a_habitual_flake_that_turns_the_run_red_is_named_in_the_state():
    """02.10: guard_red fired 11 times with '(имён нет)': the run was red for a habitual flake, failed_ids held only the tests that failed twice, and every consumer
    (the briefing, the watchdog, the alert) prints failed_ids - the culprit sat in flaky_ids, which nobody printed."""
    res = {"failed": 1, "failed_ids": ["tests/test_a.py::t"]}
    red, _lines = sweep.apply_rerun(res, ["tests/test_a.py::t"], [], {"tests/test_a.py::t": sweep.FLAKY_MAX})
    assert red is True and res["rc"] == 1
    assert res["failed_ids"] == ["tests/test_a.py::t"] and res["flaky_ids"] == ["tests/test_a.py::t"]
    assert res["failed"] == 1 and res["failed_first"] == 1                       # T-545: the final count names the habitual flake too


def test_an_excused_flake_is_not_named_as_a_failure():
    res = {"failed": 1, "failed_ids": ["tests/test_a.py::t"]}
    red, _lines = sweep.apply_rerun(res, ["tests/test_a.py::t"], [], {})
    assert red is False and res["rc"] == 0
    assert res["failed_ids"] == [] and res["flaky_ids"] == ["tests/test_a.py::t"]


def test_both_kinds_of_culprit_are_named_once_each():
    res = {"failed": 2, "failed_ids": ["tests/test_a.py::t", "tests/test_b.py::t"]}
    red, _lines = sweep.apply_rerun(res, ["tests/test_a.py::t"], ["tests/test_b.py::t"], {"tests/test_a.py::t": sweep.FLAKY_MAX})
    assert red is True and res["failed_ids"] == ["tests/test_b.py::t", "tests/test_a.py::t"]
    assert sweep.habitual_flaky(["tests/test_a.py::t", "tests/test_c.py::t"], {"tests/test_a.py::t": sweep.FLAKY_MAX}) == ["tests/test_a.py::t"]


def test_ten_flakes_that_all_passed_on_the_rerun_leave_no_red_count():
    """T-545, 04.10: the nightly full run failed 10 tests in the first pass, all ten passed on the rerun, and the record kept
    failed: 10 beside rc 0 and failed_ids [] - every reader calls `failed` red, so tests_red cried crit for a day on a green run."""
    ids = ["tests/test_x.py::t%d" % i for i in range(10)]
    res = {"failed": 10, "failed_ids": list(ids), "rc": 1, "passed": 4851}
    red, _lines = sweep.apply_rerun(res, ids, [], {})
    assert red is False and res["rc"] == 0
    assert res["failed"] is None and res["failed_first"] == 10 and res["failed_ids"] == []


def test_a_red_run_keeps_a_final_count_that_names_who_is_red():
    res = {"failed": 3, "failed_ids": ["a", "b", "c"]}
    red, _lines = sweep.apply_rerun(res, ["a"], ["b", "c"], {})
    assert red is True and res["failed"] == 2 and res["failed_first"] == 3 and res["failed_ids"] == ["b", "c"]


def test_the_stale_record_of_the_old_format_is_healed_not_hand_edited():
    state = {"full": {"passed": 4851, "failed": 10, "failed_ids": [], "rc": 0, "flaky_ids": ["x"]},
             "fast": {"passed": 2032, "failed": None, "failed_ids": [], "rc": 0}}
    out = sweep.normalize_state(state)
    assert out["full"]["failed"] is None and out["full"]["failed_first"] == 10
    assert out["fast"]["failed"] is None and "failed_first" not in out["fast"]
    really_red = {"full": {"failed": 2, "failed_ids": ["a", "b"], "rc": 1}}
    assert sweep.normalize_state(really_red)["full"]["failed"] == 2        # a red record is not touched
    older = {"full": {"failed": 3}}                                        # no rc at all: red stays red
    assert sweep.normalize_state(older)["full"]["failed"] == 3


def test_a_run_heals_the_other_modes_stale_record_when_it_writes_its_own(tmp_path, monkeypatch):
    """The call site of normalize_state: the stale nightly record is healed by the next hourly run, with no hand edit."""
    state_file = tmp_path / "test_state.json"
    state_file.write_text(json.dumps({"full": {"passed": 4851, "failed": 10, "failed_ids": [], "rc": 0}}), encoding="utf-8")

    class R:
        returncode, stdout, stderr = 0, "5 passed in 1.0s", ""

    monkeypatch.setattr(sweep, "STATE", str(state_file))
    monkeypatch.setattr(sweep, "_head", lambda: "abc123")
    monkeypatch.setattr(sweep.subprocess, "run", lambda *a, **k: R())
    assert sweep._run_locked("fast", quiet=True) == 0
    st = json.loads(state_file.read_text(encoding="utf-8"))
    assert st["full"]["failed"] is None and st["full"]["failed_first"] == 10
    assert st["fast"]["rc"] == 0 and st["fast"]["passed"] == 5


def test_the_alarm_reader_stays_quiet_on_a_green_run_with_excused_flakes(tmp_path, monkeypatch):
    """The reader that cried: health_sweep.check_tests_red reads `failed`. Fed the record the sweep itself writes for ten excused
    flakes it must return no problem; fed the stale record of the old format it still cries, until normalize_state heals it."""
    import datetime as dt
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import health_sweep as hs
    ids = ["tests/test_x.py::t%d" % i for i in range(10)]
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    res = {"passed": 4851, "failed": 10, "failed_ids": list(ids), "rc": 1, "at": now}
    stale = {"full": json.loads(json.dumps(res))}
    sweep.apply_rerun(res, ids, [], {})
    (tmp_path / "logs").mkdir()
    state_file = tmp_path / "logs" / "test_state.json"
    monkeypatch.setattr(hs, "ROOT", str(tmp_path))

    state_file.write_text(json.dumps({"full": res}), encoding="utf-8")
    assert [p.key for p in hs.check_tests_red()] == []

    stale["full"].update({"rc": 0, "failed_ids": []})                      # what the pre-T-545 sweep left: green verdict, red count
    state_file.write_text(json.dumps(stale), encoding="utf-8")
    assert [p.key for p in hs.check_tests_red()] == ["tests_red"]
    state_file.write_text(json.dumps(sweep.normalize_state(stale)), encoding="utf-8")
    assert [p.key for p in hs.check_tests_red()] == []


def test_flake_history_counts_only_inside_the_window(tmp_path):
    p = str(tmp_path / "flaky.jsonl")
    now = time.time()
    sweep.note_flaky(["tests/test_a.py::t"], "fast", path=p, now=now - 3 * 86400)
    sweep.note_flaky(["tests/test_a.py::t", "tests/test_b.py::t"], "fast", path=p, now=now - 1 * 86400)
    sweep.note_flaky(["tests/test_a.py::t"], "fast", path=p, now=now - 30 * 86400)   # вне окна
    hist = sweep.flaky_history(path=p, window_days=7, now=now)
    assert hist == {"tests/test_a.py::t": 2, "tests/test_b.py::t": 1}


def test_flake_history_survives_a_broken_line(tmp_path):
    p = str(tmp_path / "flaky.jsonl")
    sweep.note_flaky(["tests/test_a.py::t"], "fast", path=p)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("{это не json\n")
    assert sweep.flaky_history(path=p) == {"tests/test_a.py::t": 1}


def test_the_flake_is_written_down_not_swallowed(tmp_path):
    """Молчаливое прощение - это и есть то, как «иногда падает» живёт годами."""
    p = str(tmp_path / "flaky.jsonl")
    sweep.note_flaky(["tests/test_a.py::t"], "fast", path=p)
    rec = json.loads(open(p, encoding="utf-8").read().strip())
    assert rec["flaky"] == ["tests/test_a.py::t"] and rec["mode"] == "fast" and rec["ts"] > 0


def test_nothing_is_written_when_nothing_flaked(tmp_path):
    p = str(tmp_path / "flaky.jsonl")
    sweep.note_flaky([], "fast", path=p)
    assert not os.path.exists(p)


def test_a_collection_error_is_never_forgiven(monkeypatch):
    """Повтор, упавший НЕ на тесте (сбор, импорт), не даёт списка FAILED -
    и это ровно тот случай, когда прощение спрятало бы поломку целиком."""
    class R:
        returncode, stdout, stderr = 2, "ERROR tests/test_a.py - ImportError", ""

    monkeypatch.setattr(sweep.subprocess, "run", lambda *a, **k: R())
    flaky, still = sweep._rerun(["tests/test_a.py::t"])
    assert flaky == [] and still == ["tests/test_a.py::t"]


def test_retry_runs_only_the_failed_ids(monkeypatch):
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "1 passed", ""

    def fake_run(argv, **kw):
        seen["argv"] = argv
        return R()

    monkeypatch.setattr(sweep.subprocess, "run", fake_run)
    flaky, still = sweep._rerun(["tests/test_a.py::t"])
    assert flaky == ["tests/test_a.py::t"] and still == []
    assert seen["argv"][-1] == "tests/test_a.py::t"
    assert "tests/" not in seen["argv"], "повторять надо упавшие, а не весь набор"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
