# -*- coding: utf-8 -*-
"""dw-11 (cloud brief dw-11-fix-floor-instruments, 02.10.2026): windows and
verdict words - items M6 (the common-window fallback), M7 (T-485 halves by the
window END) and L12 (an identical arm against a zero control) of the dw-03
review.

Hermetic: seeded synthetic documents and windows, no ticks, no run_catalog.
Every test here except the explicit invariance guards was RED on master d8296af.

    python -X utf8 -m pytest tests/test_dw11_windows.py -q -p no:cacheprovider
"""
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

H = 3600


# --- M6: the common view refuses a pair's own earlier-started window -------------

def _doc(sym, window, seed):
    """A pair's own run whose basket is already standing at the common start (carried-in floating)."""
    import t508_floor_levers as T
    rng = random.Random(seed)
    a, b = T._ep(window[0]), T._ep(window[1])
    ep = list(range(a, min(b, a + 24 * H * 900), 24 * H))                # one point a day keeps it small
    fl = [-rng.uniform(100, 900) for _ in ep]
    z = [0.0] * len(ep)
    return {"symbol": sym, "window": list(window), "arm": "control", "tape": "duka",
            "leg": {"hours": [(e, f, 10.0) for e, f in zip(ep, fl)], "cycles": []},
            "sides": {"long": {"hour_epoch": ep, "floating_close": fl, "floating_min": fl, "margin_close": [5.0] * len(ep)},
                      "short": {"hour_epoch": ep, "floating_close": z, "floating_min": z, "margin_close": z}}, "cycles_raw": []}


def test_m6_common_view_refuses_an_earlier_started_own_window(monkeypatch, tmp_path):
    import t508_floor_levers as T
    monkeypatch.setattr(T, "HIST_DIR", str(tmp_path))                  # no common run saved
    d0, _d1 = T.COMMON_ERA["early"]
    pick = _doc("TST", ["2008-02-01", "2015-02-01"], seed=3)
    with pytest.raises(Exception) as ei:                                 # master: the own window came back silently
        T._common_view(pick, "early")
    assert "НЕ ОБЩЕЕ ОКНО" in str(ei.value)
    assert isinstance(ei.value, T.NoCommonRun) and not isinstance(ei.value, SystemExit)   # t509.expected_peak_mb's `except Exception` still catches it


def test_m6_what_the_fallback_used_to_hide(monkeypatch, tmp_path):
    """Why the refusal: cut at the common start, the fallback's income ignores the floating carried in (measure() = closed + terminal)."""
    import t508_floor_levers as T
    monkeypatch.setattr(T, "HIST_DIR", str(tmp_path))
    d0, d1 = T.COMMON_ERA["early"]
    pick = _doc("TST", ["2008-02-01", "2015-02-01"], seed=5)
    a, b = T._ep(d0), T._ep(d1)
    carried = [h[1] for h in pick["leg"]["hours"] if h[0] < a][-1]
    view = T._common_view(pick, "early", strict=False)                  # the old behaviour, kept for own-window readers
    assert view is pick
    m = T.measure(T._cut(T._leg(view), a, b))
    assert carried < 0 and m["income"] == pytest.approx(m["closed"] + m["terminal"])   # the carried-in floating is in nobody's numbers


def test_m6_clean_starts_still_pass():
    """Invariance guard (green on master too): a run starting AT or AFTER the common start is a clean start and is returned."""
    import t508_floor_levers as T
    d0, d1 = T.COMMON_ERA["mid"]
    at = _doc("TST", [d0, "2023-01-01"], seed=7)
    v = T._common_view(at, "mid")
    assert v["window"] == [d0, d1]
    later = _doc("TST", ["2016-03-01", "2022-05-01"], seed=9)
    assert T._common_view(later, "mid") is later
    assert T._common_view(at, "ours") is at


# --- M7: a T-485 window belongs to the half its END falls in ---------------------

def test_m7_first_half_windows_do_not_reach_into_the_second_half():
    import t485_reserve as R
    rows = [{"a": a, "b": b} for a, b in R.windows(R._ep("2022-06-01"), R._ep("2026-07-15"))]
    h1, h2 = R.halves(rows)
    s, ev = R._ep(R.SPLIT), R._ep("2024-08-05")
    assert len(h1) + len(h2) == len(rows)
    assert all(r["b"] <= s for r in h1)                                  # master: 25 first-half windows, latest ending 2025-06-01
    assert sum(1 for r in h1 if r["a"] <= ev < r["b"]) == 0               # master: 10 held the second half's crisis


def test_m7_seeded_windows_are_split_by_their_end():
    import t485_reserve as R
    rng = random.Random(13)
    split = "2019-01-01"
    s = R._ep(split)
    rows = []
    for _ in range(200):
        a = R._ep("2016-01-01") + rng.randrange(0, 5 * 365) * 86400
        rows.append({"a": a, "b": R.add_months(a, rng.choice([6, 12, 18]))})
    h1, h2 = R.halves(rows, split)
    assert all(r["b"] <= s for r in h1) and all(r["b"] > s for r in h2) and len(h1) + len(h2) == len(rows)
    assert any(r["a"] < s for r in h2)                                    # the straddlers are in the second half (the end decides)


# --- L12: an identical arm against a zero control ties ---------------------------

def test_l12_identical_arm_against_zero_control_ties():
    import t354_short_ladder as S
    assert S.word(0.0, 0.0) == "ничья"                                    # master: "проиграла"
    assert S.word(0.01, 0.0) == "выиграла" and S.word(-0.01, 0.0) == "проиграла"


def test_l12_nonzero_controls_unchanged():
    """Invariance guard: for a nonzero control the word is what the old rule gave."""
    import t354_short_ladder as S
    rng = random.Random(19)
    for _ in range(500):
        ctl = rng.choice([-1, 1]) * rng.uniform(0.01, 3.0)
        arm = ctl * (1 + rng.uniform(-3 * S.TIE, 3 * S.TIE)) if rng.random() < 0.5 else rng.uniform(-3, 3)
        old = "ничья" if abs(arm - ctl) <= S.TIE * abs(ctl) else ("выиграла" if arm > ctl else "проиграла")
        assert S.word(arm, ctl) == old
