# -*- coding: utf-8 -*-
"""T-550 phase 3: the install package of the live layer (scripts/vps_import_closure.py, scripts/vps_pack.py,
deploy/vps/*.ps1). Two halves:

* the REAL tree: the plan is clean (no secret, no unresolved import, every name launched from packaged code
  accounted for), a package builds, verifies and imports under `python -I` from an unpacked copy outside the tree;
* the PowerShell scripts on a SYNTHETIC package, in temp folders only: -DryRun writes nothing, a damaged package
  and a wrong python stop the run before anything changes, a real install is idempotent, an upgrade keeps the old
  copy, rollback puts it back, verify.ps1 goes red on a changed file. No terminal, no bot, no scheduled task, no
  network is touched (-SkipTasks, -SkipPip)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import vps_import_closure as IC  # noqa: E402
import vps_pack as VP  # noqa: E402
from conftest import console_python, requires_exe, requires_windows  # noqa: E402

DEPLOY = os.path.join(ROOT, "deploy", "vps")
STAMP = "2026-01-01T00:00:00Z"
PYVER = f"{sys.version_info[0]}.{sys.version_info[1]}"


# ---- the real tree --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def real_plan():
    return VP.plan(ROOT, VP.MANIFEST_PATH)


def test_real_plan_is_clean(real_plan):
    assert VP.secret_hits(real_plan) == []
    rep = real_plan["closure"]
    assert rep["unresolved"] == [] and rep["errors"] == []
    for entry in real_plan["manifest"]["entry_points"]:
        assert entry in real_plan["members"], entry


def test_real_plan_carries_the_live_layer_and_not_the_lab(real_plan):
    members = set(real_plan["members"])
    for must in ("scripts/live_bot_demo.py", "scripts/live_watchdog.py", "scripts/live_pause.py", "scripts/stan_alert.py",
                 "gui/live_server.py", "gui/static/live.html", "gui/static/live.js", "gui/static/live.css",
                 "scripts/live_recovery.ps1", "python_bridge/live/driver.py", "python_bridge/live/mt5_broker.py",
                 "deploy/vps/install.ps1", "deploy/vps/verify.ps1", "deploy/vps/rollback.ps1", "deploy/vps/lib.ps1"):
        assert must in members, must
    # the cut import and what only it needed, and the lab's own folders, stay out
    assert "python_bridge/tick_cache.py" not in members and "python_bridge/mt5_feed.py" not in members
    assert "gui/static/app.js" not in members and "gui/server.py" not in members
    assert not any(m.startswith(("run_catalog/", "tick_cache/", "logs/", "docs/", "tests/")) for m in members)
    assert real_plan["closure"]["pruned"].get("python_bridge.tick_cache")


def test_real_third_party_set_is_the_thin_one(real_plan):
    got = set(real_plan["closure"]["third_party"])
    assert {"MetaTrader5", "flask", "numpy", "pandas", "psutil"} <= got
    # the fills sweep's optional tick-cache import is cut: pyarrow and dateutil must not come back through it
    assert "pyarrow" not in got and "dateutil" not in got, got


def test_real_package_builds_verifies_and_imports_outside_the_tree(tmp_path):
    r = VP.build(ROOT, VP.MANIFEST_PATH, str(tmp_path / "out"), stamp=STAMP)
    assert VP.verify(r["zip"]) == []
    res = VP.probe(r["zip"])
    bad = {k: v for k, v in res.items() if v != "OK"}
    assert not bad, bad
    assert len(res) >= 40
    with zipfile.ZipFile(r["zip"]) as zf:
        names = zf.namelist()
    assert "MANIFEST.json" in names and "requirements-live.txt" in names
    assert not any(n.startswith("cards/") for n in names), "cards are packed only with --cards-dir"


def test_same_commit_same_bytes(tmp_path):
    a = VP.build(ROOT, VP.MANIFEST_PATH, str(tmp_path / "a"), stamp=STAMP)
    b = VP.build(ROOT, VP.MANIFEST_PATH, str(tmp_path / "b"), stamp=STAMP)
    assert a["sha256"] == b["sha256"] and a["content_sha256"] == b["content_sha256"]


def test_the_closure_command_line_runs_and_flags_nothing():
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "vps_import_closure.py")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert p.returncode == 0, p.stdout[-800:] + p.stderr[-400:]
    assert "UNRESOLVED imports: 0" in p.stdout


def test_closure_of_the_live_entry_points_has_no_unresolved_import():
    rep = IC.compute(ROOT, IC.DEFAULT_ENTRIES)
    assert not IC.failed(rep), (rep["unresolved"], rep["errors"])


# ---- the PowerShell scripts on a synthetic package -----------------------------------------
def _manifest(python=PYVER):
    return VP._MANIFEST_OK.replace('python: "3.10"', f'python: "{python}"')


def _package(td, name, extra=None, python=PYVER):
    sub = td / name
    sub.mkdir()
    root, mpath = VP._fresh(str(sub), extra, _manifest(python))
    return VP.build(root, mpath, str(sub / "out"), stamp=STAMP)["zip"]


def _ps(script, *args):
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(DEPLOY, script), *args],
                       capture_output=True, text=True, encoding="cp866", errors="replace", timeout=240)
    return p.returncode, p.stdout + p.stderr


def _install(zip_path, tgt, live, *extra):
    return _ps("install.ps1", "-Package", zip_path, "-Target", str(tgt), "-LiveDir", str(live), "-Python", console_python(),
               "-SkipTasks", "-SkipPip", *extra)


def _tree_snapshot(path):
    return sorted(os.listdir(path))


ps_only = [requires_windows("PowerShell 5.1 scripts"), requires_exe("powershell")]


def _mark(fn):
    for deco in reversed(ps_only):
        fn = deco(fn)
    return fn


@_mark
def test_dry_run_writes_nothing(tmp_path):
    z = _package(tmp_path, "p")
    tgt, live = tmp_path / "app", tmp_path / "live"
    before = _tree_snapshot(tmp_path)
    rc, out = _install(z, tgt, live, "-DryRun")
    assert rc == 0, out
    assert "[DRY RUN]" in out and "package verified: 6 files" in out and "[DRY] would: extract the package" in out, out
    assert not tgt.exists() and not live.exists()
    assert _tree_snapshot(tmp_path) == before, "a dry run left a trace next to the target"


@_mark
def test_damaged_package_stops_before_anything_changes(tmp_path):
    z = _package(tmp_path, "p")
    bad = str(tmp_path / "bad.zip")
    with zipfile.ZipFile(z) as zi, zipfile.ZipFile(bad, "w") as zo:
        for info in zi.infolist():
            blob = zi.read(info)
            zo.writestr(info, blob + b"#" if info.filename == "pkg/core.py" else blob)
    tgt, live = tmp_path / "app", tmp_path / "live"
    rc, out = _install(bad, tgt, live)
    assert rc == 3 and "changed: pkg/core.py" in out, out
    assert not tgt.exists() and not live.exists() and not any(".new-" in n for n in os.listdir(tmp_path))


@_mark
def test_pythonw_is_refused_with_a_clear_message(tmp_path):
    """A GUI-subsystem python prints nothing PowerShell can read (the nightly sweep runs under it): the scripts must say so, not report 'python  found'."""
    pw = os.path.join(os.path.dirname(console_python()), "pythonw.exe")
    if not os.path.exists(pw):
        pytest.skip("no pythonw.exe next to this python")
    z = _package(tmp_path, "p")
    tgt, live = tmp_path / "app", tmp_path / "live"
    rc, out = _ps("install.ps1", "-Package", z, "-Target", str(tgt), "-LiveDir", str(live), "-Python", pw, "-SkipTasks", "-SkipPip")
    assert rc == 4 and "pythonw.exe" in out and "python.exe" in out, out
    assert not tgt.exists() and not live.exists()


@_mark
def test_wrong_python_stops_before_anything_changes(tmp_path):
    z = _package(tmp_path, "p", python="9.9")
    tgt, live = tmp_path / "app", tmp_path / "live"
    rc, out = _install(z, tgt, live)
    assert rc == 4 and "built for 9.9" in out, out
    assert not tgt.exists() and not live.exists()


@_mark
def test_install_is_idempotent_and_verify_is_green(tmp_path):
    z = _package(tmp_path, "p")
    tgt, live = tmp_path / "app", tmp_path / "live"
    rc, out = _install(z, tgt, live)
    assert rc == 0, out
    assert (tgt / "install.state.json").is_file() and (tgt / "pkg" / "core.py").is_file() and live.is_dir()
    state = json.loads((tgt / "install.state.json").read_text(encoding="utf-8-sig"))
    assert state["previous_copy"] is None and len(state["content_sha256"]) == 64
    siblings = _tree_snapshot(tmp_path)
    rc, out = _install(z, tgt, live)
    assert rc == 0 and "already installed" in out, out
    assert _tree_snapshot(tmp_path) == siblings, "the second install created something"
    rc, out = _ps("verify.ps1", "-Target", str(tgt), "-LiveDir", str(live), "-Python", console_python())
    assert rc == 0 and "VERIFY: GREEN" in out and "imports: all 3 modules import under python -I" in out, out


@_mark
def test_verify_goes_red_on_a_changed_file(tmp_path):
    z = _package(tmp_path, "p")
    tgt, live = tmp_path / "app", tmp_path / "live"
    assert _install(z, tgt, live)[0] == 0
    with open(tgt / "pkg" / "core.py", "a", encoding="utf-8") as fh:
        fh.write("# edited on the server\n")
    rc, out = _ps("verify.ps1", "-Target", str(tgt), "-LiveDir", str(live), "-Python", console_python(), "-SkipImports")
    assert rc == 1 and "changed: pkg/core.py" in out and "VERIFY: RED" in out, out


@_mark
def test_upgrade_keeps_the_old_copy_and_rollback_puts_it_back(tmp_path):
    z1 = _package(tmp_path, "p1")
    z2 = _package(tmp_path, "p2", extra={"pkg/core.py": "import json\nimport pip\nVALUE = json.dumps(2)\n"})
    tgt, live = tmp_path / "app", tmp_path / "live"
    assert _install(z1, tgt, live)[0] == 0
    old = (tgt / "pkg" / "core.py").read_text(encoding="utf-8")
    rc, out = _install(z2, tgt, live)
    assert rc == 0, out
    new = (tgt / "pkg" / "core.py").read_text(encoding="utf-8")
    assert new != old
    prevs = [n for n in os.listdir(tmp_path) if n.startswith("app.prev-")]
    assert len(prevs) == 1 and (tmp_path / prevs[0] / "pkg" / "core.py").read_text(encoding="utf-8") == old
    # a dry rollback says what it would do and changes nothing
    rc, out = _ps("rollback.ps1", "-Target", str(tgt), "-DryRun")
    assert rc == 0 and "[DRY] would put back" in out and (tgt / "pkg" / "core.py").read_text(encoding="utf-8") == new, out
    rc, out = _ps("rollback.ps1", "-Target", str(tgt))
    assert rc == 0, out
    assert (tgt / "pkg" / "core.py").read_text(encoding="utf-8") == old
    assert any(n.startswith("app.bad-") for n in os.listdir(tmp_path)), "the replaced folder must be kept, not deleted"
    assert not any(n.startswith("app.prev-") for n in os.listdir(tmp_path))


@_mark
def test_rollback_without_a_previous_copy_says_so(tmp_path):
    (tmp_path / "app").mkdir()
    rc, out = _ps("rollback.ps1", "-Target", str(tmp_path / "app"))
    assert rc == 2 and "no previous copy" in out, out


@_mark
def test_cards_are_never_overwritten(tmp_path):
    cards = tmp_path / "cards_src"
    cards.mkdir()
    (cards / "live_family_a.json").write_text(json.dumps({"login": 1, "symbol": "EURUSD"}), encoding="utf-8")
    (cards / "autostart.json").write_text(json.dumps({"bots": [{"name": "a", "config": "x", "enabled": True}]}), encoding="utf-8")
    sub = tmp_path / "p"
    sub.mkdir()
    m = _manifest() + "cards:\n  glob: 'live_family_*.json'\n  strip_keys: [login]\n  autostart: autostart.json\n"
    root, mpath = VP._fresh(str(sub), None, m)
    z = VP.build(root, mpath, str(sub / "out"), cards_dir=str(cards), stamp=STAMP)["zip"]
    tgt, live = tmp_path / "app", tmp_path / "live"
    live.mkdir()
    (live / "live_family_a.json").write_text('{"login": 999, "typed_by": "the operator"}', encoding="utf-8")
    rc, out = _install(z, tgt, live)
    assert rc == 0, out
    assert json.loads((live / "live_family_a.json").read_text(encoding="utf-8"))["login"] == 999, "an existing card was overwritten"
    assert "never overwritten" in out
    auto = json.loads((live / "autostart.json").read_text(encoding="utf-8-sig"))
    assert all(b["enabled"] is False for b in auto["bots"]), "the packed autostart.json must start every bot OFF"
    assert "login" not in (tgt / "cards" / "live_family_a.json").read_text(encoding="utf-8")
