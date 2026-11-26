# -*- coding: utf-8 -*-
"""T-230 (06.09): dead dispatcher watch directories on the farm are reaped by
the janitor (cache_gc --scratch), called by fleet_heal's routine sweep - not
by a duty session over ssh. 268 of 322 were dead that morning."""
import importlib.util
import os
import sys

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _gc():
    spec = importlib.util.spec_from_file_location("cache_gc_t", os.path.join(ROOT, "scripts", "cache_gc.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_plan_reaps_only_old_and_ownerless():
    gc = _gc()
    live = {"dispatch_watch_t136_wf_mts43200_EURCAD_13216_27d110"}
    listing = [
        ("dispatch_watch_t136_wf_mts43200_EURCAD_13216_27d110", 30.0),      # live, old: keep
        ("dispatch_watch_t136_wf_mts43200_EURCAD_13216_27d110_out", 30.0),  # its _out: keep
        ("dispatch_watch_study_side_lot_NZDCAD_2260_0cef7f", 40.0),         # dead, old: reap
        ("dispatch_watch_study_side_lot_NZDCAD_2260_0cef7f_out", 40.0),     # reap
        ("dispatch_watch_study_t215_realmoney_EURCHF_12956_8607c5", 2.0),   # dead but young: keep
    ]
    dead = gc.scratch_plan(listing, live, hours=6.0)
    assert dead == ["dispatch_watch_study_side_lot_NZDCAD_2260_0cef7f",
                    "dispatch_watch_study_side_lot_NZDCAD_2260_0cef7f_out"]


def test_sweep_dry_lists_but_never_deletes():
    gc = _gc()
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return ("LIVE dispatch_watch_alive_1_aaaa\n"
                "DIR dispatch_watch_alive_1_aaaa 1000\n"
                "DIR dispatch_watch_dead_2_bbbb 1000\n"
                "DIR dispatch_watch_dead_2_bbbb_out 1000\n"
                "NOW 100000\n")
    res = gc.sweep_scratch(apply=False, hours=6.0, runner=runner)
    assert res["dead"] == ["dispatch_watch_dead_2_bbbb", "dispatch_watch_dead_2_bbbb_out"]
    assert res["applied"] is False and len(calls) == 1
    assert "rm -rf" not in calls[0] and "ps -eo args" in calls[0] and "pgrep" not in calls[0]


def test_sweep_apply_deletes_exactly_the_dead_ones():
    gc = _gc()
    calls = []

    def runner(cmd):
        calls.append(cmd)
        if "rm -rf" in cmd:
            return "ok\n"
        return ("LIVE dispatch_watch_alive_1_aaaa\n"
                "DIR dispatch_watch_alive_1_aaaa 1000\n"
                "DIR dispatch_watch_dead_2_bbbb 1000\n"
                "NOW 100000\n")
    res = gc.sweep_scratch(apply=True, hours=6.0, runner=runner)
    assert res["applied"] is True and res["dead"] == ["dispatch_watch_dead_2_bbbb"]
    rm = [c for c in calls if "rm -rf" in c]
    assert len(rm) == 1 and "dispatch_watch_dead_2_bbbb" in rm[0] and "alive" not in rm[0]


def test_farm_without_clock_answer_touches_nothing():
    gc = _gc()
    res = gc.sweep_scratch(apply=True, hours=6.0, runner=lambda cmd: "DIR dispatch_watch_x 1000\n")
    assert res["dead"] == [] and res["applied"] is False


def test_fleet_heal_routine_sweep_calls_the_scratch_reaper():
    src = open(os.path.join(ROOT, "scripts", "fleet_heal.py"), encoding="utf-8").read()
    assert '"--scratch"' in src, "fleet_heal must call cache_gc --scratch in its routine sweep (T-230)"


def test_fleet_heal_disk_low_reaches_for_unused_sidecars_first():
    src = open(os.path.join(ROOT, "scripts", "fleet_heal.py"), encoding="utf-8").read()
    i_un, i_cov = src.find('("--unused-now",)'), src.find('("--covered",)')
    assert 0 < i_un < i_cov, "DISK_LOW must try --unused-now before --covered (sidecars rebuild in 12 s)"


def test_local_plan_keeps_young_and_referenced_entries():
    gc = _gc()
    entries = [("study_t214_reselect", 5.0), ("t159_EURUSD", 10.0), ("wfv3_fold4", 20.0), ("fresh_dir", 0.5)]
    cmd = ["python scripts/t159_v2_judge.py --v2-judge run_catalog/X --scratch scratch/t159_EURUSD"]
    assert gc.scratch_local_plan(entries, cmd, days=3.0) == ["study_t214_reselect", "wfv3_fold4"]


def test_local_sweep_dry_and_apply(tmp_path):
    gc = _gc()
    import os, time
    old = tmp_path / "dead_old"; old.mkdir(); (old / "f.bin").write_bytes(b"x" * 1024)
    young = tmp_path / "young"; young.mkdir()
    live = tmp_path / "live_old"; live.mkdir()
    past = time.time() - 10 * 86400
    for d in (old, live):
        os.utime(d, (past, past))
    res = gc.sweep_scratch_local(False, days=3.0, cmdlines=["python x.py --scratch live_old"], root=str(tmp_path))
    assert res["dead"] == ["dead_old"] and res["applied"] is False and old.exists()
    res = gc.sweep_scratch_local(True, days=3.0, cmdlines=["python x.py --scratch live_old"], root=str(tmp_path))
    assert res["applied"] is True and not old.exists() and live.exists() and young.exists()


def test_local_sweep_without_process_table_touches_nothing(tmp_path):
    gc = _gc()
    import os, time
    d = tmp_path / "dead_old"; d.mkdir()
    past = time.time() - 10 * 86400; os.utime(d, (past, past))
    res = gc.sweep_scratch_local(True, days=3.0, cmdlines=[], root=str(tmp_path))
    assert res["dead"] == [] and d.exists()


def test_local_plan_keeps_git_tracked_entries():
    """06.09: the reaper removed scratch/_so_classify.json, a file under git -
    git status showed a deletion. Tracked entries are not scratch."""
    gc = _gc()
    entries = [("_so_classify.json", 10.0), ("dead_old", 10.0)]
    assert gc.scratch_local_plan(entries, ["x"], days=3.0, tracked={"_so_classify.json"}) == ["dead_old"]
    assert set(gc._tracked_scratch(os.path.join(ROOT, "scratch"))) >= {"_so_classify.json"}


def test_only_a_human_stamp_protects_a_slice():
    """Tape policy п.1 (06.09): 341 of 356 stamps were automatic and the janitor
    kept 68.6 GB of covered slices under «ПОДПИСАНО человеком»."""
    gc = _gc()
    assert gc.human_signed({"verified": True, "verified_by": "auto: every gap is holiday-labeled"}) is False
    assert gc.human_signed({"verified": True, "verified_by": "AUTO: all gaps ..."}) is False
    assert gc.human_signed({"verified": True, "verified_by": "user"}) is True
    assert gc.human_signed({"verified": True, "verified_by": "праздничные закрытия, просмотрено 08.08.2026"}) is True
    assert gc.human_signed({"verified": True}) is True          # unknown signer: keep
    assert gc.human_signed({"verified": False, "verified_by": "user"}) is False
    assert gc.human_signed({}) is False
