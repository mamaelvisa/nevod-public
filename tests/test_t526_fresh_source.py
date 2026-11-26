# -*- coding: utf-8 -*-
"""T-528 / T-526: the multi-era selection instrument reads the FRESH pilot set when asked, and only then.

18:48 04.10 the instrument that judged the pool of T-509 (scripts/t526_selectors.py --multiera) got a --source switch so that the three pilot pairs of T-528 stage 0b could be asked the
question the rank correlations leave open: does a pick made on two eras stand high on the third. The pool report is the registered one - it must not change by a word, must not be
overwritten by the fresh run, and must not score the pool's pre-registered predictions on a set they were not written for.
"""
import os
import random
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t509_rank_transfer as T509          # noqa: E402
import t526_selectors as S                  # noqa: E402


def _tables():
    rnd = random.Random(5)
    return {"L0": S._synthetic(rnd), "L1": S._synthetic(rnd)}


def _stub(monkeypatch, tabs, seen):
    monkeypatch.setattr(T509, "metrics", lambda sym, log=print, source="pool": (seen.append((sym, source)), tabs[sym])[1])


def test_part_2a_reads_the_fresh_metrics_too_and_keeps_its_own_report(tmp_path, monkeypatch):
    seen = []
    _stub(monkeypatch, _tables(), seen)
    out = tmp_path / "fresh2a.txt"
    assert S.main(["--source", "fresh", "--legs", "L0,L1", "--out", str(out)]) == 0
    assert seen == [("L0", "fresh"), ("L1", "fresh")]
    txt = out.read_text(encoding="utf-8")
    assert "НА СВЕЖЕМ СЛУЧАЙНОМ НАБОРЕ" in txt and "predict_1004w" in txt and "ТРИ ПРАВИЛА ОТБОРА" in txt
    assert "восемь ног, три эпохи" not in txt and "(g1 " not in txt, "the pool corpus limit or the pool predictions leaked into the fresh report"
    pool = tmp_path / "pool2a.txt"
    assert S.main(["--legs", "L0,L1", "--out", str(pool)]) == 0
    ptxt = pool.read_text(encoding="utf-8")
    assert "СВЕЖЕМ" not in ptxt and "восемь ног, три эпохи" in ptxt and seen[-2:] == [("L0", "pool"), ("L1", "pool")]


def test_fresh_run_reads_the_fresh_metrics_and_says_so_in_its_report(tmp_path, monkeypatch):
    seen = []
    _stub(monkeypatch, _tables(), seen)
    out = tmp_path / "fresh.txt"
    assert S.main(["--multiera", "--source", "fresh", "--legs", "L0,L1", "--out", str(out)]) == 0
    assert seen == [("L0", "fresh"), ("L1", "fresh")]
    txt = out.read_text(encoding="utf-8")
    assert "СВЕЖЕМ СЛУЧАЙНОМ НАБОРЕ" in txt and "ПРОИСХОЖДЕНИЕ:" in txt.split("\n")[1] and "metrics_fresh_" in txt
    assert "записаны для пула и здесь НЕ считаются" in txt and "(m1 " not in txt and "СИЛА ВЫВОДА ПРО maximin" not in txt


def test_the_pool_report_is_what_it_was(tmp_path, monkeypatch):
    seen = []
    _stub(monkeypatch, _tables(), seen)
    out = tmp_path / "pool.txt"
    assert S.main(["--multiera", "--legs", "L0,L1", "--out", str(out)]) == 0
    assert seen == [("L0", "pool"), ("L1", "pool")]
    txt = out.read_text(encoding="utf-8")
    assert "T-526 ЧАСТЬ 2С" in txt and "(m1 " in txt and "СИЛА ВЫВОДА ПРО maximin" in txt and "СВЕЖЕМ" not in txt


def test_default_names_keep_the_two_reports_apart(tmp_path, monkeypatch):
    seen = []
    _stub(monkeypatch, _tables(), seen)
    (tmp_path / "docs" / "reports").mkdir(parents=True)
    monkeypatch.setattr(S, "ROOT", str(tmp_path))
    monkeypatch.setattr(S, "FRESH_LEGS", ("L0", "L1"))
    assert S.main(["--multiera", "--source", "fresh"]) == 0
    assert S.main(["--multiera", "--legs", "L0,L1"]) == 0
    assert S.main(["--source", "fresh"]) == 0
    assert S.main(["--legs", "L0,L1"]) == 0
    names = sorted(os.listdir(tmp_path / "docs" / "reports"))
    assert names == ["T526_multiera.txt", "T526_selectors.txt", "T528_selectors2a_fresh.txt", "T528_selectors_fresh.txt"], names


def test_the_fresh_default_legs_are_the_three_pilot_pairs():
    assert S.FRESH_LEGS == ("USDJPY", "NZDCHF", "GBPCAD")
