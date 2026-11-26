# -*- coding: utf-8 -*-
"""T-219: missing mmap sidecars must be REBUILT on the farm, not answered
with a gigabyte of parquet - and two dispatchers must not scp into one path.

THE TWO DEFECTS, both seen 05.09.2026.

  1. The farm's disk janitor (scripts/cache_gc.py, fired by fleet_heal.py on
     DISK_LOW) evicts .npy sidecars by age while the parquet stays - 21 + 27
     files, 15.8 GiB, in two sweeps that hour, 39 and 24 of them open. The
     preflight's sidecar-integrity check read that as "window missing" and
     re-shipped the whole ~1 GB slice, 15 symbols of it, every morning after
     a sweep. The sidecars are DERIVED from the parquet the box already
     holds: a rebuild costs farm CPU and no network at all.
  2. Two dispatchers preflighting the same symbol wrote the same remote file
     at once (T-214 and T-213 - the second one had to be killed by hand).

WHY FAKES AND NOT A RUN. The farm cannot be touched to prove either: the
reproduction of (1) is a disk sweep on a live box, and the reproduction of
(2) is the collision itself. The fakes drive the exact geometry instead - a
farm that answers "parquet here, sidecars gone", a farm whose parquet is a
different size, a farm carrying someone else's fresh .part - and every
assertion here could only pass if the fix is wired in.
"""
import os
import subprocess

import pytest

from python_bridge import optimize_supervisor_config_fast as osc
from python_bridge import tick_cache

# T-087: guards the preflight, the gate every remote campaign passes through.
pytestmark = pytest.mark.guard

CACHE = "/home/worker/setka/tick_cache"
REPO = "/home/worker/setka"
SSH = ["ssh", "-i", "key", "worker@192.0.2.40"]
SCP = ["scp", "-i", "key", "-q"]
NAME = "EURUSD_2022-06-01_2026-07-28_0123456789abcdef.parquet"
SFX = (".times.npy", ".ask.npy", ".bid.npy")


# ---------------------------------------------------------------------------
# fakes - no ssh, no scp, no farm
# ---------------------------------------------------------------------------
class _FakeCompleted:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class _FakeFarm:
    """Stands in for `subprocess` inside the preflight's namespace.

    Answers the four shell probes the preflight actually sends (parquet size,
    sidecar sizes, the NOW/FINAL/PART window state, the build) and records
    every argv, so a test can tell "rebuilt in place" from "shipped a
    gigabyte" by the commands alone.
    """

    TimeoutExpired = subprocess.TimeoutExpired
    CalledProcessError = subprocess.CalledProcessError
    PIPE = subprocess.PIPE
    DEVNULL = subprocess.DEVNULL

    def __init__(self, *, parquet_size=0, sidecar_sizes=(0, 0, 0),
                 sidecars_after_build=(11, 12, 13), build_rc=0,
                 now=1_000_000, part_mtimes=(), final_size=None,
                 final_after_polls=None, publish_rc=0,
                 marker="", unpack_rc=0, swap_rc=0):
        self.marker = marker
        self.unpack_rc = unpack_rc
        self.swap_rc = swap_rc
        self.tar_payloads: list[bytes] = []
        self.parquet_size = parquet_size
        self.sidecar_sizes = list(sidecar_sizes)
        self.sidecars_after_build = list(sidecars_after_build)
        self.build_rc = build_rc
        self.now = now
        self.part_mtimes = list(part_mtimes)
        self.final_size = final_size
        self.final_after_polls = final_after_polls
        self.publish_rc = publish_rc
        self.commands: list[str] = []
        self.scp_argv: list[list[str]] = []
        self.builds = 0
        self.state_probes = 0

    # -- helpers -----------------------------------------------------------
    @property
    def scps(self) -> list[str]:
        return [c for c in self.commands if c.startswith("scp ")]

    @property
    def build_cmds(self) -> list[str]:
        return [c for c in self.commands if "--build-sidecars" in c]

    @property
    def tars(self) -> list[str]:
        return [c for c in self.commands if "tar xzf" in c]

    def _window_state(self) -> str:
        self.state_probes += 1
        # final_after_polls=N: the neighbour's ship lands on probe N+1
        final = (self.final_size if self.final_after_polls is None
                 or self.state_probes > self.final_after_polls else None)
        lines = [f"NOW {self.now}"]
        if final is not None:
            lines.append(f"FINAL {final}")
        lines += [f"PART {m}" for m in self.part_mtimes]
        lines.append("END")
        return "\n".join(lines) + "\n"

    # -- subprocess API ----------------------------------------------------
    def run(self, cmd, **kw):
        argv = [str(c) for c in cmd]
        self.commands.append(" ".join(argv))
        if argv[0] == "scp":
            self.scp_argv.append(argv)
            return _FakeCompleted()
        shell = argv[-1]
        if shell.startswith("cat '") and "python_bridge.sha256" in shell:
            return _FakeCompleted(stdout=(self.marker + "\n") if self.marker else "")
        if "tar xzf" in shell:
            self.tar_payloads.append(kw.get("input") or b"")
            return _FakeCompleted(returncode=self.unpack_rc, stderr=b"")
        if "mv python_bridge.new python_bridge" in shell:
            return _FakeCompleted(returncode=self.swap_rc)
        if "--build-sidecars" in shell:
            self.builds += 1
            if self.build_rc == 0:
                self.sidecar_sizes = list(self.sidecars_after_build)
            return _FakeCompleted(stdout="[tick_cache] built 3 sidecar(s) in 84.2s\n",
                                  returncode=self.build_rc)
        if "echo NOW" in shell:
            return _FakeCompleted(stdout=self._window_state())
        if shell.startswith("stat -c%s"):
            return _FakeCompleted(stdout=f"{self.parquet_size}\n")
        if shell.startswith("for f in") and ".npy" in shell:
            return _FakeCompleted(stdout="\n".join(str(s) for s in self.sidecar_sizes) + "\n")
        if shell.startswith("ok=1;"):
            return _FakeCompleted(returncode=self.publish_rc,
                                  stdout="" if self.publish_rc == 0 else "TORN\n")
        return _FakeCompleted()


@pytest.fixture()
def farm(monkeypatch):
    def _install(**kw):
        f = _FakeFarm(**kw)
        monkeypatch.setattr(osc, "subprocess", f)
        return f
    return _install


def _local_parquet(tmp_path, size: int, name: str = NAME) -> str:
    """A local file of an exact byte size - the preflight compares SIZES, and
    a fake that cannot be told apart from the farm's answer proves nothing."""
    p = tmp_path / name
    p.write_bytes(b"PAR1" + b"\0" * (size - 8) + b"PAR1")
    assert p.stat().st_size == size
    return str(p)


# ---------------------------------------------------------------------------
# (a) parquet present, sidecars gone -> BUILD on the farm, ship nothing
# ---------------------------------------------------------------------------
def test_intact_parquet_missing_sidecars_is_built_in_place(tmp_path, farm, capsys):
    local = _local_parquet(tmp_path, 1_000_000)
    f = farm(parquet_size=1_000_000, sidecar_sizes=(0, 0, 0))

    assert osc._repair_remote_sidecars(SSH, REPO, CACHE, NAME, list(SFX), local) is True

    assert f.builds == 1, "the farm was never asked to build anything"
    assert any(f"{CACHE}/{NAME}" in c for c in f.build_cmds)
    assert f.scps == [], "a gigabyte crossed the LAN for files the farm could rebuild"
    err = capsys.readouterr().err
    assert "строю их НА МЕСТЕ" in err
    assert "сайдкары построены на ферме" in err


def test_build_that_leaves_empty_sidecars_falls_back_to_a_reship(tmp_path, farm, capsys):
    """Exit 0 is not proof: a full disk yields 0-byte sidecars, which is the
    very defect this branch repairs (the worker self-heal fires on ABSENT
    only). The post-build verification must catch it and downgrade."""
    local = _local_parquet(tmp_path, 1_000_000)
    f = farm(parquet_size=1_000_000, sidecar_sizes=(0, 0, 0),
             sidecars_after_build=(0, 0, 0))

    assert osc._repair_remote_sidecars(SSH, REPO, CACHE, NAME, list(SFX), local) is False
    assert f.builds == 1
    assert "всё ещё" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# (c) the farm's parquet is a DIFFERENT file -> re-ship, never a build
# ---------------------------------------------------------------------------
def test_size_mismatch_forces_a_reship(tmp_path, farm, capsys):
    local = _local_parquet(tmp_path, 1_000_000)
    f = farm(parquet_size=999_000, sidecar_sizes=(0, 0, 0))

    assert osc._repair_remote_sidecars(SSH, REPO, CACHE, NAME, list(SFX), local) is False
    assert f.builds == 0, "built sidecars over a parquet that is not our file"
    err = capsys.readouterr().err
    assert "это ДРУГОЙ файл" in err
    assert "пересылаю срез заново" in err


def test_absent_remote_parquet_forces_a_reship(tmp_path, farm, capsys):
    local = _local_parquet(tmp_path, 1_000_000)
    f = farm(parquet_size=0)

    assert osc._repair_remote_sidecars(SSH, REPO, CACHE, NAME, list(SFX), local) is False
    assert f.builds == 0
    assert "нет самого parquet" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# (b) nothing on the farm -> scp to a TEMP name, then rename
# ---------------------------------------------------------------------------
def test_ship_goes_through_a_temp_name_and_an_atomic_rename(tmp_path, farm, capsys):
    local = _local_parquet(tmp_path, 4_000)
    quality = tmp_path / (NAME + ".quality.json")
    quality.write_text("{}", encoding="utf-8")
    f = farm(final_size=None)

    assert osc._ship_window_atomic(SSH, SCP, "worker@192.0.2.40", CACHE,
                                   [local, str(quality)]) is True

    assert len(f.scp_argv) == 2, "each file needs its own temp destination"
    for argv in f.scp_argv:
        dest = argv[-1]
        assert ".part." in dest, f"scp wrote straight into the shared path: {dest}"
        assert dest.startswith("worker@192.0.2.40:" + CACHE)
    publish = [c for c in f.commands if "ok=1;" in c]
    assert publish, "no verify-then-rename step was sent"
    assert "mv -f" in publish[0]
    # the parquet is published LAST: the coverage check keys on it, so it must
    # not appear before the files that make the window usable
    body = publish[0]
    assert body.index(f"'{CACHE}/{NAME}.quality.json'") < body.index(f"mv -f '{CACHE}/{NAME}.part.")
    assert "переименован на месте" in capsys.readouterr().err


def test_publish_refuses_a_torn_temp_copy(tmp_path, farm, capsys):
    local = _local_parquet(tmp_path, 4_000)
    f = farm(final_size=None, publish_rc=3)

    assert osc._ship_window_atomic(SSH, SCP, "worker@192.0.2.40", CACHE, [local]) is False
    assert "не совпала по размеру" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# (d) a neighbour's FRESH .part -> wait, then reuse what it produced
# ---------------------------------------------------------------------------
def test_fresh_part_of_another_dispatcher_is_waited_for_not_raced(tmp_path, farm, capsys):
    local = _local_parquet(tmp_path, 4_000)
    # a .part touched 30 s ago on the FARM's clock, and the final file appears
    # after the first poll - exactly the T-214/T-213 geometry
    f = farm(final_size=4_000, final_after_polls=1,
             part_mtimes=[1_000_000 - 30])
    slept: list[float] = []

    assert osc._ship_window_atomic(SSH, SCP, "worker@192.0.2.40", CACHE, [local],
                                   sleep=slept.append) is True

    assert f.scp_argv == [], "shipped on top of a neighbour that was mid-scp"
    assert slept, "did not wait at all"
    err = capsys.readouterr().err
    assert "везёт другой диспетчер" in err
    assert "свою отгрузку отменяю" in err


def test_stale_part_is_debris_and_does_not_block_a_ship(tmp_path, farm, capsys):
    """A dispatcher that died mid-scp leaves a .part nobody will finish.
    Waiting on it would be waiting on nobody, so age decides - and the ship
    still uses its OWN unique temp name, so a wrong guess cannot corrupt."""
    local = _local_parquet(tmp_path, 4_000)
    f = farm(final_size=None,
             part_mtimes=[1_000_000 - osc.REMOTE_PART_FRESH_SEC - 60])
    slept: list[float] = []

    assert osc._ship_window_atomic(SSH, SCP, "worker@192.0.2.40", CACHE, [local],
                                   sleep=slept.append) is True
    assert slept == [], "waited on debris"
    assert len(f.scp_argv) == 1
    assert ".part." in f.scp_argv[0][-1]


def test_window_already_complete_is_not_shipped_again(tmp_path, farm):
    local = _local_parquet(tmp_path, 4_000)
    f = farm(final_size=4_000)

    assert osc._ship_window_atomic(SSH, SCP, "worker@192.0.2.40", CACHE, [local]) is True
    assert f.scp_argv == []


# ---------------------------------------------------------------------------
# the builder itself - the command the preflight sends must actually DO this
# ---------------------------------------------------------------------------
def test_build_sidecars_rebuilds_missing_and_empty_ones(tmp_path):
    import numpy as np
    import pandas as pd

    path = str(tmp_path / "EURUSD_2024-01-01_2024-01-02_deadbeefdeadbeef.parquet")
    df = pd.DataFrame({
        "time": pd.to_datetime(["2024-01-01T00:00:00", "2024-01-01T00:00:01",
                                "2024-01-01T00:00:02"]),
        "bid": [1.1, 1.2, 1.3],
        "ask": [1.11, 1.21, 1.31],
    })
    df.to_parquet(path, index=False)

    written = tick_cache.build_sidecars(path)
    assert len(written) == 3
    assert np.load(path + ".bid.npy").tolist() == [1.1, 1.2, 1.3]

    # complete -> nothing to do
    assert tick_cache.build_sidecars(path) == []

    # a 0-BYTE sidecar is the case the ABSENT-only self-heal misses
    open(path + ".ask.npy", "wb").close()
    assert os.path.getsize(path + ".ask.npy") == 0
    written = tick_cache.build_sidecars(path)
    assert written == [path + ".ask.npy"]
    assert np.load(path + ".ask.npy").tolist() == [1.11, 1.21, 1.31]


def test_build_sidecars_refuses_a_torn_parquet(tmp_path):
    path = str(tmp_path / "EURUSD_2024-01-01_2024-01-02_cafecafecafecafe.parquet")
    with open(path, "wb") as fh:
        fh.write(b"\0" * 4096)
    with pytest.raises(ValueError):
        tick_cache.build_sidecars(path)
    assert not os.path.exists(path + ".times.npy")


# ---------------------------------------------------------------------------
# T-225: the code resync must not rewrite files a running worker is importing
#
# At 16:50 on 05.09 two farm workers imported tick_core.py exactly while the
# preflight's `cd <repo> && tar xzf -` was rewriting it in place, and died with
# `ImportError: cannot import name '_PRELUDE_SKIP'` - a name defined at the END
# of a 213 KB file, i.e. a reader that arrived mid-write. The ctime of 134 .py
# files shows the rewrite, and the code was IDENTICAL: a no-op that cost two
# legs. Fix 1 sends nothing when the content digest matches; fix 2 unpacks
# beside the tree and swaps whole directories.
# ---------------------------------------------------------------------------
def _fake_repo(tmp_path) -> str:
    pkg = tmp_path / "python_bridge"
    (pkg / "engine").mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "tick_core.py").write_text("x = 1\n", encoding="utf-8")
    (pkg / "engine" / "core.py").write_text("y = 2\n", encoding="utf-8")
    # must be ignored by the digest, exactly as the tar filter ignores it
    cache = pkg / "__pycache__"
    cache.mkdir()
    (cache / "tick_core.cpython-311.pyc").write_bytes(b"\0\1\2")
    return str(tmp_path)


def test_identical_code_sends_no_tar_at_all(tmp_path, farm, capsys):
    repo = _fake_repo(tmp_path)
    digest = osc._python_bridge_payload_sha256(os.path.join(repo, "python_bridge"))
    f = farm(marker=digest)

    ok, synced = osc._resync_python_bridge(SSH, REPO, repo)

    assert (ok, synced) == (True, False)
    assert f.tars == [], "rewrote a live tree for code that had not changed"
    assert not any("mv python_bridge" in c for c in f.commands)
    assert "код совпал" in capsys.readouterr().err


def test_changed_code_goes_to_new_and_is_swapped_in(tmp_path, farm, capsys):
    repo = _fake_repo(tmp_path)
    digest = osc._python_bridge_payload_sha256(os.path.join(repo, "python_bridge"))
    f = farm(marker="0" * 64)

    ok, synced = osc._resync_python_bridge(SSH, REPO, repo)

    assert (ok, synced) == (True, True)
    assert len(f.tars) == 1, "the tar was not sent although the code changed"
    unpack = f.tars[0]
    assert f"{REPO}/python_bridge.new" in unpack
    assert f"cd {REPO} && tar xzf -" not in unpack, "still extracting over the live tree"
    assert f.tar_payloads and f.tar_payloads[0][:2] == b"\x1f\x8b", "no gzip payload on stdin"
    swap = [c for c in f.commands if "mv python_bridge.new python_bridge" in c]
    assert swap, "no directory swap was issued"
    assert "rm -rf python_bridge.old" in swap[0]
    assert (swap[0].index("rm -rf python_bridge.old")
            < swap[0].index("mv python_bridge python_bridge.old"))
    # the marker is written LAST, so a half-done swap re-deploys next time
    assert swap[0].index("mv python_bridge.new python_bridge") < swap[0].index(digest)
    err = capsys.readouterr().err
    assert f"00000000 -> {digest[:8]}" in err
    assert "подменён целиком" in err


def test_missing_marker_is_a_deploy_not_a_skip(tmp_path, farm, capsys):
    repo = _fake_repo(tmp_path)
    f = farm(marker="")

    ok, synced = osc._resync_python_bridge(SSH, REPO, repo)

    assert (ok, synced) == (True, True)
    assert len(f.tars) == 1
    assert "(нет метки)" in capsys.readouterr().err


def test_failed_unpack_never_touches_the_live_tree(tmp_path, farm, capsys):
    repo = _fake_repo(tmp_path)
    f = farm(marker="0" * 64, unpack_rc=2)

    ok, synced = osc._resync_python_bridge(SSH, REPO, repo)

    assert (ok, synced) == (False, False)
    assert not any("mv python_bridge.new" in c for c in f.commands), \
        "swapped in a tree that failed to unpack"
    assert "tar resync FAILED" in capsys.readouterr().err


def test_digest_ignores_mtime_and_pycache_but_follows_content(tmp_path):
    """The marker can only ever match if the digest is content-only. A hash of
    the tar BYTES cannot be used - tarfile stamps the current time into the
    gzip header, so an unchanged package would digest differently every call -
    and an mtime-based one is re-triggered by a bare `git checkout`, which is
    the very rewrite this exists to avoid."""
    repo = _fake_repo(tmp_path)
    pkg = os.path.join(repo, "python_bridge")
    first = osc._python_bridge_payload_sha256(pkg)

    os.utime(os.path.join(pkg, "tick_core.py"), (1, 1))
    with open(os.path.join(pkg, "__pycache__", "junk.pyc"), "wb") as fh:
        fh.write(b"\3\2\1")
    assert osc._python_bridge_payload_sha256(pkg) == first

    with open(os.path.join(pkg, "tick_core.py"), "a", encoding="utf-8") as fh:
        fh.write("z = 3\n")
    assert osc._python_bridge_payload_sha256(pkg) != first
