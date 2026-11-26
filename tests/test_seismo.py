"""Seismo-score components (python_bridge/seismo.py) on hand-built data:
a hung side must light up the hang components, ragged monthly tempo the
tempo ones, a giant cycle the concentration ones - and a calm, even run
must score near zero."""

import numpy as np

from python_bridge.engine.orders import GridCycleResult
from python_bridge.seismo import seismo_components


def _hourly(n, long_min, long_close, short_min, short_close):
    base = {"hour_epoch": list(range(n))}
    return {
        "long": dict(base, floating_min=long_min, floating_max=long_close,
                     floating_close=long_close, margin_close=[0.0] * n),
        "short": dict(base, floating_min=short_min, floating_max=short_close,
                      floating_close=short_close, margin_close=[0.0] * n),
    }


def _cycle(profit, close_month, levels=1):
    t = np.datetime64(f"2025-{close_month:02d}-15T12:00")
    return GridCycleResult(direction=1, levels=levels, open_time=t, close_time=t,
                           lifetime_hours=1.0, profit=profit, closed=True)


def test_hung_side_scores_high():
    n = 200
    curves = _hourly(
        n,
        long_min=[-3000.0] * 100 + [-50.0] * 100,   # 100 hours at -30% of 10k
        long_close=[-2900.0] * 100 + [-40.0] * 100,
        short_min=[5.0] * n, short_close=[10.0] * n,  # opposite side earning
    )
    cycles = [_cycle(10.0, m) for m in range(1, 6)]
    s = seismo_components(curves, cycles, 10000.0)
    assert s["hang_depth_max"] == 0.3
    assert s["hang_hours_frac_10"] == 0.5
    assert s["hang_hours_frac_25"] == 0.5
    assert s["masked_hang_frac"] == 0.5  # other side non-negative while hanging
    assert s["seismo_score"] >= 20


def test_calm_even_run_scores_low():
    n = 100
    curves = _hourly(n, [-100.0] * n, [-50.0] * n, [-80.0] * n, [-30.0] * n)
    cycles = [_cycle(10.0, m) for m in range(1, 6) for _ in range(4)]  # even months, many cycles
    s = seismo_components(curves, cycles, 10000.0)
    assert s["hang_hours_frac_10"] == 0.0
    assert s["max_month_share"] == 0.2
    assert s["top3_cycle_share"] < 0.25
    assert s["seismo_score"] == 0.0


def test_concentration_and_tempo():
    n = 10
    curves = _hourly(n, [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n)
    cycles = [_cycle(1000.0, 1, levels=8)] + [_cycle(1.0, m) for m in range(2, 6)]
    s = seismo_components(curves, cycles, 10000.0)
    assert s["max_month_share"] > 0.99
    assert s["top3_cycle_share"] > 0.99
    assert s["deep_cycle_share"] > 0.99
    assert s["seismo_score"] >= 55  # tempo 30 + concentration 30, no hang


def test_dict_cycles_and_empty_inputs():
    cycles = [{"closed": True, "profit": 5.0, "close_time": "2025-01-10T00:00", "levels": 2}]
    s = seismo_components({}, cycles, 10000.0)
    assert s["hang_depth_max"] == 0.0
    assert s["max_month_share"] == 1.0
    assert seismo_components({}, [], 10000.0)["seismo_score"] == 0.0
