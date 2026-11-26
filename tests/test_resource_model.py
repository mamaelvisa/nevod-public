"""Window-aware resource planning (2026-07-20). The model is linear in a
window's tick count after the task-A memory fix; these lock the calibration
(so a future engine change that breaks linearity is caught, not silently
mis-budgeted) and the automatic per-machine worker sizing."""
from datetime import datetime

from python_bridge.loadtest.resource_model import (
    estimate_worker_peak_mb, plan_workers, plan_round, Machine, BASE_MB, SLOPE_MB_PER_MTICK)

FARMNODE = Machine("farmnode", ram_mb=46000, cores=120)
LOCAL = Machine("local", ram_mb=32000, cores=16)


def test_peak_model_matches_measured_points():
    # measured (task-A engine, 2026-07-20 profiles):
    #   13.0M-tick EURUSD year -> 716MB; 3-month window -> ~297MB peak
    assert estimate_worker_peak_mb("EURUSD", datetime(2024, 7, 1), datetime(2025, 7, 1),
                                   tick_count=13_000_000) == BASE_MB + SLOPE_MB_PER_MTICK * 13
    year = estimate_worker_peak_mb("EURUSD", datetime(2024, 7, 1), datetime(2025, 7, 1),
                                   tick_count=13_000_000)
    assert 650 <= year <= 780                      # brackets the measured 716
    three_mo = estimate_worker_peak_mb("EURUSD", datetime(2024, 7, 1), datetime(2024, 10, 1),
                                       tick_count=3_250_000)
    assert 200 <= three_mo <= 300                  # measured peak 297, model ~246


def test_worker_count_scales_down_as_the_window_grows():
    est_3mo = estimate_worker_peak_mb("EURUSD", datetime(2024, 7, 1), datetime(2024, 10, 1),
                                      tick_count=3_250_000)
    est_4yr = estimate_worker_peak_mb("EURUSD", datetime(2021, 7, 1), datetime(2025, 7, 1),
                                      tick_count=52_000_000)
    n_3mo = plan_workers(FARMNODE, est_3mo)
    n_4yr = plan_workers(FARMNODE, est_4yr)
    assert n_3mo > n_4yr                            # small window packs more workers
    assert n_3mo == 118                             # 3mo is core-bound (120 - 2 reserve)
    assert 8 <= n_4yr <= 14                         # 4yr is RAM-bound on 46GB


def test_plan_workers_never_starves_and_respects_hard_cap():
    huge = estimate_worker_peak_mb("EURUSD", datetime(2010, 1, 1), datetime(2025, 1, 1),
                                   tick_count=200_000_000)
    assert plan_workers(Machine("tiny", ram_mb=4000, cores=4), huge) >= 1  # never 0
    assert plan_workers(FARMNODE, 300.0, hard_cap=30) == 30                   # cap honored


def test_plan_round_shape():
    p = plan_round("EURUSD", datetime(2024, 7, 1), datetime(2024, 10, 1), [FARMNODE, LOCAL])
    assert set(p["workers_per_machine"]) == {"farmnode", "local"}
    assert p["total_workers"] == p["workers_per_machine"]["farmnode"] + p["workers_per_machine"]["local"]
    assert p["reservation_mb"] > p["est_peak_mb"]  # margin applied
