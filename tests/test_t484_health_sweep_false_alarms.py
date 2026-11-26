# -*- coding: utf-8 -*-
"""T-484: health_sweep false alarms found by assistant's triage, each pinned on the log line that produced it."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

import health_sweep as HS  # noqa: E402


def test_passing_regiment_check_is_not_a_document_over_its_cap():
    # item 2 (assistant 28.09 17:17): the PASSING check "[OK ] местный полк не больше потолка" was reported as
    # "документ перерос потолок" for eleven days because the filter matched the word "потолка" anywhere
    out = "\n".join([
        "[OK ] местный полк не больше потолка  (0.2 с)",
        "    LAB_MANUAL.md: 60.3 КБ > потолка 60 КБ",
        "    docs/STATE.md: ОТСУТСТВУЕТ",
        "[OK ] размеры документов (0.1 с)",
    ])
    assert HS.doc_size_lines(out) == ["LAB_MANUAL.md: 60.3 КБ > потолка 60 КБ", "docs/STATE.md: ОТСУТСТВУЕТ"]


def test_a_clean_preflight_raises_nothing():
    assert HS.doc_size_lines("[OK ] местный полк не больше потолка  (0.2 с)\nВСЁ ЧИСТО") == []


def test_a_just_raised_bot_is_not_an_alarm():
    # item 1 (assistant 28.09 10:50): "ПОДНЯТ" - by bot_liveness' own definition not silence - was voiced for 19 h
    assert "ПОДНЯТ" in HS.BOT_QUIET_VERDICTS
    for loud in ("УПАЛ", "МОЛЧИТ", "БРОШЕНА", "МАГИЯ ДВАЖДЫ"):
        assert loud not in HS.BOT_QUIET_VERDICTS


def test_a_red_run_without_names_keeps_its_output(tmp_path):
    # item 4 (assistant 28.09 16:58): rc != 0 with no FAILED line - the cause lived only in 1500 chars of hook stdout
    import test_sweep as TS
    p = str(tmp_path / "unnamed.log")
    rel = TS.save_unnamed_tail("x" * 10000 + "ImportError: boom", "fast", "abcdef1234567890", 2, path=p)
    body = open(p, encoding="utf-8").read()
    assert rel == p and "ImportError: boom" in body and "rc=2" in body and "commit=abcdef123456" in body
    rc, lines = TS.trace_verdict({"fast": {"rc": 2, "failed": 0, "failed_ids": [], "unnamed_tail": rel,
                                           "at": "2026-09-28T13:48:07+00:00", "commit": "01b4d7a8"}},
                                 "01b4d7a8", now=None)
    assert rc == 1 and rel in lines[0], lines
