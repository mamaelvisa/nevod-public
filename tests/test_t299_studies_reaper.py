# -*- coding: utf-8 -*-
"""T-299 (15.09): the scratch reaper worked one level above the garbage.

`scratch/study_t260_daily` is ONE top-level entry and stays alive as long as
campaigns of that name run, so the top-level reaper never touched it - while
inside it sat 24 960 per-job directories holding 25.07 GB, 19 199 of them
untouched for over a day. The volume had 15.2 GB free at the time, which is
the fleet's own worker disk floor. These tests pin the death test: the client
pid must be dead AND the directory must be old - two independent signatures,
because pids get reused and age alone cannot tell a dead job from a slow one.
"""
import importlib.util
import json
import os
import sys
import time

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _gc():
    spec = importlib.util.spec_from_file_location(
        "cache_gc_t299", os.path.join(ROOT, "scripts", "cache_gc.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_dead_pid_and_old_is_the_only_reapable_combination():
    gc = _gc()
    live = {44920, 111}
    entries = [
        ("study_t260_daily_AUDNZD_44920_993651", 44920, 99.0),   # жив: не трогать никогда
        ("study_t260_daily_AUDCAD_11056_0a600f", 11056, 30.0),   # мёртв и стар: снять
        ("study_t260_daily_EURCAD_11057_c6970e", 11057, 2.0),    # мёртв, но молод: оставить
        ("study_t260_daily_EURUSD_111_aaaaaa", 111, 500.0),      # жив и очень стар: оставить
    ]
    dead = gc.studies_plan(entries, live, cmdlines=["python x.py"], hours=6.0)
    assert dead == ["study_t260_daily_AUDCAD_11056_0a600f"], dead


def test_unknown_pid_is_never_reaped():
    """Неизвестность не есть смерть: без pid каталог остаётся, сколько бы ни лежал."""
    gc = _gc()
    dead = gc.studies_plan([("study_broken_name", None, 10000.0)], {1},
                           cmdlines=["python x.py"], hours=6.0)
    assert dead == []


def test_name_in_a_live_command_line_is_never_reaped():
    gc = _gc()
    name = "study_t260_daily_AUDCAD_11056_0a600f"
    dead = gc.studies_plan([(name, 11056, 99.0)], live_pids={1},
                           cmdlines=["python run.py --scratch scratch/%s" % name],
                           hours=6.0)
    assert dead == []


def test_empty_process_table_reaps_nothing(tmp_path, capsys):
    """Пустая таблица процессов - это «спросить не удалось», а не «никто не жив»."""
    gc = _gc()
    top = tmp_path / "study_x"
    (top / "study_x_EURUSD_999_aaa").mkdir(parents=True)
    r = gc.sweep_studies_local(True, hours=0.0, root=str(tmp_path),
                               live_pids=set(), cmdlines=[])
    assert r["dead"] == [] and r["freed_gb"] == 0.0
    assert (top / "study_x_EURUSD_999_aaa").exists()
    assert "НИЧЕГО не трогаю" in capsys.readouterr().out


def test_pid_comes_from_ns_meta_first_then_from_the_name(tmp_path):
    gc = _gc()
    d = tmp_path / "study_x_EURUSD_777_aaa"
    d.mkdir(parents=True)
    assert gc._pid_of_study(str(d), d.name) == 777          # из имени
    (d / "NS.meta").write_text(json.dumps({"client_pid": 31337}), encoding="utf-8")
    assert gc._pid_of_study(str(d), d.name) == 31337        # NS.meta главнее
    (d / "NS.meta").write_text("не json", encoding="utf-8")
    assert gc._pid_of_study(str(d), d.name) == 777          # битый - откат на имя


def test_dry_run_lists_but_deletes_nothing(tmp_path):
    gc = _gc()
    d = tmp_path / "study_x" / "study_x_EURUSD_999_aaa"
    d.mkdir(parents=True)
    (d / "LEASE").write_text("1", encoding="utf-8")
    old = time.time() - 48 * 3600
    os.utime(d, (old, old))
    os.utime(d / "LEASE", (old, old))
    r = gc.sweep_studies_local(False, hours=6.0, root=str(tmp_path),
                               live_pids={1}, cmdlines=["python x.py"])
    assert r["dead"] == ["study_x_EURUSD_999_aaa"] and r["applied"] is False
    assert d.exists(), "примерка обязана ничего не удалять"


def test_apply_removes_the_dead_and_keeps_the_live(tmp_path):
    gc = _gc()
    top = tmp_path / "study_x"
    dead = top / "study_x_EURUSD_999_aaa"
    live = top / "study_x_EURUSD_44920_bbb"
    for d in (dead, live):
        d.mkdir(parents=True)
        (d / "LEASE").write_text("1", encoding="utf-8")
    old = time.time() - 48 * 3600
    for d in (dead, live):
        os.utime(d / "LEASE", (old, old))
        os.utime(d, (old, old))
    r = gc.sweep_studies_local(True, hours=6.0, root=str(tmp_path),
                               live_pids={44920}, cmdlines=["python x.py"])
    assert r["dead"] == ["study_x_EURUSD_999_aaa"] and r["applied"] is True
    assert not dead.exists()
    assert live.exists(), "каталог живого клиента не трогается НИКОГДА"


def test_only_study_prefixed_tops_are_walked(tmp_path):
    """Жнец ходит только в scratch/study_*, а не по всему scratch."""
    gc = _gc()
    other = tmp_path / "preflight" / "study_x_EURUSD_999_aaa"
    other.mkdir(parents=True)
    old = time.time() - 48 * 3600
    os.utime(other, (old, old))
    r = gc.sweep_studies_local(True, hours=6.0, root=str(tmp_path),
                               live_pids={1}, cmdlines=["python x.py"])
    assert r["seen"] == 0 and other.exists()


def test_age_follows_the_newest_child_not_the_directory_alone():
    """result.json приходит позже feed - возраст обязан считаться по детям."""
    gc = _gc()
    import tempfile
    d = tempfile.mkdtemp()
    sub = os.path.join(d, "study_x_EURUSD_999_aaa")
    os.makedirs(os.path.join(sub, "remote_out"))
    old = time.time() - 48 * 3600
    os.utime(os.path.join(sub, "remote_out"), (old, old))
    os.utime(sub, (old, old))
    assert gc._study_age_hours(sub, time.time()) > 24
    # задание дописало результат - каталог снова живой, хотя сам он не менялся
    os.utime(os.path.join(sub, "remote_out"), (time.time(), time.time()))
    os.utime(sub, (old, old))
    assert gc._study_age_hours(sub, time.time()) < 1
