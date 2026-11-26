# -*- coding: utf-8 -*-
"""T-024: the floor_ab report must name the sample behind every floor.

The number alone was never the problem - "35 041" and "122 799" are both
arithmetically correct for their own samples. What was missing is that a
reader could not tell WHICH sample produced the number on screen, so a
floor built on 8 windows and a floor built on 18 read identically.

Three things are asserted here, and the first two are the acceptance
criterion of the task:
  1. a substituted 8-observation sample and an 18-observation sample give
     DIFFERENT floors;
  2. BOTH printed reports name their sample size and coverage;
  3. an arm with a shorter history does not shorten the sample of the
     others - the intersection bug that silently deleted the worst
     quarter on 2026-08-15.
"""

import io
import json
import os
import sys
from contextlib import redirect_stdout

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from scripts.floor_ab import report            # noqa: E402


def _rows(arm, n, deepest=None, start_year=2022):
    """n quarterly rows for one arm; the LAST one is the deep quarter."""
    out = []
    y, q = start_year, 0
    for i in range(n):
        a = f"{y}-{3 * q + 1:02d}-01"
        q += 1
        if q == 4:
            q, y = 0, y + 1
        b = f"{y}-{3 * q + 1:02d}-01"
        fl = -1000.0 * (i + 1)
        if deepest is not None and i == n - 1:
            fl = deepest
        out.append({"arm": arm, "window": [a, b], "error": None,
                    "net_profit_liquidation": 100.0,
                    "worst_floating": fl, "margin_peak": 200.0})
    return out


def _render(tmp_path, rows, name="OUT"):
    d = tmp_path / name
    d.mkdir()
    buf = io.StringIO()
    with redirect_stdout(buf):
        payload = report(rows, str(d), "so50", 1_000_000.0,
                         symbol="XAUUSD", run_id="deadbeef")
    text = (d / "report.txt").read_text(encoding="utf-8")
    return text, payload, buf.getvalue(), d


def test_eight_vs_eighteen_observations_differ_and_both_name_the_sample(
        tmp_path):
    small_text, small_pay, _, _ = _render(
        tmp_path, _rows("base", 8), "SMALL")
    big_text, big_pay, _, _ = _render(
        tmp_path, _rows("base", 18, deepest=-97_701.94), "BIG")

    small_floor = small_pay["floors"][0]["floor"]
    big_floor = big_pay["floors"][0]["floor"]
    # 8 quarters never see the -97 702 quarter: (8000 + 100) x 1.25
    assert small_floor == pytest.approx((8000.0 + 100.0) * 1.25)
    # 18 quarters do: (97 701.94 + 100) x 1.25
    assert big_floor == pytest.approx((97_701.94 + 100.0) * 1.25)
    assert big_floor > small_floor * 3            # the 3.5x of the task

    # ...and the PRINT says which is which, in both directions
    assert "по 8 кварталам" in small_text
    assert "охват 2022-01-01..2024-01-01" in small_text
    assert "по 18 кварталам" in big_text
    assert "охват 2022-01-01..2026-07-01" in big_text
    assert small_pay["floors"][0]["n_obs"] == 8
    assert big_pay["floors"][0]["n_obs"] == 18


def test_short_arm_does_not_shorten_the_others(tmp_path):
    """The intersection bug: adding a third, incomplete arm used to take
    the worst quarter away from the arms that DID run it."""
    rows = _rows("base", 18, deepest=-97_701.94) + _rows("c25", 15)
    text, payload, _, _ = _render(tmp_path, rows, "MIX")
    floors = {f["arm"]: f for f in payload["floors"]}
    assert floors["base"]["n_obs"] == 18
    assert floors["base"]["floor"] == pytest.approx((97_701.94 + 100.0) * 1.25)
    assert floors["c25"]["n_obs"] == 15
    # the comparison sample is separate, named, and does not touch the floor
    assert "СРАВНЕНИЕ ПЛЕЧ НА ОБЩИХ 15 КВАРТАЛАХ" in text
    assert floors["base"]["n_common"] == 15


def test_floor_json_is_written_for_the_gate(tmp_path):
    _, payload, _, d = _render(tmp_path, _rows("base", 18), "GATE")
    doc = json.loads((d / "floor.json").read_text(encoding="utf-8"))
    assert doc["symbol"] == "XAUUSD" and doc["primary_arm"] == "base"
    assert doc["floors"][0]["coverage"] == ["2022-01-01", "2026-07-01"]
    assert doc["obs_kind"] == "кварталам"


def test_anonymous_sample_is_not_published(tmp_path):
    """A floor.json without a symbol would be silently ignored by the gate,
    which is worse than none at all - so it is refused loudly instead."""
    d = tmp_path / "NOSYM"
    d.mkdir()
    buf = io.StringIO()
    with redirect_stdout(buf):
        report(_rows("base", 5), str(d), "so50", 1_000_000.0)
    assert not (d / "floor.json").exists()
    assert "floor.json НЕ записан" in buf.getvalue()


def test_report_is_ascii_clean_around_numbers(tmp_path):
    """CLAUDE.md standing rule: no non-ASCII math glyph near a digit."""
    text, _, _, _ = _render(tmp_path, _rows("base", 18), "ASCII")
    for glyph in "−×≈≤≥":
        assert glyph not in text
