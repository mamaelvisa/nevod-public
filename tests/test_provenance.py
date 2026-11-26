# -*- coding: utf-8 -*-
"""Провенанс/целостность JSON-карточек (python_bridge/provenance.py) -
идея пользователя 2026-07-10: версия ядра в каждой карточке результата
для разбора полётов + checksum для детекта порчи."""

import json

from python_bridge import provenance


def test_fingerprint_always_carries_a_core_hash():
    fp = provenance.engine_fingerprint(engine="test")
    # core_sha256 - ЕДИНСТВЕННЫЙ идентификатор кода на rsync-копиях без
    # .git (FARMNODE), он обязан быть всегда и быть настоящим sha256
    assert len(fp["core_sha256"]) == 64
    int(fp["core_sha256"], 16)
    assert fp["engine"] == "test"
    for key in ("python", "numpy", "pandas", "host", "captured_at"):
        assert fp[key]


def test_core_hash_is_deterministic():
    assert provenance.core_sha256() == provenance.core_sha256()


def test_checksum_independent_of_key_order_and_formatting():
    a = {"rel": "x.set", "py": {"profit": -1.23, "cycles": 7}}
    b = json.loads(json.dumps({"py": {"cycles": 7, "profit": -1.23}, "rel": "x.set"}, indent=3))
    assert provenance.card_checksum(a) == provenance.card_checksum(b)


def test_seal_and_verify_roundtrip():
    doc = provenance.seal({"rel": "x.set", "py": {"profit": 10.0}})
    assert provenance.verify_card(doc)
    # сериализация/десериализация (как ляжет на диск) сумму не меняет
    assert provenance.verify_card(json.loads(json.dumps(doc)))


def test_verify_detects_any_data_change():
    doc = provenance.seal({"rel": "x.set", "py": {"profit": 10.0, "cycles": 5}})
    tampered = json.loads(json.dumps(doc))
    tampered["py"]["profit"] = 10.01  # порча на один цент
    assert not provenance.verify_card(tampered)


def test_unsealed_legacy_card_is_not_trusted():
    assert not provenance.verify_card({"rel": "x.set", "py": {"profit": 10.0}})


# --- worker-vs-current-picture verification (2026-07-25, user request:
# "встрой сверку ... уже несколько раз попадались на старом ядре/тиках") ---

def test_fingerprint_captures_nevod_flags(monkeypatch):
    monkeypatch.setenv("NEVOD_TOUCH_EPS", "1")
    monkeypatch.setenv("NEVOD_SOMETHING_ELSE", "x")
    monkeypatch.setenv("UNRELATED_VAR", "y")
    fp = provenance.engine_fingerprint()
    assert fp["nevod_flags"]["NEVOD_TOUCH_EPS"] == "1"
    assert fp["nevod_flags"]["NEVOD_SOMETHING_ELSE"] == "x"
    assert "UNRELATED_VAR" not in fp["nevod_flags"]


def test_diff_flags_stale_core():
    actual = provenance.engine_fingerprint()
    expected = {"core_sha256": "0" * 64}
    diff = provenance.diff_fingerprint(expected, actual)
    assert any("CORE MISMATCH" in d for d in diff)


def test_diff_matching_core_is_clean():
    # synthetic clean worker (git_dirty False) so this tests the core-match
    # logic in isolation, not the ambient repo's dirty state
    actual = {"core_sha256": "a" * 64, "git_dirty": False}
    assert provenance.diff_fingerprint({"core_sha256": "a" * 64}, actual) == []


def test_diff_flags_lost_env_flag():
    actual = {"core_sha256": "a" * 64, "nevod_flags": {}}  # worker lost the flag
    expected = {"core_sha256": "a" * 64, "nevod_flags": {"NEVOD_TOUCH_EPS": "1"}}
    diff = provenance.diff_fingerprint(expected, actual)
    assert any("NEVOD_TOUCH_EPS" in d for d in diff)


def test_diff_flags_dirty_tree():
    actual = {"core_sha256": "a" * 64, "git_dirty": True}
    assert any("DIRTY" in d for d in provenance.diff_fingerprint({"core_sha256": "a" * 64}, actual))


def test_check_worker_strict_raises_on_stale_core(monkeypatch):
    monkeypatch.setenv("NEVOD_EXPECT_CORE", "0" * 64)  # never matches real core
    monkeypatch.setenv("NEVOD_STRICT_PROVENANCE", "1")
    try:
        provenance.check_worker(engine="test")
        raised = False
    except provenance.ProvenanceMismatch:
        raised = True
    assert raised


def test_check_worker_matching_core_ok(monkeypatch):
    real_core = provenance.core_sha256()
    monkeypatch.setenv("NEVOD_EXPECT_CORE", real_core)
    monkeypatch.setenv("NEVOD_STRICT_PROVENANCE", "1")
    fp = provenance.check_worker(engine="test")  # must not raise
    assert fp["core_sha256"] == real_core
