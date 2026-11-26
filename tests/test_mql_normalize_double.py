"""T-091: порт NormalizeDouble сверяется с ИЗМЕРЕННЫМ поведением терминала.

Все ожидания ниже - не вывод из документации, а числа, напечатанные самим
советником в тестере (`tools/tp_probe/tp_probe.mq5`, прогон 17.08.2026), плюс
четыре тейка, которые тестер реально выставил на штормовом окне.

Тест устроен так, чтобы падать ГРОМКО при возврате к `round()`: каждая точка
подобрана разводить кандидатов, и рядом записано, что дал бы питоновский
round, чтобы следующий читатель видел цену вопроса без прогона.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.engine.mql_math import normalize_double  # noqa: E402


# (значение, знаков, что напечатал MQL, что даёт питоновский round)
MEASURED = [
    # истинная середина: MQL от нуля, питон к чётному
    (0.125, 2, 0.13, 0.12),
    # двоичное 0.13500000000000001 - обе стороны вверх, контроль
    (0.135, 2, 0.14, 0.14),
    # двоичное 4364.73499999999967 - НИЖЕ середины, а MQL поднял:
    # округляется десятичное представление, не двоичное число
    (4364.735, 2, 4364.74, 4364.73),
    # двоичное 4364.72500000000036 - выше середины, обе вверх
    (4364.725, 2, 4364.73, 4364.73),
]


@pytest.mark.parametrize("value,digits,mql,py_round", MEASURED)
def test_matches_the_terminal(value, digits, mql, py_round):
    got = normalize_double(value, digits)
    assert got == mql, (
        f"NormalizeDouble({value!r}, {digits}) терминал дал {mql}, порт дал {got}. "
        f"Питоновский round дал бы {py_round}.")


def test_the_four_take_profits_the_tester_actually_set():
    """Штормовое окно, 2026-01-05: четыре одноордерные корзины подряд.

    Уровень = вход + 74 пункта + центовая комиссия/(лот x контракт) = вход +
    0.74 + 0.045. В двоичном виде он ложится на ulp НИЖЕ середины, и питоновский
    round дал бы на пункт меньше на каждой из четырёх.
    """
    cases = [(4363.94, 4364.73), (4364.86, 4365.65),
             (4365.90, 4366.69), (4366.82, 4367.61)]
    for open_price, tester_tp in cases:
        raw = open_price + 74 * 0.01 + 0.09 / (0.02 * 100.0)
        assert normalize_double(raw, 2) == tester_tp, (
            f"вход {open_price}: тестер поставил {tester_tp}, "
            f"порт дал {normalize_double(raw, 2)} (сырое {raw!r})")
        assert round(raw, 2) != tester_tp, (
            f"вход {open_price}: питоновский round вдруг совпал - "
            f"значит тест больше ничего не стережёт")


def test_negative_values_round_away_from_zero():
    """«Половина от нуля» - именно от нуля, а не всегда вверх."""
    assert normalize_double(-0.125, 2) == -0.13
    assert normalize_double(-4364.735, 2) == -4364.74


def test_zero_digits_and_degenerate_input():
    assert normalize_double(2.5, 0) == 3.0        # от нуля, round дал бы 2.0
    assert normalize_double(3.5, 0) == 4.0
    assert normalize_double(-2.5, 0) == -3.0
    assert normalize_double(1.0, 2) == 1.0
    assert normalize_double(0.0, 2) == 0.0


def test_ordinary_values_are_unchanged_by_the_port():
    """Подавляющее большинство цен не лежит у середины, и там порт обязан
    совпадать с прежним поведением - иначе правка тронула бы всё подряд."""
    for v in (1.23456, 4363.94, 0.4357, 2.32463, 1234.5678, 0.0872788):
        assert normalize_double(v, 2) == round(v, 2), v
        assert normalize_double(v, 5) == round(v, 5), v
