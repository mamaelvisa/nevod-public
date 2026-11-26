# -*- coding: utf-8 -*-
"""T-024: the launch gate must quote a floor together with its sample.

Two halves, and only one of them could be landed on 2026-08-15:

  * the DECISION (which of several samples wins, and what the loser would
    have said) lives in scripts/capital_floor.merge_floor_candidates and
    is tested here for real - 8 observations and 18 observations give
    different floors and both carry their size and coverage;

  * the PRINT lives in python_bridge/manager/launch_gates.py, which was
    closed for writing that day (a live measurement was running and pool
    children re-import modules on Windows). The exact patch is in the
    T-024 report. Until it lands the debt is a DEFERRED entry with a
    neighbour test that fails the moment the entry goes stale - the
    project rule is "долг помечают падающим тестом, а не записью в
    файле" (tests/test_payload_level_guard.py is the model).

APPLYING THE PATCH IS A TWO-FILE CHANGE: patch launch_gates.py AND empty
DEFERRED below. Leaving the entry behind makes
test_deferred_entry_is_not_stale fail on purpose - a debt note that
outlives the debt is the next stale backlog.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.manager import launch_gates as G       # noqa: E402
from scripts.capital_floor import merge_floor_candidates  # noqa: E402

#: what is NOT done yet, why, and who owns it.
DEFERRED = {
    "python_bridge/manager/launch_gates.py": (
        "T-024: estimate_floor must merge published floor samples with the "
        "walk-forward curves (widest sample wins) and floor_gate must print "
        "n + coverage beside the number. Patch handed to the operator "
        "2026-08-15; python_bridge/ was read-only during a live run."),
}

THIN = {"floor": 35041.21, "n_obs": 9, "gaps": 1, "mtime": 1000.0,
        "run": "T42_XAUUSD_1M", "kind": "curves",
        "source": "кривые T42_XAUUSD_1M, худшая плавающая -26 909 $",
        "sample": "по 9 фолдам, охват 2023-12-01..2026-06-01, "
                  "разрывов внутри охвата 1"}
WIDE = {"floor": 122799.38, "n_obs": 18, "gaps": 0, "mtime": 1.0,
        "run": "T71_FLOOR_AB_73730c78", "kind": "sample",
        "source": "выборка T71_FLOOR_AB_73730c78, худшая плавающая -97 702 $",
        "sample": "по 18 кварталам, охват 2022-01-01..2026-07-01"}


def _patch_applied() -> bool:
    return hasattr(G, "floor_from_samples")


# ---------------------------------------------------------------------------
# the half that IS landed
# ---------------------------------------------------------------------------

def test_wider_sample_wins_and_the_loser_is_quoted():
    got = merge_floor_candidates([THIN, WIDE])
    assert got["floor"] == pytest.approx(122799.38)
    assert "по 18 кварталам" in got["sample"]
    # the rejected, narrower, 3.5x lower estimate stays visible
    assert "35 041" in got["source"]
    assert "по 9 фолдам" in got["source"]
    assert got["rejected"]["n_obs"] == 9


def test_eight_and_eighteen_are_different_verdicts_at_the_same_deposit():
    """$50k passes the thin estimate and fails the wide one. That is the
    whole danger of a floor printed without its sample."""
    thin = merge_floor_candidates([THIN])
    wide = merge_floor_candidates([WIDE])
    assert G.floor_gate("XAUUSD", 50_000.0, thin).kind == G.OK
    assert G.floor_gate("XAUUSD", 50_000.0, wide).kind == G.REFUSE
    # both estimates carry a printable sample, in both directions
    for info in (thin, wide):
        assert info["sample"] and "по " in info["sample"]


def test_no_candidates_is_no_data_not_a_zero_floor():
    assert merge_floor_candidates([]) is None
    assert merge_floor_candidates([None, {"floor": None}]) is None


# ---------------------------------------------------------------------------
# the half that is DEFERRED
# ---------------------------------------------------------------------------

def test_deferred_entry_is_not_stale():
    if _patch_applied():
        assert not DEFERRED, (
            "патч T-024 применён к launch_gates.py - удалите запись из "
            "DEFERRED, иначе она врёт о состоянии кода")
    else:
        assert DEFERRED, "патч не применён, но долг нигде не записан"


def test_gate_prints_the_sample_once_patched():
    if not _patch_applied():
        pytest.skip(DEFERRED["python_bridge/manager/launch_gates.py"])
    for info, needle in ((merge_floor_candidates([THIN]), "по 9 фолдам"),
                         (merge_floor_candidates([WIDE]), "по 18 кварталам")):
        msg = G.floor_gate("XAUUSD", 1_000_000.0, info).message
        assert needle in msg, f"печать ворот не называет выборку: {msg}"
        assert "охват" in msg


def test_gate_detail_carries_the_sample_once_patched():
    if not _patch_applied():
        pytest.skip(DEFERRED["python_bridge/manager/launch_gates.py"])
    v = G.floor_gate("XAUUSD", 1_000_000.0, merge_floor_candidates([WIDE]))
    assert v.detail["n_obs"] == 18
    assert v.detail["coverage"] is None or len(v.detail["coverage"]) == 2
