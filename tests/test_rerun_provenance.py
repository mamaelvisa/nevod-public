# -*- coding: utf-8 -*-
"""Dispatcher-side provenance pinning in scripts/rerun_after_108.py.

Two guarantees are covered:
1. run_one() pins the dispatcher's engine core into the worker subprocess env
   (NEVOD_EXPECT_CORE + NEVOD_STRICT_PROVENANCE=1) while preserving os.environ,
   so a stale worker refuses to run instead of silently producing stale numbers.
2. The verify step drops a worker result whose provenance.core_sha256 differs
   from the dispatcher's reference, and tolerates an older worker that returns
   no provenance field at all (warn, do not crash).
"""
import json
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import rerun_after_108 as r  # noqa: E402


class _FakeProc:
    def __init__(self, stdout):
        self.returncode = 0
        self.stdout = stdout
        self.stderr = ""


def test_run_one_pins_expect_core_and_strict(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "SCRATCH", str(tmp_path))
    monkeypatch.setenv("SOME_EXISTING", "keepme")
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        captured["env"] = kw.get("env")
        payload = {"provenance": {"core_sha256": "deadbeef"}}
        return _FakeProc(stdout=json.dumps(payload) + "\n")

    job = {"key": "EURUSD_s0", "symbol": "EURUSD", "cfg": {}}
    with patch.object(r.subprocess, "run", side_effect=fake_run):
        key, payload, err, _ = r.run_one(job, "2025-01-01", "2025-02-01",
                                         expect_core="deadbeef")

    assert err is None and key == "EURUSD_s0"
    env = captured["env"]
    assert env["NEVOD_EXPECT_CORE"] == "deadbeef"
    assert env["NEVOD_STRICT_PROVENANCE"] == "1"
    # existing environment is preserved, not replaced
    assert env["SOME_EXISTING"] == "keepme"


def test_run_one_no_pin_when_expect_core_none(tmp_path):
    captured = {}

    def fake_run(cmd, **kw):
        captured["env"] = kw.get("env")
        return _FakeProc(stdout=json.dumps({"provenance": {"core_sha256": "x"}}) + "\n")

    r.SCRATCH = str(tmp_path)
    job = {"key": "K", "symbol": "EURUSD", "cfg": {}}
    with patch.object(r.subprocess, "run", side_effect=fake_run):
        r.run_one(job, "2025-01-01", "2025-02-01")

    env = captured["env"]
    assert "NEVOD_EXPECT_CORE" not in env
    assert "NEVOD_STRICT_PROVENANCE" not in env


def test_verify_drops_mismatched_core():
    assert r.provenance_verdict("STALE_CORE_HASH", "REF_CORE_HASH") == "stale"


def test_verify_accepts_matching_core():
    assert r.provenance_verdict("REF_CORE_HASH", "REF_CORE_HASH") == "accept"


def test_verify_backward_safe_when_no_provenance():
    # older worker: no provenance field -> warn, not crash / not stale
    assert r.provenance_verdict(None, "REF_CORE_HASH") == "warn"
