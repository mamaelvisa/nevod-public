# -*- coding: utf-8 -*-
"""Resume-state survival across a power cut (2026-08-07 outage).

The outage left run_catalog/T25R_USDCAD/wf_state.json as 269 bytes of NUL:
the old writer truncated the live file and wrote into it, so losing power
mid-write destroyed the fold history. A ten-fold walk-forward is ~26h of
compute; these tests pin the two properties that make that survivable.
"""
import importlib.util
import json
import os

_WF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "scripts", "walk_forward.py")
_spec = importlib.util.spec_from_file_location("walk_forward_mod", _WF)
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)


def _state(n_folds: int) -> dict:
    return {"folds": {f"fold{i}": {"phase": "done", "oos_rows": [{"oos_net_liq": i}]}
                      for i in range(n_folds)}}


def test_save_is_atomic_and_leaves_no_tmp(tmp_path):
    p = str(tmp_path / "wf_state.json")
    wf._save_state(p, _state(3))
    assert json.load(open(p, encoding="utf-8"))["folds"].keys() == _state(3)["folds"].keys()
    assert not [f for f in os.listdir(tmp_path) if f.endswith(".tmp")]


def test_blackout_blanked_file_falls_back_to_backup(tmp_path):
    """The real failure mode: full-length file, all NUL, previous copy intact."""
    p = str(tmp_path / "wf_state.json")
    wf._save_state(p, _state(5))          # first good save
    wf._save_state(p, _state(7))          # creates .bak holding the 5-fold state
    with open(p, "wb") as f:              # power cut during the next write
        f.write(b"\x00" * 269)

    got = wf._load_state(p)
    assert len(got["folds"]) == 5, "должен подняться резервный снимок, а не пустой старт"


def test_blank_state_is_never_read_as_fresh_start(tmp_path):
    """A blanked file with no backup must NOT silently look like fold 0.

    Reading it as "nothing done yet" would re-run a finished walk-forward
    and overwrite good champions with worse ones.
    """
    p = str(tmp_path / "wf_state.json")
    with open(p, "wb") as f:
        f.write(b"\x00" * 269)

    logged = []
    orig, wf._log = wf._log, logged.append
    try:
        got = wf._load_state(p)
    finally:
        wf._log = orig

    assert got == {"folds": {}}
    assert any("С НУЛЯ" in m or "повреж" in m or "нечитаем" in m for m in logged), \
        "повреждённое состояние обязано быть громким, а не тихим"


def test_missing_file_is_a_quiet_fresh_start(tmp_path):
    """No file at all is the normal first run - it must stay silent."""
    logged = []
    orig, wf._log = wf._log, logged.append
    try:
        got = wf._load_state(str(tmp_path / "wf_state.json"))
    finally:
        wf._log = orig
    assert got == {"folds": {}}
    assert logged == []
