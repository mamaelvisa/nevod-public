# -*- coding: utf-8 -*-
"""dw-11 (cloud brief dw-11-fix-floor-instruments, 02.10.2026): the floor curve
instruments of t417 / t510 - items M3, M4, L9 of the dw-03 review
(docs/reports/cloud_dw-03-lab-instruments-review.md).

Hermetic: seeded synthetic curves only (random.Random with fixed seeds), no
ticks, no run_catalog. Every test here was RED on master d8296af (the red lines
are quoted in docs/reports/cloud_dw-11-fix-floor-instruments.md).

    python -X utf8 -m pytest tests/test_dw11_floor_curves.py -q -p no:cacheprovider
"""
import calendar
import datetime as dt
import os
import random
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

H = 3600


def _week_tape(weeks, seed):
    """A live/closed hour grid of `weeks` weeks (Mon 00:00 .. Fri 23:00 live) and, per live hour, a seeded min and a close >= min."""
    from t429_week_open import hour_of_week
    t0 = calendar.timegm(dt.datetime(2022, 9, 5).utctimetuple())       # a Monday
    hrs = [t0 + H * i for i in range(168 * weeks)]
    live = [hour_of_week(t) < 120 for t in hrs]
    rng = random.Random(seed)
    mn, cl = [], []
    for lv in live:
        if lv:
            m = -rng.uniform(5.0, 15.0)
            mn.append(m)
            cl.append(m + rng.uniform(0.0, 4.0))                        # the close is never below the hour's min
        else:
            mn.append(None)
            cl.append(None)
    return hrs, live, mn, cl


# --- M3: one statistic on live and closed hours ---------------------------------

def test_m3_t417_closed_hour_carries_the_last_live_min():
    """t417.curves: a closed hour carried the last floating_CLOSE while live hours read floating_MIN (master)."""
    from t417_floor_lottery import curves
    hrs, live, mn, cl = _week_tape(4, seed=11)
    z = [0.0 if x is not None else None for x in mn]
    run = {"hourly_curves": {"long": {"hour_epoch": hrs, "floating_min": mn, "floating_close": cl},
                             "short": {"hour_epoch": hrs, "floating_min": z, "floating_close": z}}}
    h, f, lv = curves(run, with_live=True)
    last_min = None
    for i in range(len(hrs)):
        if live[i]:
            last_min = mn[i]
            assert f[i] == pytest.approx(mn[i])
        elif last_min is not None:
            assert f[i] == pytest.approx(last_min), (i, f[i], last_min, cl[i - 1])


def test_m3_t417_stationary_curve_books_no_week_open_damage():
    """The verifier's synthetic, seeded: every live hour has the SAME min (-10) and a random close above it.
    Nothing gets worse, so the damage increments (t429.attribute) must total 0; master booked close_fri - min_mon at every reopen."""
    from t417_floor_lottery import curves, drawdown
    from t429_week_open import attribute, hour_of_week
    t0 = calendar.timegm(dt.datetime(2022, 9, 5).utctimetuple())
    hrs = [t0 + H * i for i in range(168 * 8)]
    rng = random.Random(3)
    live = [hour_of_week(t) < 120 for t in hrs]
    mn = [-10.0 if lv else None for lv in live]
    cl = [(-10.0 + rng.uniform(0.5, 8.0)) if lv else None for lv in live]
    z = [0.0 if lv else None for lv in live]
    run = {"hourly_curves": {"long": {"hour_epoch": hrs, "floating_min": mn, "floating_close": cl},
                             "short": {"hour_epoch": hrs, "floating_min": z, "floating_close": z}}}
    h, f, lv = curves(run, with_live=True)
    g, _c = attribute(h, drawdown(f), live=lv)
    assert sum(g.values()) == pytest.approx(0.0), g


def test_m3_t417_floor_is_unchanged_by_the_carry():
    """The carry can only repeat a value already seen: the floor (max drawdown) equals the max of the live mins."""
    from t417_floor_lottery import curves, drawdown
    hrs, live, mn, cl = _week_tape(6, seed=29)
    z = [0.0 if x is not None else None for x in mn]
    run = {"hourly_curves": {"long": {"hour_epoch": hrs, "floating_min": mn, "floating_close": cl},
                             "short": {"hour_epoch": hrs, "floating_min": z, "floating_close": z}}}
    _h, f = curves(run)
    assert float(drawdown(f).max()) == pytest.approx(max(-x for x in mn if x is not None))


def test_m3_t510_side_curve_carries_the_last_live_min():
    """t510.side_curve had the same min/close mix (master)."""
    from t510_regime_markers import side_curve
    _hrs, live, mn, cl = _week_tape(3, seed=7)
    sc = side_curve(mn, cl, len(mn))
    last_min = 0.0
    for i, lv in enumerate(live):
        if lv:
            last_min = mn[i]
            assert sc[i] == pytest.approx(mn[i])
        else:
            assert sc[i] == pytest.approx(last_min), (i, sc[i], last_min)


def test_m3_t510_stationary_curve_books_no_damage():
    from t510_regime_markers import side_curve, damage_days
    rng = random.Random(5)
    _hrs, live, _mn, _cl = _week_tape(4, seed=5)
    mn = [-10.0 if lv else None for lv in live]
    cl = [(-10.0 + rng.uniform(0.5, 8.0)) if lv else None for lv in live]
    sc = side_curve(mn, cl, len(mn))
    cell = {"ep": np.arange(len(mn), dtype=np.int64) * H, "fl": sc}
    _ud, dmg, _fl = damage_days(cell, q=0.95)
    assert float(dmg.sum()) == pytest.approx(10.0), dmg                 # only the first fall 0 -> -10, never a reopen


# --- M4: an episode belongs to one half ----------------------------------------

def _straddlers(seed):
    rng = random.Random(seed)
    out = []
    for _k in range(12):
        h = np.arange(1000, dtype="int64") * H
        flo = np.array([-rng.uniform(0, 5) if rng.random() < 0.05 else 0.0 for _ in range(1000)])
        depth = rng.uniform(50, 500)
        flo[480:530] = -depth                                            # one event straddling the split (499.5 h)
        out.append((h, flo, depth))
    return out


def test_m4_straddling_episode_is_counted_once():
    """T-525 (dw-12 A-F4): the straddler is purged from BOTH halves (it used to go whole to the half where it starts, which put depth reached inside half B into half A)."""
    from t417_floor_lottery import half_floors, concentration, drawdown
    for h, flo, depth in _straddlers(seed=1):
        (ca, cb), _split = half_floors(h, flo)
        assert ca["floor"] < depth and cb["floor"] < depth, (ca["floor"], cb["floor"], depth)   # in neither half
        assert ca["straddling"] == 1 and cb["straddling"] == 1
        assert ca["straddling_depth"] == pytest.approx(depth) and cb["straddling_depth"] == pytest.approx(depth)
        whole = concentration(drawdown(flo))
        assert ca["n_episodes"] + cb["n_episodes"] + ca["straddling"] == whole["n_episodes"]    # every episode is in exactly one place


def test_m4_one_event_no_longer_makes_the_ranking_allowed():
    """Master: 12 candidates with one straddling event gave rho +1.00 and 'allowed' from one event counted twice."""
    from t417_floor_lottery import half_floors
    from rank_signal import signal
    A, B = [], []
    for h, flo, _d in _straddlers(seed=1):
        (ca, cb), _ = half_floors(h, flo)
        A.append(ca["floor"])
        B.append(cb["floor"])
    s = signal(A, B, "halves")
    assert not (s["rho"] is not None and s["rho"] > 0.99), s


def test_m4_episodes_inside_one_half_are_unchanged():
    """An episode that does not straddle is measured exactly as before (the old per-half cut gives the same floor)."""
    from t417_floor_lottery import half_floors, concentration, drawdown
    rng = random.Random(17)
    h = np.arange(800, dtype="int64") * H
    flo = np.zeros(800)
    da, db = rng.uniform(10, 90), rng.uniform(10, 90)
    flo[100:140] = -da
    flo[600:620] = -db
    (ca, cb), split = half_floors(h, flo)
    m = h < split
    assert ca["floor"] == pytest.approx(concentration(drawdown(flo[m]))["floor"]) == pytest.approx(da)
    assert cb["floor"] == pytest.approx(concentration(drawdown(flo[~m]))["floor"]) == pytest.approx(db)


# --- L9: top_share is computed -------------------------------------------------

def test_l9_top_share_is_the_worst_episode_over_the_sum():
    from t417_floor_lottery import concentration
    rng = random.Random(23)
    dd = np.zeros(60)
    depths = [rng.uniform(1, 50) for _ in range(6)]
    for i, d in enumerate(depths):
        dd[2 + 9 * i: 5 + 9 * i] = d
    c = concentration(dd)
    assert c["top_share"] == pytest.approx(max(depths) / sum(depths)), c   # master: always 1.0
    assert concentration(np.array([0., 4., 0.]))["top_share"] == pytest.approx(1.0)
    assert concentration(np.zeros(4))["top_share"] == 0.0
