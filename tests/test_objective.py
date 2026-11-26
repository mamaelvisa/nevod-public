# -*- coding: utf-8 -*-
"""T-072: целевая функция приёмки - инварианты и защита от расхождения копий.

Главный тест здесь - НЕ арифметика, а `test_legacy_matches_campaign`: копия
действующей целевой функции живёт в двух местах (кампания и модуль замера), а
этот проект уже терял эталон детерминизма ровно так - три файла, три разных
числа. Тест падает в тот день, когда копии разойдутся, а не через месяц.
"""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.objective import (  # noqa: E402
    MIN_FLOOR_USD, ObjectiveUnavailable, floor_of, gate_objective,
    hang_frequency, joint_floating, legacy_objective, median_ci,
    sub_period_incomes, wilson)
from scripts.objective_rerank import (  # noqa: E402
    compare, indistinguishable, kendall_tau_b, spearman, trial_row)


# ---------------------------------------------------------------------------
# фикстуры: одно испытание, посчитанное руками
# ---------------------------------------------------------------------------

def _curves(long_fmin, long_margin, short_fmin, short_margin, hours=None):
    hours = hours or list(range(len(long_fmin)))
    def side(fmin, margin):
        return {"hour_epoch": list(hours),
                "floating_min": list(fmin),
                "floating_max": [0.0] * len(fmin),
                "floating_close": list(fmin),
                "margin_close": list(margin)}
    return {"long": side(long_fmin, long_margin),
            "short": side(short_fmin, short_margin)}


#: суммарная плавающая [-120, -340, -60], суммарная маржа [15, 60, 10]:
#: пол so50 = (340 + 0.5 x 60) x 1.25 = 462.5
HAND = {
    "trades": 100,
    "net_profit": 1000.0,
    "net_profit_liquidation": 925.0,
    "equity_max_drawdown": 500.0,
    "equity_recovery_factor": 2.0,
    "hourly_curves": _curves([-100, -300, -50], [10, 40, 5],
                             [-20, -40, -10], [5, 20, 5]),
    "sub_periods": [
        {"net_profit": 200.0, "net_profit_liquidation": 200.0,
         "open_cycle_floating": 0.0},
        {"net_profit": 200.0, "net_profit_liquidation": 200.0,
         "open_cycle_floating": 0.0},
        {"net_profit": 250.0, "net_profit_liquidation": 200.0,
         "open_cycle_floating": -50.0},
        {"net_profit": 350.0, "net_profit_liquidation": 325.0,
         "open_cycle_floating": -25.0},
    ],
}
HAND_FLOOR = 462.5


# ---------------------------------------------------------------------------
# анти-расхождение: копия обязана совпадать с оригиналом кампании
# ---------------------------------------------------------------------------

def test_legacy_matches_campaign():
    from python_bridge.optimize_supervisor_config_fast import _objective_value

    cases = [
        {"trades": 0, "equity_recovery_factor": 9.0},
        {"trades": 10, "equity_recovery_factor": 2.5},
        {"trades": 10, "equity_recovery_factor": -1.25},
        {"trades": 10, "equity_recovery_factor": None, "net_profit": 300.0},
        {"trades": 10, "equity_recovery_factor": None, "net_profit": -300.0},
        {"trades": 10, "net_profit": 0.0},
    ]
    for m in cases:
        assert legacy_objective(m) == _objective_value(m), m


# ---------------------------------------------------------------------------
# пол считается по СЧЁТУ, а не по стороне
# ---------------------------------------------------------------------------

def test_joint_floating_sums_sides():
    fmin, margin, hours, mode = joint_floating(HAND["hourly_curves"])
    assert mode == "same_grid"
    assert list(fmin) == [-120.0, -340.0, -60.0]
    assert list(margin) == [15.0, 60.0, 10.0]
    assert hours.size == 3


def test_joint_floating_intersects_when_grids_differ():
    cur = _curves([-100, -300], [10, 40], [-20, -40], [5, 20])
    cur["short"]["hour_epoch"] = [1, 2]
    fmin, _margin, hours, mode = joint_floating(cur)
    assert mode == "intersect"
    assert list(hours) == [1]
    assert list(fmin) == [-320.0]


def test_joint_floating_single_side():
    cur = _curves([-100, -300], [10, 40], [-20, -40], [5, 20])
    del cur["short"]
    _fmin, _margin, _hours, mode = joint_floating(cur)
    assert mode == "single"


def test_floor_of_hand_computed():
    est, mode, hours = floor_of(HAND)
    assert mode == "same_grid" and hours == 3
    assert est.floor == pytest.approx(HAND_FLOOR)
    assert est.fmin == pytest.approx(-340.0)
    assert est.margin_peak == pytest.approx(60.0)


def test_no_curves_is_loud_not_zero():
    """Отсутствие данных обязано отличаться от «просадки не было»."""
    with pytest.raises(ObjectiveUnavailable):
        floor_of({"trades": 5, "net_profit_liquidation": 10.0})
    with pytest.raises(ObjectiveUnavailable):
        gate_objective({"trades": 5, "net_profit_liquidation": 10.0})


def test_zero_floor_refused_not_infinite():
    m = dict(HAND)
    m["hourly_curves"] = _curves([0, 0], [0, 0], [0, 0], [0, 0])
    with pytest.raises(ObjectiveUnavailable) as exc:
        gate_objective(m)
    assert str(MIN_FLOOR_USD).split(".")[0] in str(exc.value) or "пол" in str(exc.value)


# ---------------------------------------------------------------------------
# целевые функции
# ---------------------------------------------------------------------------

def test_gate_is_income_per_floor_dollar():
    assert gate_objective(HAND) == pytest.approx(925.0 / HAND_FLOOR)


def test_tail_uses_median_not_sum():
    # медиана под-периодов = 200, их четыре -> 800, а сумма была бы 925
    assert gate_objective(HAND, tail_safe=True) == pytest.approx(
        800.0 / HAND_FLOOR)


def test_dead_config_penalised_like_the_campaign():
    dead = dict(HAND, trades=0)
    assert gate_objective(dead) == -1000.0
    assert legacy_objective(dead) == -1000.0


def test_sub_period_incomes_prefer_liquidation():
    assert sub_period_incomes(HAND) == [200.0, 200.0, 200.0, 325.0]


def test_hang_frequency_counts_open_baskets():
    assert hang_frequency(HAND) == (2, 4)


def test_hang_frequency_falls_back_to_net_difference():
    m = {"sub_periods": [{"net_profit": 10.0,
                          "net_profit_liquidation": 10.0},
                         {"net_profit": 10.0,
                          "net_profit_liquidation": -5.0}]}
    assert hang_frequency(m) == (1, 2)


# ---------------------------------------------------------------------------
# статистика при alpha < 2
# ---------------------------------------------------------------------------

def test_wilson_reproduces_published_interval():
    """3 висяка из 18 кварталов = 5.8%..39.2% (docs/FINDINGS.md)."""
    lo, hi = wilson(3, 18)
    assert lo == pytest.approx(0.058, abs=0.002)
    assert hi == pytest.approx(0.392, abs=0.002)


def test_median_ci_absent_below_six_observations():
    """При n = 5 самый широкий интервал покрывает 93.75%, а не 95% - и
    выдумывать 95% на пяти точках нельзя."""
    assert math.isnan(median_ci([1, 2, 3, 4, 5])[0])
    lo, hi = median_ci([1, 2, 3, 4, 5, 6])
    assert lo <= 3.5 <= hi


def test_median_ci_on_eight_points_is_the_whole_range():
    """И это НЕ дефект, а ответ: на восьми наблюдениях честный
    непараметрический интервал для медианы - весь размах, то есть различить
    там нечего. Первая редакция теста требовала, чтобы выброс не попал в
    интервал, и честно упала: [x(1), x(8)] - единственный интервал с
    покрытием >= 95% при n = 8."""
    sample = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 1e9]
    lo, hi = median_ci(sample)
    assert (lo, hi) == (1.0, 1e9)


def test_median_ci_narrows_and_drops_the_outlier_when_n_grows():
    """При n = 21 интервал уже исключает единственный хвостовой розыгрыш -
    ровно то свойство, ради которого квантиль и берётся вместо суммы."""
    sample = [float(i) for i in range(1, 21)] + [1e9]
    lo, hi = median_ci(sample)
    assert lo <= 11.0 <= hi
    assert hi < 1e9


# ---------------------------------------------------------------------------
# ранговая арифметика замера
# ---------------------------------------------------------------------------

def test_rank_identities():
    x = [3.0, 1.0, 4.0, 1.5, 9.0, 2.6]
    assert spearman(x, x) == pytest.approx(1.0)
    assert spearman(x, [-v for v in x]) == pytest.approx(-1.0)
    assert kendall_tau_b(x, x) == pytest.approx(1.0)
    assert kendall_tau_b(x, [-v for v in x]) == pytest.approx(-1.0)


def test_spearman_handles_ties():
    a = [1.0, 1.0, 2.0, 3.0]
    b = [5.0, 5.0, 6.0, 7.0]
    assert spearman(a, b) == pytest.approx(1.0)


def test_compare_reports_champion_movement():
    rows = [{"run_id": "a", "x": 3.0, "y": 1.0},
            {"run_id": "b", "x": 2.0, "y": 2.0},
            {"run_id": "c", "x": 1.0, "y": 3.0}]
    res = compare(rows, "x", "y", top=2)
    assert res["n"] == 3
    assert res["spearman"] == pytest.approx(-1.0)
    assert res["champion_a"] == "a" and res["champion_a_rank_in_b"] == 3
    assert res["champion_b"] == "c" and res["champion_b_rank_in_a"] == 3
    assert res["top_overlap"] == 1


def test_trial_row_carries_everything_the_report_prints():
    row = trial_row("hand", HAND, "so50")
    assert row["recF"] == pytest.approx(2.0)
    assert row["gate"] == pytest.approx(925.0 / HAND_FLOOR)
    assert row["tail"] == pytest.approx(800.0 / HAND_FLOOR)
    assert row["floor"] == pytest.approx(HAND_FLOOR)
    assert row["hang_k"] == 2 and row["hang_n"] == 4
    assert row["n_sub"] == 4
    assert row["worst_sub"] == pytest.approx(200.0)


def test_default_objective_is_the_acceptance_gate():
    """Умолчание сменено решением оператора 15.08. Тест держит ОБА конца: и что
    оно теперь то самое, и что прежнее осталось выбираемым (обратный ход - один
    флаг, а не откат правки)."""
    from python_bridge.optimize_supervisor_config_fast import (
        DEFAULT_SINGLE_OBJECTIVE, _SINGLE_OBJECTIVES)

    assert DEFAULT_SINGLE_OBJECTIVE == "income_per_floor"
    assert "equity_recovery_factor" in _SINGLE_OBJECTIVES
    assert "income_per_floor_tail" in _SINGLE_OBJECTIVES


def test_reuse_refuses_a_card_it_cannot_score():
    """Карточка без кривых НЕ переиспользуется под воротами - её считают
    заново, а не штрафуют. Это и есть защита от T-073: конфиг не должен быть
    вычеркнут за дефект ЗАПИСИ месячной давности."""
    from python_bridge.optimize_supervisor_config_fast import (
        _reuse_rejected, _reuse_scorable)

    before = _reuse_rejected["n"]
    curveless = {"trades": 500, "net_profit": 900.0,
                 "net_profit_liquidation": 900.0}
    assert _reuse_scorable(curveless, "income_per_floor") is False
    assert _reuse_rejected["n"] == before + 1
    # ...а под ПРЕЖНИМ критерием та же карточка годится: recF кривых не просит
    assert _reuse_scorable(curveless, "equity_recovery_factor") is True
    assert _reuse_rejected["n"] == before + 1
    # полная карточка годится под обоими
    assert _reuse_scorable(HAND, "income_per_floor") is True


def test_dead_config_is_scorable_without_curves():
    """trades == 0 имеет законное значение (штраф) и пересчёта не требует -
    иначе кампания гоняла бы заново каждый мёртвый конфиг из картотеки."""
    from python_bridge.objective import can_score

    ok, reason = can_score({"trades": 0})
    assert ok and reason == ""


def test_indistinguishable_needs_a_band_and_says_when_absent():
    """На четырёх под-периодах полосы нет - и отчёт обязан это сказать,
    а не молча объявить лидера различимым."""
    rows = [trial_row("hand", HAND, "so50")]
    res = indistinguishable(rows, "gate", top=5)
    assert res.get("error") or res["n"] == 0
