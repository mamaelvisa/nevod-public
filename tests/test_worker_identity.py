# -*- coding: utf-8 -*-
"""Идентичность воркера + HMAC карточек (решение пользователя 10.07,
задел community-пула): seal() вписывает worker{nick, worker_id} и hmac на
пер-машинном ключе; verify_hmac ловит вмешательство в готовую карточку и
чужой ключ; старый verify_card (checksum) продолжает работать, hmac-поле
не ломает канонизацию легаси-проверки."""

import json

import pytest

from python_bridge import provenance as P


def test_identity_created_once_and_reused(tmp_path):
    path = str(tmp_path / "worker_identity.json")
    a = P.load_worker_identity(path=path, create=True)
    assert set(a) >= {"nick", "worker_id", "key"}
    assert len(bytes.fromhex(a["key"])) == 32
    b = P.load_worker_identity(path=path, create=True)
    assert b == a  # переиспользована, не пересоздана


def test_seal_signs_and_verify_hmac_detects_tampering():
    doc = {"profit": 123.45, "provenance": {"core_sha256": "abc"}}
    P.seal(doc)
    ident = P.load_worker_identity()
    assert doc["worker"]["worker_id"] == ident["worker_id"]
    assert P.verify_card(doc)
    assert P.verify_hmac(doc, ident["key"])

    tampered = dict(doc)
    tampered["profit"] = 999.0
    assert not P.verify_card(tampered)
    assert not P.verify_hmac(tampered, ident["key"])
    assert not P.verify_hmac(doc, "00" * 32)  # чужой ключ


def test_hmac_field_does_not_break_checksum_canonicalization():
    doc = {"x": 1}
    P.seal(doc, sign=False)          # только checksum, без worker/hmac
    assert "worker" not in doc and "hmac" not in doc
    assert P.verify_card(doc)
    # добавление hmac НЕ меняет каноническую форму checksum-проверки
    signed = {"x": 1}
    P.seal(signed)
    unsigned_body = {k: v for k, v in signed.items() if k not in ("checksum", "hmac")}
    assert P.card_checksum(signed) == P.card_checksum({**unsigned_body})


def test_roundtrip_through_json(tmp_path):
    doc = P.seal({"combo": [80, 5.3], "piggy_total": -1.5})
    p = tmp_path / "card.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    loaded = json.loads(p.read_text(encoding="utf-8"))
    ident = P.load_worker_identity()
    assert P.verify_card(loaded) and P.verify_hmac(loaded, ident["key"])


def test_first_seal_writes_no_history():
    doc = {"profit": 1.0}
    P.seal(doc)
    assert "seal_history" not in doc  # nothing to preserve yet on creation


def test_reseal_preserves_prior_worker_in_history():
    doc = {"profit": 1.0}
    P.seal(doc)
    first_worker = doc["worker"]
    first_checksum = doc["checksum"]
    first_hmac = doc["hmac"]

    doc["profit"] = 2.0  # simulates a mutation (test_runs appended, scores set)
    P.seal(doc)

    assert doc["worker"] == first_worker  # same machine re-sealing, but...
    assert len(doc["seal_history"]) == 1
    assert doc["seal_history"][0] == {
        "worker": first_worker, "checksum": first_checksum, "hmac": first_hmac,
    }
    # current stamp is fresh, not the preserved one
    assert doc["checksum"] != first_checksum
    assert doc["hmac"] != first_hmac


def test_reseal_history_accumulates_and_stays_covered_by_the_checksum():
    doc = {"profit": 1.0}
    P.seal(doc)
    doc["profit"] = 2.0
    P.seal(doc)
    doc["profit"] = 3.0
    P.seal(doc)
    assert len(doc["seal_history"]) == 2
    assert P.verify_card(doc)  # checksum covers seal_history too

    tampered = dict(doc)
    tampered["seal_history"] = []  # erasing history should be caught, not free
    assert not P.verify_card(tampered)


def test_keep_history_false_opts_out():
    doc = {"profit": 1.0}
    P.seal(doc)
    doc["profit"] = 2.0
    P.seal(doc, keep_history=False)
    assert "seal_history" not in doc
