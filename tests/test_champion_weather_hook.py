# -*- coding: utf-8 -*-
"""T-579: THE THREE 'WEATHER OR SETTING' NUMBERS IN THE PASSPORT REPORT - the wiring, not the arithmetic.

The arithmetic lives in scripts/champion_weather.py (its own --self-test, strict mutants 51 of 51).  What
these tests keep shut are the doors of the HOOK in scripts/champion_judge.py:

  * the numbers are information: the hook must never raise into a passport, a helper that fails becomes a
    line of the report;
  * the numbers never touch a verdict: judge_card() stays free of them and JUDGE_VERSION is unchanged
    (a bump would make every certificate on disk stale);
  * the fold profile (walk-forward cards) prints nothing: a card that is not the champion has no weather.

Guard set: runs on every commit.
"""
import inspect
import os
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import champion_judge as cj          # noqa: E402
import champion_weather as cw        # noqa: E402


def test_a_failing_helper_becomes_a_line_not_an_exception(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("source unreadable")

    monkeypatch.setattr(cw, "report_lines", boom)
    out = cj.weather_lines("EURCAD", "run_catalog/V9_EURCAD_CONS/EURCAD_NA_NA_NA_BS_402c713f.json", "lab-4y", True)
    assert len(out) == 1 and "числа не напечатаны" in out[0] and "RuntimeError" in out[0] and "source unreadable" in out[0]


def test_the_hook_passes_the_card_the_profile_and_the_mode_through(monkeypatch):
    seen = []

    def spy(sym, card_path, profile, champions_mode):
        seen.append((sym, card_path, profile, champions_mode))
        return ["x"]

    monkeypatch.setattr(cw, "report_lines", spy)
    assert cj.weather_lines("NZDUSD", "p/NZDUSD_b9557d17.json", "fold", False) == ["x"]
    assert seen == [("NZDUSD", "p/NZDUSD_b9557d17.json", "fold", False)]


def test_the_fold_profile_prints_nothing_even_for_the_champion():
    assert cj.weather_lines("EURCAD", "run_catalog/V9_EURCAD_CONS/EURCAD_NA_NA_NA_BS_402c713f.json", "fold", True) == []


def test_the_reading_paragraph_comes_from_the_instrument():
    text = "\n".join(cj.weather_reading())
    assert "ГРАНИЦА КОРПУСА" in text and "не критерий паспорта" in text


def test_a_verdict_never_reads_the_weather():
    """judge_card() decides a passport; the weather numbers must not reach it (so no certificate goes stale because of them)."""
    for fn in (cj.judge_card, cj.judge, cj.require_cert, cj.status):
        src = inspect.getsource(fn)
        assert "weather" not in src and "champion_weather" not in src, fn.__name__


def test_main_prints_the_weather_after_the_criteria_and_the_reading_once():
    """The wiring in main(): the lines go under each champion and the reading paragraph is printed once, after the general reading."""
    src = inspect.getsource(cj.main)
    assert "weather_lines(sym, path," in src and "weather_reading()" in src
    assert src.index("weather_lines(") < src.index("Паспорт выдан") < src.index("weather_reading()")
