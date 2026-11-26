# -*- coding: utf-8 -*-
"""wf_repair: which folds are infrastructure-damaged, and what a repair
is allowed to touch.

The cases are the real ones: fold7 of T42 (every OOS leg killed by
ENOSPC while the phase says "done"), a fold that merely lost money (must
NOT be touched), and a fold whose champion computed but a runner-up did
not (deploy-honest aggregates use the champion, so redoing it is opt-in).
"""

import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    path = os.path.join(ROOT, "scripts", "wf_repair.py")
    spec = importlib.util.spec_from_file_location("wf_repair_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wf_repair = _load()

ENOSPC = "OSError: [Errno 28] Error writing bytes to file."


def _fold(phase="done", rows=None, top=None, **extra):
    st = {"phase": phase, "is": ["2024-03-01", "2025-09-01"],
          "oos": ["2025-09-01", "2025-12-01"], "catalog": "cat"}
    if rows is not None:
        st["oos_rows"] = rows
    st["is_top"] = top if top is not None else [
        {"run_id": "champ", "is_recf": 1.0}, {"run_id": "second", "is_recf": 0.9}]
    st.update(extra)
    return st


def _ok(run_id, net=100.0):
    return {"run_id": run_id, "oos_net_liq": net, "oos_recf": 0.5,
            "error": None}


def _err(run_id):
    return {"run_id": run_id, "error": ENOSPC}


# --- classification --------------------------------------------------------

def test_all_legs_failed_is_repairable():
    state = {"folds": {"fold7": _fold(
        rows=[_err("champ"), _err("second"), _err("third")],
        oos_incomplete=True)}}
    v = wf_repair.classify(state)
    assert [(k, verdict) for k, verdict, _ in v] == [("fold7", "redo_oos")]
    assert "errno 28" in v[0][2].lower() or "Errno 28" in v[0][2]


def test_healthy_losing_fold_is_never_touched():
    state = {"folds": {"fold6": _fold(
        rows=[_ok("champ", -10629.39), _ok("second", 3207.72)])}}
    assert wf_repair.classify(state) == []


def test_champion_missing_is_repairable_even_if_others_ran():
    state = {"folds": {"fold3": _fold(
        rows=[_err("champ"), _ok("second"), _ok("third")])}}
    v = wf_repair.classify(state)
    assert v[0][1] == "redo_oos"
    assert "чемпион" in v[0][2]


def test_runner_up_failure_is_partial_not_redo():
    state = {"folds": {"fold2": _fold(
        rows=[_ok("champ"), _err("second"), _ok("third")])}}
    v = wf_repair.classify(state)
    assert v[0][1] == "partial"


def test_done_with_no_rows_at_all_is_repairable():
    state = {"folds": {"fold9": _fold(rows=[])}}
    assert wf_repair.classify(state)[0][1] == "redo_oos"


def test_unfinished_phases_are_left_to_the_driver():
    # campaign_failed / campaign / oos already have driver-side handling
    state = {"folds": {
        "fold8": _fold(phase="campaign_cancelled", rows=None),
        "fold9": _fold(phase="campaign", rows=None),
        "fold5": _fold(phase="oos", rows=None)}}
    assert wf_repair.classify(state) == []


def test_folds_are_reported_in_numeric_order():
    state = {"folds": {f"fold{i}": _fold(rows=[_err("champ")])
                       for i in (10, 2, 1)}}
    assert [k for k, _v, _r in wf_repair.classify(state)] == [
        "fold1", "fold2", "fold10"]


# --- repair ----------------------------------------------------------------

def test_repair_demotes_to_oos_and_keeps_the_campaign():
    state = {"folds": {"fold7": _fold(
        rows=[_err("champ")], oos_incomplete=True, ticket="t1")}}
    n = wf_repair.repair(state, wf_repair.classify(state))
    st = state["folds"]["fold7"]
    assert n == 1
    assert st["phase"] == "oos"           # driver redoes ONLY the OOS legs
    assert "oos_rows" not in st           # stale error rows cleared
    assert "oos_incomplete" not in st
    assert st["catalog"] == "cat"         # IS campaign untouched
    assert st["is_top"][0]["run_id"] == "champ"
    assert st["repaired"] == 1


def test_repair_is_idempotent_in_counting():
    state = {"folds": {"f0": _fold(rows=[_err("champ")])}}
    wf_repair.repair(state, wf_repair.classify(state))
    # after repair the fold is phase=oos -> no longer classified as damaged
    assert wf_repair.classify(state) == []
    assert state["folds"]["f0"]["repaired"] == 1


def test_partial_is_skipped_unless_asked():
    state = {"folds": {"f1": _fold(rows=[_ok("champ"), _err("second")])}}
    v = wf_repair.classify(state)
    assert wf_repair.repair(state, v) == 0
    assert state["folds"]["f1"]["phase"] == "done"
    assert wf_repair.repair(state, v, include_partial=True) == 1
    assert state["folds"]["f1"]["phase"] == "oos"


# --- owner guard -----------------------------------------------------------

def test_owner_pids_returns_sentinel_without_psutil(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake(name, *a, **k):
        if name == "psutil":
            raise ImportError("no psutil")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    # unknown ownership must fail CLOSED (sentinel -1), never "nobody"
    assert wf_repair.owner_pids("run_catalog/X") == [-1]


def test_owner_pids_ignores_unrelated_processes():
    # this very pytest process is python but not a walk_forward driver
    assert os.getpid() not in wf_repair.owner_pids("run_catalog/NO_SUCH_RUN")


def test_repairer_does_not_mistake_itself_for_the_driver(monkeypatch):
    """--relaunch carries the driver's command line as an ARGUMENT.

    The first real run waited for its own exit forever: its cmdline
    contained both 'walk_forward' and the run directory.
    """
    class FakeProc:
        def __init__(self, pid, cmdline):
            self.info = {"pid": pid, "cmdline": cmdline, "name": "python.exe"}

    me = os.getpid()
    run = "run_catalog/T42_XAUUSD_1M"
    fakes = [
        FakeProc(me, ["python", "scripts/wf_repair.py", run, "--apply",
                      "--relaunch", f"python scripts/walk_forward.py XAUUSD "
                                    f"--out-dir {run}"]),
        FakeProc(4242, ["python", "-X", "utf8", "scripts/wf_repair.py", run,
                        "--apply", "--wait", "--relaunch",
                        f"python scripts/walk_forward.py --out-dir {run}"]),
        FakeProc(777, ["python", "-u", "scripts/walk_forward.py", "XAUUSD",
                       "--out-dir", run]),                    # the real driver
    ]
    import psutil
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: fakes)
    assert wf_repair.owner_pids(run) == [777]


# --- end to end on disk ----------------------------------------------------

def test_state_roundtrip_through_the_drivers_own_io(tmp_path):
    wf = wf_repair._load_wf_module()
    state = {"folds": {"fold7": _fold(rows=[_err("champ")],
                                      oos_incomplete=True)}}
    p = tmp_path / "wf_state.json"
    wf._save_state(str(p), state)
    loaded = wf._load_state(str(p))
    wf_repair.repair(loaded, wf_repair.classify(loaded))
    wf._save_state(str(p), loaded)
    again = wf._load_state(str(p))
    assert again["folds"]["fold7"]["phase"] == "oos"
    assert (tmp_path / "wf_state.json.bak").exists()
