# -*- coding: utf-8 -*-
"""T-176 follow-up: capped_income - деньги окна при явном потолке пола.

Мерилось 30.08 так: кампания, получившая доступ к семье выходов (рычаги
ПОЛА), купила доход/пол 4.86 -> 8.74 и проиграла ВСЕ десять окон вне
выборки с медианой -525. Дыра глубже эксплойта: отношение вознаграждает
капиталоэффективность, а она окупается только если освобождённый капитал
можно доложить. Депозит и лот у нас фиксированы.

Тесты идут ПАРАМИ "плохое отвергнуто И хорошее пропущено" - урок того же
дня: сторож, проверенный с одной стороны, кладёт боевой контур.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

from python_bridge.objective import (ObjectiveUnavailable,      # noqa: E402
                                     capped_income)


def _m(net_liq, floor_dollars, deposit=10000.0, trades=50):
    """Метрики с почасовой кривой, дающей ровно заданный пол.

    floor_of берёт |сумму минимумов сторон| и надбавку резерва, поэтому
    точное значение пола здесь не важно - важен ПОРЯДОК относительно
    потолка, а его задаёт одна глубокая точка."""
    return {
        "trades": trades, "net_profit_liquidation": net_liq,
        "deposit": deposit,
        "hourly_curves": {
            "long": {"hour_epoch": [0, 1], "floating_min": [0.0, -floor_dollars],
                     "margin_close": [0.0, 0.0]},
            "short": {"hour_epoch": [0, 1], "floating_min": [0.0, 0.0],
                      "margin_close": [0.0, 0.0]},
        },
    }


def test_money_wins_when_risk_fits():
    """Тот самый разворот: конфиг с БОЛЬШИМ полом, но большими деньгами,
    обязан обойти малый-и-бедный. Отношение ставило их наоборот."""
    rich = capped_income(_m(2757.0, 758.0))
    poor = capped_income(_m(1577.0, 215.0))
    assert rich > poor, (rich, poor)
    assert rich == pytest.approx(2757.0)


def test_floor_above_the_line_is_refused_not_scored():
    """Пол выше доли депозита - отказ, а не плохой балл: риск задан ЛИНИЕЙ."""
    assert capped_income(_m(9999.0, 4000.0)) == -1000.0
    # и ровно на линии ещё проходит
    ok = capped_income(_m(100.0, 1000.0), cap_share=0.25)
    assert ok == pytest.approx(100.0)


def test_shrinking_the_floor_buys_nothing():
    """Эксплойт, ради которого всё затевалось: сжать пол вдесятеро при том же
    доходе. У отношения балл вырос бы в десять раз, здесь - не меняется."""
    a = capped_income(_m(1000.0, 2000.0))
    b = capped_income(_m(1000.0, 200.0))
    assert a == b == pytest.approx(1000.0)


def test_dead_config_is_punished_not_ignored():
    assert capped_income(_m(0.0, 100.0, trades=0)) == -1000.0


def test_missing_money_is_unavailable_not_zero():
    """Отсутствие данных обязано отличаться от отказа по риску."""
    m = _m(0.0, 100.0)
    m.pop("net_profit_liquidation")
    with pytest.raises(ObjectiveUnavailable):
        capped_income(m)


def test_losing_config_stays_negative_and_ranks_below_zero_earner():
    loss = capped_income(_m(-800.0, 500.0))
    flat = capped_income(_m(0.0, 500.0))
    assert loss < flat <= 0.0
