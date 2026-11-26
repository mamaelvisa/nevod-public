# -*- coding: utf-8 -*-
"""The commit paths of the Saturday window of 10.10.2026 (six patches in ONE window, docs/WINDOW_RUNBOOK_1010.md 'THE SET OF 10.10').

The window's commit step passes ONE file of paths to `git commit --pathspec-from-file`: docs/patches/commit_paths_window_1010.txt. If a patch is rebuilt and its commit_paths.txt grows a file, or a bundle is renamed,
a stale union file would leave a changed live file out of the commit (a tree that differs from the tested one) or name a path that does not exist (git refuses the whole commit). This test is the check that nobody
had to remember: the union file is exactly the union of the six commit_paths.txt, in no particular order, with no duplicates, and every installed bundle name is the one patch_bundle_check/window_run install."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import patch_bundle_check as PB  # noqa: E402

pytestmark = pytest.mark.guard

SET = [("T557", "live_snapshot_curve_off.patch"), ("T561", "live_preflight_freeze_autoclear.patch"), ("T564", "live_server_offset_follow.patch"),
       ("T569", "live_state_v2.patch"), ("T570", "live_tape_rotation.patch"), ("T571", "live_fuse_alive_heal.patch")]
UNION = os.path.join(ROOT, "docs", "patches", "commit_paths_window_1010.txt")


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return [x.strip() for x in f.read().splitlines() if x.strip()]


def test_the_union_file_is_exactly_the_union_of_the_six_commit_paths():
    want = set()
    for folder, _ in SET:
        want |= set(_lines(os.path.join(ROOT, "docs", "patches", folder, "commit_paths.txt")))
    got = _lines(UNION)
    assert len(got) == len(set(got)), "duplicate path in the union file: %s" % sorted(x for x in got if got.count(x) > 1)
    assert set(got) == want, ("missing from the union file: %s; stale in it: %s" % (sorted(want - set(got)), sorted(set(got) - want)))


def test_every_patch_of_the_set_exists_and_names_one_bundle_installed_under_its_commit_path():
    for folder, patch in SET:
        pp = os.path.join(ROOT, "docs", "patches", folder, patch)
        assert os.path.exists(pp), pp
        bundles = PB.find_bundles(pp)
        assert len(bundles) == 1, (folder, bundles)
        installed = "tests/" + PB.bundle_install_name(pp, bundles[0])
        assert installed in _lines(os.path.join(ROOT, "docs", "patches", folder, "commit_paths.txt")), (folder, installed)
        assert installed in _lines(UNION), (folder, installed)


def test_the_paths_are_repository_files_or_the_installed_tests_and_no_other_session_files_are_named():
    for rel in _lines(UNION):
        assert rel.startswith(("python_bridge/live/", "scripts/live_", "tests/test_t5")), rel          # the live layer, the launchers and the installed bundles - nothing else
        if not rel.startswith("tests/"):
            assert os.path.exists(os.path.join(ROOT, *rel.split("/"))), "%s does not exist" % rel      # a bundle is installed on the day; the sources must exist now


def test_the_order_of_the_runbook_is_the_verified_one_bases_first():
    order = [folder for folder, _ in SET]
    assert order[:3] == ["T557", "T561", "T564"] and sorted(order[3:]) == ["T569", "T570", "T571"], order
