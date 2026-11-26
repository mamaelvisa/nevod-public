# -*- coding: utf-8 -*-
"""T-176: комплексный критерий - устойчивость ворота, деньги цель, пол линия.

Пары "плохое отвергнуто И хорошее пропущено" обязательны: 30.08 восемь
зелёных тестов на числах инцидента не поймали, что сторож кладёт боевой
контур, ровно потому что все проверяли опасный случай.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

from python_bridge.objective import (ObjectiveUnavailable,       # noqa: E402
                                     consistent_income)


def _m(net_liq, floor_dollars, subs, deposit=10000.0, trades=50):
    return {
        "trades": trades, "net_profit_liquidation": net_liq,
        "deposit": deposit,
        "sub_periods": [{"net_profit_liquidation": v} for v in subs],
        "hourly_curves": {
            "long": {"hour_epoch": [0, 1], "floating_min": [0.0, -floor_dollars],
                     "margin_close": [0.0, 0.0]},
            "short": {"hour_epoch": [0, 1], "floating_min": [0.0, 0.0],
                      "margin_close": [0.0, 0.0]},
        },
    }


def test_consistent_earner_scores_its_money():
    """Четыре под-периода из пяти в плюсе, пол в норме - берём деньги."""
    v = consistent_income(_m(2000.0, 700.0, [300, 400, -100, 500, 900]))
    assert v == pytest.approx(2000.0)


def test_lucky_one_period_config_is_gated_out():
    """ТОТ САМЫЙ СЛУЧАЙ: те же деньги окна, но заработаны одним периодом из
    пяти. Агрегат их не различает, ворота устойчивости - различают."""
    lucky = consistent_income(_m(2000.0, 700.0, [-200, -150, 2600, -100, -150]))
    steady = consistent_income(_m(2000.0, 700.0, [300, 400, -100, 500, 900]))
    assert lucky < 0 < steady
    assert lucky > -1000.0, "порядок между отсеянными обязан сохраняться"


def test_gated_configs_keep_a_gradient_between_themselves():
    """Плато из одинаковых -1000 лишило бы оптимизатор направления."""
    worse = consistent_income(_m(100.0, 700.0, [-1, -1, -1, -1, 5]))
    better = consistent_income(_m(100.0, 700.0, [-1, -1, 5, 5, -1]))
    assert worse < better < 0


def test_floor_above_the_line_is_refused_regardless_of_consistency():
    """Линия риска не перевешивается идеальной устойчивостью."""
    v = consistent_income(_m(5000.0, 4000.0, [900, 900, 900, 900, 900]))
    assert v == -1000.0


def test_shrinking_the_floor_buys_nothing():
    a = consistent_income(_m(1000.0, 2000.0, [300, 300, 300]))
    b = consistent_income(_m(1000.0, 200.0, [300, 300, 300]))
    assert a == b == pytest.approx(1000.0)


def test_too_few_sub_periods_is_unavailable_not_scored():
    with pytest.raises(ObjectiveUnavailable):
        consistent_income(_m(1000.0, 500.0, [300, 300]))


def test_dead_config_is_punished():
    assert consistent_income(_m(0.0, 100.0, [0, 0, 0], trades=0)) == -1000.0
