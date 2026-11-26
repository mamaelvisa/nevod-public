# -*- coding: utf-8 -*-
"""T-215 п.3: паспорт стоит В ЦЕЛЕВОЙ ФУНКЦИИ кампании, а не в пересуде.

ЧТО ЭТИ ТЕСТЫ СТЕРЕГУТ. T-214 (05.09) переотобрал верхнюю десятку каждого из
15 каталогов по consistent_income и отдал 150 карточек паспортному судье на
четырёх годах: паспортов НОЛЬ, отказ у всех 150 по no_dead_side и у 102 по
both_legs. Значит пересуд готовых карточек бесполезен - если верхушку выбрали
не по тому, паспортных в ней может не быть в принципе. Ворота обязаны стоять
ВНУТРИ критерия отбора, и тесты здесь проверяют ровно это: одноногая карточка,
карточка с корзиной старше 180 дней и карточка со стоп-аутом получают штраф
отказа, а дружественная - доход на доллар пола.

Прибор, а не арифметика движка: @pytest.mark.guard, гоняется на каждом коммите.
"""
import os
import sys
from datetime import datetime

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import passport_objective as po          # noqa: E402
from python_bridge.optimize_supervisor_config_fast import (  # noqa: E402
    _MO_OBJECTIVES, _SINGLE_OBJECTIVES, _objective_tuple, _parse_objectives,
    _passport_axis)

W0, W1 = datetime(2022, 6, 1), datetime(2026, 7, 15)


def _cycle(direction=1, open_time="2023-01-01T00:00", close_time="2023-01-05T00:00",
           lifetime_hours=96.0, profit=10.0, closed=True, levels=3):
    return {"direction": direction, "levels": levels, "open_time": open_time,
            "close_time": close_time, "lifetime_hours": lifetime_hours,
            "profit": profit, "closed": closed}


def _metrics(cycles, income=1000.0, floor=-500.0, trades=42, **extra):
    m = {"trades": trades, "net_profit_liquidation": income,
         "equity_max_drawdown": floor, "cycles": cycles}
    m.update(extra)
    return m


def _friendly_cycles():
    """Обе стороны в каждом году окна, ничего не висит, корзины короткие."""
    out = []
    for year in (2022, 2023, 2024, 2025, 2026):
        for d in (1, -1):
            out.append(_cycle(direction=d,
                              open_time="%d-06-02T00:00" % year,
                              close_time="%d-06-06T00:00" % year))
    return out


@pytest.fixture(autouse=True)
def _campaign(monkeypatch):
    """Контекст четырёхлетней кампании; лента не читается - экскурсия внутри."""
    import champion_judge as cj
    monkeypatch.setattr(cj, "max_excursion_date", lambda *a, **k: "2023-01-01")
    po.configure("EURCAD", W0, W1, deposit=90000.0, check_stop_out=True,
                 enable_swap=True, enable_commission=True)
    yield
    po.reset()


# --- регистрация критерия ------------------------------------------------------

def test_passport_is_registered_in_both_registries():
    assert "passport" in _SINGLE_OBJECTIVES, "--objective passport не выбирается"
    assert "passport" in _MO_OBJECTIVES, "--objectives passport не парсится"
    assert _MO_OBJECTIVES["passport"][0] == "maximize"


def test_parse_objectives_accepts_passport_as_a_pareto_axis():
    assert _parse_objectives("passport,net_profit_liquidation") == \
        ("passport", "net_profit_liquidation")
    # одна цель - это ОДНОцелевой путь, ровно как у всех прочих имён:
    # --objectives passport (без второй оси) уходит на --objective
    assert _parse_objectives("passport") == ()


def test_pareto_tuple_uses_the_passport_value():
    m = _metrics(_friendly_cycles())
    vals = _objective_tuple(m, ("passport", "net_profit_liquidation"))
    assert vals[0] == pytest.approx(2.0)
    assert vals[1] == pytest.approx(1000.0)


# --- дружественная карточка ----------------------------------------------------

def test_friendly_card_scores_income_over_floor():
    v = po.verdict(_metrics(_friendly_cycles(), income=1000.0, floor=-500.0))
    assert v["passed"], v["fail"]
    assert v["value"] == pytest.approx(2.0)
    assert po.passport_objective(_metrics(_friendly_cycles())) == pytest.approx(2.0)


def test_floor_never_divides_by_a_missing_drawdown():
    """Конфиг, чья плавающая не уходила в минус, требования капитала не имеет -
    делить на ноль нельзя, и «бесконечно хорошим» он тоже не становится."""
    v = po.verdict(_metrics(_friendly_cycles(), income=7.0, floor=0.0))
    assert v["floor"] >= 1.0
    assert v["value"] == pytest.approx(7.0)


# --- отказы --------------------------------------------------------------------

def test_dead_side_is_refused():
    """Одноногая карточка - тот самый брак, из-за которого заведена T-215."""
    cycles = [c for c in _friendly_cycles() if c["direction"] == 1]
    v = po.verdict(_metrics(cycles))
    assert not v["passed"] and "both_legs" in v["fail"], v
    assert po.passport_objective(_metrics(cycles)) == po.REFUSED


def test_basket_older_than_the_policy_threshold_is_refused():
    import champion_judge as cj
    limit = cj.POLICY["lab-4y"]["MAX_BASKET_DAYS"]
    cycles = _friendly_cycles()
    cycles[0]["lifetime_hours"] = (limit + 1) * 24.0
    v = po.verdict(_metrics(cycles))
    assert not v["passed"] and "no_dead_side" in v["fail"], v
    assert str(limit) in v["notes"]["no_dead_side"]


def test_basket_hanging_at_the_window_edge_is_refused():
    """Корзина, открытая в 2022 и не закрытая к срезу, - четырёхлетний висяк."""
    cycles = _friendly_cycles() + [_cycle(direction=-1, open_time="2022-06-07T00:00",
                                          close_time=None, closed=False,
                                          lifetime_hours=0.0, profit=-25000.0)]
    v = po.verdict(_metrics(cycles))
    assert not v["passed"] and "no_dead_side" in v["fail"], v


def test_stop_out_is_refused():
    m = _metrics(_friendly_cycles())
    m["stop_out"] = {"outcome": {"stopped_out": True}}
    v = po.verdict(m)
    assert not v["passed"] and "finite_deposit" in v["fail"], v


def test_stop_out_dict_that_did_not_fire_is_not_a_refusal():
    """Карточка диспетчера несёт stop_out словарём - истинным по факту
    существования; первый судья читал его как «да» (05.09)."""
    m = _metrics(_friendly_cycles())
    m["stop_out"] = {"outcome": {"stopped_out": False}}
    assert po.verdict(m)["passed"]


def test_a_config_that_never_traded_is_refused():
    assert po.passport_objective(_metrics([], trades=0)) == po.REFUSED


def test_card_without_a_cycle_list_is_not_judged_and_says_so():
    """compute_metrics кладёт в metrics['cycles'] ЧИСЛО; список туда кладёт
    кампания. Число здесь - «нечем судить», а не «висяков нет»."""
    ok, why = po.can_judge(_metrics(17))
    assert not ok and "числом" in why
    assert po.verdict(_metrics(17))["value"] == po.REFUSED
    ok, _ = po.can_judge(_metrics(_friendly_cycles()))
    assert ok


# --- строка старта и счётчики --------------------------------------------------

def test_gates_line_names_the_objective_and_the_live_gates():
    line = po.gates_line()
    assert "passport" in line
    assert "both_legs" in line and "no_dead_side" in line and "finite_deposit" in line
    assert "окно проходит window_days и has_monster" in line
    assert "−" not in line and "×" not in line, "ASCII-математика рядом с числами"


def test_short_window_defers_the_window_criterion_and_still_scores(monkeypatch):
    """Окно кампании короче 1000 дней - критерий window_days отложен судье
    четырёх лет, но по конфиговым критериям кампания всё равно судит."""
    import champion_judge as cj
    monkeypatch.setattr(cj, "max_excursion_date", lambda *a, **k: "2023-01-01")
    po.configure("EURCAD", datetime(2025, 1, 2), datetime(2025, 6, 1),
                 deposit=90000.0, check_stop_out=True)
    line = po.gates_line()
    assert "ОТЛОЖЕНО СУДЬЕ 4 ЛЕТ" in line and "window_days" in line
    assert "has_monster" in line, "экскурсия 2023 вне окна 2025 - тоже отложена"
    cycles = [_cycle(direction=1, open_time="2025-02-01T00:00", close_time="2025-02-05T00:00"),
              _cycle(direction=-1, open_time="2025-03-01T00:00", close_time="2025-03-05T00:00")]
    assert po.verdict(_metrics(cycles, income=300.0, floor=-100.0))["value"] == \
        pytest.approx(3.0)


def test_short_window_says_no_dead_side_cannot_bite(monkeypatch):
    """05.09, офлайновый прогон по 4734 карточкам V9_*_CONS: на окне
    2025-01-01..2025-06-01 no_dead_side не срезал НИ ОДНОЙ - и не мог, корзина
    не живёт дольше окна, а 151 дн короче порога 180. Ворота, которые не могут
    сработать, обязаны называться отложенными, иначе кампания зовётся
    паспортной, будучи income_per_floor."""
    import champion_judge as cj
    monkeypatch.setattr(cj, "max_excursion_date", lambda *a, **k: "2023-01-01")
    po.configure("EURCAD", datetime(2025, 1, 1), datetime(2025, 6, 1),
                 deposit=10000.0, check_stop_out=False)
    assert po.vacuous_no_dead_side()
    assert po.live_criteria() == ["both_legs"]
    line = po.gates_line()
    assert "no_dead_side (окно 151 дн короче порога 180" in line
    assert "вырождается в income_per_floor" in line


def test_four_year_window_keeps_no_dead_side_live():
    assert not po.vacuous_no_dead_side()
    assert po.live_criteria() == ["both_legs", "no_dead_side", "finite_deposit"]


def test_summary_line_counts_refusals():
    po.passport_objective(_metrics(_friendly_cycles()))
    po.passport_objective(_metrics([c for c in _friendly_cycles() if c["direction"] == 1]))
    line = po.summary_line()
    assert po.stats["n"] == 2 and po.stats["refused"] == 1 and po.stats["scored"] == 1
    assert "both_legs" in line


def test_axis_without_a_campaign_context_refuses_instead_of_scoring(capsys):
    """Без контекста «доход/пол» неотличим от income_per_floor - молча вернуть
    его значило бы вернуть кампанию к тому, что T-214 измерил как непригодное."""
    po.reset()
    assert _passport_axis(_metrics(_friendly_cycles())) == po.REFUSED
    assert "контекст кампании не задан" in capsys.readouterr().err
