"""mem_calibration.py (2026-07-17, docs/RESOURCE_SCHEDULING_PLAN.md):
config-geometry-aware memory calibration for AdaptiveScheduler."""

import json
import os

import pytest

from python_bridge.loadtest.mem_calibration import CalibrationRecord, CalibrationStore, load_from_logs
from python_bridge.loadtest.scheduler import AdaptiveScheduler, Job


def _rec(symbol="EURUSD", tick_count=10_000_000, peak_memory_mb=1000.0,
         grid_step_pips=15.0, take_proffit_pips=20.0, mult_stop=5.0, multi_lots_factor=1.4):
    return CalibrationRecord(
        symbol=symbol, tick_count=tick_count, peak_memory_mb=peak_memory_mb,
        grid_step_pips=grid_step_pips, take_proffit_pips=take_proffit_pips,
        mult_stop=mult_stop, multi_lots_factor=multi_lots_factor,
    )


def test_estimate_mb_none_with_no_history():
    store = CalibrationStore()
    assert store.estimate_mb("EURUSD", 10_000_000) is None


def test_estimate_mb_none_below_min_symbol_history():
    store = CalibrationStore()
    store.add(_rec())
    store.add(_rec())  # only 2, min_symbol_history defaults to 3
    assert store.estimate_mb("EURUSD", 10_000_000) is None


def test_estimate_mb_falls_back_to_symbol_median_without_geometry():
    store = CalibrationStore()
    for mb in (500.0, 1000.0, 1500.0):
        store.add(_rec(peak_memory_mb=mb, tick_count=10_000_000))
    # no geometry passed by the caller - symbol-only fallback path
    est = store.estimate_mb("EURUSD", 10_000_000)
    assert est is not None
    assert est > 0


def test_estimate_mb_never_crosses_symbols():
    store = CalibrationStore()
    for _ in range(5):
        store.add(_rec(symbol="EURUSD"))
    assert store.estimate_mb("XAUUSD", 10_000_000) is None


def test_estimate_mb_scales_with_tick_count():
    store = CalibrationStore()
    for _ in range(5):
        store.add(_rec(tick_count=10_000_000, peak_memory_mb=1000.0))
    est_1x = store.estimate_mb("EURUSD", 10_000_000)
    est_2x = store.estimate_mb("EURUSD", 20_000_000)
    assert est_2x == pytest.approx(est_1x * 2, rel=0.01)


def test_estimate_mb_prefers_the_nearest_geometry_neighbor():
    store = CalibrationStore()
    # a cluster of "tight grid" configs with high memory-per-tick...
    for _ in range(4):
        store.add(_rec(grid_step_pips=10.0, take_proffit_pips=12.0,
                        tick_count=10_000_000, peak_memory_mb=5000.0))
    # ...and a cluster of "wide grid" configs with low memory-per-tick
    for _ in range(4):
        store.add(_rec(grid_step_pips=100.0, take_proffit_pips=120.0,
                        tick_count=10_000_000, peak_memory_mb=500.0))
    tight_est = store.estimate_mb("EURUSD", 10_000_000, grid_step_pips=11.0, take_proffit_pips=13.0)
    wide_est = store.estimate_mb("EURUSD", 10_000_000, grid_step_pips=95.0, take_proffit_pips=110.0)
    assert tight_est > wide_est  # nearest-neighbor picked the matching cluster, not a blend of both


def test_scheduler_without_calibration_is_unchanged():
    """None (the default) reproduces the exact pre-2026-07-17 formula -
    no behavior change for any existing caller that doesn't opt in."""
    sched = AdaptiveScheduler()
    job = Job(job_id="x", command=[], estimated_tick_count=10_000_000, symbol="EURUSD")
    assert sched.estimate_memory_mb(job) == pytest.approx(
        sched.mem_base_mb + sched.mem_per_million_ticks_mb * 10.0
    )


def test_scheduler_ignores_calibration_when_job_has_no_symbol():
    store = CalibrationStore()
    for _ in range(5):
        store.add(_rec())
    sched = AdaptiveScheduler(calibration=store)
    job = Job(job_id="x", command=[], estimated_tick_count=10_000_000)  # no symbol
    formula_only = sched.mem_base_mb + sched.mem_per_million_ticks_mb * 10.0
    assert sched.estimate_memory_mb(job) == pytest.approx(formula_only)


def test_scheduler_uses_calibration_when_available_even_if_lower_than_formula():
    """The whole point of the 2026-07-17 fix: calibration is trusted
    directly, not max()-ed against a formula that historical data shows
    can substantially OVERESTIMATE for a real workload (validated against
    8684 real runs, see docs/RESOURCE_SCHEDULING_PLAN.md)."""
    store = CalibrationStore()
    for _ in range(5):
        store.add(_rec(tick_count=10_000_000, peak_memory_mb=300.0))  # far below the formula's guess
    sched = AdaptiveScheduler(calibration=store)  # default formula: 90 + 220*10 = 2290 MB
    job = Job(job_id="x", command=[], estimated_tick_count=10_000_000, symbol="EURUSD")
    est = sched.estimate_memory_mb(job)
    assert est < 1000.0  # trusts the (much lower) calibrated figure, not the formula


def test_load_from_logs_parses_and_joins_real_shaped_data(tmp_path):
    catalog_dir = tmp_path / "run_catalog" / "EURUSD_test"
    catalog_dir.mkdir(parents=True)
    card = {
        "run_id": "abc123", "symbol": "EURUSD",
        "config": {
            "grid_step_base_pips_buy": 15, "grid_step_base_pips_sell": 17,
            "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 22,
            "mult_stop_base_buy": 5, "mult_stop_base_sell": 5,
            "multi_lots_factor_base_buy": 1.4, "multi_lots_factor_base_sell": 1.4,
        },
    }
    card_path = catalog_dir / "EURUSD_x_abc123.json"
    card_path.write_text(json.dumps(card), encoding="utf-8")

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_path = log_dir / "campaign.log"
    log_path.write_text(
        "[continuous] 1/10 told\n"
        "[mem-calibration] run=abc123 tick_count=12345678 peak_memory_mb=987.6 estimated_memory_mb=1520.6\n",
        encoding="utf-8",
    )

    store = load_from_logs(str(log_dir / "*.log"), str(tmp_path / "run_catalog" / "*" / "*.json"))
    assert len(store.records) == 1
    r = store.records[0]
    assert r.symbol == "EURUSD"
    assert r.tick_count == 12345678
    assert r.peak_memory_mb == pytest.approx(987.6)
    assert r.grid_step_pips == pytest.approx(16.0)  # (15+17)/2
    assert r.take_proffit_pips == pytest.approx(21.0)


def test_load_from_logs_skips_run_ids_with_no_catalog_match(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "campaign.log").write_text(
        "[mem-calibration] run=orphan999 tick_count=1000000 peak_memory_mb=500.0 estimated_memory_mb=1.0\n",
        encoding="utf-8",
    )
    store = load_from_logs(str(log_dir / "*.log"), str(tmp_path / "run_catalog" / "*" / "*.json"))
    assert store.records == []


def test_estimate_mb_does_not_extrapolate_across_wildly_different_tick_counts():
    """Regression test for a real 2026-07-17 finding: calibrated on
    ~11-36M-tick campaigns, the estimator extrapolated a ~6x-too-high
    memory-per-tick ratio onto a real 3.96M-tick job (the SAME class of
    mistake as the 2026-07-13 FARMNODE incident, "don't trust a borrowed
    memory-per-tick constant across a large change in window size" -
    just rediscovered one layer down, inside calibration itself). A
    query at a tick_count close to the SHORT-window cluster must prefer
    that cluster's own (much lower) ratio, not the long-window cluster's."""
    store = CalibrationStore()
    # long-window cluster: ~20M ticks, high absolute memory but a LOWER
    # per-tick ratio in this synthetic setup is irrelevant - the point is
    # the two clusters must not blend into each other
    for _ in range(5):
        store.add(_rec(tick_count=20_000_000, peak_memory_mb=13000.0))  # ratio 650/M
    # short-window cluster: ~4M ticks, much lower per-tick ratio (a fixed
    # base overhead amortizes differently at this scale)
    for _ in range(5):
        store.add(_rec(tick_count=4_000_000, peak_memory_mb=430.0))  # ratio ~107.5/M

    short_query = store.estimate_mb("EURUSD", 3_960_000)
    long_query = store.estimate_mb("EURUSD", 20_500_000)
    assert short_query < 800.0  # must land near the short-window cluster (430ish +margin), not ~2560
    assert long_query > 10_000.0  # must land near the long-window cluster, not get dragged down


def test_estimate_mb_refuses_to_extrapolate_when_no_neighbor_is_close_in_scale():
    """Regression test for the actual bug the scale guard fixes: when
    EVERY same-symbol record sits at a wildly different scale than the
    query (a real shape - this project's own campaign history for a
    symbol is often all one window length), calibration must decline
    rather than extrapolate a ratio measured at a different scale."""
    store = CalibrationStore()
    for _ in range(5):
        store.add(_rec(tick_count=15_000_000, peak_memory_mb=10000.0))  # all ~15M ticks
    # query at 4.6M ticks - more than max_scale_ratio (3x default) away
    # from the ONLY available scale
    assert store.estimate_mb("EURUSD", 4_600_000) is None
    # but a query still within 3x of the available history is fine
    assert store.estimate_mb("EURUSD", 6_000_000) is not None


def test_affine_branch_recovers_the_base_across_three_window_sizes():
    """T-196 п.3: тест на синтетике из трёх окон, которого требовала приёмка.

    Истина несёт БАЗУ: пик = 500 + 30 МБ на миллион тиков. Прежняя модель -
    отношение peak/ticks соседей, умноженное на тики запроса, - свободного
    члена не имеет и обязана врать в обе стороны: на окне КОРОЧЕ эталона
    занижать (база не успела амортизироваться), на ДЛИННЕЕ завышать. Числа
    ниже не подобраны, а посчитаны: отношение, снятое на 10M тиков, равно 80
    МБ на миллион, и оно даёт 240 на трёх миллионах против истинных 590
    (занижение на 59 процентов - тот самый класс, что загоняет машину в своп,
    T-003) и 2000 на двадцати пяти против 1250 (завышение на 60 процентов,
    оплаченное шириной фермы)."""
    store = CalibrationStore()
    for t in (2, 4, 6, 9, 12, 16, 22, 30):
        store.add(_rec(tick_count=t * 1_000_000, peak_memory_mb=500.0 + 30.0 * t))
    for q in (3, 10, 25):
        truth = 500.0 + 30.0 * q
        est = store.estimate_mb("EURUSD", q * 1_000_000)
        assert est is not None
        assert 0.9 <= est / truth <= 1.3, (q, est, truth)
    # и ровно там, где прежняя модель промахивалась сильнее всего
    assert store.estimate_mb("EURUSD", 3_000_000) < 800.0     # не 240
    assert store.estimate_mb("EURUSD", 25_000_000) < 1700.0   # не 2000


def test_affine_branch_refuses_on_a_narrow_tick_spread():
    """Отказ - часть модели, а не её сбой: на узком разбросе длин окна наклон
    неустойчив, подогнанная база уезжает, и работать обязан ПРЕЖНИЙ путь."""
    store = CalibrationStore()
    for i in range(12):                     # точек хватает, разброса нет
        store.add(_rec(tick_count=10_000_000 + i, peak_memory_mb=900.0 + i))
    assert store._fit_affine(
        [(r.tick_count, r.peak_memory_mb) for r in store.records]) is None
    got = store.estimate_mb("EURUSD", 10_000_000)
    assert got is not None and 850.0 < got < 1000.0   # прежний путь ответил
