# -*- coding: utf-8 -*-
"""Ворота приёмки ноги: пара чисел вместо суммы, и честность про n.

ПОВОД (Т43, пункт 4.7 новой редакции гипотез). Всё до сих пор судится по
СУММЕ net_liq за 30 месяцев - худшая возможная метрика для стратегии с
редким крупным убытком: она вознаграждает ровно то поведение, которое
взрывается, потому что одна везучая история прячет хвост целиком.

ГЛАВНОЕ, ЧТО ВЫЯСНИЛОСЬ ПРИ ПОСТРОЕНИИ. Предложение из документа - судить
по (медиана, 5-й процентиль) - НЕВЫПОЛНИМО на наших данных: эмпирический
p-й процентиль требует не меньше 1/p наблюдений, то есть двадцати фолдов
для p=0.05, а walk-forward даёт десять. numpy на такой запрос вернёт число,
и число это - интерполяция между двумя худшими точками, которая пойдёт в
отчёт как «измеренный хвост». Тот же класс ложной уверенности, что отметка
verified на неразобранных данных.

Поэтому модуль отказывается называть процентиль, которого не может
оценить, и говорит, что именно он вернул.
"""
import pytest

from python_bridge import acceptance as acc


TEN = [200, 150, 120, 100, 90, 80, 60, 40, 20, -300]


def test_percentile_needs_one_over_p_observations():
    assert not acc.percentile_is_estimable(10, 0.05)   # нужно 20
    assert acc.percentile_is_estimable(20, 0.05)
    assert acc.percentile_is_estimable(10, 0.10)
    assert not acc.percentile_is_estimable(9, 0.10)


def test_ten_folds_step_down_to_p10_and_say_so():
    """Десять фолдов - ровно минимум для p10 и заведомо мало для p05."""
    tail, kind = acc.tail_statistic(TEN, p=0.05)
    assert kind == "p10"
    assert tail == -300


def test_too_few_folds_report_the_worst_and_label_it():
    """Пять фолдов не тянут даже p10: возвращается худший, и это сказано."""
    tail, kind = acc.tail_statistic([100, 50, -20, 30, 10], p=0.05)
    assert kind == "worst observed" and tail == -20


def test_verdict_names_the_downgrade_in_its_reasons():
    """Понижение до p10 обязано попасть в текст: иначе отчёт процитирует
    «5-й процентиль», которого никто не считал."""
    v = acc.judge(TEN, deposit=10000.0, p=0.05)
    assert any("не оценивается" in r for r in v.reasons)
    assert v.tail_kind == "p10"


def test_a_leg_with_a_ruinous_quarter_is_rejected():
    """Ровно тот случай, ради которого ворота и заводятся: сумма большая,
    один квартал уносит треть депозита."""
    vals = [900] * 9 + [-3500]
    v = acc.judge(vals, deposit=10000.0)
    assert sum(vals) > 0                       # сумма БЫ пропустила
    assert not v.accepted
    assert any("теряет" in r for r in v.reasons)


def test_a_calm_leg_passes():
    vals = [117, 97, 95, -58, 60, 40, 80, 30, 55, -20]
    v = acc.judge(vals, deposit=10000.0)
    assert v.accepted


def test_negative_median_is_rejected_even_with_a_soft_tail():
    """Нога может не иметь страшного квартала и всё равно не зарабатывать.
    Сумма это скрывает, медиана - нет."""
    vals = [-50, -40, -30, -20, -10, 10, 20, 5, -5, -15]
    v = acc.judge(vals, deposit=10000.0)
    assert not v.accepted
    assert any("медианный фолд" in r for r in v.reasons)


def test_threshold_is_a_parameter_not_a_buried_constant():
    vals = [900] * 9 + [-1600]
    assert acc.judge(vals, 10000.0, max_quarter_loss_pct=20.0).accepted
    assert not acc.judge(vals, 10000.0, max_quarter_loss_pct=10.0).accepted


def test_empty_input_is_an_error_not_a_pass():
    """Нет фолдов - нет вердикта. Молчаливое «принята» на пустом входе
    было бы худшим из возможных поведений."""
    with pytest.raises(ValueError):
        acc.tail_statistic([])


def test_deposit_must_be_positive():
    with pytest.raises(ValueError):
        acc.judge(TEN, deposit=0.0)


def test_line_states_which_tail_was_used():
    v = acc.judge(TEN, deposit=10000.0)
    assert "p10" in v.line()
